"""D40-D43 reservation and opening-time configuration APIs."""

import hashlib
import json
import sqlite3
from datetime import UTC, datetime, time
from typing import Annotated

from fastapi import APIRouter, Header, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator

from . import audit, identity, queries
from .identity_api import RoomId, bearer

router = APIRouter(prefix="/api/v1/d")
Key = Annotated[str, Header(alias="Idempotency-Key", min_length=1)]


class PolicyChange(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    maxHours: int = Field(ge=1)
    expectedVersion: int = Field(ge=1)
    reason: str = Field(min_length=1)


class Window(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    start: str
    end: str

    @field_validator("start", "end")
    @classmethod
    def valid_time(cls, value):
        try:
            time.fromisoformat(value)
        except ValueError:
            raise ValueError("时间格式必须为HH:MM")
        if len(value) != 5 or value[2] != ":":
            raise ValueError("时间格式必须为HH:MM")
        return value


class OpeningChange(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    expectedVersion: int = Field(ge=1)
    openingWindows: list[Window] = Field(min_length=1, max_length=1)
    reason: str = Field(min_length=1)


def _change(db, actor, action, target, key, fields, updater):
    digest = hashlib.sha256(
        json.dumps(fields, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    old = db.execute(
        "SELECT * FROM d_configuration_changes WHERE actor_id=? AND action=? AND target_id=? AND request_key=?",
        (actor, action, target, key),
    ).fetchone()
    if old:
        if old["input_digest"] != digest:
            raise identity.conflict()
        return json.loads(old["after_value"])
    before, after = updater(db, fields)
    db.execute(
        """INSERT INTO d_configuration_changes(
            actor_id,action,target_id,request_key,input_digest,before_value,after_value,reason,audit_status
        ) VALUES (?,?,?,?,?,?,?,?,'RECORDED')""",
        (
            actor,
            action,
            target,
            key,
            digest,
            json.dumps(before, ensure_ascii=False) if before else None,
            json.dumps(after, ensure_ascii=False),
            fields["reason"],
        ),
    )
    audit.administrative(db, actor, action, target, before, after, fields["reason"])
    return after


@router.get("/reservation-policy", operation_id="D40")
def get_policy(request: Request):
    with identity.transaction(request.app.state.settings.d_database) as db:
        identity.session(db, bearer(request))
        row = db.execute(
            "SELECT max_hours,version FROM d_reservation_policy WHERE policy_id='M1'"
        ).fetchone()
        if not row:
            raise sqlite3.DatabaseError("reservation policy unavailable")
        return {"maxHours": row["max_hours"], "version": row["version"]}


def manager(db, request, room_id=None, action="ROOM_POLICY_EDIT"):
    access = identity.access_for(db, identity.session(db, bearer(request)))
    if room_id is None and action in access.global_permissions:
        return access.user_id
    if room_id is not None and access.allows(action, room_id):
        return access.user_id
    rooms = identity.public_rooms(db) if room_id is None else {room_id}
    if not rooms or not rooms.issubset(
        access.permission_rooms.get("ROOM_MANAGE", set())
    ):
        raise identity.forbidden()
    return access.user_id


def update_policy(db, fields):
    row = db.execute(
        "SELECT max_hours,version FROM d_reservation_policy WHERE policy_id='M1'"
    ).fetchone()
    if not row:
        raise sqlite3.DatabaseError("reservation policy unavailable")
    if row["version"] != fields["expectedVersion"]:
        raise identity.conflict()
    before = {"maxHours": row["max_hours"], "version": row["version"]}
    if fields["maxHours"] > 2**63 - 1:
        raise identity.IdentityError(422, "VALIDATION_ERROR", "预约上限超出存储范围")
    after = {"maxHours": fields["maxHours"], "version": row["version"] + 1}
    db.execute(
        "UPDATE d_reservation_policy SET max_hours=?,version=? WHERE policy_id='M1'",
        (after["maxHours"], after["version"]),
    )
    return before, after


@router.put("/reservation-policy", operation_id="D41")
def put_policy(request: Request, body: PolicyChange, key: Key):
    with identity.transaction(request.app.state.settings.d_database, write=True) as db:
        actor = manager(db, request)
        return _change(
            db, actor, "reservation-policy", "M1", key, body.model_dump(), update_policy
        )


def update_window(db, fields):
    rid = fields["roomId"]
    row = db.execute(
        "SELECT start_time,end_time FROM d_room_opening_windows WHERE room_id=?", (rid,)
    ).fetchone()
    if not row:
        raise identity.IdentityError(404, "ROOM_NOT_FOUND", "教室不存在")
    w = fields["openingWindows"][0]
    start, end = w["start"], w["end"]
    if start >= end:
        raise identity.IdentityError(422, "INVALID_INTERVAL", "开放时间区间非法")
    # The disposition of existing bookings that would fall outside a shortened
    # window has not been approved.  Protect them conservatively: leave the
    # current configuration untouched and report a conflict to the administrator.
    # Claims are D-owned occupancy facts; no M1/M2 tables are read here.
    room = queries.require_room(db, rid)
    if room["version"] != fields["expectedVersion"]:
        raise identity.conflict()
    if start > row["start_time"] or end < row["end_time"]:
        outside = db.execute(
            """
            SELECT 1 FROM d_claims WHERE room_id=? AND status='ACTIVE'
              AND julianday(ends_at)>julianday(?)
              AND (time(starts_at,'+8 hours') < time(?)
                OR time(ends_at,'+8 hours') > time(?)
                OR date(starts_at,'+8 hours') <> date(ends_at,'+8 hours'))
            LIMIT 1
            """,
            (rid, datetime.now(UTC).isoformat(), start, end),
        ).fetchone()
        if outside:
            raise identity.IdentityError(
                409,
                "OPENING_WINDOW_CONFLICT",
                "已有占用超出拟设开放时间，请调整时间范围",
            )
    before = {
        "openingWindows": [{"start": row["start_time"], "end": row["end_time"]}],
        "version": room["version"],
    }
    db.execute(
        "UPDATE d_room_opening_windows SET start_time=?,end_time=? WHERE room_id=?",
        (start, end, rid),
    )
    db.execute("UPDATE d_rooms SET version=version+1 WHERE room_id=?", (rid,))
    after = queries.room_value(db, queries.require_room(db, rid))
    return before, after


@router.put("/rooms/{roomId}/opening-windows", operation_id="D43")
def put_window(request: Request, roomId: RoomId, body: OpeningChange, key: Key):
    fields = body.model_dump()
    fields["roomId"] = roomId
    with identity.transaction(request.app.state.settings.d_database, write=True) as db:
        actor = manager(db, request, roomId, "ROOM_WINDOW_EDIT")
        return _change(db, actor, "opening-window", roomId, key, fields, update_window)


class StatusChange(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    expectedVersion: int = Field(ge=1)
    disabled: bool
    reason: str = Field(min_length=1)


def update_status(db, fields):
    rid = fields["roomId"]
    row = queries.require_room(db, rid)
    before = queries.room_value(db, row)
    if row["version"] != fields["expectedVersion"]:
        raise identity.conflict()
    disabled = fields["disabled"]
    if disabled == before["disabled"]:
        raise identity.conflict()
    effective = datetime.now(UTC).isoformat()
    db.execute(
        "UPDATE d_rooms SET disabled=?,version=version+1 WHERE room_id=?",
        (disabled, rid),
    )
    from .coordination import admin_transition

    coordination = admin_transition(db, rid, disabled, effective)
    return before, {
        "room": queries.room_value(db, queries.require_room(db, rid)),
        "effectiveAt": effective,
        "coordinationId": coordination if disabled else None,
        "coordinationStatus": "PROCESSING" if disabled else "NOT_NEEDED",
    }


@router.put("/rooms/{roomId}/status", operation_id="D42")
def put_status(request: Request, roomId: RoomId, body: StatusChange, key: Key):
    with identity.transaction(request.app.state.settings.d_database, write=True) as db:
        actor = manager(
            db, request, roomId, "ROOM_DISABLE" if body.disabled else "ROOM_ENABLE"
        )
        return _change(
            db,
            actor,
            "room-status",
            roomId,
            key,
            body.model_dump() | {"roomId": roomId},
            update_status,
        )


@router.get("/rooms/{roomId}/stop-progress/{coordinationId}", operation_id="D56")
def stop_progress(request: Request, roomId: RoomId, coordinationId: str):
    with identity.transaction(request.app.state.settings.d_database) as db:
        manager(db, request, roomId, "ROOM_STOP_READ")
        events = db.execute(
            """
            SELECT e.recipient,json_extract(e.receipt,'$.status') AS state
            FROM d_stop_events e JOIN d_restrictions r USING(restriction_id)
            WHERE r.room_id=? AND r.source_module='D' AND e.coordination_id=?
            AND json_extract(e.snapshot,'$.eventType')='ESTABLISHED'
            """,
            (roomId, coordinationId),
        ).fetchall()
        if not events:
            raise identity.IdentityError(404, "NOT_FOUND", "未找到该教室的停用进度")
        completed = {e["recipient"] for e in events if e["state"] == "COMPLETED"}
        return dict(
            roomId=roomId,
            coordinationId=coordinationId,
            coordinationStatus="COMPLETED"
            if completed == {"M1", "M2"}
            else "PROCESSING",
        )
