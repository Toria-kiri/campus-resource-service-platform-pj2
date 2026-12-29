"""M3 maintenance service."""

import os
import re
import sqlite3
from datetime import date
from functools import partial
from typing import Annotated
from uuid import uuid4

from fastapi import Depends, FastAPI, Header, Query
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BeforeValidator

from . import audit, cleanup, plan_work
from .d_client import Directory, directory
from .impact import ResourceImpact, begin_impact, lookup, process, result_for
from .models import (
    Acceptance,
    ApiError,
    Assessment,
    Assignment,
    CorrectionReview,
    EvaluationCreate,
    FinishCommand,
    Id,
    Impact,
    PlanReschedule,
    ProgressCommand,
    ReasonCommand,
    Report,
    Room,
    RoomId,
    Status,
    TaskView,
    Urgency,
    VersionCommand,
    WorkOrder,
    forbidden,
    not_found,
    unavailable,
)
from .models import Page as ResultPage
from .recovery import lifespan
from .repair import check_work_can_proceed
from .store import Store, database_path, payload_hash

app = FastAPI(title="M3 Maintenance", lifespan=lifespan)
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
    report: Report,
    d: D,
    store: Orders,
    key: Annotated[Id, Header(alias="Idempotency-Key")],
):
    context = d.context()
    fingerprint = payload_hash(report)
    previous = store.previous(context.userId, key, fingerprint)
    if previous:
        return previous
    if not context.permits("M3_REPORT", report.roomId):
        raise forbidden()
    d.check_location(report.roomId, report.seatId)
    event = audit.event("M302", report.roomId, uuid4().hex)
    d.authorize(context.userId, report.roomId, "M3_REPORT", event)
    return store.create(context.userId, key, report, fingerprint, event)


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
    order = visible_detail(context, store.detail(workOrderId), directory=d)
    if reason := store.termination_reason(order):
        order["terminationReason"] = reason
    if order.get("stopCorrection") and any(
        permission in context.permissions
        and d.allowed(context.userId, order["roomId"], permission)
        for permission in (
            "M3_ACCEPT",
            "M3_RESOURCE_CONTROL",
            "M3_DISPATCH",
            "M3_CORRECTION_REQUEST",
            "M3_CORRECTION_REVIEW",
            "M3_RESTORE",
        )
    ):
        order["stopCorrection"].update(store.correction_notes(order))
    if plan_work.enabled():
        plan_work.decorate(store, order)
    return order


MANAGEMENT_READ = {
    "M3_DISPATCH",
    "M3_ACCEPT",
    "M3_RESOURCE_CONTROL",
    "M3_DISPATCH_READ",
    "M3_ACCEPT_READ",
    "M3_STOP",
    "M3_RESTORE",
    "M3_PLAN",
    "M3_CORRECTION_REQUEST",
    "M3_CORRECTION_REVIEW",
}


def visible_detail(
    context, record, snapshot=None, *, directory=None, operation_code=None
):
    if record is None:
        raise not_found()
    reporter, current = record
    result = current if snapshot is None else snapshot
    if reporter == context.userId:
        return result
    room = current["roomId"]
    worker_actions = {"M3_START", "M3_PROGRESS", "M3_FINISH"}
    managing = MANAGEMENT_READ | (
        {operation_code}
        if operation_code and operation_code not in worker_actions
        else set()
    )
    for permission in sorted(managing.intersection(context.permissions)):
        if context.permits(permission, room) and (
            directory is None or directory.allowed(context.userId, room, permission)
        ):
            return result
    if current.get("workerId") == context.userId:
        worker_codes = ["M3_WORK_READ", "M3_WORK"]
        if operation_code in worker_actions:
            worker_codes.append(operation_code)
        for permission in worker_codes:
            if context.permits(permission, room) and (
                directory is None or directory.allowed(context.userId, room, permission)
            ):
                return {
                    key: value for key, value in result.items() if key != "evaluation"
                }
    raise not_found()


