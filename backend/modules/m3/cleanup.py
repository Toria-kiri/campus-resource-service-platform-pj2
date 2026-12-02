"""Persist and finish same-source D16/D12 writes after a technical acceptance."""

import json
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone
from urllib.parse import quote
from uuid import uuid4

import httpx

from .models import ApiError
from .resource_client import ERROR_CODES, NOTICE, PENDING, RESTRICTION, same_instant

CAMPUS = timezone(timedelta(hours=8))


def stamp():
    return datetime.now(CAMPUS).isoformat()


def start_cleanup(db, order, actor, key, reference, command, now):
    # Technical PASS is sufficient to retract ordinary notices. Stops require a separate safety decision.
    needs_safety = order["impact"] in {"PLANNED_STOP", "EMERGENCY_STOP"}
    if needs_safety and not command.confirmSafetyRecovery:
        return
    keys = [entry["resourceKey"] for entry in order["resourceSync"]]
    safety_ref = uuid4().hex if command.confirmSafetyRecovery else None
    db.execute(
        """INSERT INTO m3_acceptance_cleanup(actor,request_key,order_id,round,source_keys,
         accepted_at,updated_at,safety_ref,delegation,state) VALUES(?,?,?,?,?,?,?,?,?,'QUEUED')""",
        (
            actor,
            key,
            order["workOrderId"],
            order["round"],
            json.dumps(keys),
            now.isoformat(),
            now.isoformat(),
            safety_ref,
            reference if safety_ref else None,
        ),
    )


def public_status(row):
    result = {
        "module": "M3",
        "requestId": row["request_key"],
        "operationType": "M313",
        "targetId": row["order_id"],
        "status": row["state"],
        "updatedAt": row["updated_at"],
        "statusUrl": "/api/v1/m3/operations/" + quote(row["request_key"], safe=""),
    }
    if row["state"] == "SUCCEEDED":
        result.update(resultType="WORK_ORDER", resultId=row["order_id"])
    if row["state"] == "FAILED":
        result["error"] = json.loads(row["error"])
    return result


def update_links(order, group):
    operation = public_status(group)
    for entry in order["resourceSync"]:
        link = entry.get("operation", {})
        if (
            link.get("operationType") == "M313"
            and link.get("requestId") == group["request_key"]
            and link.get("status") != operation["status"]
        ):
            entry["operation"] = operation
            order["version"] += 1


def finish(db, row, order, state, code=None, message=None):
    error = (
        {"code": code, "message": message, "requestId": row["request_key"]}
        if code
        else None
    )
    updated_at = stamp()
    db.execute(
        "UPDATE m3_acceptance_cleanup SET state=?,error=?,updated_at=?,delegation=NULL WHERE actor=? AND request_key=?",
        (state, json.dumps(error), updated_at, row["actor"], row["request_key"]),
    )
    update_links(
        order,
        {
            **dict(row),
            "state": state,
            "updated_at": updated_at,
            "error": json.dumps(error),
        },
    )
    if state == "FAILED":
        entries = {e["resourceKey"]: e for e in order["resourceSync"]}
        for job in db.execute(
            "SELECT * FROM m3_release_jobs WHERE actor=? AND request_key=? AND state='QUEUED'",
            (row["actor"], row["request_key"]),
        ).fetchall():
            payload = json.loads(job["payload"])
            payload.pop("delegation", None)
            db.execute(
                "UPDATE m3_release_jobs SET payload=?,state='CANCELLED' WHERE d_request=?",
                (json.dumps(payload), job["d_request"]),
            )
            entry = entries[job["source_key"]]
            if entry["status"] == "RELEASE_PENDING":
                entry["status"] = "ACTIVE"
        db.execute(
            "UPDATE m3_work_orders SET document=? WHERE id=?",
            (json.dumps(order), row["order_id"]),
        )
    if state == "SUCCEEDED":
        order.update(
            status="COMPLETED",
            phase="TERMINAL",
            deadlineAt=None,
            version=order["version"] + 1,
        )
        snapshot = json.dumps(order)
        db.execute(
            "UPDATE m3_work_orders SET status='COMPLETED',document=? WHERE id=?",
            (snapshot, row["order_id"]),
        )
        db.execute(
            "UPDATE m3_request_receipts SET original_result=? WHERE actor=? AND request_key=?",
            (snapshot, row["actor"], row["request_key"]),
        )


