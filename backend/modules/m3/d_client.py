"""Access D over its public HTTP interfaces. Credentials never come from report DTOs."""

import os
from dataclasses import dataclass
from hmac import compare_digest
from uuid import uuid4

import httpx
from fastapi import Request
from pydantic import BaseModel

from .models import (
    ApiError,
    Authorization,
    Context,
    Page,
    Room,
    Seat,
    forbidden,
    not_found,
    unavailable,
)


@dataclass(frozen=True)
class WriteSession:
    """Trusted per-request D session metadata supplied by the app's auth adapter."""

    actor: str
    csrf_token: str
    allowed_origins: frozenset[str]
    authorization_ref: str


def write_reference(request: Request, actor: str) -> str:
    csrf = request.headers.get("x-csrf-token")
    origin = request.headers.get("origin")
    if not csrf or not origin:
        raise forbidden()
    # U01 does not specify how D issues delegation or exposes a CSRF verifier.
    # Only trusted server middleware may populate this request-local state.
    grant = getattr(request.state, "m3_write_session", None)
    if not isinstance(grant, WriteSession) or not grant.authorization_ref:
        raise unavailable()
    if (
        grant.actor != actor
        or origin not in grant.allowed_origins
        or not compare_digest(csrf.encode(), grant.csrf_token.encode())
    ):
        raise forbidden()
    return grant.authorization_ref


class Directory:
    def __init__(self, http: httpx.Client, session: str):
        self.http = http
        self.session = session

    def call[T: BaseModel](self, model: type[T], method: str, path: str, **kwargs) -> T:
        try:
            response = self.http.request(method, path, **kwargs)
            if response.status_code == 401 and not path.startswith("/service/"):
                raise ApiError(401, "UNAUTHORIZED", "请重新登录")
            if response.status_code == 403:
                raise forbidden()
            if response.status_code == 404 and path.startswith("/api/v1/d/rooms/"):
                raise not_found()
            if response.status_code != 200:
                raise unavailable()
            return model.model_validate(response.json(), strict=True)
        except (httpx.HTTPError, ValueError) as exc:
            raise unavailable() from exc

    def read[T: BaseModel](self, model: type[T], path: str, **params) -> T:
        return self.call(
            model,
            "GET",
            "/api/v1/d/" + path,
            params=params,
            headers={"Cookie": "campus_session=" + self.session},
        )

    def context(self):
        return self.read(Context, "context")

    def rooms(self, building, page, size):
        params = {"building": building} if building is not None else {}
        return self.read(
            Page[Room], "rooms", purpose="REPAIR", page=page, size=size, **params
        )

    def check_location(self, room_id, seat_id):
        room = self.read(Room, f"rooms/{room_id}")
        if room.roomId != room_id:
            raise unavailable()
        if seat_id is None:
            return
        # D has a fixed maximum of 50 seats per room.
        seats = self.read(Page[Seat], f"rooms/{room_id}/seats", page=1, size=100)
        if seats.hasMore:
            raise unavailable()
        if not any(
            seat.roomId == room_id and seat.seatId == seat_id for seat in seats.items
        ):
            raise ApiError(400, "INVALID_INPUT", "座位不属于所选教室")

    def authorize_report(self, actor, reference, room_id):
        token = os.environ.get("M3_D_SERVICE_TOKEN")
        if not token:
            raise unavailable()
        result = self.call(
            Authorization,
            "POST",
            "/service/v1/d/authorization-checks",
            headers={
                "Authorization": "Bearer " + token,
                "Idempotency-Key": uuid4().hex,
            },
            json={
                "action": "M3_REPORT",
                "roomId": room_id,
                "delegation": {"actorId": actor, "authorizationRef": reference},
            },
        )
        if not result.allowed:
            raise forbidden()


def directory(request: Request):
    session = request.cookies.get("campus_session")
    if not session:
        raise ApiError(401, "UNAUTHORIZED", "请先登录")
    if not session.isascii() or any(
        ord(ch) < 33 or ord(ch) >= 127 or ch in '";,\\' for ch in session
    ):
        raise ApiError(401, "UNAUTHORIZED", "会话无效")
    base = os.environ.get("M3_D_BASE_URL")
    if not base:
        raise unavailable()
    with httpx.Client(
        base_url=base, timeout=5, follow_redirects=False, trust_env=False
    ) as client:
        yield Directory(client, session)
