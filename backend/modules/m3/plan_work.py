"""Durable P1 planned work commands. D remains the authority for the hold."""

import json
import os
import sqlite3
from contextlib import closing
from datetime import datetime
from time import time
from urllib.parse import quote
from uuid import uuid4

import httpx
from fastapi.responses import JSONResponse

from . import audit, cleanup, correction, notifications
from .dispatch import conflict
from .models import ApiError, forbidden
from .overdue import CAMPUS_TIME, record_due_stage
from .repair import perform
from .resource_client import ERROR_CODES, PENDING, RESTRICTION, same_instant


def enabled():
    return os.getenv("M3_P1_PLANNED_WORK") == "1"


def pending_on(db, order_id):
    return db.execute(
        """SELECT 1 FROM m3_plan_commands WHERE order_id=?
           AND state IN ('QUEUED','IN_FLIGHT','RESULT_UNKNOWN')""",
        (order_id,),
    ).fetchone()


def row_for(db, actor, key):
    return db.execute(
        "SELECT * FROM m3_plan_commands WHERE actor=? AND request_key=?", (actor, key)
    ).fetchone()


def read(store, actor, key):
    with closing(store.connect()) as db:
        db.row_factory = sqlite3.Row
        return row_for(db, actor, key)


def facts(db, order):
    known = {}
    for source, raw in db.execute(
        "SELECT resource_key,d_result FROM m3_resource_operations WHERE order_id=? AND state='SUCCEEDED'",
        (order["workOrderId"],),
    ):
        if raw:
            value = json.loads(raw)
            if value.get("kind") == "PLANNED_STOP":
                known[source] = value
    return known


def plan_window(fact):
    window = {
        "startAt": fact["effectiveAt"],
        "endAt": fact["plannedEndAt"] if fact.get("startedAt") else fact["endAt"],
    }
    if fact.get("startedAt"):
        window["startedAt"] = fact["startedAt"]
    return window


def target_for(order, source, fact):
    return {
        "restrictionId": fact["restrictionId"],
        "source": {
            "module": "M3",
            "businessId": order["workOrderId"],
            "resourceKey": source["resourceKey"],
        },
        "expectedRevision": fact["revision"],
    }


def begin(
    store,
    order_id,
    actor,
    key,
    fingerprint,
    operation,
    command,
    target,
    reference,
    event,
):
    with closing(store.connect()) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN IMMEDIATE")
        if store.replay(db, actor, key, fingerprint) is not None:
            return
        order = json.loads(
            db.execute(
                "SELECT document FROM m3_work_orders WHERE id=?", (order_id,)
            ).fetchone()[0]
        )
        if order["version"] != command.expectedVersion:
            raise ApiError(409, "VERSION_CONFLICT", "工单版本已更新，请刷新")
        if pending_on(db, order_id) or order["impact"] != "PLANNED_STOP":
            raise conflict("仅可操作当前没有在途操作的计划施工")
        if correction.state(order) in correction.OPEN:
            raise conflict("误停用更正处理中，请先核实更正结果")
        if any(
            source.get("operation", {}).get("status") in PENDING
            for source in order["resourceSync"]
        ):
            raise conflict("请先核实在途资源操作")
        if order["status"] not in {"SUBMITTED", "ASSIGNED"}:
            raise conflict("仅可操作尚未开工的计划")
        if operation == "M310" and (
            order["status"] != "ASSIGNED" or order.get("workerId") != actor
        ):
            raise forbidden()

        known = facts(db, order)
        selected = []
        for source in order["resourceSync"]:
            fact = known.get(source["resourceKey"])
            if operation == "M321" and source.get("restrictionId") != target:
                continue
            if source["status"] in {"RELEASED", "CREATE_REJECTED", "NONE"}:
                continue
            if source["status"] != "ACTIVE" or not fact:
                raise conflict("请先核实计划限制及其版本")
            if fact.get("startedAt"):
                raise conflict("该计划已经开工")
            selected.append(target_for(order, source, fact))
        if not selected:
            raise conflict("缺少可操作的有效计划")
        path = RESTRICTION + "/" + quote(selected[0]["restrictionId"], safe="")
        body = {
            "source": selected[0]["source"],
            "expectedRevision": selected[0]["expectedRevision"],
            "delegation": {"actorId": actor, "authorizationRef": reference},
        }
        if operation == "M310":
            path += "/start"
            body["otherPlans"] = selected[1:]
        else:
            path += "/reschedule"
            body.update(
                effectiveAt=command.plannedStartAt,
                endAt=command.plannedEndAt,
                publicReason=command.reason.strip(),
            )

        now = datetime.now(CAMPUS_TIME)
        order["version"] += 1
        db.execute(
            "INSERT INTO m3_request_receipts VALUES (?,?,?,?,?)",
            (actor, key, fingerprint, order_id, "{}"),
        )
        db.execute(
            """INSERT INTO m3_plan_commands(actor,request_key,order_id,operation_type,
            d_request,path,payload,targets,event,state,updated_at)
            VALUES (?,?,?,?,?,?,?,?,?,'QUEUED',?)""",
            (
                actor,
                key,
                order_id,
                operation,
                uuid4().hex,
                path,
                json.dumps(body),
                json.dumps(selected),
                json.dumps(event),
                now.isoformat(),
            ),
        )
        public = cleanup.public_status(row_for(db, actor, key))
        for source in order["resourceSync"]:
            if any(
                source["resourceKey"] == t["source"]["resourceKey"] for t in selected
            ):
                source["operation"] = public
        db.execute(
            "UPDATE m3_work_orders SET document=? WHERE id=?",
            (json.dumps(order), order_id),
        )


