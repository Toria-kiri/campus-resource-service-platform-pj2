"""M3-T32/T41: the room remains closed while one cancellation callback retries."""

import json
import os
import secrets
import time
from datetime import datetime, timedelta
from threading import Event

import httpx
import pytest

from backend.modules.m1 import reservations
from tests.course_demo import M1, approve, checked, lab
from tests.test_m2_http import bearer, eventually, write


@pytest.mark.parametrize("unavailable_module", ["m1", "m2"])
def test_emergency_room_stop_survives_one_unavailable_callback(
    tmp_path, monkeypatch, unavailable_module
):
    with lab(tmp_path, secrets.token_urlsafe(16)) as (clients, tokens):
        d, m1, m2, m3 = (clients[name] for name in ("d", "m1", "m2", "m3"))
        learner = tokens["learner"]
        learner_auth = bearer(learner)
        m2_order, slot = approve(m2, tokens)
        start = datetime.fromisoformat(slot["startAt"])
        monkeypatch.setattr(reservations, "now", lambda: start - timedelta(hours=1))

        seat_slot = dict(
            roomId=slot["roomId"],
            seatId="20215",
            startAt=(start + timedelta(hours=2)).isoformat(),
            endAt=(start + timedelta(hours=3)).isoformat(),
        )
        booking_root = M1 + "/reservations"
        booking = checked(write(m1, booking_root, learner, "reserve", seat_slot), 201)
        m1_order = booking_root + "/" + booking["reservationId"]
        free_slot = dict(
            seat_slot,
            startAt=(start + timedelta(hours=3)).isoformat(),
            endAt=(start + timedelta(hours=4)).isoformat(),
        )

        def available():
            return checked(
                m1.get(M1 + "/availability", params=free_slot, headers=learner_auth)
            )["available"]

        assert available()

        ready = Event()
        blocked_events = []
        send = httpx.AsyncClient.send
        target = f"/service/v1/{unavailable_module}/restriction-events"
        target_port = clients[unavailable_module].base_url.port

        async def send_with_outage(client, request, **kwargs):
            if (
                request.method == "POST"
                and request.url.port == target_port
                and request.url.path == target
                and not ready.is_set()
            ):
                event = json.loads(request.content)
                blocked_events.append(
                    (event["eventId"], request.headers["Idempotency-Key"])
                )
                return httpx.Response(503, request=request)
            return await send(client, request, **kwargs)

        monkeypatch.setattr(httpx.AsyncClient, "send", send_with_outage)

        report_url = "/api/v1/m3/work-orders"
        order = checked(
            write(
                m3,
                report_url,
                learner,
                "report",
                dict(
                    roomId=slot["roomId"],
                    category="ELECTRICAL",
                    title="教室总开关异常",
                    description="教室总开关触点过热，需要断电检查。",
                    suspectedSafetyIssue=True,
                ),
            ),
            201,
        )
        report_url += "/" + order["workOrderId"]
        # M314 performs identity, authorization and restriction calls in series.
        # Give only this test request room for all three D calls on a slow runner.
        with httpx.Client(base_url=m3.base_url, timeout=16, trust_env=False) as repair:
            stop = write(
                repair,
                report_url + "/resource-impact",
                tokens["repair"],
                "stop",
                dict(
                    expectedVersion=order["version"],
                    impact="EMERGENCY_STOP",
                    scope="ROOM",
                    publicReason="电气设备排查",
                ),
            )
        if stop.status_code == 202:
            receipt = eventually(
                lambda: m3.get(
                    stop.headers["Location"], headers=bearer(tokens["repair"])
                ),
                "SUCCEEDED",
            )
            assert receipt["operationType"] == "M314"
            assert receipt["resultId"] == order["workOrderId"]
            stopped = checked(m3.get(report_url, headers=learner_auth))
        else:
            stopped = checked(stop)
        restriction = stopped["resourceSync"][0]
        assert stopped["status"] == "SUBMITTED" and restriction["status"] == "ACTIVE"
        assert not available()
        attempt = write(m1, booking_root, learner, "blocked", free_slot)
        if attempt.status_code == 202:
            receipt = eventually(
                lambda: m1.get(attempt.headers["Location"], headers=learner_auth),
                "FAILED",
            )
            assert receipt["error"]["code"] == "CONFLICT"
        else:
            assert attempt.status_code == 409, attempt.text

        service_root = "/service/v1/d"
        service_auth = bearer(os.environ["M3_D_SERVICE_TOKEN"])
        receipts_url = service_root + "/coordination/" + restriction["coordinationId"]
        reads = {
            "m1": lambda: m1.get(m1_order, headers=learner_auth),
            "m2": lambda: m2.get(m2_order, headers=learner_auth),
        }

        def receipts_for(modules):
            deadline = time.monotonic() + 10
            while True:
                progress = checked(d.get(receipts_url, headers=service_auth))
                assert progress["restrictionId"] == restriction["restrictionId"]
                receipts = progress["receipts"]
                if {
                    r["module"] for r in receipts if r["status"] == "COMPLETED"
                } == modules:
                    return receipts
                assert time.monotonic() < deadline, receipts
                time.sleep(0.05)

        working_module = "m2" if unavailable_module == "m1" else "m1"
        eventually(reads[working_module], "SYSTEM_CANCELLED")
        first_receipts = receipts_for({working_module.upper()})
        assert len(first_receipts) == 1
        assert checked(reads[unavailable_module]())["status"] == (
            "RESERVED" if unavailable_module == "m1" else "APPROVED"
        )
        # Leave the outage in place through a retry to observe stable delivery identity.
        deadline = time.monotonic() + 10
        while len(blocked_events) < 2:
            assert time.monotonic() < deadline, blocked_events
            time.sleep(0.05)
        event_id, key = blocked_events[0]
        assert event_id == key and set(blocked_events) == {(event_id, key)}
        assert not available()

        ready.set()
        eventually(reads[unavailable_module], "SYSTEM_CANCELLED")
        receipts = receipts_for({"M1", "M2"})
        assert len(receipts) == 2
        assert {r["eventId"] for r in receipts} == {
            first_receipts[0]["eventId"],
            event_id,
        }
        for receipt in receipts:
            event = checked(
                d.get(
                    service_root + "/restriction-events/" + receipt["eventId"],
                    headers=service_auth,
                )
            )
            assert event["recipientModule"] == receipt["module"]
            assert event["restrictionId"] == restriction["restrictionId"]
            assert event["source"] == {
                "module": "M3",
                "businessId": order["workOrderId"],
                "resourceKey": restriction["resourceKey"],
            }

        assert not available()
        assert (
            checked(m1.get(M1 + "/eligibility", headers=learner_auth))["violationCount"]
            == 0
        )
        assert checked(m3.get(report_url, headers=learner_auth))["resourceSync"] == [
            restriction
        ]
