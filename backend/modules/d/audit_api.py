"""D20 records verified service events. D21 scopes before paging."""

import json
import re
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Query, Request, Response
from pydantic import Field, field_validator, model_validator

from backend.runtime.delegation import audit_key

from . import audit, identity
from .identity_api import Input, Key, NonEmpty, RoomId, bearer, db_path, service
from .queries import offset, page_value

router = APIRouter()
M2_ACTIONS = {
    "CREATE": "M2_APPLY",
    "WITHDRAW": "M2_APPLY",
    "FIRST_REVIEW": "M2_APPROVE_L1",
    "REJECT_L1": "M2_APPROVE_L1",
    "FINAL_REVIEW": "M2_APPROVE_L2",
    "REJECT_L2": "M2_APPROVE_L2",
    "APPROVED": "M2_APPROVE_L2",
}
M3_ACTIONS = {
    "M302": "M3_REPORT",
    "M308": "M3_REPORT",
    "M316": "M3_REPORT",
    "M306": "M3_DISPATCH",
    "M307": "M3_DISPATCH",
    "M309": "M3_DISPATCH",
    "M310": "M3_WORK",
    "M311": "M3_WORK",
    "M312": "M3_WORK",
    "M313": "M3_ACCEPT",
    "M314": "M3_RESOURCE_CONTROL",
    "M315": "M3_RESOURCE_CONTROL",
    "M317": "M3_RESOURCE_CONTROL",
    "M321": "M3_RESOURCE_CONTROL",
    "M319": "M3_DISPATCH",
    "M320": "M3_ACCEPT",
}


# Entries with multiple alternatives share an existing audit operation ID.
FINE_ACTIONS = {
    "CREATE": {"M2_SUBMIT"},
    "WITHDRAW": {"M2_WITHDRAW"},
    "FIRST_REVIEW": {"M2_REVIEW_L1_APPROVE"},
    "REJECT_L1": {"M2_REVIEW_L1_REJECT"},
    "FINAL_REVIEW": {"M2_REVIEW_L2_APPROVE"},
    "APPROVED": {"M2_REVIEW_L2_APPROVE"},
    "REJECT_L2": {"M2_REVIEW_L2_REJECT"},
    "M306": {"M3_ASSESS"},
    "M307": {"M3_REJECT"},
    "M308": {"M3_CANCEL_OWN"},
    "M309": {"M3_ASSIGN", "M3_REASSIGN"},
    "M310": {"M3_START"},
    "M311": {"M3_PROGRESS"},
    "M312": {"M3_FINISH"},
    "M313": {"M3_ACCEPT_PASS", "M3_ACCEPT_RETURN"},
    "M314": {"M3_STOP", "M3_PLAN"},
    "M315": {"M3_RESTORE"},
    "M316": {"M3_EVALUATE_OWN"},
    "M317": {"M3_PLAN"},
    "M319": {"M3_CORRECTION_REQUEST"},
    "M320": {"M3_CORRECTION_REVIEW"},
    "M321": {"M3_PLAN"},
}


class Change(Input):
    field: Literal["status", "phase", "version", "round", "impact", "urgency"]
    before: str | int | bool | None
    after: str | int | bool | None

    @field_validator("before", "after")
    @classmethod
    def summary(cls, value):
        if isinstance(value, str) and (
            not re.fullmatch("[A-Z_]{1,40}", value) or audit.PRIVATE.search(value)
        ):
            raise ValueError("只允许状态摘要")
        return value


class AuditCreate(Input):
    businessModule: Literal["M1", "M2", "M3", "D"]
    businessId: NonEmpty
    action: NonEmpty
    roomId: RoomId
    occurredAt: str
    correlationId: NonEmpty
    reason: Annotated[str, Field(min_length=1, max_length=160)] | None = None
    changes: list[Change] | None = None

    @field_validator("occurredAt")
    @classmethod
    def timestamp(cls, value):
        if not re.fullmatch(
            r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?(?:Z|[+-]\d\d:\d\d)", value
        ):
            raise ValueError("需要带时区的时间")
        datetime.fromisoformat(value)
        return value

    @model_validator(mode="after")
    def safe_fields(self):
        for name in self.model_fields_set:
            if getattr(self, name) is None:
                raise ValueError("请省略未提供的字段")
        if self.reason and audit.PRIVATE.search(self.reason):
            raise ValueError("禁止敏感内容")
        for value in (self.businessId, self.correlationId):
            if (
                not re.fullmatch(r"[\w.:-]{1,128}", value)
                or re.fullmatch(r"\d{4,8}", value)
                or re.search(r"(?i)^(bearer|password|token|v1\.)", value)
            ):
                raise ValueError("无效标识")
        return self


@router.post("/service/v1/d/audit-events", operation_id="D20", status_code=201)
def create(request: Request, body: AuditCreate, key: Key):
    module = service(request)
    if body.businessModule != module:
        raise identity.forbidden()
    event = body.model_dump(exclude_unset=True)
    binding = audit_key(event)
    request_hash = audit.digest(key)
    with identity.transaction(db_path(request), write=True) as db:
        old = db.execute(
            """SELECT request_hash,event_hash,record FROM d_audit_events
               WHERE module=? AND (request_hash=? OR correlation_id=?)""",
            (module, request_hash, body.correlationId),
        ).fetchone()
        if old:
            if old["request_hash"] != request_hash or old["event_hash"] != binding:
                raise identity.conflict()
            return json.loads(old["record"])
        proof = db.execute(
            """SELECT actor_id,permission,room_id FROM d_audit_authorizations
               WHERE module=? AND event_hash=?""",
            (module, binding),
        ).fetchone()
        actions = {"M2": M2_ACTIONS, "M3": M3_ACTIONS}.get(module, {})
        required = actions.get(body.action, body.action)
        if (
            not proof
            or proof["room_id"] != body.roomId
            or (
                proof["permission"] != required
                and proof["permission"] not in FINE_ACTIONS.get(body.action, ())
            )
        ):
            raise identity.forbidden()
        return audit.append(db, proof["actor_id"], event, request_hash, binding)


@router.get("/api/v1/d/audit-events", operation_id="D21")
def query(
    request: Request,
    response: Response,
    roomId: RoomId | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=100)] = 20,
):
    response.headers["Cache-Control"] = "no-store"
    with identity.transaction(db_path(request)) as db:
        principal = identity.access_for(db, identity.session(db, bearer(request)))
        rooms = principal.permission_rooms.get("D_AUDIT_READ", set())
        if not rooms or (roomId and roomId not in rooms):
            raise identity.forbidden()
        scope = [roomId] if roomId else sorted(rooms)
        where = "room_id IN (" + ",".join("?" for _ in scope) + ")"
        if not roomId and rooms == identity.public_rooms(db):
            where += " OR room_id IS NULL"
        rows = db.execute(
            "SELECT record FROM d_audit_events WHERE "
            + where
            + " ORDER BY rowid DESC LIMIT ? OFFSET ?",
            (*scope, size + 1, offset(page, size)),
        ).fetchall()
    return page_value([json.loads(row[0]) for row in rows], page, size)
