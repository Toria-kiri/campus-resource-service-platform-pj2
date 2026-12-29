"""M1 personal reservations."""

import asyncio
import logging
import os
import sqlite3
from contextlib import asynccontextmanager
from datetime import date
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import Field

from backend.runtime.config import ConfigurationError
from database.migrate import MigrationError

from . import history, jobs, lifecycle, stops
from . import reservations as r
from .gateway import Gateway, Unavailable
from .migrate import database_path, transaction


async def recovery(app, stop):
    while not stop.is_set():
        try:
            await asyncio.to_thread(lifecycle.sweep, database_path(), app.state.d)
            await asyncio.to_thread(r.sweep, database_path(), app.state.d)
            await asyncio.to_thread(stops.sweep, database_path(), app.state.d)
            await asyncio.to_thread(jobs.sweep, database_path(), app.state.d)
        except (ConfigurationError, MigrationError, sqlite3.Error, OSError):
            logging.getLogger(__name__).warning("M1 恢复暂停，请检查配置和数据库迁移")
        try:
            await asyncio.wait_for(stop.wait(), timeout=2)
        except TimeoutError:
            pass


@asynccontextmanager
async def lifespan(app):
    app.state.d = Gateway()
    stop = asyncio.Event()
    task = (
        asyncio.create_task(recovery(app, stop))
        if os.getenv("M1_D_SERVICE_TOKEN") and os.getenv("D_BASE_URL")
        else None
    )
    try:
        yield
    finally:
        stop.set()
        if task:
            await task
        app.state.d.client.close()


app = FastAPI(title="M1 Seat Reservation", lifespan=lifespan)
app.include_router(stops.router)
ROOT = "/api/v1/m1"


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.exception_handler(HTTPException)
@app.exception_handler(RequestValidationError)
async def problem(request, error):
    status, message = (
        (error.status_code, error.detail)
        if isinstance(error, HTTPException)
        else (422, "请检查参数、时间和请求编号")
    )
    return JSONResponse(
        dict(
            code=r.error_code(status),
            message=message,
            requestId=getattr(request.state, "key", uuid4().hex),
        ),
        status_code=status,
    )


async def unavailable(request, error):
    return await problem(
        request,
        HTTPException(
            503,
            "M1 数据库或 D 服务暂不可用，请检查配置和迁移，已提交请求请按原编号查询",
        ),
    )


for exc in (Unavailable, ConfigurationError, MigrationError, sqlite3.Error, OSError):
    app.add_exception_handler(exc, unavailable)


def session(request: Request):
    auth = request.headers.get("Authorization", "")
    scheme, _, token = auth.partition(" ")
    if scheme.lower() != "bearer" or not token or any(c.isspace() for c in token):
        raise HTTPException(401, "请先登录")
    d = request.app.state.d
    user = d.call("/context", user=token).get("userId")
    if not isinstance(user, str) or not user:
        raise Unavailable()
    return d, user, token


Session = Annotated[tuple, Depends(session)]
Page = Annotated[int, Query(ge=1, le=2**53)]
Size = Annotated[int, Query(ge=1, le=100)]
Room = Annotated[str, Field(pattern=f"^{r.ROOM}$")]


@app.get(ROOT + "/rooms", operation_id="M101")
def rooms(
    session: Session, building: str | None = None, page: Page = 1, size: Size = 20
):
    d, _, token = session
    params = dict(purpose="PERSONAL", page=page, size=size)
    if building is not None:
        params["building"] = building
    return d.call("/rooms", user=token, params=params)


@app.get(ROOT + "/rooms/{roomId}/seats", operation_id="M102")
def seats(
    session: Session,
    roomId: Room,
    hasSocket: Literal["true", "false"] | None = None,
    page: Page = 1,
    size: Size = 20,
):
    d, actor, token = session
    d.delegation(token, actor, roomId, "M1_SEAT_READ")
    params = dict(page=page, size=size)
    if hasSocket is not None:
        params["hasSocket"] = hasSocket
    return d.call(f"/rooms/{roomId}/seats", user=token, params=params)


