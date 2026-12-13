"""D40/D41/D43 reservation and opening-time configuration APIs."""

import hashlib
import json
import sqlite3
from datetime import time
from typing import Annotated

from fastapi import APIRouter, Header, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator

from . import identity
from .identity_api import RoomId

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
        if len(value) != 5:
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
        "INSERT INTO d_configuration_changes(actor_id,action,target_id,request_key,input_digest,before_value,after_value,reason) VALUES (?,?,?,?,?,?,?,?,?)",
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
    return after


@router.get("/reservation-policy", operation_id="D40")
def get_policy(request: Request):
    with identity.transaction(request.app.state.settings.d_database) as db:
        identity.session(db, identity_api_token(request))
        row = db.execute(
            "SELECT max_hours,version FROM d_reservation_policy WHERE policy_id='M1'"
        ).fetchone()
        if not row:
            raise sqlite3.DatabaseError("reservation policy unavailable")
        return {"maxHours": row["max_hours"], "version": row["version"]}


def identity_api_token(request):
    from .identity_api import bearer

    return bearer(request)


def update_policy(db, fields):
    row = db.execute(
        "SELECT max_hours,version FROM d_reservation_policy WHERE policy_id='M1'"
    ).fetchone()
    if not row:
        raise sqlite3.DatabaseError("reservation policy unavailable")
    if row["version"] != fields["expectedVersion"]:
        raise identity.conflict()
    before = {"maxHours": row["max_hours"], "version": row["version"]}
    after = {"maxHours": fields["maxHours"], "version": row["version"] + 1}
    db.execute(
        "UPDATE d_reservation_policy SET max_hours=?,version=? WHERE policy_id='M1'",
        (after["maxHours"], after["version"]),
    )
    return before, after


@router.put("/reservation-policy", operation_id="D41")
def put_policy(request: Request, body: PolicyChange, key: Key):
    with identity.transaction(request.app.state.settings.d_database, write=True) as db:
        actor = identity.require_admin(db, identity_api_token(request))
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
    outside = db.execute(
        """
        SELECT 1 FROM d_claims
        WHERE room_id=? AND status='ACTIVE'
          AND (time(starts_at) < time(?) OR time(ends_at) > time(?))
        LIMIT 1
        """,
        (rid, start, end),
    ).fetchone()
    if outside:
        raise identity.IdentityError(
            409,
            "OPENING_WINDOW_CONFLICT",
            "现有预约超出新的开放时间，处置政策尚未确定",
        )
    room = db.execute("SELECT version FROM d_rooms WHERE room_id=?", (rid,)).fetchone()
    if room["version"] != fields["expectedVersion"]:
        raise identity.conflict()
    before = {
        "openingWindows": [{"start": row["start_time"], "end": row["end_time"]}],
        "version": room["version"],
    }
    after = {"openingWindows": [w], "version": room["version"] + 1}
    db.execute(
        "UPDATE d_room_opening_windows SET start_time=?,end_time=? WHERE room_id=?",
        (start, end, rid),
    )
    db.execute("UPDATE d_rooms SET version=? WHERE room_id=?", (after["version"], rid))
    after.update({"roomId": rid})
    return before, after


@router.put("/rooms/{roomId}/opening-windows", operation_id="D43")
def put_window(request: Request, roomId: RoomId, body: OpeningChange, key: Key):
    fields = body.model_dump()
    fields["roomId"] = roomId
    with identity.transaction(request.app.state.settings.d_database, write=True) as db:
        actor = identity.require_admin(db, identity_api_token(request))
        return _change(db, actor, "opening-window", roomId, key, fields, update_window)