def prepare(db, row, order):
    """Resolve resource creates, then queue one immutable release per confirmed source."""
    expected = set(json.loads(row["source_keys"]))
    entries = {e["resourceKey"]: e for e in order["resourceSync"]}
    if (
        set(entries) != expected
        or not set(order.get("activeNoticeIds", {})).issubset(expected)
        or order["round"] != row["round"]
        or order["status"] != "PENDING_ACCEPTANCE"
    ):
        finish(
            db,
            row,
            order,
            "FAILED",
            "STATE_CONFLICT",
            "资源影响或维修轮次已变化，原验收不能关闭工单",
        )
        return
    if db.execute(
        """SELECT 1 FROM m3_resource_operations WHERE order_id=?
        AND state IN ('QUEUED','IN_FLIGHT','RESULT_UNKNOWN') LIMIT 1""",
        (row["order_id"],),
    ).fetchone():
        return
    waiting = False
    for key, entry in entries.items():
        created = db.execute(
            "SELECT * FROM m3_resource_operations WHERE resource_key=? AND order_id=?",
            (key, row["order_id"]),
        ).fetchone()
        if created is None:
            finish(
                db,
                row,
                order,
                "FAILED",
                "RECOVERY_NOT_CONFIRMED",
                "缺少来源记录，须核实资源",
            )
            return
        job = db.execute(
            "SELECT state FROM m3_release_jobs WHERE actor=? AND request_key=? AND source_key=?",
            (row["actor"], row["request_key"], key),
        ).fetchone()
        if job:
            waiting |= job["state"] != "SUCCEEDED"
            continue
        prior = db.execute(
            """SELECT state FROM m3_release_jobs
            WHERE source_key=? AND state IN ('IN_FLIGHT','RESULT_UNKNOWN','SUCCEEDED')""",
            (key,),
        ).fetchone()
        if prior:
            waiting |= prior["state"] != "SUCCEEDED"
            continue
        if entry["status"] in {"CREATE_REJECTED", "RELEASED"}:
            continue
        if (
            created["state"] == "FAILED"
            and entry["status"] == "CREATE_FAILED"
            and json.loads(created["request_body"]).get("kind") == "EMERGENCY_STOP"
            and any(
                other.get("restrictionId")
                and other.get("scope", "ROOM") == entry.get("scope", "ROOM")
                and other.get("seatId") == entry.get("seatId")
                for other in entries.values()
            )
        ):
            # D definitively rejected this create. The replacement has a separate release job.
            continue
        if created["state"] != "SUCCEEDED":
            finish(
                db,
                row,
                order,
                "FAILED",
                "RECOVERY_NOT_CONFIRMED",
                "未核实该来源的安全状态",
            )
            return
        fact = json.loads(created["d_result"])
        source = {"module": "M3", "businessId": row["order_id"], "resourceKey": key}
        notice = order.get("activeNoticeIds", {}).get(key)
        if notice:
            if (
                fact.get("source") != source
                or fact.get("noticeId") != notice
                or type(fact.get("version")) is not int
            ):
                finish(
                    db,
                    row,
                    order,
                    "FAILED",
                    "VERSION_CONFLICT",
                    "缺少已确认的提示版本，须与 D 核实",
                )
                return
            resource_id = notice
            path = f"{NOTICE}/{quote(notice, safe='')}/retract"
            body = {"expectedVersion": fact["version"]}
        elif (
            entry.get("restrictionId")
            and entry["status"] == "ACTIVE"
            and row["safety_ref"]
        ):
            resource_id = entry["restrictionId"]
            if (
                fact.get("restrictionId") != resource_id
                or fact.get("source") != source
                or type(fact.get("revision")) is not int
            ):
                finish(
                    db, row, order, "FAILED", "VERSION_CONFLICT", "缺少限制来源或版本"
                )
                return
            path = f"{RESTRICTION}/{quote(resource_id, safe='')}/release"
            body = {
                "expectedRevision": fact["revision"],
                "source": source,
                "releasedAt": row["accepted_at"],
                "recoveryRef": row["safety_ref"],
                "delegation": {
                    "actorId": row["actor"],
                    "authorizationRef": row["delegation"],
                },
            }
            entry["status"] = "RELEASE_PENDING"
        else:
            finish(
                db, row, order, "FAILED", "RECOVERY_NOT_CONFIRMED", "来源尚未确认清理"
            )
            return
        db.execute(
            "INSERT INTO m3_release_jobs VALUES(?,?,?,?,?,?,?,'QUEUED')",
            (
                uuid4().hex,
                row["actor"],
                row["request_key"],
                key,
                path,
                json.dumps(body),
                resource_id,
            ),
        )
        entry["operation"] = public_status(row)
        order["version"] += 1
        waiting = True
    if not waiting:
        finish(db, row, order, "SUCCEEDED")
    else:
        db.execute(
            "UPDATE m3_work_orders SET document=? WHERE id=?",
            (json.dumps(order), row["order_id"]),
        )