def same_target(result, expected):
    return (
        isinstance(result, dict)
        and result.get("restrictionId") == expected["restrictionId"]
        and result.get("source") == expected["source"]
        and result.get("status") == "ESTABLISHED"
        and result.get("kind") == "PLANNED_STOP"
        and type(result.get("revision")) is int
        and result["revision"] == expected["expectedRevision"] + 1
    )


def deliver(http, token, job):
    body = json.loads(job["payload"])
    reply = http.post(
        job["path"],
        json=body,
        headers={"Authorization": token, "Idempotency-Key": job["d_request"]},
    )
    result = reply.json()
    if not isinstance(result, dict):
        return "RESULT_UNKNOWN", None
    code = result.get("code")
    if (
        result.get("requestId") == job["d_request"]
        and isinstance(code, str)
        and reply.status_code == ERROR_CODES.get(code)
        and code
        in {
            "FORBIDDEN",
            "NOT_FOUND",
            "PLAN_CONFLICT",
            "VERSION_CONFLICT",
            "STATE_CONFLICT",
            "VALIDATION_ERROR",
        }
    ):
        return "FAILED", code
    if reply.status_code != 200:
        return "RESULT_UNKNOWN", None
    targets = json.loads(job["targets"])
    related = result.get("otherRestrictions", [])
    results = [result, *related] if isinstance(related, list) else []
    if len(results) != len(targets) or any(
        not same_target(fact, target)
        for fact, target in zip(results, targets, strict=True)
    ):
        return "RESULT_UNKNOWN", None
    if job["operation_type"] == "M310":
        for fact in results:
            if fact.get("endAt", "missing") is not None:
                return "RESULT_UNKNOWN", None
            window = plan_window(fact)
            start, opened, end = (
                datetime.fromisoformat(window[field])
                for field in ("startAt", "startedAt", "endAt")
            )
            if (
                any(instant.utcoffset() is None for instant in (start, opened, end))
                or not start <= opened < end
            ):
                return "RESULT_UNKNOWN", None
    elif (
        not same_instant(result.get("effectiveAt"), body["effectiveAt"])
        or not same_instant(result.get("endAt"), body["endAt"])
        or result.get("startedAt")
    ):
        return "RESULT_UNKNOWN", None
    result.pop("otherRestrictions", None)
    return "SUCCEEDED", results


def pending(store):
    with closing(store.connect()) as db:
        return db.execute(
            """SELECT actor,request_key FROM m3_plan_commands
               WHERE state IN ('QUEUED','IN_FLIGHT','RESULT_UNKNOWN') AND lease_until<=?
               ORDER BY updated_at LIMIT 50""",
            (time(),),
        ).fetchall()


