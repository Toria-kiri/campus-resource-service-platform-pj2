"""Withdraw one unstarted planned restriction without closing the work order."""

import json
from datetime import datetime, timedelta
from urllib.parse import quote
from uuid import uuid4

from .dispatch import conflict
from .models import not_found
from .resource_client import ERROR_CODES, PENDING, RESTRICTION, deliver_release


def start_withdraw(db, order, actor, key, reference, target, reason, now):
    oid = order["workOrderId"]
    # Before D assigns a restrictionId the published resourceKey identifies the generation.
    entries = [
        s
        for s in order["resourceSync"]
        if s.get("restrictionId", s["resourceKey"]) == target
    ]
    if len(entries) != 1:
        raise not_found()
    entry = entries[0]
    source_key = entry["resourceKey"]
    created = db.execute(
        "SELECT d_request,state,request_body,d_result FROM m3_resource_operations WHERE order_id=? AND resource_key=?",
        (oid, source_key),
    ).fetchone()
    if not created:
        raise conflict("缺少原计划记录")
    original, state, raw, result = created
    intent = json.loads(raw)
    if intent.get("kind") != "PLANNED_STOP":
        raise conflict("只能撤回计划停用")
    fact = json.loads(result) if state == "SUCCEEDED" else None
    plan_start = fact["effectiveAt"] if fact else intent["effectiveAt"]
    if (
        order["status"] not in {"SUBMITTED", "ASSIGNED"}
        or now >= datetime.fromisoformat(plan_start)
        or entry["status"] not in {"CREATE_PENDING", "ACTIVE"}
        or db.execute(
            "SELECT 1 FROM m3_dispatch_events WHERE order_id=? AND operation='M310'",
            (oid,),
        ).fetchone()
    ):
        raise conflict("计划已生效、已开工或当前来源不允许撤回")
    source = {"module": "M3", "businessId": oid, "resourceKey": source_key}
    recovery_ref = uuid4().hex
    if state in PENDING:
        resource_id = original
        path = "/service/v1/d/operations/" + quote(original, safe="") + "/close"
        body = {"source": source, "reason": reason.strip()}
        # Ignore any late local create response. D14 serializes with that exact request at D.
        db.execute(
            "UPDATE m3_resource_operations SET lease_owner=NULL,lease_until=0 WHERE d_request=?",
            (original,),
        )
    elif fact:
        resource_id = entry.get("restrictionId")
        if (
            not resource_id
            or fact.get("restrictionId") != resource_id
            or fact.get("source") != source
            or fact.get("kind") != "PLANNED_STOP"
            or type(fact.get("revision")) is not int
        ):
            raise conflict("缺少已核实的计划限制及版本")
        path = RESTRICTION + "/" + quote(resource_id, safe="") + "/release"
        body = {
            "source": source,
            "expectedRevision": fact["revision"],
            "releasedAt": now.isoformat(),
            "recoveryRef": recovery_ref,
            "delegation": {"actorId": actor, "authorizationRef": reference},
        }
    else:
        raise conflict("该来源没有可撤回的计划")
    stamp = now.isoformat()
    db.execute(
        """INSERT INTO m3_acceptance_cleanup(actor,request_key,order_id,round,source_keys,accepted_at,updated_at,
        safety_ref,state,operation_type,withdraw_source,plan_start) VALUES(?,?,?,?,?,?,?,?,'QUEUED','M317',?,?)""",
        (
            actor,
            key,
            oid,
            order["round"],
            json.dumps([source_key]),
            stamp,
            stamp,
            recovery_ref,
            source_key,
            plan_start,
        ),
    )
    db.execute(
        """INSERT INTO m3_release_jobs(d_request,actor,request_key,source_key,path,payload,resource_id,state)
        VALUES(?,?,?,?,?,?,?,'QUEUED')""",
        (uuid4().hex, actor, key, source_key, path, json.dumps(body), resource_id),
    )
    entry["status"] = "RELEASE_PENDING"
    entry["operation"] = {
        "module": "M3",
        "operationType": "M317",
        "status": "QUEUED",
        "requestId": key,
        "targetId": oid,
        "updatedAt": stamp,
        "statusUrl": "/api/v1/m3/operations/" + quote(key, safe=""),
    }
    db.execute(
        "UPDATE m3_work_orders SET document=? WHERE id=?", (json.dumps(order), oid)
    )


