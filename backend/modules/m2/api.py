"""M201–M211 transport, authorization and response formatting."""

import hmac
import json
import os
import sqlite3
from datetime import date
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, FastAPI, Header, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from backend.runtime.config import ConfigurationError
from database.migrate import MigrationError

from . import flow, rules, store
from .d_client import Directory
from .migrate import database_path

router = APIRouter()
NonEmpty = Annotated[str, StringConstraints(min_length=1)]
Key = Annotated[NonEmpty, Header(alias="Idempotency-Key")]
RoomId = Literal["101", "102", "103", "201", "202", "203", "301", "302", "303"]
Page = Annotated[int, Query(ge=1)]
Size = Annotated[int, Query(ge=1, le=100)]
Status = Literal[
    "PENDING_L1",
    "PENDING_L2",
    "CONFIRMING",
    "APPROVED",
    "REJECTED",
    "EXPIRED",
    "WITHDRAWN",
    "CONFLICT_FAILED",
    "COMPLETED",
    "SYSTEM_CANCELLED",
]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Application(Input):
    roomId: RoomId
    startAt: NonEmpty
    endAt: NonEmpty
    purpose: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=5, max_length=200)
    ]
    participantCount: int = Field(ge=1)


class Version(Input):
    expectedVersion: int = Field(ge=1)


class Decision(Version):
    stage: Literal[1, 2]
    decision: Literal["APPROVE", "REJECT"]
    comment: Annotated[
        str, StringConstraints(strip_whitespace=True, max_length=200)
    ] = ""

    @model_validator(mode="after")
    def rejection_reason(self):
        if self.decision == "REJECT" and len(self.comment) < 2:
            raise ValueError("驳回原因须为2至200字符")
        return self


class Source(Input):
    module: Literal["D", "M3"]
    businessId: NonEmpty
    resourceKey: NonEmpty


class Restriction(Input):
    eventId: NonEmpty
    eventType: Literal["ESTABLISHED", "RELEASED"]
    restrictionId: NonEmpty
    source: Source
    roomId: RoomId
    revision: int = Field(ge=1)
    effectiveAt: NonEmpty
    endAt: NonEmpty | None
    recordedAt: NonEmpty
    publicReason: str
    recipientModule: Literal["M2"]
    coordinationId: NonEmpty
    scope: Literal["ROOM", "SEAT"] = "ROOM"
    seatId: str | None = None

    @model_validator(mode="after")
    def scope_and_interval(self):
        effective = rules.local(self.effectiveAt)
        rules.local(self.recordedAt)
        if self.endAt and rules.local(self.endAt) <= effective:
            raise ValueError("停用区间无效")
        if (self.scope == "SEAT") != bool(self.seatId):
            raise ValueError("停用范围不一致")
        if self.seatId and self.seatId[:3] != self.roomId:
            raise ValueError("座位不属于教室")
        return self


def token(request):
    scheme, _, bearer = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not bearer or any(c.isspace() for c in bearer):
        raise rules.RuleError(401, "UNAUTHENTICATED", "请先登录")
    return bearer


def requester(request: Request):
    directory = Directory(request.app.state.d_http, token(request))
    return directory, directory.context()


User = Annotated[tuple, Depends(requester)]


def server(request):
    raw = token(request)
    trusted = os.environ.get("D_M2_SERVICE_TOKEN")
    if not trusted or not hmac.compare_digest(trusted.encode(), raw.encode()):
        raise rules.RuleError(401, "UNAUTHENTICATED", "无法核实D服务身份")


def get_path(request):
    path = request.app.state.database
    return path if path is not None else database_path()


def response_for(value, operation, response, request):
    if operation["operation_status"] not in store.TERMINAL_OPERATIONS:
        request.app.state.wake.set()
        result = store.operation(operation)
        response.status_code = 202
        response.headers["Location"] = result["statusUrl"]
        return result
    if operation["operation_status"] == "FAILED":
        result = store.operation(operation)
        error = result["error"]
        raise rules.RuleError(409, error["code"], error["message"])
    return store.public(value)


def page_result(rows, page, size):
    offset = (page - 1) * size
    subset = rows[offset : offset + size + 1]
    return {
        "items": [store.public(value) for value in subset[:size]],
        "page": page,
        "size": size,
        "hasMore": len(subset) > size,
    }


def review_stage(value, actor, *, processed):
    if value["applicantId"] == actor:
        return None
    reviewed = next(
        (
            record["stage"]
            for record in value["approvalRecords"]
            if record["reviewerId"] == actor
        ),
        None,
    )
    if processed:
        return reviewed
    if reviewed is not None or value["status"] not in rules.PENDING.values():
        return None
    if rules.now() >= rules.local(value["deadlineAt"]):
        return None
    return value["currentStage"]


def add_applicant_student_numbers(directory, person, approvals, items):
    if not approvals:
        return
    numbers = directory.applicant_student_numbers(person, approvals)
    for item, number in zip(items, numbers):
        if number is not None:
            item["applicantStudentNumber"] = number


