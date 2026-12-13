from typing import Annotated
from fastapi import APIRouter, Header, Request, Response
from pydantic import BaseModel, ConfigDict, StringConstraints
from uuid import uuid4
from . import checkin, identity
from .identity_api import RoomId, db_path, bearer, service

router = APIRouter()
class Verification(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    roomId: RoomId
    reservationId: Annotated[str, StringConstraints(min_length=1)]
    code: Annotated[str, StringConstraints(pattern=r"^[0-9]{6}$")]
    delegation: dict

@router.post("/service/v1/d/check-in-code-verifications", operation_id="D17")
def verify_code(request: Request, body: Verification, response: Response, idempotency_key: Annotated[str, Header(alias="Idempotency-Key")]):
    if service(request) != "M1":
        raise identity.forbidden()
    with identity.transaction(db_path(request)) as db:
        if not db.execute("SELECT 1 FROM d_rooms WHERE room_id=? AND archived=0", (body.roomId,)).fetchone():
            raise identity.IdentityError(404, "ROOM_NOT_FOUND", "room not found")
    if not checkin.verify(body.roomId, body.code):
        raise identity.IdentityError(404, "CODE_INVALID", "code invalid")
    return {"valid": True, "roomId": body.roomId, "verifiedAt": checkin.day_now().isoformat(), "verificationRef": uuid4().hex}

@router.get("/api/v1/d/rooms/{roomId}/check-in-code", operation_id="D35")
def read_code(request: Request, roomId: RoomId, response: Response):
    with identity.transaction(db_path(request)) as db:
        identity.require_admin(db, bearer(request))
        if not db.execute("SELECT 1 FROM d_rooms WHERE room_id=? AND archived=0", (roomId,)).fetchone():
            raise identity.IdentityError(404, "ROOM_NOT_FOUND", "room not found")
    value = checkin.display(roomId)
    value.pop("_ref", None)
    response.headers["Cache-Control"] = "no-store"
    return value
