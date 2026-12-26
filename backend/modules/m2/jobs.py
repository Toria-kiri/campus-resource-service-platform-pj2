"""Recover M2's original D operations and maintain timed application states."""

import json
import logging
import sqlite3
from urllib.parse import quote

from database.migrate import MigrationError

from . import flow, rules, store
from .d_client import Directory, object_value, unavailable

logger = logging.getLogger(__name__)


def claim_matches(claim, value):
    return (
        claim.get("source") == flow.source(value)
        and claim.get("kind") == "WHOLE_ROOM"
        and claim.get("roomId") == value["roomId"]
        and claim.get("plannedStartAt") is not None
        and rules.local(claim["plannedStartAt"]) == rules.local(value["startAt"])
        and rules.local(claim["plannedEndAt"]) == rules.local(value["endAt"])
        and isinstance(claim.get("claimId"), str)
        and type(claim.get("revision")) is int
        and claim["revision"] >= 1
    )


def read_claim(directory, claim_id, value):
    response = directory.call(
        "GET", f"/service/v1/d/claims/{quote(claim_id, safe='')}", service=True
    )
    if response.status_code != 200:
        raise unavailable()
    claim = object_value(response)
    if not claim_matches(claim, value):
        raise unavailable()
    return claim


def failed(db, row, clock, code, message):
    store.finish(
        db,
        row,
        "FAILED",
        clock,
        error={
            "code": code,
            "message": message,
            "requestId": row["request_id"],
        },
    )


def close(directory, value, request_id):
    response = directory.call(
        "POST",
        f"/service/v1/d/operations/{request_id}/close",
        service=True,
        key=request_id + "-close",
        json={"source": flow.source(value), "reason": "M2审批截止或受停用影响"},
    )
    if response.status_code != 200:
        return False
    result = object_value(response)
    return (
        result.get("creationRequestId") == request_id
        and result.get("source") == flow.source(value)
        and result.get("creationFenced") is True
        and result.get("resourceCleared") is True
    )


def save_candidate(path, row, value, claim):
    """Persist a local approval candidate before proving it survived the commit."""
    approval = json.loads(row["resource_command"]).get("approvalAudit")
    request_id = row["request_id"]
    cutoff = rules.local(value["finalizeBefore"])
    if (
        not claim_matches(claim, value)
        or claim.get("status") != "ESTABLISHED"
        or not isinstance(claim.get("confirmedAt"), str)
        or rules.local(claim["confirmedAt"]) >= cutoff
    ):
        return
    with store.transaction(path, write=True) as db:
        current = store.get(db, value["applicationId"])
        if (
            current["status"] != "CONFIRMING"
            or rules.now() >= cutoff
            or has_pending_restriction(db, current)
        ):
            return
        db.execute(
            "UPDATE m2_requests SET resource_command=? WHERE request_id=?",
            (
                store.encode(
                    {
                        "action": "approval_candidate",
                        "claim": claim,
                        "approvalAudit": approval,
                    }
                ),
                request_id,
            ),
        )
    # Observing the transaction return before the cutoff is conservative proof
    # of the durable local decision. An unobserved commit is never published.
    observed = rules.now()
    if observed >= cutoff:
        return
    with store.transaction(path, write=True) as db:
        current = store.get(db, value["applicationId"])
        pending = store.get_request(db, request_id)
        if (
            current["status"] != "CONFIRMING"
            or not pending["resource_command"]
            or has_pending_restriction(db, current)
        ):
            return
        approved_at = rules.now()
        if approved_at >= cutoff:
            return
        current["claimId"] = claim["claimId"]
        current["claimRevision"] = claim["revision"]
        current["approvedAt"] = approved_at.isoformat()
        store.transition(
            db,
            current,
            "APPROVED",
            row["actor_id"],
            "APPROVED",
            approved_at,
            audit=approval,
            notice="APPROVAL_RESULT",
        )
        store.finish(db, row, "SUCCEEDED", approved_at)


def has_pending_restriction(db, value):
    start, end = rules.local(value["startAt"]), rules.local(value["endAt"])
    for row in db.execute(
        "SELECT snapshot FROM m2_restriction_events WHERE status != 'COMPLETED'"
    ):
        event = json.loads(row["snapshot"])
        if (
            event["roomId"] == value["roomId"]
            and event["eventType"] == "ESTABLISHED"
            and event.get("scope", "ROOM") == "ROOM"
            and rules.local(event["effectiveAt"]) < end
            and (not event["endAt"] or start < rules.local(event["endAt"]))
        ):
            return True
    return False


def operation_claim(directory, row, value):
    rid = row["request_id"]
    response = directory.call("GET", f"/service/v1/d/operations/{rid}", service=True)
    if response.status_code != 200:
        return None
    fact = object_value(response)
    if (
        fact.get("requestId") != rid
        or fact.get("source") != flow.source(value)
        or fact.get("status") != "SUCCEEDED"
        or not isinstance(fact.get("resultId"), str)
    ):
        return None
    return read_claim(directory, fact["resultId"], value)


