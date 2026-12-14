"""Daily classroom display and online verification. M1 owns attendance."""

import hmac
import secrets
from datetime import datetime, time, timedelta, timezone
from typing import get_args
from uuid import uuid4

from fastapi import APIRouter, Request
from pydantic import Field

from . import identity, queries
from .identity_api import (
    Delegation,
    Input,
    Key,
    NonEmpty,
    RoomId,
    bearer,
    db_path,
    service,
)

router = APIRouter()
BEIJING = timezone(timedelta(hours=8))
ROOMS = get_args(RoomId)


class Verification(Input):
    roomId: RoomId
    reservationId: NonEmpty
    code: str = Field(pattern=r"^[0-9]{6}$", repr=False)
    delegation: Delegation


def now():
    return datetime.now(BEIJING)


def codes(seed):
    result = {}
    for room in ROOMS:
        digest = hmac.digest(seed, b"room:" + room.encode(), "sha256")
        result[room] = f"{int.from_bytes(digest, 'big') % 1000000:06d}"
    return result


def daily(db, day):
    # Called under BEGIN IMMEDIATE so concurrent first readers share one draw.
    def lookup(date):
        row = db.execute(
            "SELECT seed FROM d_code_days WHERE day=?", (date.isoformat(),)
        ).fetchone()
        return row["seed"] if row else None

    seed = lookup(day)
    if seed:
        return seed, codes(seed)
    previous = lookup(day - timedelta(days=1))
    expired = set(codes(previous).values()) if previous else set()
    while True:
        seed = secrets.token_bytes(32)
        values = codes(seed)
        if len(set(values.values())) == len(ROOMS) and expired.isdisjoint(
            values.values()
        ):
            db.execute(
                "INSERT INTO d_code_days(day,seed) VALUES (?,?)",
                (day.isoformat(), seed),
            )
            return seed, values


@router.get("/api/v1/d/rooms/{roomId}/check-in-code", operation_id="D35")
def display(request: Request, roomId: RoomId):
    token = bearer(request)
    with identity.transaction(db_path(request), write=True) as db:
        account = identity.session(db, token)
        access = identity.access_for(db, account)
        rooms = identity.public_rooms(db)
        scope = access.permission_rooms.get("ROOM_CODE_DISPLAY", set())
        if (
            account["student_number"] is not None
            or not scope
            or not rooms.issubset(scope)
        ):
            raise identity.forbidden()
        if roomId not in rooms:
            raise queries.RoomNotFound()
        day = now().date()
        _, values = daily(db, day)
        return {
            "roomId": roomId,
            "code": values[roomId],
            "validDate": day.isoformat(),
            "expiresAt": datetime.combine(
                day + timedelta(days=1), time.min, BEIJING
            ).isoformat(),
        }


@router.post("/service/v1/d/check-in-code-verifications", operation_id="D17")
def verify(request: Request, body: Verification, key: Key):
    if service(request) != "M1":
        raise identity.forbidden()
    with identity.transaction(db_path(request), write=True) as db:
        access = identity.delegated_access(
            db,
            "M1",
            body.delegation.actorId,
            "M1_CHECK_IN",
            body.roomId,
            body.delegation.authorizationRef,
        )
        if not access.allows("M1_CHECK_IN", body.roomId):
            raise identity.forbidden()
        instant = now()
        day = instant.date()
        seed, values = daily(db, day)
        fingerprint = hmac.digest(
            seed, b"check:" + identity.encode(body.model_dump()).encode(), "sha256"
        ).hex()
        key_hash = identity.digest(key)
        prior = db.execute(
            "SELECT * FROM d_code_checks WHERE key_hash=?", (key_hash,)
        ).fetchone()
        if prior:
            if prior["day"] != day.isoformat() or not hmac.compare_digest(
                prior["fingerprint"], fingerprint
            ):
                raise identity.conflict()
            valid, verified, ref = (
                bool(prior["valid"]),
                prior["verified_at"],
                prior["ref"],
            )
        else:
            valid = hmac.compare_digest(values[body.roomId], body.code)
            verified, ref = instant.isoformat(), uuid4().hex
            db.execute(
                """INSERT INTO d_code_checks(key_hash,day,fingerprint,valid,verified_at,ref)
                VALUES (?,?,?,?,?,?)""",
                (key_hash, day.isoformat(), fingerprint, valid, verified, ref),
            )
        return {
            "valid": valid,
            "roomId": body.roomId,
            "verifiedAt": verified,
            "verificationRef": ref,
        }
