"""Persist and finish same-source D16/D12 writes after a technical acceptance."""

import json
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone
from urllib.parse import quote
from uuid import uuid4

import httpx

from . import correction, notifications, withdraw
from .dispatch import conflict
from .models import ApiError
from .overdue import record_due_stage
from .resource_client import ERROR_CODES, NOTICE, PENDING, RESTRICTION, deliver_release

CAMPUS = timezone(timedelta(hours=8))


def stamp():
    return datetime.now(CAMPUS).isoformat()


def correcting(order, operation):
    return (
        operation == "M315"
        and order["status"] == "SUBMITTED"
        and correction.state(order) == "RELEASING"
    )


def start_cleanup(db, order, actor, key, reference, operation, confirm_safety, now):
    # Technical PASS is sufficient to retract ordinary notices. Stops require a separate safety decision.
    needs_safety = order["impact"] in {"PLANNED_STOP", "EMERGENCY_STOP"}
    if operation == "M315":
        if not correcting(order, operation) and (
            not needs_safety
            or order["status"] != "PENDING_ACCEPTANCE"
            or order.get("reworkSources")
            or not any(
                a["decision"] == "PASS" and a["round"] == order["round"]
                for a in order.get("acceptances", [])
            )
        ):
            raise conflict("安全恢复需要当前维修轮次的独立验收通过及有效停用依据")
        if db.execute(
            """SELECT 1 FROM m3_acceptance_cleanup WHERE order_id=?
            AND state IN ('QUEUED','IN_FLIGHT','RESULT_UNKNOWN')""",
            (order["workOrderId"],),
        ).fetchone():
            raise conflict("工单已有在途资源清理，请查询原操作")
    if needs_safety and not confirm_safety:
        return
    keys = [entry["resourceKey"] for entry in order["resourceSync"]]
    safety_ref = uuid4().hex if confirm_safety else None
    db.execute(
        """INSERT INTO m3_acceptance_cleanup(actor,request_key,order_id,round,source_keys,
         accepted_at,updated_at,safety_ref,delegation,operation_type,state) VALUES(?,?,?,?,?,?,?,?,?,?,'QUEUED')""",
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
            operation,
        ),
    )


def public_status(row):
    result = {
        "module": "M3",
        "requestId": row["request_key"],
        "operationType": row["operation_type"],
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
            link.get("operationType") == group["operation_type"]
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
        if correcting(order, row["operation_type"]):
            order["stopCorrection"]["state"] = "VERIFIED"
            order["version"] += 1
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
        record_due_stage(db, order, datetime.fromisoformat(updated_at))
        if correcting(order, row["operation_type"]):
            # No repair took place. Keep the order open for a separate R11 decision.
            order["stopCorrection"]["state"] = "CLEARED"
            order.update(impact="UNASSESSED", version=order["version"] + 1)
            withdraw.reset_assessment(order)
        elif row["operation_type"] == "M317":
            withdraw.restore_impact(db, order)
        else:
            order.update(
                status="COMPLETED",
                phase="TERMINAL",
                deadlineAt=None,
                version=order["version"] + 1,
            )
            notifications.enqueue(db, order, "COMPLETE")
        snapshot = json.dumps(order)
        db.execute(
            "UPDATE m3_work_orders SET status=?,document=? WHERE id=?",
            (order["status"], snapshot, row["order_id"]),
        )
        db.execute(
            "UPDATE m3_request_receipts SET original_result=? WHERE actor=? AND request_key=?",
            (snapshot, row["actor"], row["request_key"]),
        )


def prepare(db, row, order):
    """Resolve resource creates, then queue one immutable release per confirmed source."""
    if row["operation_type"] == "M317":
        job = db.execute(
            "SELECT state FROM m3_release_jobs WHERE actor=? AND request_key=?",
            (row["actor"], row["request_key"]),
        ).fetchone()
        if job["state"] == "SUCCEEDED":
            finish(db, row, order, "SUCCEEDED")
        return
    expected = set(json.loads(row["source_keys"]))
    entries = {e["resourceKey"]: e for e in order["resourceSync"]}
    if (
        set(entries) != expected
        or not set(order.get("activeNoticeIds", {})).issubset(expected)
        or order["round"] != row["round"]
        or (
            order["status"] != "PENDING_ACCEPTANCE"
            and not correcting(order, row["operation_type"])
        )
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
            "INSERT INTO m3_release_jobs(d_request,actor,request_key,source_key,path,payload,resource_id,state) VALUES(?,?,?,?,?,?,?,'QUEUED')",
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
        evidence = None
        if row["operation_type"] == "M317":
            state, code, evidence = withdraw.deliver(http, token, job, row)
        else:
            state, code = deliver_release(http, token, job, row)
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
            if evidence:
                withdraw.record_fence(db, job, evidence)
            if "expectedVersion" in json.loads(job["payload"]):
                order["activeNoticeIds"].pop(job["source_key"], None)
            else:
                entry["status"] = "RELEASED"
            order["version"] += 1
        if state == "FAILED" and entry["status"] == "RELEASE_PENDING":
            entry["status"] = (
                "CREATE_PENDING" if job["path"].endswith("/close") else "ACTIVE"
            )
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
                    "资源清理未完成，请核实当前来源及操作结果",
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
