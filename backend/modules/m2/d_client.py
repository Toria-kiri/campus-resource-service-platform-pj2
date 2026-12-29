"""M2 client for D's public HTTP interface."""

import os
from urllib.parse import quote
from uuid import uuid4

import httpx

from backend.runtime.delegation import audit_key, reference

from .rules import RuleError, local


def unavailable():
    return RuleError(503, "D_UNAVAILABLE", "暂时无法核实公共层结果，请稍后再试")


def resource_conflict():
    return RuleError(409, "RESOURCE_CONFLICT", "该时段已不可用")


def object_value(response):
    try:
        result = response.json()
    except ValueError:
        raise unavailable() from None
    if not isinstance(result, dict):
        raise unavailable()
    return result


def action_for(person, room, action, legacy):
    # D02 remains authoritative. D01 picks which precise proof to sign.
    scopes = person.get("permissionRooms")
    if action in person["permissions"] and (
        scopes is None or room in scopes.get(action, ())
    ):
        return action
    return legacy


def review_action(person, room, stage, decision="READ"):
    return action_for(
        person, room, f"M2_REVIEW_L{stage}_{decision}", f"M2_APPROVE_L{stage}"
    )


class Directory:
    def __init__(self, client, user_token=None):
        self.client = client
        self.user_token = user_token

    def call(self, method, path, *, service=False, key=None, **kwargs):
        token = os.environ.get("M2_D_SERVICE_TOKEN") if service else self.user_token
        if not token:
            raise unavailable()
        headers = {"Authorization": f"Bearer {token}"}
        if key:
            headers["Idempotency-Key"] = key
        try:
            return self.client.request(method, path, headers=headers, **kwargs)
        except httpx.HTTPError:
            raise unavailable() from None

    def user_read(self, path, **params):
        response = self.call("GET", "/api/v1/d/" + path, params=params)
        if response.status_code == 401:
            raise RuleError(401, "UNAUTHENTICATED", "登录凭据无效或已失效")
        if response.status_code == 403:
            raise RuleError(403, "FORBIDDEN", "没有该教室或用途的权限")
        if response.status_code != 200:
            raise unavailable()
        return object_value(response)

    def context(self):
        result = self.user_read("context")
        if (
            not isinstance(result.get("userId"), str)
            or not result["userId"]
            or not isinstance(result.get("permissions"), list)
            or not isinstance(result.get("roomScopes"), list)
        ):
            raise unavailable()
        return result

    def delegation(self, actor, permission, room, *, binding=None):
        return {
            "actorId": actor,
            "authorizationRef": reference(
                self.user_token, "M2", actor, permission, room, audit_binding=binding
            ),
        }

    def allows(self, person, permission, room, *, event=None):
        if permission not in person["permissions"] or room not in person["roomScopes"]:
            return False
        binding = audit_key(event) if event is not None else None
        response = self.call(
            "POST",
            "/service/v1/d/authorization-checks",
            service=True,
            key=binding or uuid4().hex,
            json={
                "delegation": self.delegation(
                    person["userId"], permission, room, binding=binding
                ),
                "action": permission,
                "roomId": room,
            },
        )
        if response.status_code == 403:
            return False
        if response.status_code != 200:
            raise unavailable()
        allowed = object_value(response).get("allowed")
        if type(allowed) is not bool:
            raise unavailable()
        return allowed

    def applicant_student_numbers(self, person, approvals):
        items = []
        actor = person["userId"]
        for value, stage in approvals:
            action = review_action(person, value["roomId"], stage)
            room, applicant = value["roomId"], value["applicantId"]
            items.append(
                {
                    "applicantId": applicant,
                    "action": action,
                    "roomId": room,
                    "delegation": {
                        "actorId": actor,
                        "authorizationRef": reference(
                            self.user_token,
                            "M2",
                            actor,
                            action,
                            room,
                            applicant_id=applicant,
                        ),
                    },
                }
            )
        try:
            response = self.call(
                "POST",
                "/service/v1/d/applicant-student-numbers",
                service=True,
                key=uuid4().hex,
                json={"items": items},
            )
            if response.status_code != 200:
                return []
            result = object_value(response).get("items")
        except RuleError:
            # A secondary identity read must not make an entire approval page unavailable.
            return []
        if not isinstance(result, list) or len(result) != len(items):
            return []
        numbers = []
        for request, match in zip(items, result, strict=True):
            if (
                not isinstance(match, dict)
                or match.get("applicantId") != request["applicantId"]
            ):
                return []
            number = match.get("studentNumber")
            if number is not None and (not isinstance(number, str) or not number):
                return []
            numbers.append(number)
        return numbers

    def room(self, room_id):
        result = self.user_read(f"rooms/{quote(room_id, safe='')}")
        if (
            result.get("roomId") != room_id
            or type(result.get("effectiveCapacity")) is not int
            or type(result.get("archived")) is not bool
            or type(result.get("disabled")) is not bool
            or not isinstance(result.get("purposes"), list)
            or not isinstance(result.get("openingWindows"), list)
        ):
            raise unavailable()
        return result

    def availability(self, room, start, end):
        result = self.user_read("availability", roomId=room, startAt=start, endAt=end)
        try:
            if (
                result.get("roomId") != room
                or result.get("seatId") is not None
                or type(result.get("available")) is not bool
                or not isinstance(result.get("segments"), list)
                or local(result["startAt"]) != local(start)
                or local(result["endAt"]) != local(end)
            ):
                raise ValueError
        except (RuleError, KeyError, TypeError, ValueError):
            raise unavailable() from None
        return result
