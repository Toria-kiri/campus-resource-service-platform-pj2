"""Public D identity and scoped permission endpoints."""

import hmac
import os
from datetime import date
from email.errors import HeaderParseError
from email.headerregistry import Address
from typing import Annotated, Literal

from fastapi import APIRouter, Header, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from . import access_review, identity, role_catalog, role_queries
from .queries import offset, page_value

router = APIRouter()
NonEmpty = Annotated[str, StringConstraints(min_length=1)]
Key = Annotated[NonEmpty, Header(alias="Idempotency-Key")]
RoomId = Literal["101", "102", "103", "201", "202", "203", "301", "302", "303"]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


def checked_email(value):
    try:
        addr = Address(addr_spec=value)
        if not addr.username or not addr.domain or value != addr.addr_spec:
            raise ValueError
    except (ValueError, IndexError, HeaderParseError):
        raise ValueError("邮箱格式不正确") from None
    return value


class Credentials(Input):
    account: NonEmpty
    password: NonEmpty


class Registration(Input):
    studentNumber: NonEmpty
    email: str
    password: NonEmpty

    _email = field_validator("email")(checked_email)


class Email(Input):
    email: str
    expectedVersion: int = Field(ge=1)

    _email = field_validator("email")(checked_email)


class Change(Input):
    previewHash: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")] | None = (
        None
    )
    expectedVersion: int = Field(ge=0)
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class Permissions(Change):
    permissions: list[NonEmpty]


class Role(Permissions):
    enabled: bool = True
    description: str = ""
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class Grant(Permissions):
    subjectId: NonEmpty
    roomIds: list[NonEmpty]


class RoleScope(Input):
    roleId: NonEmpty
    scope: Literal["ALL", "SELECTED"]
    roomIds: list[RoomId]


class Assignment(Change):
    roleScopes: list[RoleScope] | None = None

    subjectId: NonEmpty
    roleIds: list[NonEmpty]

    @field_validator("roleIds")
    @classmethod
    def unique_roles(cls, value):
        if len(value) != len(set(value)):
            raise ValueError("角色不能重复")
        return value


class Delegation(Input):
    actorId: NonEmpty
    authorizationRef: NonEmpty


class AuthorizationCheck(Input):
    delegation: Delegation
    action: NonEmpty
    roomId: RoomId


class ApplicantStudentNumberQuery(Input):
    applicantId: NonEmpty
    delegation: Delegation
    action: Literal[
        "M2_APPROVE_L1", "M2_APPROVE_L2", "M2_REVIEW_L1_READ", "M2_REVIEW_L2_READ"
    ]
    roomId: RoomId


class ApplicantStudentNumberBatch(Input):
    items: list[ApplicantStudentNumberQuery] = Field(min_length=1, max_length=100)


def db_path(request):
    return request.app.state.settings.d_database


def bearer(request):
    scheme, _, value = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not value or any(char.isspace() for char in value):
        raise identity.unauthenticated()
    return value


def service(request):
    token = bearer(request).encode()
    modules = []
    for name in ("M1", "M2", "M3"):
        configured = os.environ.get(f"{name}_D_SERVICE_TOKEN")
        if configured and hmac.compare_digest(token, configured.encode()):
            modules.append(name)
    if len(modules) != 1:
        raise identity.unauthenticated()
    return modules[0]


@router.get("/api/v1/d/context", operation_id="D01")
def context(request: Request):
    return identity.access(db_path(request), bearer(request)).context()


@router.post("/service/v1/d/authorization-checks", operation_id="D02")
def authorization(request: Request, body: AuthorizationCheck, key: Key):
    return identity.authorize(
        db_path(request),
        service(request),
        body.delegation.actorId,
        body.action,
        body.roomId,
        body.delegation.authorizationRef,
        key,
    )