def deliver(http, token, job, row):
    source = {
        "module": "M3",
        "businessId": row["order_id"],
        "resourceKey": job["source_key"],
    }
    if job["state"] != "QUEUED":
        op = http.get(
            "/service/v1/d/operations/" + job["d_request"],
            headers={"Authorization": token},
        )
        if op.status_code == 200:
            data = op.json()
            if (
                not isinstance(data, dict)
                or data.get("requestId") != job["d_request"]
                or data.get("module") != "D"
            ):
                return "RESULT_UNKNOWN", None
            if data.get("status") in PENDING:
                return "IN_FLIGHT", None
            if data.get("source") != source:
                return "RESULT_UNKNOWN", None
            if (
                data.get("status") == "SUCCEEDED"
                and data.get("resultId") == job["resource_id"]
            ):
                return "SUCCEEDED", None
            error = data.get("error")
            if (
                data.get("status") == "FAILED"
                and isinstance(error, dict)
                and isinstance(error.get("code"), str)
                and error["code"] in ERROR_CODES
            ):
                return "FAILED", error["code"]
            return "RESULT_UNKNOWN", None
        if op.status_code != 404 or row["state"] == "FAILED":
            return "RESULT_UNKNOWN", None
    body = json.loads(job["payload"])
    resp = http.post(
        job["path"],
        headers={"Authorization": token, "Idempotency-Key": job["d_request"]},
        json=body,
    )
    value = resp.json()
    if not isinstance(value, dict):
        return "RESULT_UNKNOWN", None
    if (
        resp.status_code == 202
        and value.get("requestId") == job["d_request"]
        and value.get("module") == "D"
    ):
        return "IN_FLIGHT", None
    if (
        value.get("requestId") == job["d_request"]
        and isinstance(value.get("code"), str)
        and resp.status_code == ERROR_CODES.get(value["code"])
        and (
            job["state"] == "QUEUED"
            or value["code"] not in {"UNAUTHORIZED", "FORBIDDEN", "NOT_FOUND"}
        )
    ):
        return "FAILED", value["code"]
    if (
        resp.status_code == 200
        and value.get("source") == source
        and value.get("roomId") == row["room"]
    ):
        if "expectedVersion" in body:
            if (
                value.get("active") is False
                and value.get("noticeId") == job["resource_id"]
                and type(value.get("version")) is int
                and value["version"] > body["expectedVersion"]
            ):
                return "SUCCEEDED", None
        elif (
            value.get("status") == "RELEASED"
            and value.get("restrictionId") == job["resource_id"]
            and type(value.get("revision")) is int
            and value["revision"] > body["expectedRevision"]
            and same_instant(value.get("releasedAt"), body["releasedAt"])
        ):
            return "SUCCEEDED", None
    return "RESULT_UNKNOWN", None


