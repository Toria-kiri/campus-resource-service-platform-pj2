"""Deliver and reconcile M3 resource writes with D10/D11/D13/D15."""

import json
from datetime import datetime
from urllib.parse import quote

PENDING = ("QUEUED", "IN_FLIGHT", "RESULT_UNKNOWN")
NOTICE = "/service/v1/d/maintenance-notices"
RESTRICTION = "/service/v1/d/restrictions"


def same_instant(left, right):
    if left is None or right is None:
        return left is right
    return datetime.fromisoformat(left) == datetime.fromisoformat(right)


ERROR_CODES = {
    "INVALID_INPUT": 400,
    "INVALID_TIME": 400,
    "UNAUTHORIZED": 401,
    "FORBIDDEN": 403,
    "NOT_FOUND": 404,
    "RESOURCE_CONFLICT": 409,
    "PLAN_CONFLICT": 409,
    "STATE_CONFLICT": 409,
    "VERSION_CONFLICT": 409,
    "VALIDATION_ERROR": 422,
}


def rejection(code, row):
    return (
        "FAILED",
        ERROR_CODES[code],
        {
            "code": code,
            "message": "D 拒绝了本次资源操作",
            "requestId": row["request_key"],
        },
    )


def deliver(http, token, row):
    """Replay exactly the original D write. Only a matching authoritative fact confirms it."""
    payload = json.loads(row["request_body"])
    headers = {"Authorization": token, "Idempotency-Key": row["d_request"]}
    retry = row["state"] != "QUEUED"
    if retry:
        progress = http.get(
            "/service/v1/d/operations/" + row["d_request"],
            headers={"Authorization": token},
        )
        if progress.status_code == 200:
            op = progress.json()
            if not isinstance(op, dict):
                return "RESULT_UNKNOWN", 202, None
            if (
                op.get("requestId") != row["d_request"]
                or op.get("module") != "D"
                or op.get("source", payload["source"]) != payload["source"]
            ):
                return "RESULT_UNKNOWN", 202, None
            if op.get("status") == "FAILED":
                error = op.get("error")
                code = error.get("code") if isinstance(error, dict) else None
                if isinstance(code, str) and code in ERROR_CODES:
                    return rejection(code, row)
            if op.get("status") in PENDING:
                return "IN_FLIGHT", 202, None
            if (
                op.get("status") == "SUCCEEDED"
                and op.get("source") == payload["source"]
                and isinstance(op.get("resultId"), str)
                and op["resultId"]
            ):
                # A D13 receipt lacks the notice version required by D16.
                # Replay the original D15 call below to obtain the complete notice.
                if "kind" in payload:
                    fact = http.get(
                        RESTRICTION + "/" + quote(op["resultId"], safe=""),
                        headers={"Authorization": token},
                    )
                    if fact.status_code == 200:
                        data = fact.json()
                        if (
                            isinstance(data, dict)
                            and data.get("restrictionId") == op["resultId"]
                            and matches_resource(data, payload)
                        ):
                            return "SUCCEEDED", 200, data
        # A 404 can race an earlier create. Only ever resend its original key and body.
        elif progress.status_code != 404:
            return "RESULT_UNKNOWN", 202, None
    response = http.post(
        RESTRICTION if "kind" in payload else NOTICE, json=payload, headers=headers
    )
    data = response.json()
    if not isinstance(data, dict):
        raise ValueError("malformed D response")
    code = data.get("code")
    if code is not None and not isinstance(code, str):
        raise ValueError("Invalid error code")
    if (
        (
            not retry
            or code
            in {"PLAN_CONFLICT", "RESOURCE_CONFLICT", "INVALID_TIME", "INVALID_INPUT"}
        )
        and response.status_code == ERROR_CODES.get(code)
        and data.get("requestId") == row["d_request"]
    ):
        return rejection(code, row)
    if (
        response.status_code == 202
        and data.get("requestId") == row["d_request"]
        and data.get("module") == "D"
    ):
        return "IN_FLIGHT", 202, None
    if response.status_code == 201 and matches_resource(data, payload):
        return "SUCCEEDED", 200, data
    return "RESULT_UNKNOWN", 202, None


def matches_resource(data, payload):
    if (
        not isinstance(data, dict)
        or data.get("source") != payload["source"]
        or data.get("roomId") != payload["roomId"]
        or data.get("publicReason") != payload["publicReason"]
    ):
        return False
    if "kind" in payload:
        valid = (
            isinstance(data.get("restrictionId"), str)
            and data["restrictionId"]
            and data.get("kind") == payload["kind"]
            and data.get("status") == "ESTABLISHED"
            and data.get("scope", "ROOM") == payload["scope"]
            and data.get("seatId") == payload.get("seatId")
            and "endAt" in data
            and same_instant(data["effectiveAt"], payload["effectiveAt"])
            and same_instant(data["endAt"], payload["endAt"])
            and data.get("releasedAt", "missing") is None
            and isinstance(data.get("createdAt"), str)
            and datetime.fromisoformat(data["createdAt"]).utcoffset() is not None
            and type(data.get("revision")) is int
            and data["revision"] >= 1
            and (
                payload["kind"] != "EMERGENCY_STOP"
                or (
                    isinstance(data.get("coordinationId"), str)
                    and bool(data["coordinationId"])
                )
            )
        )
    else:
        valid = (
            isinstance(data.get("noticeId"), str)
            and data["noticeId"]
            and data.get("active") is True
            and type(data.get("version")) is int
            and data["version"] >= 1
        )
    return bool(valid)
