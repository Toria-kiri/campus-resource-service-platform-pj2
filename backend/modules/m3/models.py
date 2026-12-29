"""Types shared by M3 routes and the D client."""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StringConstraints,
    field_validator,
    model_validator,
)

RoomId = Literal["101", "102", "103", "201", "202", "203", "301", "302", "303"]
SeatId = Annotated[
    str, Field(pattern=r"^(101|102|103|201|202|203|301|302|303)(0[1-9]|[1-4][0-9]|50)$")
]
Category = Literal["ELECTRICAL", "LIGHTING", "FURNITURE", "ENVIRONMENT", "OTHER"]
Status = Literal[
    "SUBMITTED",
    "ASSIGNED",
    "IN_PROGRESS",
    "PENDING_ACCEPTANCE",
    "COMPLETED",
    "CANCELLED",
    "REJECTED",
]
Id = Annotated[str, StringConstraints(min_length=1)]


class Report(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    roomId: RoomId
    category: Category
    title: str
    description: str
    suspectedSafetyIssue: StrictBool
    seatId: SeatId | None = None

    @field_validator("seatId", mode="before")
    @classmethod
    def reject_explicit_null(cls, value):
        if value is None:
            raise ValueError("未指定座位时应省略 seatId")
        return value

    @field_validator("title", "description")
    @classmethod
    def check_trimmed_length(cls, value, info):
        low, high = (5, 80) if info.field_name == "title" else (10, 1000)
        if not low <= len(value.strip()) <= high:
            raise ValueError("字符数不符合要求")
        # Original strings are significant for idempotency. Trim only for display.
        return value


class Context(BaseModel):
    model_config = ConfigDict(strict=True)
    userId: Id
    permissions: list[str]
    roomScopes: list[str]
    permissionRooms: dict[str, list[str]] | None = None

    def permits(self, code, room):
        scopes = (
            self.roomScopes
            if self.permissionRooms is None
            else self.permissionRooms.get(code, ())
        )
        return code in self.permissions and room in scopes

    def action(self, room, code, legacy):
        if self.permits(code, room):
            return code
        if legacy and self.permits(legacy, room):
            return legacy
        raise forbidden()


class OpeningWindow(BaseModel):
    start: Annotated[str, Field(pattern=r"^\d{2}:\d{2}$")]
    end: Annotated[str, Field(pattern=r"^\d{2}:\d{2}$")]


class Room(BaseModel):
    roomId: RoomId
    code: str
    name: str
    building: str
    capacity: Literal[50]
    effectiveCapacity: Literal[50]
    purposes: list[Literal["PERSONAL", "WHOLE_ROOM", "REPAIR"]]
    openingWindows: list[OpeningWindow]
    disabled: StrictBool
    archived: Literal[False]
    version: Annotated[int, Field(ge=1)]


class Page[T](BaseModel):
    items: list[T]
    page: Annotated[int, Field(ge=1)]
    size: Annotated[int, Field(ge=1, le=100)]
    hasMore: StrictBool


class Seat(BaseModel):
    seatId: SeatId
    roomId: RoomId


class Authorization(BaseModel):
    allowed: StrictBool
    reasonCode: str
    authorizationVersion: Id


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str):
        self.status = status
        self.code = code
        self.message = message


def unavailable():
    return ApiError(503, "DEPENDENCY_UNAVAILABLE", "依赖暂不可用，请稍后重试")


def forbidden():
    return ApiError(403, "FORBIDDEN", "当前操作未获授权")


def not_found():
    return ApiError(404, "NOT_FOUND", "记录不存在或不可见")


class StopCorrection(BaseModel):
    state: Literal[
        "REQUESTED", "VERIFIED", "DECLINED", "RELEASING", "CLEARED", "SUPERSEDED"
    ]
    requestedAt: str
    reviewedAt: str | None = None
    requestReason: str | None = None
    reviewReason: str | None = None