@router.post("/service/v1/d/applicant-student-numbers", operation_id="D49")
def applicant_student_numbers(
    request: Request, response: Response, body: ApplicantStudentNumberBatch, key: Key
):
    if service(request) != "M2":
        raise identity.forbidden()
    response.headers["Cache-Control"] = "no-store"
    return identity.applicant_student_numbers(
        db_path(request), body.model_dump()["items"]
    )


@router.get("/service/v1/d/maintenance-workers", operation_id="D29")
def maintenance_workers(
    request: Request,
    roomId: RoomId,
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=100)] = 20,
):
    if service(request) != "M3":
        raise identity.forbidden()
    # The caller checks its dispatcher's delegation through D02. This
    # endpoint has a separate service grant for the directory it may read.
    room_scope = os.environ.get("D_M3_DISPATCH_ROOMS", "").split(",")
    if roomId not in {room.strip() for room in room_scope}:
        raise identity.forbidden()
    with identity.transaction(db_path(request)) as db:
        if roomId not in identity.public_rooms(db):
            raise identity.IdentityError(404, "ROOM_NOT_FOUND", "教室不存在")
        candidates = db.execute(
            """SELECT a.* FROM d_identity_accounts a
            WHERE a.user_id IN (SELECT user_id FROM d_identity_assignments
              UNION SELECT user_id FROM d_identity_grants)
            ORDER BY a.user_id"""
        ).fetchall()
        eligible = [
            {
                "workerId": row["user_id"],
                "displayName": row["display_name"],
                "eligible": True,
            }
            for row in candidates
            if (principal := identity.access_for(db, row)).allows("M3_WORK", roomId)
            or (
                principal.allows("M3_WORK_READ", roomId)
                and any(
                    principal.allows(action, roomId)
                    for action in ("M3_START", "M3_PROGRESS", "M3_FINISH")
                )
            )
        ]
    return page_value(eligible[offset(page, size) :], page, size)


@router.post("/api/v1/d/accounts/students", status_code=201, operation_id="D32")
def register(request: Request, body: Registration, key: Key):
    return identity.register(
        db_path(request), key, body.studentNumber, body.password, body.email
    )


@router.post("/api/v1/d/sessions", operation_id="D33")
def login(request: Request, body: Credentials, key: Key):
    return identity.login(db_path(request), key, body.account, body.password)


@router.post("/api/v1/d/sessions/logout", operation_id="D34")
def logout(request: Request, key: Key):
    return identity.logout(db_path(request), bearer(request), key)


@router.get("/api/v1/d/permissions", operation_id="D44")
def permissions(request: Request):
    with identity.transaction(db_path(request)) as db:
        identity.require_admin(db, bearer(request))
        return {"items": role_catalog.catalog(role_queries.roles(db))}


Page = Annotated[int, Query(ge=1)]
Size = Annotated[int, Query(ge=1, le=100)]


@router.get("/api/v1/d/roles", operation_id="D45")
def roles(
    request: Request, page: Page = 1, size: Size = 20, keyword: NonEmpty | None = None
):
    with identity.transaction(db_path(request)) as db:
        identity.require_admin(db, bearer(request))
        return page_value(role_queries.roles(db, keyword or "", page, size), page, size)


@router.get("/api/v1/d/users", operation_id="D52")
def users(
    request: Request,
    page: Page = 1,
    size: Size = 20,
    keyword: NonEmpty | None = None,
    roleId: NonEmpty | None = None,
    roomId: NonEmpty | None = None,
):
    with identity.transaction(db_path(request)) as db:
        identity.require_admin(db, bearer(request))
        return role_queries.users(db, page, size, keyword or "", roleId, roomId)


@router.get("/api/v1/d/roles/{roleId}/members", operation_id="D53")
def members(request: Request, roleId: NonEmpty, page: Page = 1, size: Size = 20):
    with identity.transaction(db_path(request)) as db:
        identity.require_admin(db, bearer(request))
        return role_queries.users(db, page, size, "", roleId, None, members=True)


