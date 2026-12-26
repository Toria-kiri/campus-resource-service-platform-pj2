"""Durable M314 intents and M318 operation receipts for M3."""

import json
import re
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta
from time import time
from typing import Annotated, Literal
from urllib.parse import quote
from uuid import uuid4

import httpx
from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    TypeAdapter,
    field_validator,
    model_validator,
)

from . import audit, cleanup, correction, plan_work
from .dispatch import conflict
from .models import ApiError, SeatId, WorkOrder, not_found
from .overdue import record_due_stage
from .repair import set_phase
from .resource_client import PENDING, deliver
from .store import CAMPUS_TIME, payload_hash


class ResourceImpact(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    expectedVersion: Annotated[int, Field(ge=1)]
    impact: Literal["NOTICE_ONLY", "PLANNED_STOP", "EMERGENCY_STOP"]
    publicReason: Annotated[str, Field(min_length=1, pattern=r"\S")]
    scope: Literal["ROOM", "SEAT"] = "ROOM"
    seatId: SeatId | None = None
    plannedStartAt: str | None = None
    plannedEndAt: str | None = None
    discoveredAt: str | None = None

    @field_validator(
        "plannedStartAt", "plannedEndAt", "discoveredAt", "seatId", mode="before"
    )
    @classmethod
    def omitted_not_null(cls, value):
        if value is None:
            raise ValueError("可选字段须省略或填写有效值")
        return value

    @field_validator("plannedStartAt", "plannedEndAt", "discoveredAt")
    @classmethod
    def timestamp(cls, value):
        # Retain the original string for the content-bound idempotency key.
        if not re.fullmatch(
            r"\d{4}-\d{2}-\d{2}[Tt]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})",
            value,
        ):
            raise ValueError("需要带时区的 RFC3339 时间")
        TypeAdapter(AwareDatetime).validate_python(value)
        return value

    @model_validator(mode="after")
    def check_shape(self):
        if (self.scope == "SEAT") != (self.seatId is not None):
            raise ValueError("座位范围与座位编号不匹配")
        planned = self.impact == "PLANNED_STOP"
        if (self.plannedStartAt is not None) != planned or (
            self.plannedEndAt is not None
        ) != planned:
            raise ValueError("计划停用须填写起止时间")
        return self


def status_url(key):
    return "/api/v1/m3/operations/" + quote(key, safe="")


def operation(row):
    result = {
        "requestId": row["request_key"],
        "module": "M3",
        "status": row["state"],
        "operationType": "M314",
        "targetId": row["order_id"],
        "updatedAt": row["updated_at"],
        "source": {
            "module": "M3",
            "businessId": row["order_id"],
            "resourceKey": row["resource_key"],
        },
        "statusUrl": status_url(row["request_key"]),
    }
    if row["state"] == "SUCCEEDED":
        result.update(resultType="WORK_ORDER", resultId=row["order_id"])
    elif row["state"] == "FAILED":
        result["error"] = json.loads(row["d_result"])
    return result


def check_new_source(db, order, command):
    # Never overwrite an existing stop with a notice, or retry an unknown create
    # with a new source. A new emergency may supersede a notice/planned stop.
    by_key = {entry["resourceKey"]: entry for entry in order["resourceSync"]}
    previous_ops = db.execute(
        "SELECT request_body,state,resource_key FROM m3_resource_operations WHERE order_id=?",
        (order["workOrderId"],),
    )
    for old in previous_ops:
        entry = by_key[old["resource_key"]]
        if old["state"] == "FAILED" or entry["status"] == "RELEASED":
            continue
        if command.impact != "EMERGENCY_STOP" and old["state"] in PENDING:
            raise conflict("请先核实在途资源操作")
        if (
            json.loads(old["request_body"]).get("kind", "NOTICE_ONLY") == command.impact
            and entry.get("scope", "ROOM") == command.scope
            and entry.get("seatId") == command.seatId
        ):
            if not (
                entry["status"] == "RELEASE_PENDING"
                and command.impact == "EMERGENCY_STOP"
            ):
                raise conflict("该范围已有同类资源操作")
    rank = {
        "UNASSESSED": 0,
        "NOTICE_ONLY": 1,
        "PLANNED_STOP": 2,
        "EMERGENCY_STOP": 3,
    }
    if rank[command.impact] < rank[order["impact"]]:
        raise conflict("须通过对应来源的安全恢复或撤回流程调整停用")


def shorten_emergency_deadline(db, order):
    phase = order["phase"]
    order["urgency"] = "URGENT"
    origins = {
        "AWAITING_ASSESSMENT": ("createdAt", 15),
        "AWAITING_ASSIGNMENT": ("assessmentCompletedAt", 15),
    }
    if phase in origins:
        field, minutes = origins[phase]
        started = order.get(field)
    elif phase == "AWAITING_START":
        first = db.execute(
            "SELECT occurred_at FROM m3_dispatch_events WHERE order_id=? AND operation='M309' ORDER BY version LIMIT 1",
            (order["workOrderId"],),
        ).fetchone()
        started = first[0] if first else None
        minutes = 30
    else:
        started = order.get("phaseStartedAt")
        minutes = 240 if phase == "REPAIR" else 120

    if started and order.get("deadlineAt"):
        bound = datetime.fromisoformat(started) + timedelta(minutes=minutes)
        order["deadlineAt"] = min(
            datetime.fromisoformat(order["deadlineAt"]), bound
        ).isoformat()


def begin_impact(store, order_id, actor, key, command, reference, event):
    """Reserve the public key, D key, source, immutable D request and intent atomically."""
    fingerprint = payload_hash(command, action="M314", order_id=order_id)
    with closing(store.connect()) as db:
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
        if command.impact != "EMERGENCY_STOP" and plan_work.pending_on(db, order_id):
            raise conflict("已有在途计划操作，请先核实原请求")
        if order["status"] in {"CANCELLED", "REJECTED", "COMPLETED"}:
            raise conflict("终态工单不能确认资源影响")
        now = datetime.now(CAMPUS_TIME)
        if command.plannedStartAt and not now < datetime.fromisoformat(
            command.plannedStartAt
        ) < datetime.fromisoformat(command.plannedEndAt):
            raise ApiError(400, "INVALID_TIME", "计划停用需要一个尚未开始的有效时段")
        if command.discoveredAt and datetime.fromisoformat(command.discoveredAt) > now:
            raise ApiError(400, "INVALID_TIME", "发现时间不能晚于确认时间")
        if command.seatId and not command.seatId.startswith(order["roomId"]):
            raise ApiError(400, "INVALID_INPUT", "座位与工单教室不符")
        passed = any(
            a["round"] == order["round"] and a["decision"] == "PASS"
            for a in order.get("acceptances", [])
        )
        new_hazard = passed and command.impact == "EMERGENCY_STOP"
        if passed and not new_hazard:
            raise conflict("本轮验收已通过，新安全隐患请确认紧急停用")
        check_new_source(db, order, command)
        if correction.state(order) in correction.OPEN:
            # A new hazard outranks an old review, even if D is still replying.
            pending = db.execute(
                """SELECT * FROM m3_acceptance_cleanup WHERE order_id=? AND operation_type='M315'
                   AND state IN ('QUEUED','IN_FLIGHT','RESULT_UNKNOWN')""",
                (order_id,),
            ).fetchone()
            if pending:
                cleanup.finish(
                    db,
                    pending,
                    order,
                    "FAILED",
                    "STATE_CONFLICT",
                    "资源来源已变更，须重新核实",
                )
            order["stopCorrection"]["state"] = "SUPERSEDED"
        elif correction.state(order) in {"CLEARED", "DECLINED"}:
            order.pop("stopCorrection")
        record_due_stage(db, order, now)
        source = {"module": "M3", "businessId": order_id, "resourceKey": uuid4().hex}
        if new_hazard:
            order.setdefault("reworkSources", []).append(source["resourceKey"])
            prior_cleanup = db.execute(
                "SELECT * FROM m3_acceptance_cleanup WHERE order_id=? AND round=? AND operation_type IN ('M313','M315') AND state IN ('QUEUED','IN_FLIGHT','RESULT_UNKNOWN')",
                (order_id, order["round"]),
            ).fetchone()
            if prior_cleanup:
                cleanup.finish(
                    db,
                    prior_cleanup,
                    order,
                    "FAILED",
                    "STATE_CONFLICT",
                    "发现新的安全隐患，原验收不能关闭工单",
                )
        payload = {
            "source": source,
            "roomId": order["roomId"],
            "publicReason": command.publicReason.strip(),
            "delegation": {"actorId": actor, "authorizationRef": reference},
        }
        if command.impact != "NOTICE_ONLY":
            payload.update(
                kind=command.impact,
                scope=command.scope,
                effectiveAt=command.plannedStartAt or now.isoformat(),
                endAt=command.plannedEndAt,
            )
            if command.seatId:
                payload["seatId"] = command.seatId
        sync = {
            "resourceKey": source["resourceKey"],
            "status": "NONE" if command.impact == "NOTICE_ONLY" else "CREATE_PENDING",
            "scope": command.scope,
        }
        if command.seatId:
            sync["seatId"] = command.seatId
        order["resourceSync"].append(sync)
        order["impact"] = command.impact
        if command.impact == "EMERGENCY_STOP":
            shorten_emergency_deadline(db, order)
        assessed = db.execute(
            "SELECT command FROM m3_dispatch_events WHERE order_id=? AND operation='M306' ORDER BY version DESC LIMIT 1",
            (order_id,),
        ).fetchone()
        if (
            order["phase"] == "AWAITING_ASSESSMENT"
            and assessed
            and json.loads(assessed[0])["valid"]
        ):
            record_due_stage(db, order, now)
            order.setdefault("assessmentCompletedAt", now.isoformat())
            order.update(
                phase="AWAITING_ASSIGNMENT",
                deadlineAt=(
                    datetime.fromisoformat(order["assessmentCompletedAt"])
                    + timedelta(minutes=15 if order["urgency"] == "URGENT" else 120)
                ).isoformat(),
            )
        order["version"] += 1
        db.execute(
            "INSERT INTO m3_request_receipts VALUES (?,?,?,?,?)",
            (actor, key, fingerprint, order_id, "{}"),
        )
        d_id = uuid4().hex
        db.execute(
            """INSERT INTO m3_resource_operations
            (d_request,actor,request_key,order_id,request_body,resource_key,confirmed_at,discovered_at,state,updated_at,http_status)
            VALUES (?,?,?,?,?,?,?,?,'QUEUED',?,202)""",
            (
                d_id,
                actor,
                key,
                order_id,
                json.dumps(payload),
                source["resourceKey"],
                now.isoformat(),
                command.discoveredAt,
                now.isoformat(),
            ),
        )
        row = db.execute(
            "SELECT * FROM m3_resource_operations WHERE d_request=?", (d_id,)
        ).fetchone()
        sync["operation"] = operation(row)
        db.execute(
            "UPDATE m3_work_orders SET document=? WHERE id=?",
            (json.dumps(order), order_id),
        )
        audit.enqueue(db, event)
        db.commit()
        return sync["operation"]


def process(store, http, token, d_id):
    # A lease is for worker scheduling; D idempotency still protects duplicated delivery after crashes.
    lease = uuid4().hex
    with closing(store.connect()) as db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            "SELECT * FROM m3_resource_operations WHERE d_request=?", (d_id,)
        ).fetchone()
        if (
            row is None
            or row["state"] not in PENDING
            or row["lease_until"] > time()
            or db.execute(
                """SELECT 1 FROM m3_acceptance_cleanup WHERE withdraw_source=? AND state IN ('QUEUED','IN_FLIGHT','RESULT_UNKNOWN')""",
                (row["resource_key"],),
            ).fetchone()
        ):
            return
        db.execute(
            "UPDATE m3_resource_operations SET state='IN_FLIGHT',lease_until=?,lease_owner=? WHERE d_request=?",
            (time() + 30, lease, d_id),
        )
        db.commit()
    try:
        state, status, result = deliver(http, token, row)
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        state, status, result = "RESULT_UNKNOWN", 202, None
    with closing(store.connect()) as db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN IMMEDIATE")
        changed = db.execute(
            """UPDATE m3_resource_operations SET state=?,updated_at=?,http_status=?,d_result=?,lease_owner=NULL,lease_until=?
             WHERE d_request=? AND lease_owner=?""",
            (
                state,
                datetime.now(CAMPUS_TIME).isoformat(),
                status,
                json.dumps(result),
                time() + 2 if state in PENDING else 0,
                d_id,
                lease,
            ),
        )
        if not changed.rowcount:
            return
        row = db.execute(
            "SELECT * FROM m3_resource_operations WHERE d_request=?", (d_id,)
        ).fetchone()
        order = json.loads(
            db.execute(
                "SELECT document FROM m3_work_orders WHERE id=?", (row["order_id"],)
            ).fetchone()[0]
        )
        sync = next(
            s for s in order["resourceSync"] if s["resourceKey"] == row["resource_key"]
        )
        op = operation(row)
        changed_state = sync.get("operation", {}).get("status") != state
        sync["operation"] = op
        if state not in PENDING:
            # Terminal receipts no longer need a delegated credential for delivery.
            payload = json.loads(row["request_body"])
            payload.pop("delegation", None)
            db.execute(
                "UPDATE m3_resource_operations SET request_body=? WHERE d_request=?",
                (json.dumps(payload), d_id),
            )
        if state == "SUCCEEDED":
            # A published notice never represents an active booking restriction.
            if "noticeId" in result:
                sync["status"] = "NONE"
                order.setdefault("activeNoticeIds", {})[row["resource_key"]] = result[
                    "noticeId"
                ]
            else:
                sync["status"] = "ACTIVE"
            for field in ("restrictionId", "coordinationId"):
                if field in result:
                    sync[field] = result[field]
            if (
                row["resource_key"] in order.get("reworkSources", [])
                and order["status"] == "PENDING_ACCEPTANCE"
            ):
                now = datetime.now(CAMPUS_TIME)
                record_due_stage(db, order, now)
                order.pop("reworkSources")
                order["round"] += 1
                set_phase(order, "IN_PROGRESS", "REPAIR", now, 24, 4)
        elif state == "FAILED":
            kind = json.loads(row["request_body"]).get("kind")
            if kind == "PLANNED_STOP" and result["code"] in {
                "PLAN_CONFLICT",
                "RESOURCE_CONFLICT",
            }:
                sync["status"] = "CREATE_REJECTED"
            else:
                sync["status"] = "CREATE_FAILED"
        if changed_state:
            order["version"] += 1
        db.execute(
            "UPDATE m3_work_orders SET status=?, document=? WHERE id=?",
            (order["status"], json.dumps(order), row["order_id"]),
        )
        if state == "SUCCEEDED":
            db.execute(
                "UPDATE m3_request_receipts SET original_result=? WHERE actor=? AND request_key=?",
                (
                    json.dumps(
                        WorkOrder.model_validate(order).model_dump(exclude_unset=True)
                    ),
                    row["actor"],
                    row["request_key"],
                ),
            )
        db.commit()