def advance_create(path, directory, row, value, command):
    rid = row["request_id"]
    if rules.now() >= rules.local(value["finalizeBefore"]):
        if close(directory, value, rid):
            with store.transaction(path, write=True) as db:
                current = store.get(db, value["applicationId"])
                if current["status"] == "CONFIRMING":
                    clock = rules.now()
                    current["cancelReason"] = "申请在最终截止前未完成确认"
                    store.transition(
                        db,
                        current,
                        "EXPIRED",
                        "SYSTEM",
                        "CUTOFF_CLEANED",
                        clock,
                        notice="APPROVAL_EXPIRED",
                    )
                    failed(
                        db, row, clock, "APPROVAL_EXPIRED", "审批超时，占用已核实清理"
                    )
        return
    if command["action"] == "approval_candidate":
        # A process may have restarted before observing the local commit.
        # Conservatively require a new before-cutoff durable decision.
        save_candidate(path, row, value, command["claim"])
        return
    claim = (
        operation_claim(directory, row, value)
        if row["operation_status"] != "QUEUED"
        else None
    )
    if claim:
        save_candidate(path, row, value, claim)
        return
    response = directory.call(
        "POST", "/service/v1/d/claims", service=True, key=rid, json=command["payload"]
    )
    if response.status_code == 201:
        save_candidate(path, row, value, object_value(response))
        return
    if (
        response.status_code == 409
        and object_value(response).get("code") == "RESOURCE_CONFLICT"
    ):
        with store.transaction(path, write=True) as db:
            current = store.get(db, value["applicationId"])
            if current["status"] == "CONFIRMING":
                clock = rules.now()
                current["cancelReason"] = "该时段已不可用"
                store.transition(
                    db,
                    current,
                    "CONFLICT_FAILED",
                    "SYSTEM",
                    "RESOURCE_CONFLICT",
                    clock,
                    notice="APPROVAL_RESULT",
                )
                failed(db, row, clock, "RESOURCE_CONFLICT", "该时段已不可用")


def release(directory, value, claim_id, payload, key):
    response = directory.call(
        "POST",
        f"/service/v1/d/claims/{quote(claim_id, safe='')}/release",
        service=True,
        key=key,
        json=payload,
    )
    if response.status_code == 200:
        claim = object_value(response)
    elif response.status_code in {202, 404, 409}:
        claim = read_claim(directory, claim_id, value)
    else:
        return False
    return (
        claim_matches(claim, value)
        and claim.get("claimId") == claim_id
        and rules.local(claim["effectiveEndAt"]) <= rules.local(payload["releaseFrom"])
    )


def advance_withdraw(path, directory, row, value, command):
    if not release(
        directory, value, command["claimId"], command["payload"], row["request_id"]
    ):
        return
    with store.transaction(path, write=True) as db:
        current = store.get(db, value["applicationId"])
        clock = rules.now()
        if current["status"] == "APPROVED":
            current["cancelReason"] = "申请人撤销"
            store.transition(
                db,
                current,
                "WITHDRAWN",
                row["actor_id"],
                "WITHDRAW",
                clock,
                audit=command.get("withdrawAudit"),
            )
        store.finish(db, row, "SUCCEEDED", clock)


def advance_request(path, directory, request_id):
    with store.transaction(path, write=True) as db:
        row = store.get_request(db, request_id)
        if row["operation_status"] in store.TERMINAL_OPERATIONS:
            return
        value = store.get(db, row["application_id"])
        db.execute(
            "UPDATE m2_requests SET operation_status='IN_FLIGHT',updated_at=? WHERE request_id=?",
            (rules.now().isoformat(), request_id),
        )
    command = json.loads(row["resource_command"])
    try:
        if command["action"] == "release":
            advance_withdraw(path, directory, row, value, command)
        elif value["status"] == "CONFIRMING":
            advance_create(path, directory, row, value, command)
    except (rules.RuleError, KeyError, TypeError, ValueError):
        # A failed round never implies the original D write failed.
        pass
    with store.transaction(path, write=True) as db:
        latest = store.get_request(db, request_id)
        if latest["operation_status"] not in store.TERMINAL_OPERATIONS:
            store.uncertain(db, latest, rules.now())


def event_rows(path, event):
    clock = rules.local(event["effectiveAt"])
    stop_end = rules.local(event["endAt"]) if event["endAt"] else None
    with store.transaction(path) as db:
        rows = db.execute(
            """SELECT snapshot FROM m2_applications WHERE room_id=?
            AND status IN ('CONFIRMING','APPROVED','COMPLETED')""",
            (event["roomId"],),
        ).fetchall()
    for row in rows:
        value = json.loads(row["snapshot"])
        if clock < rules.local(value["endAt"]) and (
            stop_end is None or stop_end > rules.local(value["startAt"])
        ):
            yield value