@app.get(
    BASE + "/tasks",
    operation_id="M305",
    response_model=ResultPage[WorkOrder],
    response_model_exclude_unset=True,
)
def tasks(
    d: D,
    store: Orders,
    view: TaskView | None = None,
    roomId: RoomId | None = None,
    status: Status | None = None,
    urgency: Urgency | None = None,
    impact: Impact | None = None,
    suspectedSafetyIssue: bool | None = None,
    overdue: bool | None = None,
    page: Page = 1,
    size: Size = 20,
):
    context = d.context()
    permissions = {
        "DISPATCH": ("M3_DISPATCH_READ", "M3_DISPATCH"),
        "WORK": ("M3_WORK_READ", "M3_WORK"),
        "ACCEPTANCE": ("M3_ACCEPT_READ", "M3_ACCEPT"),
    }
    views = [
        v
        for v, codes in permissions.items()
        if set(codes).intersection(context.permissions)
    ]
    if view is None and views:
        view = views[0]
    if view not in views:
        raise forbidden()
    filters = {
        "roomId": roomId,
        "status": status,
        "urgency": urgency,
        "impact": impact,
        "suspectedSafetyIssue": suspectedSafetyIssue,
    }
    rooms = [
        room
        for room in context.roomScopes
        if (roomId is None or room == roomId)
        and any(
            context.permits(p, room) and d.allowed(context.userId, room, p)
            for p in permissions[view]
        )
    ]
    context = context.model_copy(update={"roomScopes": rooms})
    return store.tasks(context, view, filters, overdue, page, size)


Key = Annotated[Id, Header(alias="Idempotency-Key")]
ORDER = BASE + "/work-orders/{workOrderId}"
ORDER_RESPONSE = {"response_model": WorkOrder, "response_model_exclude_unset": True}


def operation_actions(operation, order, command):
    if operation == "M309":
        return (
            "M3_ASSIGN" if order["status"] == "SUBMITTED" else "M3_REASSIGN",
            "M3_DISPATCH",
        )
    if operation == "M313":
        return ("M3_ACCEPT_" + command.decision, "M3_ACCEPT")
    return {
        "M306": ("M3_ASSESS", "M3_DISPATCH"),
        "M307": ("M3_REJECT", "M3_DISPATCH"),
        "M308": ("M3_CANCEL_OWN", None),
        "M310": ("M3_START", "M3_WORK"),
        "M311": ("M3_PROGRESS", "M3_WORK"),
        "M312": ("M3_FINISH", "M3_WORK"),
        "M315": ("M3_RESTORE", "M3_RESOURCE_CONTROL"),
        "M316": ("M3_EVALUATE_OWN", None),
        "M317": ("M3_PLAN", "M3_RESOURCE_CONTROL"),
        "M319": ("M3_CORRECTION_REQUEST", "M3_DISPATCH"),
        "M320": ("M3_CORRECTION_REVIEW", "M3_ACCEPT"),
        "M321": ("M3_PLAN", "M3_RESOURCE_CONTROL"),
    }[operation]


