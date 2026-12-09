"""HTTP operations for identity administration, as defined by D."""

from typing import Annotated

from fastapi import APIRouter, Query, Request
from pydantic import Field, field_validator

from . import identity, rbac
from .identity_api import Body, Email, Key, RequiredText, bearer, path

router = APIRouter(prefix="/api/v1/d")
Page = Annotated[int, Query(ge=1)]
Size = Annotated[int, Query(ge=1, le=100)]
FirstVersion = Annotated[int, Field(ge=0)]
Version = Annotated[int, Field(ge=1)]


class RoleChange(Body):
    expectedVersion: FirstVersion
    name: RequiredText
    permissions: list[str]
    reason: RequiredText

    @field_validator("permissions")
    @classmethod
    def unique_permissions(cls, value):
        if len(set(value)) != len(value):
            raise ValueError("权限不能重复")
        return value


class RoleAssignment(Body):
    subjectId: RequiredText
    roleIds: list[RequiredText]
    expectedVersion: FirstVersion
    reason: RequiredText

    @field_validator("roleIds")
    @classmethod
    def unique_roles(cls, value):
        if len(set(value)) != len(value):
            raise ValueError("角色不能重复")
        return value


class GrantChange(Body):
    expectedVersion: FirstVersion
    subjectId: RequiredText
    permissions: list[str]
    roomIds: list[RequiredText]
    reason: RequiredText


class EmailChange(Body):
    expectedVersion: Version
    email: Email


def admin_read(request, action):
    with identity.identity_db(path(request)) as db:
        rbac.require_admin(db, bearer(request))
        return action(db)


def admin_write(request, operation, key, body, apply):
    return rbac.command(
        path(request), bearer(request), operation, key, body.model_dump(), apply
    )


@router.get("/permissions", operation_id="D44")
def permissions(request: Request):
    return admin_read(request, rbac.permissions_page)


@router.get("/roles", operation_id="D45")
def roles(request: Request, page: Page = 1, size: Size = 20):
    return admin_read(request, lambda db: rbac.roles_page(db, page, size))


@router.put("/roles/{roleId}", operation_id="D46")
def change_role(request: Request, roleId: str, body: RoleChange, key: Key):
    return admin_write(
        request,
        f"D46/{roleId}",
        key,
        body,
        lambda db, actor, access: rbac.change_role(
            db, actor, access, roleId, body.model_dump()
        ),
    )


@router.get("/users/{userId}/roles", operation_id="D47")
def user_roles(request: Request, userId: str):
    def read(db):
        result = rbac.user_roles(db, userId)
        # Version in the response schema starts at 1. An absent assignment
        # stays absent, so D48 can create it with expectedVersion=0.
        if result["version"] == 0:
            raise identity.IdentityError(
                404, "ROLE_ASSIGNMENT_NOT_FOUND", "该用户尚无角色分配记录"
            )
        return result

    return admin_read(request, read)


@router.put("/users/{userId}/roles", operation_id="D48")
def change_user_roles(request: Request, userId: str, body: RoleAssignment, key: Key):
    return admin_write(
        request,
        f"D48/{userId}",
        key,
        body,
        lambda db, actor, access: rbac.change_user_roles(
            db, actor, access, userId, body.model_dump()
        ),
    )


@router.put("/grants/{grantId}", operation_id="D28")
def change_grant(request: Request, grantId: str, body: GrantChange, key: Key):
    return admin_write(
        request,
        f"D28/{grantId}",
        key,
        body,
        lambda db, actor, access: rbac.change_grant(
            db, actor, access, grantId, body.model_dump()
        ),
    )


@router.patch("/users/{userId}/email", operation_id="D39")
def change_email(request: Request, userId: str, body: EmailChange, key: Key):
    return admin_write(
        request,
        f"D39/{userId}",
        key,
        body,
        lambda db, actor, access: rbac.change_email(
            db, actor, access, userId, body.model_dump()
        ),
    )
