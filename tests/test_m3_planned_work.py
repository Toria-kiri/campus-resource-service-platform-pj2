"""Opt-in P1 draft at the public M3 and D HTTP boundaries."""

import os
import secrets
import time
from threading import Event

import httpx

from tests.course_demo import M1, D, checked, lab
from tests.demo_clock import DemoClock
from tests.test_m2_http import bearer, eventually, write


def wait_for_receipt(client, location, token):
    """Poll only the original receipt. Slow CI may span several recovery cycles."""
    deadline = time.monotonic() + 30
    last = None
    while (remaining := deadline - time.monotonic()) > 0:
        try:
            last = checked(
                client.get(location, headers=bearer(token), timeout=min(5, remaining))
            )
        except httpx.ReadTimeout:
            pass
        else:
            if last["status"] == "SUCCEEDED":
                return last
            assert last["status"] in {"QUEUED", "IN_FLIGHT", "RESULT_UNKNOWN"}, last
        time.sleep(0.25)
    raise AssertionError(f"未收到计划操作终态回执，最后结果 {last}")


def test_p1_planned_work_reschedules_and_confirms_lost_start(tmp_path, monkeypatch):
    monkeypatch.setenv("M3_P1_PLANNED_WORK", "1")
    clock = DemoClock()
    day = clock.now().date()
    with lab(tmp_path, secrets.token_urlsafe(16), clock=clock) as (clients, tokens):
        d, m1, m3 = (clients[name] for name in ("d", "m1", "m3"))
        learner = tokens["learner"]
        student = bearer(learner)
        start_path = "/api/v1/m3/work-orders"

        def jump(hour):
            with clock.lock:
                clock.change(
                    dict(
                        action="jump",
                        target=f"{day}T{hour}:00:00",
                        revision=clock.revision,
                    )
                )

        def at(hour):
            return f"{day}T{hour}:00:00+08:00"

        def slot(start, end, seat="10115"):
            return dict(roomId="101", seatId=seat, startAt=at(start), endAt=at(end))

        def available():
            return checked(
                m1.get(M1 + "/availability", params=slot("16", "17"), headers=student)
            )["available"]

        order = checked(
            write(
                m3,
                start_path,
                learner,
                "report",
                dict(
                    roomId="101",
                    category="ELECTRICAL",
                    title="计划更换两处电源面板",
                    description="已确认可预约，需要在计划时间更换两个座位的电源面板。",
                    suspectedSafetyIssue=False,
                ),
            ),
            201,
        )
        detail = start_path + "/" + order["workOrderId"]

        def action(actor, route, key=None, **body):
            return write(
                m3,
                detail + "/" + route,
                tokens[actor],
                key or route,
                dict(expectedVersion=order["version"], **body),
            )

        def read():
            return checked(m3.get(detail, headers=student))

        for seat in ("10115", "10116"):
            order = checked(
                action(
                    "repair",
                    "resource-impact",
                    "plan-" + seat,
                    impact="PLANNED_STOP",
                    scope="SEAT",
                    seatId=seat,
                    plannedStartAt=at("10"),
                    plannedEndAt=at("11"),
                    publicReason="更换电源面板",
                )
            )
        blocker = checked(
            write(
                m1,
                M1 + "/reservations",
                learner,
                "blocking-booking",
                slot("13", "14", "10116"),
            ),
            201,
        )
        source_id = order["resourceSync"][0]["restrictionId"]
        change = "planned-restrictions/" + source_id + "/reschedule"
        old_version = order["version"]
        send = httpx.Client.send
        reschedule_requests = []
        reschedule_replies = Event()

        def drop_reschedule(client, request, **kwargs):
            reply = send(client, request, **kwargs)
            if (
                request.url.port == d.base_url.port
                and request.method == "POST"
                and request.url.path.endswith("/" + source_id + "/reschedule")
            ):
                reschedule_requests.append(request.headers["Idempotency-Key"])
                assert reply.status_code == 200
                if not reschedule_replies.is_set():
                    raise httpx.ReadTimeout("lost reschedule receipt", request=request)
            return reply

        with monkeypatch.context() as wire:
            wire.setattr(httpx.Client, "send", drop_reschedule)
            rescheduled = action(
                "repair",
                change,
                reason="更换窗口",
                plannedStartAt=at("10"),
                plannedEndAt=at("12"),
            )
            assert checked(rescheduled, 202)["status"] == "RESULT_UNKNOWN"
            assert read()["resourceSync"][0]["plan"]["endAt"] == at("11")
            reschedule_replies.set()
            wait_for_receipt(m3, rescheduled.headers["Location"], tokens["repair"])
        assert len(reschedule_requests) >= 2 and len(set(reschedule_requests)) == 1
        order = read()
        assert order["version"] > old_version
        assert read()["resourceSync"][0]["plan"]["endAt"] == at("12")
        worker = checked(d.get(D + "/context", headers=bearer(tokens["technician"])))[
            "userId"
        ]
        order = checked(
            action(
                "dispatcher",
                "assessment",
                valid=True,
                urgency="NORMAL",
                reason="确认计划",
            )
        )
        order = checked(
            action("dispatcher", "assignments", workerId=worker, reason="安排检修")
        )
        jump("10")

        assert action("technician", "start", "blocked").status_code == 409
        order = read()
        assert order["status"] == "ASSIGNED"
        assert all("startedAt" not in entry["plan"] for entry in order["resourceSync"])
        # Conflict in the second source must not leave a partial hold on the first.
        assert available()
        assert (
            action(
                "repair",
                change,
                "during-active-window",
                reason="改到预约之后",
                plannedStartAt=at("14"),
                plannedEndAt=at("15"),
            ).status_code
            == 409
        )
        order = read()
        jump("12")
        # Both original windows ended without opening; preserve the confirmed booking.
        for entry in order["resourceSync"]:
            order = checked(
                action(
                    "repair",
                    "planned-restrictions/" + entry["restrictionId"] + "/reschedule",
                    "after-window-" + entry["resourceKey"],
                    reason="改到预约之后",
                    plannedStartAt=at("14"),
                    plannedEndAt=at("15"),
                )
            )
        saved_booking = checked(
            m1.get(M1 + "/reservations/" + blocker["reservationId"], headers=student)
        )
        assert saved_booking["status"] == blocker["status"]
        jump("14")

        allow = Event()
        protocol_requests = []
        path = "/service/v1/d/restrictions/" + source_id + "/start"

        def drop_first_receipt(client, request, **kwargs):
            reply = send(client, request, **kwargs)
            if (
                request.url.port == d.base_url.port
                and request.method == "POST"
                and request.url.path == path
            ):
                protocol_requests.append(
                    (request.headers["Idempotency-Key"], reply.status_code)
                )
                if not allow.is_set():
                    raise httpx.ReadTimeout("lost start receipt", request=request)
            return reply

        monkeypatch.setattr(httpx.Client, "send", drop_first_receipt)
        launched = action("technician", "start", "start")
        assert checked(launched, 202)["status"] == "RESULT_UNKNOWN"
        assert protocol_requests[0][1] == 200
        pending = read()
        assert pending["status"] == "ASSIGNED"
        assert not available()
        jump("15")
        assert not available()
        allow.set()
        receipt = wait_for_receipt(
            m3, launched.headers["Location"], tokens["technician"]
        )
        assert receipt["resultId"] == order["workOrderId"]
        order = read()
        assert order["status"] == "IN_PROGRESS"
        assert all(entry["plan"].get("startedAt") for entry in order["resourceSync"])
        assert len({key for key, _ in protocol_requests}) == 1

        order = checked(action("technician", "finish", result="更换面板并完成绝缘检查"))
        order = checked(action("reviewer", "acceptance", round=1, decision="PASS"))
        assert not available()
        recovery = action("repair", "recovery", reason="现场确认可安全供电")
        if recovery.status_code == 202:
            eventually(lambda: m3.get(detail, headers=student), "COMPLETED")
            order = read()
        else:
            order = checked(recovery)
        assert order["status"] == "COMPLETED" and available()
        assert all(entry["status"] == "RELEASED" for entry in order["resourceSync"])
        assert checked(
            d.get(
                "/service/v1/d/restrictions/" + source_id,
                headers=bearer(os.environ["M3_D_SERVICE_TOKEN"]),
            )
        )["plannedEndAt"] == at("15")