def list_applications(db, *, owner=None, rooms=None, start=None, end=None, state=None):
    if start and end and start > end:
        raise rules.RuleError(422, "INVALID_DATE_RANGE", "开始日期不能晚于结束日期")
    conditions, params = [], []
    for column, value in (("applicant_id", owner), ("status", state)):
        if value is not None:
            conditions.append(f"{column}=?")
            params.append(value)
    if rooms is not None:
        conditions.append("room_id IN (" + ",".join("?" for _ in rooms) + ")")
        params.extend(sorted(rooms))
    if start:
        conditions.append("use_date>=?")
        params.append(start.isoformat())
    if end:
        conditions.append("use_date<=?")
        params.append(end.isoformat())
    where = " WHERE " + " AND ".join(conditions) if conditions else ""
    rows = db.execute(
        "SELECT snapshot FROM m2_applications"
        + where
        + " ORDER BY use_date DESC,application_id",
        params,
    )
    return [json.loads(row["snapshot"]) for row in rows]


@router.get("/api/v1/m2/rooms", operation_id="M201")
def rooms(user: User, building: str | None = None, page: Page = 1, size: Size = 20):
    directory, person = user
    if not {"M2_ROOM_READ", "M2_APPLY"}.intersection(person["permissions"]):
        raise rules.RuleError(403, "FORBIDDEN", "未获得整室申请权限")
    params = {"purpose": "WHOLE_ROOM", "page": page, "size": size}
    if building is not None:
        params["building"] = building
    return directory.user_read("rooms", **params)


@router.get("/api/v1/m2/availability", operation_id="M202")
def availability(user: User, roomId: RoomId, startAt: str, endAt: str):
    directory, person = user
    flow.require(
        directory,
        person,
        flow.action_for(person, roomId, "M2_ROOM_READ", "M2_APPLY"),
        roomId,
    )
    start, end = rules.interval(startAt, endAt)
    return directory.availability(roomId, start.isoformat(), end.isoformat())


@router.post("/api/v1/m2/applications", status_code=201, operation_id="M203")
def create(request: Request, user: User, body: Application, key: Key):
    directory, person = user
    return store.public(
        flow.create(get_path(request), directory, person, key, body.model_dump())
    )


@router.get("/api/v1/m2/applications/my", operation_id="M204")
def my_applications(
    request: Request,
    user: User,
    dateFrom: date | None = None,
    dateTo: date | None = None,
    status: Status | None = None,
    page: Page = 1,
    size: Size = 20,
):
    _, person = user
    with store.transaction(get_path(request)) as db:
        rows = list_applications(
            db, owner=person["userId"], start=dateFrom, end=dateTo, state=status
        )
    return page_result(rows, page, size)


@router.get("/api/v1/m2/applications/{applicationId}", operation_id="M205")
def detail(request: Request, user: User, applicationId: NonEmpty):
    directory, person = user
    with store.transaction(get_path(request)) as db:
        value = store.get(db, applicationId)
        pending = db.execute(
            """SELECT * FROM m2_requests WHERE application_id=? AND resource_command IS NOT NULL
            ORDER BY updated_at DESC LIMIT 1""",
            (applicationId,),
        ).fetchone()
    if not flow.can_view(directory, person, value):
        raise rules.RuleError(404, "NOT_FOUND", "申请不存在或不可见")
    result = store.public(value)
    if pending:
        result["resourceOperation"] = store.operation(pending)
    actor = person["userId"]
    stage = review_stage(value, actor, processed=False) or review_stage(
        value, actor, processed=True
    )
    if stage is not None and directory.allows(
        person, flow.review_action(person, value["roomId"], stage), value["roomId"]
    ):
        add_applicant_student_numbers(directory, person, [(value, stage)], [result])
    return result


@router.post("/api/v1/m2/applications/{applicationId}/withdraw", operation_id="M206")
def withdraw(
    request: Request,
    response: Response,
    user: User,
    applicationId: str,
    body: Version,
    key: Key,
):
    directory, person = user
    result = flow.withdraw(
        get_path(request), directory, person, applicationId, key, body.model_dump()
    )
    return response_for(*result, response, request)


@router.get("/api/v1/m2/approvals/tasks", operation_id="M207")
def tasks(
    request: Request,
    user: User,
    stage: Annotated[int | None, Query(ge=1, le=2)] = None,
    view: Literal["PENDING", "PROCESSED"] = "PENDING",
    roomId: RoomId | None = None,
    dateFrom: date | None = None,
    dateTo: date | None = None,
    page: Page = 1,
    size: Size = 20,
):
    directory, person = user
    granted = {
        level: {
            room
            for room in person["roomScopes"]
            if (roomId is None or room == roomId)
            and directory.allows(person, flow.review_action(person, room, level), room)
        }
        for level in ((stage,) if stage else (1, 2))
    }
    rooms = set().union(*granted.values())
    if not rooms:
        raise rules.RuleError(403, "FORBIDDEN", "没有该级或该教室审批权限")
    with store.transaction(get_path(request)) as db:
        rows = list_applications(
            db,
            rooms=rooms,
            start=dateFrom,
            end=dateTo,
        )
    actor = person["userId"]
    matched = []
    for value in rows:
        level = review_stage(value, actor, processed=view == "PROCESSED")
        if level is not None and value["roomId"] in granted.get(level, ()):
            matched.append((value, level))
    result = page_result([value for value, _ in matched], page, size)
    offset = (page - 1) * size
    add_applicant_student_numbers(
        directory, person, matched[offset : offset + size], result["items"]
    )
    return result