@router.get("/api/v1/d/users/{userId}/effective-access", operation_id="D54")
def effective_access(request: Request, userId: NonEmpty):
    with identity.transaction(db_path(request)) as db:
        identity.require_admin(db, bearer(request))
        return identity.effective_access(db, identity.require_account(db, userId))


@router.get("/api/v1/d/role-scope-rooms", operation_id="D55")
def scope_rooms(
    request: Request, page: Page = 1, size: Size = 20, roleId: NonEmpty | None = None
):
    with identity.transaction(db_path(request)) as db:
        identity.require_admin(db, bearer(request))
        return role_queries.scope_rooms(db, roleId, page, size)


@router.get("/api/v1/d/users/{userId}/roles", operation_id="D47")
def user_roles(request: Request, userId: NonEmpty):
    with identity.transaction(db_path(request)) as db:
        identity.require_admin(db, bearer(request))
        result = identity.assignment(db, userId)
        if result["version"] == 0:
            raise identity.IdentityError(
                404, "ROLE_ASSIGNMENT_NOT_FOUND", "该账号尚无角色分配"
            )
        return result


@router.put("/api/v1/d/roles/{roleId}", operation_id="D46")
def put_role(request: Request, roleId: NonEmpty, body: Role, key: Key):
    return identity.modify(
        db_path(request),
        bearer(request),
        key,
        "role",
        roleId,
        body.model_dump(exclude_unset=True),
        identity.change_role,
    )


@router.put("/api/v1/d/users/{userId}/roles", operation_id="D48")
def put_assignment(request: Request, userId: NonEmpty, body: Assignment, key: Key):
    return identity.modify(
        db_path(request),
        bearer(request),
        key,
        "assignment",
        userId,
        body.model_dump(exclude_unset=True),
        identity.change_assignment,
    )


@router.put("/api/v1/d/grants/{grantId}", operation_id="D28")
def put_grant(request: Request, grantId: NonEmpty, body: Grant, key: Key):
    return identity.modify(
        db_path(request),
        bearer(request),
        key,
        "grant",
        grantId,
        body.model_dump(exclude_unset=True),
        identity.change_grant,
    )


@router.patch("/api/v1/d/users/{userId}/email", operation_id="D39")
def put_email(request: Request, userId: NonEmpty, body: Email, key: Key):
    return identity.modify(
        db_path(request),
        bearer(request),
        key,
        "email",
        userId,
        body.model_dump(),
        identity.change_email,
    )


@router.get("/api/v1/d/permission-changes", operation_id="D57")
def change_history(
    request: Request,
    page: Page = 1,
    size: Size = 20,
    action: Literal["role", "assignment", "grant"] | None = None,
    keyword: str = "",
    subjectId: NonEmpty | None = None,
    dateFrom: date | None = None,
    dateTo: date | None = None,
):
    with identity.transaction(db_path(request)) as db:
        identity.require_admin(db, bearer(request))
        if dateFrom and dateTo and dateFrom > dateTo:
            raise identity.IdentityError(
                422, "INVALID_TIME", "开始日期不能晚于结束日期"
            )
        return access_review.changes(
            db, page, size, action, keyword.strip(), subjectId, dateFrom, dateTo
        )


class Preview(Input):
    targetId: NonEmpty
    change: Role | Assignment | Grant


@router.post("/api/v1/d/permission-preview", operation_id="D58")
def preview(request: Request, body: Preview, key: Key):
    action, change = {
        Role: ("role", identity.change_role),
        Assignment: ("assignment", identity.change_assignment),
        Grant: ("grant", identity.change_grant),
    }[type(body.change)]
    fields = body.change.model_dump(exclude_unset=True, exclude={"previewHash"})
    with identity.transaction(db_path(request), write=True) as db:
        actor = identity.require_admin(db, bearer(request))
        return access_review.impact(db, actor, action, body.targetId, fields, change)
