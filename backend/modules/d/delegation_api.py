"""Service-facing D-ID endpoints. Only D02 has a verifiable actor in the draft."""

from typing import Annotated, Literal

from fastapi import APIRouter, Query, Request

from . import delegation, identity, rbac
from .identity_api import Body, Key, RequiredText, bearer, path

router = APIRouter(prefix="/service/v1/d")
RoomId = Literal["101", "102", "103", "201", "202", "203", "301", "302", "303"]
Page = Annotated[int, Query(ge=1)]
Size = Annotated[int, Query(ge=1, le=100)]


class Delegation(Body):
    actorId: RequiredText
    authorizationRef: RequiredText


class AuthorizationCheck(Body):
    delegation: Delegation
    action: RequiredText
    roomId: RoomId


@router.post("/authorization-checks", operation_id="D02")
def authorization_check(request: Request, body: AuthorizationCheck, key: Key):
    service = delegation.service_for(bearer(request))
    return delegation.check(path(request), service, key, body.model_dump())


@router.get("/maintenance-workers", operation_id="D29")
def maintenance_workers(
    request: Request, roomId: RoomId, page: Page = 1, size: Size = 20
):
    if delegation.service_for(bearer(request)) != "M3":
        raise rbac.forbidden()
    # The current D29 request cannot bind a dispatcher to this particular room.
    # Do not infer an actor from an earlier D02 check or disclose worker data.
    raise identity.IdentityError(
        503, "DISPATCH_AUTHORIZATION_UNAVAILABLE", "当前请求无法核实调度人及教室授权"
    )