def result_for(store, actor, key):
    with closing(store.connect()) as db:
        db.row_factory = sqlite3.Row
        row = db.execute(
            """SELECT o.*, r.original_result FROM m3_resource_operations o JOIN m3_request_receipts r
                     USING (actor,request_key) WHERE o.actor=? AND o.request_key=?""",
            (actor, key),
        ).fetchone()
        if row is None:
            raise not_found()
        if row["state"] == "FAILED":
            error = json.loads(row["d_result"])
            raise ApiError(row["http_status"], error["code"], error["message"])
        if row["state"] == "SUCCEEDED":
            return 200, json.loads(row["original_result"]), row["d_request"]
        return 202, operation(row), row["d_request"]


def pending_ids(store):
    with closing(store.connect()) as db:
        return [
            row[0]
            for row in db.execute(
                """SELECT d_request FROM m3_resource_operations
                WHERE state IN ('QUEUED','RESULT_UNKNOWN','IN_FLIGHT') AND lease_until<=? AND NOT EXISTS (
                    SELECT 1 FROM m3_acceptance_cleanup c WHERE c.withdraw_source=m3_resource_operations.resource_key
                    AND c.state IN ('QUEUED','IN_FLIGHT','RESULT_UNKNOWN'))
                ORDER BY lease_until,updated_at LIMIT 50""",
                (time(),),
            )
        ]


