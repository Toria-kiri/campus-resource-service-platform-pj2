"""D17/D35 daily classroom code APIs."""
import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
import sqlite3
from fastapi import APIRouter, Header, Request
from pydantic import BaseModel, ConfigDict, Field
from . import identity
from .identity_api import bearer, service, db_path

router = APIRouter()
TZ = ZoneInfo("Asia/Shanghai")

class Verification(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    roomId: str
    reservationId: str
    code: str = Field(pattern=r"^[0-9]{6}$")
    delegation: dict

def today():
    return datetime.now(TZ).date()

def code_for(room_id, day=None):
    day = day or today()
    digest = hashlib.sha256(f"{room_id}:{day.isoformat()}".encode()).hexdigest()
    return f"{int(digest[:10], 16) % 1000000:06d}"

@router.get("/api/v1/d/rooms/{room_id}/check-in-code", operation_id="D35")
def display(room_id: str, request: Request):
    path = db_path(request)
    with identity.transaction(path) as db:
        identity.require_admin(db, bearer(request))
        row = db.execute("SELECT room_id FROM d_rooms WHERE room_id=?", (room_id,)).fetchone()
        if row is None:
            raise identity.IdentityError(404, "NOT_FOUND", "room not found")
    day = today(); expiry = datetime.combine(day + timedelta(days=1), datetime.min.time(), TZ)
    return {"roomId": room_id, "code": code_for(room_id, day), "validDate": day.isoformat(), "expiresAt": expiry.isoformat()}

@router.post("/service/v1/d/check-in-code-verifications", operation_id="D17")
def verify(body: Verification, request: Request, idempotency_key: str = Header(..., alias="Idempotency-Key")):
    module = service(request)
    if module != "M1":
        raise identity.forbidden()
    path = db_path(request); day = today(); valid = body.code == code_for(body.roomId, day)
    now = datetime.now(timezone.utc).isoformat(); ref = secrets.token_hex(16)
    with identity.transaction(path, write=True) as db:
        if db.execute("SELECT 1 FROM d_rooms WHERE room_id=?", (body.roomId,)).fetchone() is None:
            raise identity.IdentityError(404, "NOT_FOUND", "room not found")
        db.execute("INSERT INTO d_check_in_code_verifications VALUES (?,?,?,?,?,?)", (ref, body.roomId, body.reservationId, "M1", now, int(valid)))
    return {"valid": valid, "roomId": body.roomId, "verifiedAt": now, "verificationRef": ref}