def cancel_for_event(path, directory, event, value):
    app_id = value["applicationId"]
    if value["status"] == "CONFIRMING":
        with store.transaction(path) as db:
            request = db.execute(
                """SELECT * FROM m2_requests WHERE application_id=? AND resource_command IS NOT NULL
                AND action='DECIDE'""",
                (app_id,),
            ).fetchone()
        if request is None or not close(directory, value, request["request_id"]):
            return False
        terminal_end = None
    else:
        request = None
        terminal_end = max(
            rules.local(event["effectiveAt"]), rules.local(value["startAt"])
        )
        claim = read_claim(directory, value["claimId"], value)
        if rules.local(claim["effectiveEndAt"]) > terminal_end:
            command = {
                "source": flow.source(value),
                "expectedRevision": claim["revision"],
                "releaseFrom": terminal_end.isoformat(),
                "reasonCode": "SYSTEM_CANCELLED",
            }
            release_key = f"{event['eventId']}-{app_id}-{claim['revision']}"
            if not release(directory, value, claim["claimId"], command, release_key):
                return False
    with store.transaction(path, write=True) as db:
        current = store.get(db, app_id)
        if current["status"] in {"CONFIRMING", "APPROVED", "COMPLETED"}:
            clock = rules.now()
            current["cancelReason"] = event["publicReason"]
            current["actualEndAt"] = terminal_end.isoformat() if terminal_end else None
            current["coordinationAt"] = event["effectiveAt"]
            store.transition(
                db,
                current,
                "SYSTEM_CANCELLED",
                "SYSTEM",
                "RESTRICTION_CANCEL",
                clock,
                notice="SYSTEM_CANCELLED",
            )
            if request:
                failed(db, request, clock, "ROOM_UNAVAILABLE", "申请因教室停用已取消")
    return True


def advance_event(path, directory, row):
    event_id = row["event_id"]
    event = json.loads(row["snapshot"])
    response = directory.call(
        "GET",
        f"/service/v1/d/restriction-events/{quote(event_id, safe='')}",
        service=True,
    )
    if response.status_code != 200 or rules.restriction_facts(
        object_value(response)
    ) != rules.restriction_facts(event):
        return
    completed = True
    if event["eventType"] == "ESTABLISHED" and event.get("scope", "ROOM") == "ROOM":
        for value in event_rows(path, event):
            completed = cancel_for_event(path, directory, event, value) and completed
    with store.transaction(path, write=True) as db:
        db.execute(
            "UPDATE m2_restriction_events SET status=?,updated_at=? WHERE event_id=?",
            (
                "COMPLETED" if completed else "PROCESSING",
                rules.now().isoformat(),
                event_id,
            ),
        )


def tick(path, http):
    directory = Directory(http)
    # Restriction coordination has priority over publishing any delayed approval.
    with store.transaction(path) as db:
        events = db.execute(
            "SELECT * FROM m2_restriction_events WHERE status != 'COMPLETED' ORDER BY received_at"
        ).fetchall()
        requests = db.execute(
            "SELECT request_id FROM m2_requests WHERE resource_command IS NOT NULL ORDER BY updated_at"
        ).fetchall()
    for event in events:
        try:
            advance_event(path, directory, event)
        except (rules.RuleError, KeyError, TypeError, ValueError):
            continue
    for row in requests:
        advance_request(path, directory, row["request_id"])
    store.sweep(path, rules.now())
    with store.transaction(path) as db:
        outbox = db.execute(
            # Preserve old unbound rows for inspection without starving later mail.
            """SELECT * FROM m2_mail_audit_outbox
               WHERE endpoint IN ('notifications','bound-audit') ORDER BY rowid LIMIT 50"""
        ).fetchall()
    for event in outbox:
        payload = json.loads(event["payload"])
        endpoint = (
            "audit-events" if event["endpoint"] == "bound-audit" else "notifications"
        )
        try:
            response = directory.call(
                "POST",
                f"/service/v1/d/{endpoint}",
                service=True,
                key=event["event_id"],
                json=payload,
            )
            if endpoint == "audit-events":
                if response.status_code != 201:
                    continue
                receipt = object_value(response)
                if not (
                    receipt.get("auditId")
                    and receipt.get("recordedAt")
                    and all(
                        receipt.get(k) == payload[k]
                        for k in (
                            "businessModule",
                            "businessId",
                            "action",
                            "occurredAt",
                        )
                    )
                ):
                    continue
        except rules.RuleError:
            continue
        if response.status_code in {200, 201}:
            with store.transaction(path, write=True) as db:
                db.execute(
                    "DELETE FROM m2_mail_audit_outbox WHERE event_id=?",
                    (event["event_id"],),
                )


def run(path, http, stop, wake):
    while not stop.is_set():
        wake.clear()
        try:
            tick(path, http)
        except (sqlite3.Error, OSError, MigrationError):
            logger.warning("M2后台任务暂时无法访问业务库")
        wake.wait(timeout=60)
