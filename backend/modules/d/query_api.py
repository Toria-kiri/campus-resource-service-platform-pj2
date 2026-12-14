"""D03-D05 transport and authorization boundary."""

import sqlite3
from dataclasses import dataclass
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, Query, Request
from fastapi.exceptions import RequestValidationError, ResponseValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict

from backend.modules.d import queries
from backend.modules.d.identity import access
from backend.modules.d.identity_api import RoomId, bearer
from database.migrate import CodeVersionTooOld, MigrationError

Purpose = Literal["PERSONAL", "WHOLE_ROOM", "REPAIR"]
Page = Annotated[int, Query(ge=1)]
Size = Annotated[int, Query(ge=1, le=100)]


class QueryError(Exception):
    def __init__(self, status, code, message):
        self.status, self.code, self.message = status, code, message


@dataclass(frozen=True)
class QueryAccess:
    """Already authorized resource scope; never constructed from client claims."""

    room_ids: frozenset[str]


def query_access(request: Request) -> QueryAccess:
    token = bearer(request)
    principal = access(request.app.state.settings.d_database, token)
    purpose = request.query_params.get("purpose")
    if "roomId" in request.path_params or purpose is None:
        rooms = principal.personal_rooms.union(*principal.permission_rooms.values())
    elif purpose == "PERSONAL":
        rooms = principal.personal_rooms
    elif purpose == "WHOLE_ROOM":
        rooms = principal.permission_rooms.get("M2_APPLY", ())
    elif purpose == "REPAIR":
        rooms = principal.permission_rooms.get("M3_REPORT", ())
    else:
        raise QueryError(422, "VALIDATION_ERROR", "用途参数不正确")
    if not rooms:
        raise QueryError(403, "FORBIDDEN", "没有该用途的教室查询权限")
    return QueryAccess(frozenset(rooms))


Access = Annotated[QueryAccess, Depends(query_access)]


class Value(BaseModel):
    model_config = ConfigDict(extra="forbid")


class OpeningWindow(Value):
    start: str
    end: str


class Room(Value):
    roomId: RoomId
    code: str
    name: str
    building: str
    capacity: Literal[50]
    effectiveCapacity: Literal[50]
    purposes: list[Purpose]
    openingWindows: list[OpeningWindow]
    disabled: bool
    archived: Literal[False]
    version: int


class Seat(Value):
    seatId: str
    roomId: RoomId
    code: str
    hasSocket: bool
    disabled: Literal[False]
    archived: Literal[False]
    version: int


class RoomPage(Value):
    items: list[Room]
    page: int
    size: int
    hasMore: bool


class SeatPage(Value):
    items: list[Seat]
    page: int
    size: int
    hasMore: bool


router = APIRouter(prefix="/api/v1/d")


@router.get("/rooms", response_model=RoomPage, operation_id="D03")
def rooms(
    request: Request,
    access: Access,
    purpose: Purpose | None = None,
    building: str | None = None,
    page: Page = 1,
    size: Size = 20,
):
    return queries.list_rooms(
        request.app.state.settings.d_database,
        room_ids=access.room_ids,
        purpose=purpose,
        building=building,
        page=page,
        size=size,
    )


def require_scope(access, room_id):
    if room_id not in access.room_ids:
        raise QueryError(403, "FORBIDDEN", "没有该教室的查询权限")


@router.get("/rooms/{roomId}", response_model=Room, operation_id="D04")
def room(request: Request, roomId: RoomId, access: Access):
    require_scope(access, roomId)
    return queries.get_room(request.app.state.settings.d_database, roomId)


@router.get("/rooms/{roomId}/seats", response_model=SeatPage, operation_id="D05")
def seats(
    request: Request,
    roomId: RoomId,
    access: Access,
    hasSocket: bool | None = None,
    page: Page = 1,
    size: Size = 20,
):
    require_scope(access, roomId)
    return queries.list_seats(
        request.app.state.settings.d_database,
        roomId,
        has_socket=hasSocket,
        page=page,
        size=size,
    )


def failure(request, status, code, message, fields=None):
    request_id = getattr(request.state, "request_id", str(uuid4()))
    body = {"code": code, "message": message, "requestId": request_id}
    if fields:
        body["fieldErrors"] = fields
    return JSONResponse(body, status_code=status, headers={"X-Request-Id": request_id})


async def query_error(request, error):
    return failure(request, error.status, error.code, error.message)


async def validation_error(request, error):
    fields = [
        {
            "field": "body" if e["type"] == "extra_forbidden" else str(e["loc"][-1]),
            "reason": "格式、类型或取值范围不正确",
        }
        for e in error.errors()
    ]
    return failure(request, 422, "VALIDATION_ERROR", "查询参数不正确", fields)


async def database_error(request, error):
    code = (
        "CODE_VERSION_TOO_OLD"
        if isinstance(error, CodeVersionTooOld)
        else "DATABASE_UNAVAILABLE"
    )
    message = (
        "当前代码版本过旧，请更新代码"
        if code == "CODE_VERSION_TOO_OLD"
        else "D资料库读取失败，请检查数据库访问及迁移状态"
    )
    return failure(request, 503, code, message)


async def not_found(request, error):
    return failure(request, 404, "ROOM_NOT_FOUND", "教室不存在")


async def invalid_data(request, error):
    return failure(
        request, 503, "MASTER_DATA_INVALID", "D资料不符合当前契约，请检查资料"
    )


async def policy_unavailable(request, error):
    return failure(request, 503, "QUERY_POLICY_UNAVAILABLE", str(error))


def install_queries(app):
    app.include_router(router)
    app.add_exception_handler(QueryError, query_error)
    app.add_exception_handler(RequestValidationError, validation_error)
    app.add_exception_handler(ResponseValidationError, invalid_data)
    app.add_exception_handler(queries.RoomNotFound, not_found)
    app.add_exception_handler(queries.QueryPolicyUnavailable, policy_unavailable)
    for error_type in (sqlite3.Error, OSError, MigrationError):
        app.add_exception_handler(error_type, database_error)

    @app.middleware("http")
    async def request_id(request, call_next):
        key = request.headers.get("Idempotency-Key")
        request.state.request_id = (
            key
            if request.url.path.startswith("/service/v1/d/")
            and not request.url.path.endswith("/check-in-code-verifications")
            and key
            and key.isascii()
            and key.isprintable()
            else str(uuid4())
        )
        response = await call_next(request)
        response.headers["X-Request-Id"] = request.state.request_id
        if request.url.path.endswith(
            ("/api/v1/d/sessions", "/check-in-code", "/check-in-code-verifications")
        ):
            response.headers["Cache-Control"] = "no-store"
        if (
            request.url.path.startswith("/api/v1/d/")
            and response.headers.get("content-type") == "application/json"
        ):
            # Windows PowerShell 5.1 otherwise decodes Chinese JSON as Latin-1.
            response.headers["Content-Type"] = "application/json; charset=utf-8"
        return response
