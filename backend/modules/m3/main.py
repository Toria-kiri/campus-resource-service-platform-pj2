"""M3 maintenance service."""

import re
import sqlite3
from datetime import date
from typing import Annotated
from uuid import uuid4

from fastapi import Depends, FastAPI, Header, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BeforeValidator

from .d_client import Directory, directory, write_reference
from .models import (
    ApiError,
    Id,
    Report,
    Room,
    RoomId,
    Status,
    WorkOrder,
    forbidden,
    not_found,
    unavailable,
)
from .models import Page as ResultPage
from .store import Store, database_path, payload_hash

app = FastAPI(title="M3 Maintenance")
BASE = "/api/v1/m3"


def get_store():
    return Store(database_path())


D = Annotated[Directory, Depends(directory)]
Orders = Annotated[Store, Depends(get_store)]
Page = Annotated[int, Query(ge=1)]
Size = Annotated[int, Query(ge=1, le=100)]


def require_date_format(value):
    if not isinstance(value, str) or not re.fullmatch(
        r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value
    ):
        raise ValueError("日期格式应为 YYYY-MM-DD")
    return value


CalendarDate = Annotated[date, BeforeValidator(require_date_format)]


@app.middleware("http")
async def correlate(request, call_next):
    request.state.request_id = (
        request.headers.get("Idempotency-Key") if request.method == "POST" else None
    ) or uuid4().hex
    response = await call_next(request)
    if request.url.path.startswith(BASE + "/"):
        response.headers["X-Request-Id"] = request.state.request_id
    return response


@app.exception_handler(ApiError)
async def business_error(request, exc):
    return JSONResponse(
        {
            "code": exc.code,
            "message": exc.message,
            "requestId": request.state.request_id,
        },
        status_code=exc.status,
    )


@app.exception_handler(RequestValidationError)
async def validation_error(request, exc):
    return await business_error(
        request, ApiError(422, "VALIDATION_ERROR", "请求字段、类型或格式不符合要求")
    )


@app.exception_handler(sqlite3.OperationalError)
async def database_error(request, exc):
    return await business_error(request, unavailable())


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get(BASE + "/rooms", operation_id="M301", response_model=ResultPage[Room])
def rooms(d: D, building: str | None = None, page: Page = 1, size: Size = 20):
    if "M3_REPORT" not in d.context().permissions:
        raise forbidden()
    return d.rooms(building, page, size)


@app.post(
    BASE + "/work-orders",
    operation_id="M302",
    status_code=201,
    response_model=WorkOrder,
    response_model_exclude_unset=True,
)
def submit(
    request: Request,
    report: Report,
    d: D,
    store: Orders,
    key: Annotated[Id, Header(alias="Idempotency-Key")],
):
    context = d.context()
    reference = write_reference(request, context.userId)
    fingerprint = payload_hash(report)
    previous = store.previous(context.userId, key, fingerprint)
    if previous:
        return previous
    if (
        "M3_REPORT" not in context.permissions
        or report.roomId not in context.roomScopes
    ):
        raise forbidden()
    d.check_location(report.roomId, report.seatId)
    d.authorize_report(context.userId, reference, report.roomId)
    return store.create(context.userId, key, report, fingerprint)


@app.get(
    BASE + "/work-orders/my",
    operation_id="M303",
    response_model=ResultPage[WorkOrder],
    response_model_exclude_unset=True,
)
def mine(
    d: D,
    store: Orders,
    dateFrom: CalendarDate | None = None,
    dateTo: CalendarDate | None = None,
    roomId: RoomId | None = None,
    status: Status | None = None,
    page: Page = 1,
    size: Size = 20,
):
    actor = d.context().userId
    if dateFrom and dateTo and dateFrom > dateTo:
        raise ApiError(400, "INVALID_TIME", "起始日期晚于结束日期")
    return store.mine(actor, dateFrom, dateTo, roomId, status, page, size)


@app.get(
    BASE + "/work-orders/{workOrderId}",
    operation_id="M304",
    response_model=WorkOrder,
    response_model_exclude_unset=True,
)
def detail(workOrderId: Id, d: D, store: Orders):
    context = d.context()
    row = store.detail(workOrderId)
    if not row:
        raise not_found()
    reporter, order = row
    if reporter == context.userId:
        return order
    managing = {"M3_DISPATCH", "M3_ACCEPT", "M3_RESOURCE_CONTROL"}
    if order["roomId"] in context.roomScopes and managing.intersection(
        context.permissions
    ):
        return order
    if order.get("workerId") == context.userId and "M3_WORK" in context.permissions:
        return {key: value for key, value in order.items() if key != "evaluation"}
    raise not_found()