def lookup(store, context, key, visible_detail):
    """Public request IDs are namespaced by actor. Do not leak inaccessible matches."""
    with closing(store.connect()) as db:
        db.row_factory = sqlite3.Row
        rows = db.execute(
            """SELECT r.actor,r.original_result,w.reporter,w.document,w.id,
                    o.d_request FROM m3_request_receipts r JOIN m3_work_orders w ON w.id=r.order_id
                    LEFT JOIN m3_resource_operations o USING (actor,request_key)
                    WHERE r.request_key=? ORDER BY (r.actor=?) DESC""",
            (key, context.userId),
        ).fetchall()
        matches = []
        for row in rows:
            if row["actor"] != context.userId:
                try:
                    visible_detail(
                        context, (row["reporter"], json.loads(row["document"]))
                    )
                except ApiError as exc:
                    if exc.status == 404:
                        continue
                    raise
            matches.append(row)
            if row["actor"] == context.userId:
                break
        if not matches:
            raise not_found()
        if len(matches) > 1:
            raise conflict("多名操作者使用了相同请求号，请通过对应工单查看操作")
        row = matches[0]
        if row["d_request"]:
            return operation(
                db.execute(
                    "SELECT * FROM m3_resource_operations WHERE d_request=?",
                    (row["d_request"],),
                ).fetchone()
            )
        plan = plan_work.row_for(db, row["actor"], key)
        if plan:
            return cleanup.public_status(plan)
        close = db.execute(
            "SELECT * FROM m3_acceptance_cleanup WHERE actor=? AND request_key=?",
            (row["actor"], key),
        ).fetchone()
        if close:
            return cleanup.public_status(close)
        order = json.loads(row["original_result"])
        event = db.execute(
            "SELECT operation,occurred_at FROM m3_dispatch_events WHERE order_id=? AND version=?",
            (row["id"], order["version"]),
        ).fetchone()
        return {
            "module": "M3",
            "requestId": key,
            "operationType": event["operation"] if event else "M302",
            "status": "SUCCEEDED",
            "resultType": "WORK_ORDER",
            "resultId": row["id"],
            "targetId": row["id"],
            "updatedAt": event["occurred_at"] if event else order["createdAt"],
            "statusUrl": status_url(key),
        }