def order_action(d, store, order_id, key, operation, command, restriction_id=None):
    context = d.context()
    record = store.detail(order_id)
    if not record:
        raise not_found()
    code, legacy = operation_actions(operation, record[1], command)
    operation_code = code if legacy is not None else None
    order = visible_detail(context, record, operation_code=operation_code)
    room = order["roomId"]
    fingerprint = payload_hash(
        command,
        action=f"{operation}/{restriction_id}"
        if restriction_id is not None
        else operation,
        order_id=order_id,
    )
    previous = store.previous(context.userId, key, fingerprint)
    plan = plan_work.read(store, context.userId, key)
    if (
        plan
        or operation == "M321"
        or (
            operation == "M310"
            and plan_work.enabled()
            and order["impact"] == "PLANNED_STOP"
        )
    ):
        return plan_work.apply_request(
            d,
            store,
            context,
            record,
            order,
            key,
            fingerprint,
            operation,
            command,
            restriction_id,
            plan,
            partial(visible_detail, operation_code=operation_code),
        )
    if previous is None:
        if operation in {"M308", "M316"} and record[0] != context.userId:
            raise forbidden()
        if (
            operation in {"M310", "M311", "M312"}
            and order.get("workerId") != context.userId
        ):
            raise forbidden()
        permission = context.action(room, code, legacy)
        event = audit.event(operation, room, order_id)
        reference = d.authorize(context.userId, room, permission, event)
        if isinstance(command, Assignment):
            d.check_worker(room, command.workerId)
        if operation in {"M310", "M311", "M312"}:
            emergency_keys = (
                store.emergency_keys(order_id)
                if order["impact"] == "EMERGENCY_STOP"
                else set()
            )
            if order["impact"] == "PLANNED_STOP" and operation != "M310":
                plan_work.check_protected(d, store, order)
            else:
                check_work_can_proceed(order, emergency_keys)
                if emergency_keys:
                    d.check_emergency_blocks(order, emergency_keys)
        if operation == "M313" and command.confirmSafetyRecovery:
            reference = d.authorize(
                context.userId,
                room,
                context.action(room, "M3_RESTORE", "M3_RESOURCE_CONTROL"),
            )
        previous = store.apply(
            order_id,
            operation,
            command,
            context.userId,
            key,
            fingerprint,
            reference,
            restriction_id,
            event=event,
        )
    if operation in {"M315", "M317"} or (
        operation == "M313" and command.decision == "PASS"
    ):
        status = cleanup.response(store, context.userId, key)
        if status:
            try:
                cleanup.advance(store, d.http, d.service_token(), context.userId, key)
                status = cleanup.response(store, context.userId, key)
            except sqlite3.OperationalError:
                status = {**status, "status": "RESULT_UNKNOWN"}
            if status:
                return JSONResponse(
                    status, status_code=202, headers={"Location": status["statusUrl"]}
                )
            previous = store.previous(context.userId, key, fingerprint)
    result = visible_detail(context, record, previous, operation_code=operation_code)
    if operation in {"M307", "M308"}:
        result["terminationReason"] = command.reason
    return result


@app.post(ORDER + "/assessment", operation_id="M306", **ORDER_RESPONSE)
def assessment(
    workOrderId: Id,
    command: Assessment,
    d: D,
    store: Orders,
    key: Key,
):
    return order_action(d, store, workOrderId, key, "M306", command)


@app.post(ORDER + "/stop-corrections", operation_id="M319", **ORDER_RESPONSE)
def request_correction(
    workOrderId: Id, command: ReasonCommand, d: D, store: Orders, key: Key
):
    return order_action(d, store, workOrderId, key, "M319", command)


@app.post(ORDER + "/stop-corrections/review", operation_id="M320", **ORDER_RESPONSE)
def review_correction(
    workOrderId: Id, command: CorrectionReview, d: D, store: Orders, key: Key
):
    return order_action(d, store, workOrderId, key, "M320", command)


@app.post(ORDER + "/reject", operation_id="M307", **ORDER_RESPONSE)
def reject(
    workOrderId: Id,
    command: ReasonCommand,
    d: D,
    store: Orders,
    key: Key,
):
    return order_action(d, store, workOrderId, key, "M307", command)


@app.post(ORDER + "/cancel", operation_id="M308", **ORDER_RESPONSE)
def cancel(
    workOrderId: Id,
    command: ReasonCommand,
    d: D,
    store: Orders,
    key: Key,
):
    return order_action(d, store, workOrderId, key, "M308", command)


@app.post(ORDER + "/assignments", operation_id="M309", **ORDER_RESPONSE)
def assign(
    workOrderId: Id,
    command: Assignment,
    d: D,
    store: Orders,
    key: Key,
):
    return order_action(d, store, workOrderId, key, "M309", command)


@app.post(
    ORDER + "/start",
    operation_id="M310",
    responses={202: {"description": "计划开工同步中"}},
    **ORDER_RESPONSE,
)
def start_work(
    workOrderId: Id,
    command: VersionCommand,
    d: D,
    store: Orders,
    key: Key,
):
    return order_action(d, store, workOrderId, key, "M310", command)


@app.post(ORDER + "/progress", operation_id="M311", **ORDER_RESPONSE)
def work_progress(
    workOrderId: Id,
    command: ProgressCommand,
    d: D,
    store: Orders,
    key: Key,
):
    return order_action(d, store, workOrderId, key, "M311", command)


@app.post(ORDER + "/finish", operation_id="M312", **ORDER_RESPONSE)
def finish_work(
    workOrderId: Id,
    command: FinishCommand,
    d: D,
    store: Orders,
    key: Key,
):
    return order_action(d, store, workOrderId, key, "M312", command)


