"""A plan can be withdrawn only before it becomes effective at D."""

import os
import secrets
import time
from datetime import datetime, timedelta
from threading import Event

import httpx
import pytest

from backend.modules.d import occupancy_api, restrictions
from backend.modules.m3 import resource_client, withdraw
from tests.course_demo import M1, checked, lab
from tests.test_m2_http import bearer, eventually, write


@pytest.mark.parametrize(
    ("known_plan", "before_start"),
    [(True, True), (True, False), (False, False)],
    ids=["d12-before", "d12-at", "d14-at"],
)
def test_plan_withdrawal_is_decided_at_d(
    tmp_path, monkeypatch, known_plan, before_start
):
    with lab(tmp_path, secrets.token_urlsafe(16)) as (clients, tokens):
        d, m1, m3 = (clients[name] for name in ("d", "m1", "m3"))
        learner = bearer(tokens["learner"])
        repair = tokens["repair"]
        d_token = bearer(os.environ["M3_D_SERVICE_TOKEN"])
        d_service = "/service/v1/d"
        restrictions_path = d_service + "/restrictions"
        operations = d_service + "/operations/"
        now = occupancy_api.now()
        start = (now + timedelta(days=1)).replace(
            hour=10, minute=0, second=0, microsecond=0
        )
        hour = timedelta(hours=1)
        reached_d = Event()
        allow_lookup = Event()
        creates = []
        decisions = []
        send = httpx.Client.send

        def decision_time():
            if not reached_d.is_set():
                return now
            return start - timedelta(microseconds=1) if before_start else start

        class M3Time(datetime):
            @classmethod
            def now(cls, tz=None):
                if reached_d.is_set():
                    return decision_time().astimezone(tz)
                return datetime.now(tz)

        def delay(client, request, **kwargs):
            if client is d or request.url.port != d.base_url.port:
                return send(client, request, **kwargs)
            path = request.url.path
            if request.method == "POST" and path == restrictions_path:
                created = send(client, request, **kwargs)
                creates.append((request.headers["Idempotency-Key"], created))
                if not known_plan:
                    raise httpx.ReadTimeout("lost plan receipt", request=request)
                return created
            if (
                not known_plan
                and not allow_lookup.is_set()
                and any(path == operations + key for key, _ in creates)
            ):
                raise httpx.ReadTimeout("plan receipt hidden from M3", request=request)
            if request.method == "POST" and path.endswith(("/release", "/close")):
                reached_d.set()
                result = send(client, request, **kwargs)
                decisions.append((request.headers["Idempotency-Key"], result))
                if not before_start:
                    raise httpx.ReadTimeout(
                        "lost withdrawal rejection", request=request
                    )
                return result
            if not allow_lookup.is_set() and any(
                path == operations + key for key, _ in decisions
            ):
                raise httpx.ReadTimeout(
                    "withdrawal receipt hidden from M3", request=request
                )
            return send(client, request, **kwargs)

        monkeypatch.setattr(restrictions, "now", decision_time)
        monkeypatch.setattr(occupancy_api, "now", decision_time)
        monkeypatch.setattr(resource_client, "datetime", M3Time)
        monkeypatch.setattr(withdraw, "datetime", M3Time)
        monkeypatch.setattr(httpx.Client, "send", delay)

        def available():
            return checked(
                m1.get(
                    M1 + "/availability",
                    headers=learner,
                    params=dict(
                        roomId="101",
                        seatId="10115",
                        startAt=start.isoformat(),
                        endAt=(start + hour).isoformat(),
                    ),
                )
            )["available"]

        root = "/api/v1/m3/work-orders"
        order = checked(
            write(
                m3,
                root,
                tokens["learner"],
                "report",
                dict(
                    roomId="101",
                    seatId="10115",
                    category="LIGHTING",
                    title="座位照明待检修",
                    description="座位旁的照明灯需要安排检修。",
                    suspectedSafetyIssue=False,
                ),
            ),
            201,
        )
        detail = root + "/" + order["workOrderId"]
        assert available()
        created = write(
            m3,
            detail + "/resource-impact",
            repair,
            "plan",
            dict(
                expectedVersion=order["version"],
                impact="PLANNED_STOP",
                scope="SEAT",
                seatId="10115",
                publicReason="计划更换灯具",
                plannedStartAt=start.isoformat(),
                plannedEndAt=(start + hour).isoformat(),
            ),
        )
        assert created.status_code == (200 if known_plan else 202)
        creation_key, creation_reply = creates[0]
        fact = checked(creation_reply, 201)
        fact_path = restrictions_path + "/" + fact["restrictionId"]
        assert not available()

        def read():
            return checked(m3.get(detail, headers=learner))

        current = read()
        sync = current["resourceSync"][0]
        target = sync.get("restrictionId", sync["resourceKey"])
        route = detail + "/planned-restrictions/" + target + "/withdraw"
        command = dict(expectedVersion=current["version"], reason="取消计划施工")
        result = write(m3, route, repair, "withdraw", command)
        assert len(decisions) == 1
        key, decision = decisions[0]
        assert reached_d.is_set()
        expected_path = (
            fact_path + "/release"
            if known_plan
            else operations + creation_key + "/close"
        )
        assert decision.request.url.path == expected_path

        if before_start:
            assert checked(result)["resourceSync"][0]["status"] == "RELEASED"
            assert checked(decision)["status"] == "RELEASED"
            assert available()
            return

        assert decision.status_code == 409, decision.text
        assert decision.json()["code"] == "STATE_CONFLICT"
        pending = checked(result, 202)
        assert pending["status"] == "RESULT_UNKNOWN"
        authoritative = checked(d.get(operations + key, headers=d_token))
        assert authoritative["status"] == "FAILED"
        assert authoritative["error"]["code"] == "STATE_CONFLICT"
        assert checked(d.get(fact_path, headers=d_token)) == fact
        assert (
            checked(d.get(operations + creation_key, headers=d_token))["status"]
            == "SUCCEEDED"
        )
        assert not available()

        allow_lookup.set()
        receipt = eventually(
            lambda: m3.get(result.headers["Location"], headers=bearer(repair)),
            "FAILED",
        )
        assert receipt["error"]["code"] == "STATE_CONFLICT"
        deadline = time.monotonic() + 10
        while read()["resourceSync"][0]["status"] != "ACTIVE":
            assert time.monotonic() < deadline, read()
            time.sleep(0.05)
        assert write(m3, route, repair, "withdraw", command).status_code == 409
        assert len(decisions) == 1 and not available()
