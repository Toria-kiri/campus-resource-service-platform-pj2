"""D06 read-only availability route."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, ConfigDict

from . import availability
from .identity_api import RoomId
from .query_api import QueryAccess, QueryError, query_access

router = APIRouter(prefix="/api/v1/d")
Access = Annotated[QueryAccess, Depends(query_access)]


class AvailabilityValue(BaseModel):
    model_config = ConfigDict(extra="forbid")
    roomId: RoomId
    seatId: str | None = None
    startAt: str
    endAt: str
    available: bool
    asOf: str
    resourceRevision: int
    segments: list[dict]


@router.get(
    "/availability",
    response_model=AvailabilityValue,
    response_model_exclude_none=True,
    operation_id="D06",
)
def get_availability(
    request: Request,
    access: Access,
    roomId: RoomId = Query(...),
    seatId: str | None = Query(None),
    startAt: str = Query(...),
    endAt: str = Query(...),
):
    if roomId not in access.room_ids:
        raise QueryError(403, "FORBIDDEN", "没有该教室的查询权限")
    if seatId is not None and not seatId.startswith(roomId):
        raise QueryError(422, "VALIDATION_ERROR", "座位不属于指定教室")
    try:
        return availability.query(
            request.app.state.settings.d_database,
            roomId,
            seatId,
            startAt,
            endAt,
        )
    except ValueError as error:
        raise QueryError(422, "VALIDATION_ERROR", str(error)) from error
    except LookupError as error:
        code = str(error)
        if code == "ROOM_NOT_FOUND":
            raise QueryError(404, code, "教室不存在") from error
        raise QueryError(404, code, "座位不存在") from error