class WorkOrder(BaseModel):
    workOrderId: Id
    roomId: RoomId
    seatId: SeatId | None = None
    category: Category
    title: str
    description: str | None = None
    terminationReason: str | None = None
    suspectedSafetyIssue: bool | None = None
    status: Status
    version: int
    urgency: Literal["NORMAL", "URGENT"]
    impact: Literal["UNASSESSED", "NOTICE_ONLY", "PLANNED_STOP", "EMERGENCY_STOP"]
    phase: Literal[
        "AWAITING_ASSESSMENT",
        "AWAITING_ASSIGNMENT",
        "AWAITING_START",
        "REPAIR",
        "ACCEPTANCE",
        "TERMINAL",
    ]
    round: int
    deadlineAt: str | None
    estimatedCompletionAt: str | None = None
    workerId: Id | None = None
    resourceSync: list[dict]
    plannedWorkEnabled: bool | None = None
    stopCorrection: StopCorrection | None = None
    progress: list[dict] | None = None
    acceptances: list[dict] | None = None
    evaluation: dict | None = None
    createdAt: str


Urgency = Literal["NORMAL", "URGENT"]
Impact = Literal["UNASSESSED", "NOTICE_ONLY", "PLANNED_STOP", "EMERGENCY_STOP"]
TaskView = Literal["DISPATCH", "WORK", "ACCEPTANCE"]


class ReasonCommand(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    expectedVersion: Annotated[int, Field(ge=1)]
    reason: Annotated[str, Field(min_length=1, pattern=r"\S")]


class PlanReschedule(ReasonCommand):
    plannedStartAt: str
    plannedEndAt: str

    @model_validator(mode="after")
    def ordered_window(self):
        start = datetime.fromisoformat(self.plannedStartAt)
        end = datetime.fromisoformat(self.plannedEndAt)
        if start.utcoffset() is None or end.utcoffset() is None or start >= end:
            raise ValueError("计划起止时间须带时区，开始须早于结束")
        return self


class CorrectionReview(ReasonCommand):
    approved: bool


class Assessment(ReasonCommand):
    valid: bool
    urgency: Urgency


Estimate = Annotated[
    str,
    Field(
        pattern=r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?(?:Z|[+-](?:[01]\d|2[0-3]):[0-5]\d)$"
    ),
]


class Assignment(ReasonCommand):
    estimatedCompletionAt: Estimate | None = None
    workerId: Id
    handoverNote: Annotated[str, Field(min_length=1, pattern=r"\S")] | None = None

    @field_validator("handoverNote", mode="before")
    @classmethod
    def reject_null_note(cls, value):
        if value is None:
            raise ValueError("未填写交接说明时应省略 handoverNote")
        return value


class Worker(BaseModel):
    workerId: Id
    displayName: str
    eligible: StrictBool


class VersionCommand(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    expectedVersion: Annotated[int, Field(ge=1)]


class ProgressCommand(VersionCommand):
    estimatedCompletionAt: Estimate | None = None
    content: str

    @field_validator("content")
    @classmethod
    def valid_content(cls, value):
        if not 1 <= len(value.strip()) <= 1000:
            raise ValueError("进度需要 1～1000 个字符")
        return value


class FinishCommand(VersionCommand):
    result: str

    @field_validator("result")
    @classmethod
    def valid_result(cls, value):
        if not 5 <= len(value.strip()) <= 1000:
            raise ValueError("维修结果需要 5～1000 个字符")
        return value


class Acceptance(VersionCommand):
    round: Annotated[int, Field(ge=1)]
    decision: Literal["PASS", "RETURN"]
    reason: str = ""
    confirmSafetyRecovery: bool = False

    @model_validator(mode="after")
    def valid_decision(self):
        length = len(self.reason.strip())
        if length > 500 or (
            self.decision == "RETURN" and (length < 5 or self.confirmSafetyRecovery)
        ):
            raise ValueError("退回需要 5～500 字符原因，且不能同时确认安全恢复")
        return self


class EvaluationCreate(VersionCommand):
    score: Annotated[int, Field(ge=1, le=5)]
    comment: str = ""

    @field_validator("comment")
    @classmethod
    def valid_comment(cls, value):
        if len(value.strip()) > 500:
            raise ValueError("评价最多 500 个字符")
        return value