@app.post(
    ORDER + "/acceptance",
    operation_id="M313",
    responses={202: {"description": "正在同步本工单的资源清理结果"}},
    **ORDER_RESPONSE,
)
def accept_work(
    workOrderId: Id,
    command: Acceptance,
    d: D,
    store: Orders,
    key: Key,
):
    return order_action(d, store, workOrderId, key, "M313", command)


@app.post(ORDER + "/evaluation", operation_id="M316", **ORDER_RESPONSE)
def evaluate_work(
    workOrderId: Id,
    command: EvaluationCreate,
    d: D,
    store: Orders,
    key: Key,
):
    return order_action(d, store, workOrderId, key, "M316", command)


@app.post(
    ORDER + "/recovery",
    operation_id="M315",
    responses={202: {"description": "安全恢复同步中"}},
    **ORDER_RESPONSE,
)
def recover_order(
    workOrderId: Id,
    command: ReasonCommand,
    d: D,
    store: Orders,
    key: Key,
):
    return order_action(d, store, workOrderId, key, "M315", command)


@app.post(
    ORDER + "/planned-restrictions/{restrictionId}/withdraw",
    operation_id="M317",
    responses={202: {"description": "计划撤回同步中"}},
    **ORDER_RESPONSE,
)
def withdraw_plan(
    workOrderId: Id,
    restrictionId: Id,
    command: ReasonCommand,
    d: D,
    store: Orders,
    key: Key,
):
    return order_action(d, store, workOrderId, key, "M317", command, restrictionId)


@app.post(
    ORDER + "/planned-restrictions/{restrictionId}/reschedule",
    operation_id="M321",
    responses={202: {"description": "计划改期同步中"}},
    **ORDER_RESPONSE,
)
def reschedule_plan(
    workOrderId: Id,
    restrictionId: Id,
    command: PlanReschedule,
    d: D,
    store: Orders,
    key: Key,
):
    return order_action(d, store, workOrderId, key, "M321", command, restrictionId)


@app.post(ORDER + "/resource-impact", operation_id="M314", **ORDER_RESPONSE)
def resource_impact(
    workOrderId: Id,
    command: ResourceImpact,
    d: D,
    store: Orders,
    key: Key,
):
    context = d.context()
    record = store.detail(workOrderId)
    order = visible_detail(context, record)
    fingerprint = payload_hash(command, action="M314", order_id=workOrderId)
    accepted = None
    if store.previous(context.userId, key, fingerprint) is None:
        code = "M3_PLAN" if command.impact == "PLANNED_STOP" else "M3_STOP"
        permission = context.action(order["roomId"], code, "M3_RESOURCE_CONTROL")
        event = audit.event("M314", order["roomId"], workOrderId)
        reference = d.authorize(context.userId, order["roomId"], permission, event)
        if command.seatId:
            d.check_location(order["roomId"], command.seatId)
        accepted = begin_impact(
            store, workOrderId, context.userId, key, command, reference, event
        )
    try:
        status, body, job = result_for(store, context.userId, key)
    except sqlite3.OperationalError:
        if accepted is None:
            raise
        return JSONResponse(
            accepted, status_code=202, headers={"Location": accepted["statusUrl"]}
        )
    token = os.environ.get("M3_D_SERVICE_TOKEN")
    if status == 202 and token:
        interrupted = False
        try:
            process(store, d.http, "Bearer " + token, job)
        except sqlite3.OperationalError:
            interrupted = True
        try:
            status, body, _ = result_for(store, context.userId, key)
        except sqlite3.OperationalError:
            # Progress cannot be read after the delivery attempt.
            body = {**body, "status": "RESULT_UNKNOWN"}
        else:
            # QUEUED proves the lease was never claimed. A claimed delivery
            # interrupted before its outcome was saved still needs reconciliation.
            if interrupted and status == 202 and body["status"] == "IN_FLIGHT":
                body = {**body, "status": "RESULT_UNKNOWN"}

    if status == 202:
        return JSONResponse(
            body, status_code=202, headers={"Location": body["statusUrl"]}
        )
    return visible_detail(context, record, body)


@app.get(BASE + "/operations/{requestId:path}", operation_id="M318")
def operation_progress(requestId: Id, d: D, store: Orders):
    return lookup(store, d.context(), requestId, partial(visible_detail, directory=d))