def advance(store, http, token, actor, key):
    lease = time() + 30
    with closing(store.connect()) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN IMMEDIATE")
        job = row_for(db, actor, key)
        if not job or job["state"] not in PENDING or job["lease_until"] > time():
            return
        db.execute(
            "UPDATE m3_plan_commands SET state='IN_FLIGHT',lease_until=? WHERE actor=? AND request_key=?",
            (lease, actor, key),
        )
    try:
        state, data = deliver(http, token, job)
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        state, data = "RESULT_UNKNOWN", None
    now = datetime.now(CAMPUS_TIME)
    with closing(store.connect()) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN IMMEDIATE")
        current = row_for(db, actor, key)
        if current["lease_until"] != lease:
            return
        order = json.loads(
            db.execute(
                "SELECT document FROM m3_work_orders WHERE id=?", (job["order_id"],)
            ).fetchone()[0]
        )
        if state == "SUCCEEDED":
            for fact in data:
                db.execute(
                    "UPDATE m3_resource_operations SET d_result=? WHERE resource_key=? AND order_id=?",
                    (json.dumps(fact), fact["source"]["resourceKey"], job["order_id"]),
                )
                for entry in order["resourceSync"]:
                    if entry["resourceKey"] == fact["source"]["resourceKey"]:
                        entry["plan"] = plan_window(fact)
            if job["operation_type"] == "M310" and order["impact"] != "PLANNED_STOP":
                state, data = "FAILED", "STATE_CONFLICT"

        if state == "SUCCEEDED":
            op = job["operation_type"]
            order["version"] += 1
            if op == "M310":
                instant = datetime.fromisoformat(data[0]["startedAt"]).astimezone(
                    CAMPUS_TIME
                )
                record_due_stage(db, order, instant)
                perform(order, op, None, actor, instant)
                notifications.enqueue(db, order, notifications.EVENTS[op])
            db.execute(
                "INSERT INTO m3_dispatch_events VALUES (?,?,?,?,?,?,?,?)",
                (
                    job["order_id"],
                    order["version"],
                    op,
                    actor,
                    now.isoformat(),
                    order["round"],
                    "{}",
                    order.get("workerId"),
                ),
            )
        if state in {"SUCCEEDED", "FAILED"}:
            audit.enqueue(db, json.loads(job["event"]))
        error = (
            {
                "code": data,
                "message": "已有预约与施工影响重叠，请保留预约并重新安排施工"
                if data == "PLAN_CONFLICT"
                else "计划操作未完成，请刷新工单并核实当前状态",
                "requestId": key,
            }
            if state == "FAILED"
            else None
        )
        db.execute(
            """UPDATE m3_plan_commands SET state=?,error=?,updated_at=?,lease_until=?,
               payload=CASE WHEN ? THEN NULL ELSE payload END
               WHERE actor=? AND request_key=?""",
            (
                state,
                json.dumps(error),
                now.isoformat(),
                time() + 2 if state in PENDING else 0,
                state not in PENDING,
                actor,
                key,
            ),
        )
        cleanup.update_links(order, row_for(db, actor, key))
        document = json.dumps(order)
        db.execute(
            "UPDATE m3_work_orders SET status=?,document=? WHERE id=?",
            (order["status"], document, job["order_id"]),
        )
        if state == "SUCCEEDED":
            db.execute(
                "UPDATE m3_request_receipts SET original_result=? WHERE actor=? AND request_key=?",
                (document, actor, key),
            )


def apply_request(
    d,
    store,
    context,
    record,
    order,
    key,
    fingerprint,
    operation,
    command,
    target,
    job,
    visible_detail,
):
    actor = context.userId
    if not job:
        if not enabled():
            raise conflict("计划施工 P1 未开启")
        room = order["roomId"]
        permission = (
            context.action(room, "M3_START", "M3_WORK")
            if operation == "M310"
            else context.action(room, "M3_PLAN", "M3_RESOURCE_CONTROL")
        )
        if operation == "M310" and order.get("workerId") != actor:
            raise forbidden()
        event = audit.event(operation, room, order["workOrderId"])
        reference = d.authorize(actor, room, permission, event)
        begin(
            store,
            order["workOrderId"],
            actor,
            key,
            fingerprint,
            operation,
            command,
            target,
            reference,
            event,
        )
        job = read(store, actor, key)
    if job["state"] in PENDING:
        try:
            advance(store, d.http, d.service_token(), actor, key)
            job = read(store, actor, key)
        except sqlite3.OperationalError:
            pass
    if job["state"] in PENDING:
        status = cleanup.public_status(job)
        return JSONResponse(
            status, status_code=202, headers={"Location": status["statusUrl"]}
        )
    if job["state"] == "FAILED":
        error = json.loads(job["error"])
        raise ApiError(
            ERROR_CODES.get(error["code"], 409), error["code"], error["message"]
        )
    result = visible_detail(context, record, store.previous(actor, key, fingerprint))
    result["plannedWorkEnabled"] = enabled()
    return result


def decorate(store, order):
    order["plannedWorkEnabled"] = True
    with closing(store.connect()) as db:
        known = facts(db, order)
    for entry in order["resourceSync"]:
        fact = known.get(entry["resourceKey"])
        if fact:
            entry["plan"] = plan_window(fact)


def check_protected(d, store, order):
    with closing(store.connect()) as db:
        known = facts(db, order)
    active = 0
    for entry in order["resourceSync"]:
        if entry["status"] in {"NONE", "RELEASED", "CREATE_REJECTED"}:
            continue
        fact = known.get(entry["resourceKey"])
        if (
            entry["status"] != "ACTIVE"
            or not fact
            or not fact.get("startedAt")
            or entry.get("restrictionId") != fact["restrictionId"]
        ):
            raise conflict("计划施工限制未确认")
        try:
            response = d.http.get(
                RESTRICTION + "/" + quote(fact["restrictionId"], safe=""),
                headers={"Authorization": d.service_token()},
            )
            live = response.json()
            if not isinstance(live, dict) or (
                response.status_code != 200
                or any(
                    live.get(field) != fact.get(field)
                    for field in (
                        "source",
                        "restrictionId",
                        "startedAt",
                        "effectiveAt",
                        "plannedEndAt",
                        "revision",
                        "roomId",
                        "scope",
                        "seatId",
                    )
                )
                or live.get("status") != "ESTABLISHED"
                or live.get("endAt", "missing") is not None
            ):
                raise conflict("D 未确认施工所需限制仍然生效")
        except (httpx.HTTPError, ValueError, TypeError) as exc:
            raise conflict("暂时无法核实施工限制") from exc
        active += 1
    if not active:
        raise conflict("缺少正在施工的有效限制")