def advance(store, http, token, actor, key):
    with closing(store.connect()) as db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            """SELECT c.*,w.document,w.room FROM m3_acceptance_cleanup c JOIN m3_work_orders w
                ON w.id=c.order_id WHERE c.actor=? AND c.request_key=?""",
            (actor, key),
        ).fetchone()
        if not row or row["state"] == "SUCCEEDED":
            return
        if row["state"] in PENDING:
            prepare(db, row, json.loads(row["document"]))
        job = db.execute(
            """SELECT j.* FROM m3_release_jobs j JOIN m3_acceptance_cleanup c USING(actor,request_key)
            WHERE j.actor=? AND j.request_key=? AND (
                (c.state IN ('QUEUED','IN_FLIGHT','RESULT_UNKNOWN') AND j.state IN ('QUEUED','IN_FLIGHT','RESULT_UNKNOWN')) OR
                (c.state='FAILED' AND j.state IN ('IN_FLIGHT','RESULT_UNKNOWN')))
            ORDER BY j.rowid LIMIT 1""",
            (actor, key),
        ).fetchone()
        # prepare() may have invalidated this acceptance inside the transaction.
        row = db.execute(
            """SELECT c.*,w.room FROM m3_acceptance_cleanup c JOIN m3_work_orders w ON w.id=c.order_id
            WHERE c.actor=? AND c.request_key=?""",
            (actor, key),
        ).fetchone()
        if job:
            db.execute(
                "UPDATE m3_release_jobs SET state='IN_FLIGHT' WHERE d_request=?",
                (job["d_request"],),
            )
        db.execute(
            """UPDATE m3_acceptance_cleanup SET updated_at=?,
            state=CASE WHEN ? AND state IN ('QUEUED','RESULT_UNKNOWN') THEN 'IN_FLIGHT' ELSE state END
            WHERE actor=? AND request_key=? AND (state != 'SUCCEEDED')""",
            (stamp(), bool(job), actor, key),
        )
        db.commit()
    if job is None:
        return
    try:
        state, code = deliver(http, token, job, row)
    except (httpx.HTTPError, ValueError, TypeError):
        state, code = "RESULT_UNKNOWN", None
    with closing(store.connect()) as db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN IMMEDIATE")
        if not db.execute(
            """UPDATE m3_release_jobs SET state=? WHERE d_request=? AND state IN ('QUEUED','IN_FLIGHT','RESULT_UNKNOWN')""",
            (state, job["d_request"]),
        ).rowcount:
            return
        order = json.loads(
            db.execute(
                "SELECT document FROM m3_work_orders WHERE id=?", (row["order_id"],)
            ).fetchone()[0]
        )
        entry = next(
            e for e in order["resourceSync"] if e["resourceKey"] == job["source_key"]
        )
        # A late reply is evidence only about the exact source it names.
        if state == "SUCCEEDED":
            if "expectedVersion" in json.loads(job["payload"]):
                order["activeNoticeIds"].pop(job["source_key"], None)
            else:
                entry["status"] = "RELEASED"
            order["version"] += 1
        if state == "FAILED" and entry["status"] == "RELEASE_PENDING":
            entry["status"] = "ACTIVE"
            order["version"] += 1
        if state in {"FAILED", "SUCCEEDED"}:
            payload = json.loads(job["payload"])
            payload.pop("delegation", None)
            db.execute(
                "UPDATE m3_release_jobs SET payload=? WHERE d_request=?",
                (json.dumps(payload), job["d_request"]),
            )
        db.execute(
            "UPDATE m3_work_orders SET document=? WHERE id=?",
            (json.dumps(order), row["order_id"]),
        )
        current = db.execute(
            "SELECT * FROM m3_acceptance_cleanup WHERE actor=? AND request_key=?",
            (actor, key),
        ).fetchone()
        if current["state"] in PENDING:
            if state == "FAILED":
                finish(
                    db,
                    current,
                    order,
                    "FAILED",
                    code,
                    "D 拒绝了本次资源清理，工单保留待验收",
                )
            elif state == "SUCCEEDED":
                prepare(db, current, order)
            else:
                updated_at = stamp()
                db.execute(
                    "UPDATE m3_acceptance_cleanup SET state=?,updated_at=? WHERE actor=? AND request_key=?",
                    (state, updated_at, actor, key),
                )
                update_links(
                    order, {**dict(current), "state": state, "updated_at": updated_at}
                )
                db.execute(
                    "UPDATE m3_work_orders SET document=? WHERE id=?",
                    (json.dumps(order), row["order_id"]),
                )
        db.commit()


def pending(store):
    with closing(store.connect()) as db:
        return db.execute("""SELECT actor,request_key FROM m3_acceptance_cleanup
            WHERE state IN ('QUEUED','IN_FLIGHT','RESULT_UNKNOWN') OR (state='FAILED' AND EXISTS(
            SELECT 1 FROM m3_release_jobs j WHERE j.actor=m3_acceptance_cleanup.actor AND j.request_key=m3_acceptance_cleanup.request_key
            AND j.state IN ('IN_FLIGHT','RESULT_UNKNOWN'))) ORDER BY updated_at LIMIT 50""").fetchall()


def response(store, actor, key):
    with closing(store.connect()) as db:
        db.row_factory = sqlite3.Row
        row = db.execute(
            "SELECT * FROM m3_acceptance_cleanup WHERE actor=? AND request_key=?",
            (actor, key),
        ).fetchone()
        if not row:
            return None
        if row["state"] == "FAILED":
            error = json.loads(row["error"])
            raise ApiError(
                ERROR_CODES.get(error["code"], 409), error["code"], error["message"]
            )
        if row["state"] == "SUCCEEDED":
            return None
        return public_status(row)