def restore_impact(db, order):
    """Use all remaining sources, including a newly reported emergency while withdrawal was pending."""
    intents = {
        key: json.loads(raw).get("kind", "NOTICE_ONLY")
        for key, raw in db.execute(
            "SELECT resource_key,request_body FROM m3_resource_operations WHERE order_id=?",
            (order["workOrderId"],),
        )
    }
    kinds = {
        intents[e["resourceKey"]]
        for e in order["resourceSync"]
        if e["status"] not in {"RELEASED", "CREATE_REJECTED"}
    }
    order["impact"] = next(
        (k for k in ("EMERGENCY_STOP", "PLANNED_STOP", "NOTICE_ONLY") if k in kinds),
        "UNASSESSED",
    )
    if order["impact"] == "UNASSESSED" and order["status"] == "SUBMITTED":
        reset_assessment(order)
    order["version"] += 1


def reset_assessment(order):
    """Re-enter assessment on the original clock, without granting a new deadline."""
    hours = 0.25 if order["urgency"] == "URGENT" else 2
    order.update(
        phase="AWAITING_ASSESSMENT",
        deadlineAt=(
            datetime.fromisoformat(order["createdAt"]) + timedelta(hours=hours)
        ).isoformat(),
    )


def record_fence(db, job, proof):
    db.execute(
        "UPDATE m3_release_jobs SET close_result=? WHERE d_request=?",
        (json.dumps(proof), job["d_request"]),
    )
    # The M314 workflow was superseded before local confirmation. Keep its original ID and audit history.
    db.execute(
        """UPDATE m3_resource_operations SET state='FAILED',http_status=409,lease_owner=NULL,lease_until=0,
        updated_at=?,request_body=json_remove(request_body,'$.delegation'),d_result=json_object(
        'code','STATE_CONFLICT','message','原计划确认已被同来源撤回取代','requestId',request_key)
        WHERE d_request=? AND state IN ('QUEUED','RESULT_UNKNOWN','IN_FLIGHT')""",
        (proof["closedAt"], job["resource_id"]),
    )


def deliver(http, token, job, row):
    if not job["path"].endswith("/close"):
        state, code = deliver_release(http, token, job, row)
        return state, code, None
    body = json.loads(job["payload"])
    headers = {"Authorization": token, "Idempotency-Key": job["d_request"]}
    deadline = datetime.fromisoformat(row["plan_start"])
    if datetime.now(deadline.tzinfo) >= deadline:
        if job["state"] == "QUEUED":
            return "FAILED", "STATE_CONFLICT", None
        # After the cutoff only retrieve an already-completed close using its original key.
        reply = http.get(
            "/service/v1/d/operations/" + job["d_request"],
            headers={"Authorization": token},
        )
        op = reply.json()
        if (
            reply.status_code != 200
            or not isinstance(op, dict)
            or op.get("module") != "D"
            or op.get("requestId") != job["d_request"]
            or op.get("source") != body["source"]
        ):
            return "RESULT_UNKNOWN", None, None
        if op.get("status") == "FAILED":
            error = op.get("error")
            if (
                isinstance(error, dict)
                and isinstance(error.get("code"), str)
                and error["code"] in ERROR_CODES
            ):
                return "FAILED", error["code"], None
        if op.get("status") != "SUCCEEDED":
            return "RESULT_UNKNOWN", None, None
    reply = http.post(job["path"], headers=headers, json=body)
    data = reply.json()
    if not isinstance(data, dict):
        return "RESULT_UNKNOWN", None, None
    if (
        reply.status_code == 200
        and data.get("creationRequestId") == job["resource_id"]
        and data.get("source") == body["source"]
        and data.get("creationFenced") is True
        and data.get("resourceCleared") is True
        and isinstance(data.get("closedAt"), str)
        and datetime.fromisoformat(data["closedAt"]).utcoffset() is not None
    ):
        return "SUCCEEDED", None, data
    if data.get("requestId") == job["d_request"]:
        if reply.status_code == 202 and data.get("module") == "D":
            return "IN_FLIGHT", None, None
        code = data.get("code")
        if (
            isinstance(code, str)
            and ERROR_CODES.get(code) == reply.status_code
            and (
                job["state"] == "QUEUED"
                or code not in {"FORBIDDEN", "NOT_FOUND", "UNAUTHORIZED"}
            )
        ):
            return "FAILED", code, None
    return "RESULT_UNKNOWN", None, None