@router.post("/api/v1/m2/applications/{applicationId}/decisions", operation_id="M208")
def decide(
    request: Request,
    response: Response,
    user: User,
    applicationId: str,
    body: Decision,
    key: Key,
):
    directory, person = user
    result = flow.decide(
        get_path(request), directory, person, applicationId, key, body.model_dump()
    )
    return response_for(*result, response, request)


@router.get("/api/v1/m2/operations/{requestId}", operation_id="M209")
def operation(request: Request, user: User, requestId: NonEmpty):
    directory, person = user
    with store.transaction(get_path(request)) as db:
        row = store.get_request(db, requestId)
        value = store.get(db, row["application_id"])
    if row["actor_id"] != person["userId"] and not flow.can_view(
        directory, person, value
    ):
        raise rules.RuleError(404, "NOT_FOUND", "操作不存在或不可见")
    return store.operation(row)


def event_value(row):
    return {
        "eventId": row["event_id"],
        "module": "M2",
        "status": row["status"],
        "receivedAt": row["received_at"],
        "updatedAt": row["updated_at"],
    }


@router.post("/service/v1/m2/restriction-events", operation_id="M210")
def accept_event(request: Request, response: Response, body: Restriction, key: Key):
    server(request)
    when = rules.now().isoformat()
    snapshot = rules.restriction_facts(body.model_dump(exclude_unset=True))
    with store.transaction(get_path(request), write=True) as db:
        previous = db.execute(
            "SELECT event_id FROM m2_restriction_events WHERE request_key=?", (key,)
        ).fetchone()
        if previous and previous["event_id"] != body.eventId:
            raise rules.RuleError(
                409, "IDEMPOTENCY_CONFLICT", "相同请求标识不可更换事件"
            )
        row = db.execute(
            "SELECT * FROM m2_restriction_events WHERE event_id=?", (body.eventId,)
        ).fetchone()
        if row:
            if rules.restriction_facts(json.loads(row["snapshot"])) != snapshot:
                raise rules.RuleError(
                    409, "IDEMPOTENCY_CONFLICT", "同一事件标识不可更改内容"
                )
            result = event_value(row)
        else:
            db.execute(
                """INSERT INTO m2_restriction_events(
                event_id,request_key,snapshot,status,received_at,updated_at)
                VALUES (?,?,?,'ACCEPTED',?,?)""",
                (body.eventId, key, store.encode(snapshot), when, when),
            )
            result = {
                "eventId": body.eventId,
                "module": "M2",
                "status": "ACCEPTED",
                "receivedAt": when,
                "updatedAt": when,
            }
    if result["status"] != "COMPLETED":
        response.status_code = 202
        response.headers["Location"] = (
            f"/service/v1/m2/restriction-events/{body.eventId}/receipt"
        )
        request.app.state.wake.set()
    return result


@router.get("/service/v1/m2/restriction-events/{eventId}/receipt", operation_id="M211")
def event_receipt(request: Request, eventId: NonEmpty):
    server(request)
    with store.transaction(get_path(request)) as db:
        row = db.execute(
            "SELECT * FROM m2_restriction_events WHERE event_id=?", (eventId,)
        ).fetchone()
        if not row:
            raise rules.RuleError(404, "NOT_FOUND", "事件尚未受理")
        return event_value(row)


def install(app: FastAPI):
    app.include_router(router)

    def reply(request, status, code, message):
        return JSONResponse(
            {"code": code, "message": message, "requestId": request.state.request_id},
            status_code=status,
        )

    @app.middleware("http")
    async def correlation(request, call_next):
        request.state.request_id = uuid4().hex
        response = await call_next(request)
        if request.url.path.startswith(("/api/", "/service/")):
            response.headers["X-Request-Id"] = request.state.request_id
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(rules.RuleError)
    async def business_error(request, error):
        return reply(request, error.status, error.code, error.message)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request, error):
        return reply(request, 422, "VALIDATION_ERROR", "申请、筛选或操作参数不正确")

    async def persistence_error(request, error):
        return reply(
            request, 503, "DATABASE_UNAVAILABLE", "M2业务库不可用，请检查配置和迁移"
        )

    for error_type in (OSError, sqlite3.Error, ConfigurationError, MigrationError):
        app.add_exception_handler(error_type, persistence_error)
