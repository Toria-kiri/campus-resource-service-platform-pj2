"""Atomic, source-owned occupancy claims (D07-D09, D13-D14)."""

import hashlib
import json
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, Body, Header, HTTPException, Path

from . import identity

router = APIRouter()


def _digest(v):
    return hashlib.sha256(
        json.dumps(v, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def _iso(v):
    try:
        return datetime.fromisoformat(v.replace("Z", "+00:00")).isoformat()
    except Exception:
        raise HTTPException(422, "INVALID_INTERVAL")


def _claim_value(row):
    value = dict(row)
    return {
        "claimId": value["claim_id"],
        "sourceModule": value["source_module"],
        "sourceId": value["source_id"],
        "kind": value["kind"],
        "roomId": value["room_id"],
        "seatId": value["seat_id"],
        "startsAt": value["starts_at"],
        "endsAt": value["ends_at"],
        "status": value["status"],
        "createdAt": value["created_at"],
        "releasedAt": value["released_at"],
    }


def _check_room(db, body):
    row = db.execute(
        """
        SELECT disabled, archived, start_time, end_time FROM d_rooms
        JOIN d_room_opening_windows USING(room_id) WHERE room_id=?
    """,
        (body["roomId"],),
    ).fetchone()
    if not row or row["disabled"] or row["archived"]:
        raise HTTPException(409, "RESOURCE_CONFLICT")
    campus = timezone(timedelta(hours=8))
    start, end = (datetime.fromisoformat(body[k]) for k in ("startsAt", "endsAt"))
    if start.tzinfo is None or end.tzinfo is None:
        raise HTTPException(422, "INVALID_INTERVAL")
    start, end = start.astimezone(campus), end.astimezone(campus)
    if (
        start >= end
        or start.date() != end.date()
        or start.time().isoformat() < row["start_time"]
        or end.time().isoformat() > row["end_time"] + ":00"
    ):
        raise HTTPException(409, "RESOURCE_CONFLICT")
    if db.execute(
        """
        SELECT 1 FROM d_restrictions WHERE status='ACTIVE'
        AND (room_id=:roomId OR (room_id IS NULL AND seat_id=:seatId))
        AND (seat_id IS NULL OR (:kind='PERSONAL' AND seat_id=:seatId))
        AND julianday(starts_at)<julianday(:endsAt) AND julianday(ends_at)>julianday(:startsAt)
    """,
        body | {"seatId": body.get("seatId")},
    ).fetchone():
        raise HTTPException(409, "RESOURCE_CONFLICT")


def _overlap(db, b):
    q = "SELECT 1 FROM d_claims WHERE status='ACTIVE' AND room_id=? AND julianday(starts_at)<julianday(?) AND julianday(ends_at)>julianday(?) AND (kind='WHOLE_ROOM' OR ?='WHOLE_ROOM' OR seat_id=?) LIMIT 1"
    return db.execute(
        q,
        (
            b["roomId"],
            b["endsAt"],
            b["startsAt"],
            b["kind"],
            b.get("seatId"),
        ),
    ).fetchone()


@router.post("/service/v1/d/claims", status_code=201, operation_id="D07")
def create_claim(
    body: dict[str, Any] = Body(...),
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
):
    required = ("sourceModule", "sourceId", "kind", "roomId", "startsAt", "endsAt")
    if any(k not in body for k in required) or body["kind"] not in (
        "PERSONAL",
        "WHOLE_ROOM",
    ):
        raise HTTPException(422, "INVALID_CLAIM")
    body = {**body, "startsAt": _iso(body["startsAt"]), "endsAt": _iso(body["endsAt"])}
    digest = _digest(body)
    from backend.runtime.config import Settings

    with identity.transaction(Settings.load().d_database, write=True) as db:
        old = db.execute(
            "SELECT * FROM d_claim_operations WHERE operation_key=?", (idempotency_key,)
        ).fetchone()
        if old:
            if old["input_digest"] != digest:
                raise HTTPException(409, "IDEMPOTENCY_KEY_REUSED")
            return json.loads(old["result"])
        _check_room(db, body)
        if _overlap(db, body):
            raise HTTPException(409, "RESOURCE_CONFLICT")
        cid = str(uuid.uuid4())
        result = {"claimId": cid, **body, "status": "ACTIVE"}
        db.execute(
            "INSERT INTO d_claims(claim_id,source_module,source_id,kind,room_id,seat_id,starts_at,ends_at) VALUES(?,?,?,?,?,?,?,?)",
            (
                cid,
                body["sourceModule"],
                body["sourceId"],
                body["kind"],
                body["roomId"],
                body.get("seatId"),
                body["startsAt"],
                body["endsAt"],
            ),
        )
        db.execute(
            "INSERT INTO d_claim_operations(operation_key,input_digest,claim_id,result) VALUES(?,?,?,?)",
            (idempotency_key, digest, cid, json.dumps(result)),
        )
        return result


@router.get("/service/v1/d/claims/{claim_id}", operation_id="D08")
def get_claim(claim_id: str = Path(...)):
    from backend.runtime.config import Settings

    with identity.transaction(Settings.load().d_database) as db:
        row = db.execute(
            "SELECT * FROM d_claims WHERE claim_id=?", (claim_id,)
        ).fetchone()
        if not row:
            raise HTTPException(404, "CLAIM_NOT_FOUND")
        return _claim_value(row)


@router.post("/service/v1/d/claims/{claim_id}/release", operation_id="D09")
def release_claim(
    claim_id: str,
    body: dict[str, Any] = Body(default={}),
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
):
    from backend.runtime.config import Settings

    with identity.transaction(Settings.load().d_database, write=True) as db:
        row = db.execute(
            "SELECT * FROM d_claims WHERE claim_id=?", (claim_id,)
        ).fetchone()
        if not row:
            raise HTTPException(404, "CLAIM_NOT_FOUND")
        if row["status"] != "ACTIVE":
            return dict(row)
        until = body.get("until")
        if until:
            until = _iso(until)
            if until <= row["starts_at"] or until >= row["ends_at"]:
                raise HTTPException(422, "INVALID截短")
            db.execute(
                "UPDATE d_claims SET ends_at=? WHERE claim_id=?", (until, claim_id)
            )
        else:
            db.execute(
                "UPDATE d_claims SET status='RELEASED',released_at=CURRENT_TIMESTAMP WHERE claim_id=?",
                (claim_id,),
            )
        return _claim_value(
            db.execute(
                "SELECT * FROM d_claims WHERE claim_id=?", (claim_id,)
            ).fetchone()
        )