@app.get(ROOT + "/availability", operation_id="M103")
def availability(
    session: Session, roomId: Room, startAt: str, endAt: str, seatId: str | None = None
):
    d, actor, token = session
    d.delegation(token, actor, roomId, "M1_AVAILABILITY_READ")
    params = dict(roomId=roomId, startAt=startAt, endAt=endAt)
    if seatId is not None:
        params["seatId"] = seatId
    return d.call("/availability", user=token, params=params)


def request_key(
    request: Request, key: Annotated[str, Header(alias="Idempotency-Key", min_length=1)]
):
    if not key.isprintable() or not key.strip() or "/" in key or key in (".", ".."):
        raise HTTPException(422, "请求编号须能用于查询路径")
    request.state.key = key
    return key


Key = Annotated[str, Depends(request_key)]


@app.post(ROOT + "/reservations", operation_id="M104", status_code=201)
def create(
    session: Session,
    body: r.Create,
    key: Key,
):
    d, actor, token = session
    path = database_path()
    r.create(path, d, actor, token, key, body)
    with transaction(path) as db:
        row = r.request_row(db, actor, key)
        if row["phase"] == "SUCCEEDED":
            return r.detail(db, actor, row["reservation_id"])
        if row["phase"] == "FAILED":
            raise HTTPException(row["failure"], row["message"])
        op = r.operation(row)
        return JSONResponse(op, status_code=202, headers={"Location": op["statusUrl"]})


Status = Literal[
    "RESERVED",
    "CHECKED_IN",
    "CANCELLED",
    "NO_SHOW",
    "EARLY_FINISHED",
    "COMPLETED",
    "SYSTEM_CANCELLED",
]


@app.get(ROOT + "/reservations/my", operation_id="M105")
def mine(
    session: Session,
    dateFrom: date | None = None,
    dateTo: date | None = None,
    status: Status | None = None,
    page: Page = 1,
    size: Size = 20,
):
    return history.records(dateFrom, dateTo, status, page, size, actor=session[1])


@app.get(ROOT + "/reservations/{reservationId}", operation_id="M106")
def detail(session: Session, reservationId: str):
    return history.detail(session, reservationId)


@app.get(ROOT + "/eligibility", operation_id="M110")
def eligibility(session: Session):
    return history.eligibility(session)


@app.get(ROOT + "/violations/my", operation_id="M111")
def violations(
    session: Session,
    month: Annotated[str, Query(pattern=r"^[0-9]{4}-(0[1-9]|1[0-2])$")] | None = None,
    page: Page = 1,
    size: Size = 20,
):
    return history.violations(session[1], month, page, size)


@app.get(ROOT + "/reports/reservations", operation_id="M113")
def report(
    session: Session,
    roomId: Room,
    dateFrom: date,
    dateTo: date,
    seatId: Annotated[str, Query(pattern=f"^{r.ROOM}(0[1-9]|[1-4][0-9]|50)$")]
    | None = None,
    status: Status | None = None,
    page: Page = 1,
    size: Size = 20,
):
    d, actor, token = session
    d.delegation(token, actor, roomId, "M1_SEAT_REPORT" if seatId else "M1_ROOM_REPORT")
    return history.records(
        dateFrom, dateTo, status, page, size, room=roomId, seat=seatId
    )


@app.get(ROOT + "/operations/{requestId}", operation_id="M112")
def operation(session: Session, requestId: str):
    with transaction(database_path()) as db:
        row = r.request_row(db, session[1], requestId) or r.action_row(
            db, session[1], requestId
        )
        if not row:
            raise HTTPException(404, "未找到本人请求")
        return r.operation(row)


@app.post(ROOT + "/reservations/{reservationId}/cancel", operation_id="M107")
def cancel(
    session: Session, reservationId: str, key: Key, body: lifecycle.VersionCommand
):
    return lifecycle.change(database_path(), session, reservationId, key, body, "M107")


@app.post(ROOT + "/reservations/{reservationId}/check-in", operation_id="M108")
def check_in(session: Session, reservationId: str, key: Key, body: lifecycle.CheckIn):
    return lifecycle.check_in(database_path(), session, reservationId, key, body)


@app.post(ROOT + "/reservations/{reservationId}/finish", operation_id="M109")
def finish(
    session: Session, reservationId: str, key: Key, body: lifecycle.VersionCommand
):
    return lifecycle.change(database_path(), session, reservationId, key, body, "M109")
