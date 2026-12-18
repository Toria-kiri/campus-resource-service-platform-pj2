"""Real service calls. Clocks advance only inside the disposable test environment."""

import json
import os
import secrets
import sqlite3
import time
from contextlib import closing
from datetime import datetime, timedelta
from threading import Event

import httpx
import pytest

from backend.modules.m1 import reservations
from backend.runtime.delegation import reference
from tests.course_demo import M1, D, approve, checked, lab
from tests.demo_clock import DemoClock
from tests.smtp_inbox import local_inbox
from tests.test_m2_http import bearer, eventually, write


@pytest.fixture
def campus(tmp_path):
    with lab(tmp_path, secrets.token_urlsafe(16)) as services:
        yield services


def test_approval_conflict_and_admin_stop(campus, monkeypatch, tmp_path):
    clients, tokens = campus
    d, m1, m2 = clients["d"], clients["m1"], clients["m2"]
    url, body = approve(m2, tokens)
    student = tokens["learner"]
    actor = bearer(student)
    start = datetime.fromisoformat(body["startAt"])
    monkeypatch.setattr(reservations, "now", lambda: start - timedelta(hours=1))
    seat = dict(
        roomId="202",
        seatId="20215",
        startAt=body["startAt"],
        endAt=(start + timedelta(hours=1)).isoformat(),
    )
    availability = M1 + "/availability"
    snapshot = checked(m1.get(availability, headers=actor, params=seat))
    assert not snapshot["available"]
    assert [s["kind"] for s in snapshot["segments"]] == ["WHOLE_ROOM"]
    assert "applicant" not in str(snapshot)
    root = M1 + "/reservations"
    assert write(m1, root, student, "clash", seat).status_code == 409
    seat.update(
        startAt=(start + timedelta(hours=2)).isoformat(),
        endAt=(start + timedelta(hours=3)).isoformat(),
    )
    created = checked(write(m1, root, student, "free", seat), 201)
    assert created["status"] == "RESERVED"
    assert (
        checked(write(m1, root, student, "free", seat), 201)["reservationId"]
        == created["reservationId"]
    )
    room = D + "/rooms/202"
    change = dict(
        disabled=True,
        reason="demo",
        expectedVersion=checked(d.get(room, headers=actor))["version"],
    )
    assert write(d, room + "/status", student, "deny", change, "PUT").status_code == 403

    def disable():
        return checked(
            write(d, room + "/status", tokens["manager"], "close", change, "PUT")
        )

    receipt = disable()
    assert receipt["coordinationId"] and receipt == disable()
    detail = root + "/" + created["reservationId"]
    cancelled = eventually(lambda: m1.get(detail, headers=actor), "SYSTEM_CANCELLED")
    assert "停用" in cancelled["cancelReason"]
    eventually(lambda: m2.get(url, headers=actor), "SYSTEM_CANCELLED")
    assert checked(m1.get(M1 + "/eligibility", headers=actor))["violationCount"] == 0
    change.update(disabled=False, expectedVersion=receipt["room"]["version"])
    checked(write(d, room + "/status", tokens["manager"], "open", change, "PUT"))
    assert checked(m1.get(detail, headers=actor))["status"] == "SYSTEM_CANCELLED"
    assert checked(m2.get(url, headers=actor))["status"] == "SYSTEM_CANCELLED"
    # A missing provider must not be recorded as successful delivery.
    row = None
    deadline = time.monotonic() + 10
    with closing(sqlite3.connect(tmp_path / "m1.sqlite3")) as db:
        while time.monotonic() < deadline:
            row = db.execute(
                "SELECT state FROM m1_background_events WHERE reservation_id=? AND kind='SYSTEM_CANCELLED'",
                (created["reservationId"],),
            ).fetchone()
            if row and row[0] != "PENDING":
                break
            time.sleep(0.1)
        assert row and row[0] in ("UNKNOWN", "SENT")
        if (
            "/service/v1/d/notifications"
            not in checked(d.get("/openapi.json"))["paths"]
        ):
            assert row[0] == "UNKNOWN"


def test_seat_stop_via_d_contract(campus, monkeypatch):
    clients, tokens = campus
    d, m1 = clients["d"], clients["m1"]
    student = tokens["learner"]
    actor = bearer(student)
    start = (reservations.now() + timedelta(days=2)).replace(
        hour=9, minute=0, second=0, microsecond=0
    )
    monkeypatch.setattr(reservations, "now", lambda: start - timedelta(hours=1))
    seat = dict(
        roomId="101",
        seatId="10115",
        startAt=start.isoformat(),
        endAt=(start + timedelta(hours=1)).isoformat(),
    )
    root = M1 + "/reservations"
    created = checked(write(m1, root, student, "reserve", seat), 201)
    repair = tokens["repair"]
    uid = checked(d.get(D + "/context", headers=bearer(repair)))["userId"]
    payload = dict(
        roomId="101",
        seatId="10115",
        scope="SEAT",
        kind="EMERGENCY_STOP",
        source=dict(module="M3", businessId="demo", resourceKey="demo-stop"),
        publicReason="演示座位维修",
        effectiveAt=(
            datetime.now(reservations.CAMPUS) - timedelta(seconds=1)
        ).isoformat(),
        endAt=None,
        delegation=dict(
            actorId=uid,
            authorizationRef=reference(repair, "M3", uid, "M3_RESOURCE_CONTROL", "101"),
        ),
    )
    stop = "/service/v1/d/restrictions"
    assert write(d, stop, repair, "denied", payload).status_code in (401, 403)
    result = checked(
        write(d, stop, os.environ["M3_D_SERVICE_TOKEN"], "repair", payload), 201
    )
    assert result["restrictionId"]
    eventually(
        lambda: m1.get(root + "/" + created["reservationId"], headers=actor),
        "SYSTEM_CANCELLED",
    )
    availability = M1 + "/availability"
    blocked = checked(m1.get(availability, headers=actor, params=seat))
    assert not blocked["available"] and any(
        s["kind"] == "RESTRICTION" for s in blocked["segments"]
    )
    seat["seatId"] = "10116"
    assert checked(m1.get(availability, headers=actor, params=seat))["available"]
    assert (
        checked(write(m1, root, student, "neighbor", seat), 201)["status"] == "RESERVED"
    )


def test_resource_inventory_and_permission_denials(campus):
    clients, tokens = campus
    m1, m3 = clients["m1"], clients["m3"]
    assert m3.get("/api/v1/m3/rooms").status_code == 401
    user = bearer(tokens["learner"])
    rooms = checked(m1.get(M1 + "/rooms", headers=user))["items"]
    assert len(rooms) == 9
    ids = set()
    sockets = set()
    for room in rooms:
        rid = room["roomId"]
        url = M1 + f"/rooms/{rid}/seats"
        for page in (1, 2):
            result = checked(m1.get(url, params=dict(page=page, size=25), headers=user))
            assert result["hasMore"] == (page == 1)
            assert len(result["items"]) == 25
            for seat in result["items"]:
                assert seat["roomId"] == rid and seat["seatId"] not in ids
                ids.add(seat["seatId"])
                if seat["hasSocket"]:
                    sockets.add(seat["seatId"])
        filtered = checked(
            m1.get(url, params=dict(hasSocket="true", size=50), headers=user)
        )
        assert {s["seatId"] for s in filtered["items"]} == {
            s for s in sockets if s.startswith(rid)
        }
    assert len(ids) == 450 and len(sockets) == 180
    day = reservations.now().date().isoformat()
    report = m1.get(
        M1 + "/reports/reservations",
        params=dict(roomId="101", dateFrom=day, dateTo=day),
        headers=user,
    )
    assert report.status_code == 403
    assert (
        clients["d"].get(D + "/rooms/101/check-in-code", headers=user).status_code
        == 403
    )


def test_lab_refuses_existing_files(tmp_path):
    existing = tmp_path / "d.sqlite3"
    existing.write_bytes(b"keep")
    with (
        pytest.raises(ValueError, match="空临时目录"),
        lab(tmp_path, secrets.token_urlsafe(16)),
    ):
        pytest.fail("不应启动")
    assert existing.read_bytes() == b"keep"


def test_shared_login_across_modules(campus):
    clients, tokens = campus
    student = tokens["learner"]
    headers = bearer(student)
    path = "/api/v1/m3/work-orders/my"
    assert checked(clients["m3"].get(path, headers=headers))["items"] == []
    assert (
        clients["m3"]
        .get("/api/v1/m3/rooms", headers=bearer(tokens["manager"]))
        .status_code
        == 403
    )
    assert clients["m3"].get(path, headers=bearer("invalid")).status_code == 401
    report = dict(
        roomId="101",
        category="LIGHTING",
        title="演示教室照明故障",
        description="教室后排灯具持续闪烁需要检查",
        suspectedSafetyIssue=False,
    )
    root = "/api/v1/m3/work-orders"
    assert (
        write(
            clients["m3"], root, tokens["manager"], "denied-report", report
        ).status_code
        == 403
    )
    created = checked(write(clients["m3"], root, student, "new-report", report), 201)
    assert (
        checked(clients["m3"].get(path, headers=headers))["items"][0]["workOrderId"]
        == created["workOrderId"]
    )
    assert clients["m2"].get("/api/v1/m2/rooms", headers=headers).status_code == 200
    assert clients["m1"].get(M1 + "/rooms", headers=headers).status_code == 200
    assert (
        clients["d"]
        .post(
            D + "/sessions/logout", headers=headers | {"Idempotency-Key": "end-session"}
        )
        .is_success
    )
    for name, url in [("m1", M1 + "/rooms"), ("m2", "/api/v1/m2/rooms"), ("m3", path)]:
        assert clients[name].get(url, headers=headers).status_code == 401


def test_m301_lists_disabled_room_and_m302_accepts_report(campus):
    clients, tokens = campus
    d, m3 = clients["d"], clients["m3"]
    student = tokens["learner"]
    actor = bearer(student)
    room = D + "/rooms/101"
    original = checked(d.get(room, headers=actor))
    change = dict(disabled=True, reason="教室检修", expectedVersion=original["version"])
    checked(write(d, room + "/status", tokens["manager"], "disable", change, "PUT"))

    page = checked(m3.get("/api/v1/m3/rooms", headers=actor, params={"size": 1}))
    selected = page["items"][0]
    assert page["hasMore"] and selected["roomId"] == "101"
    assert selected["disabled"] is True
    assert selected["purposes"] == original["purposes"]
    report = dict(
        roomId=selected["roomId"],
        seatId="10115",
        category="ELECTRICAL",
        title="前排插座破损",
        description="已停用教室的插座需要维修。",
        suspectedSafetyIssue=True,
    )
    orders = "/api/v1/m3/work-orders"
    order = checked(write(m3, orders, student, "report-disabled", report), 201)
    assert checked(m3.get(orders + "/" + order["workOrderId"], headers=actor)) == order
    assert checked(d.get(room, headers=actor))["disabled"] is True


def test_m3_uses_d_bearer_for_report_and_resource_impact(campus):
    clients, tokens = campus
    d, m3 = clients["d"], clients["m3"]
    root = "/api/v1/m3"
    student = tokens["learner"]
    repair = tokens["repair"]
    report = {
        "roomId": "101",
        "category": "LIGHTING",
        "title": "教室照明损坏",
        "description": "后排灯具持续闪烁，请检查线路",
        "suspectedSafetyIssue": False,
    }
    assert (
        m3.get(
            root + "/work-orders/my", headers={"Cookie": "campus_session=" + student}
        ).status_code
        == 401
    )
    room_list = m3.get(root + "/rooms", headers=bearer(student))
    d_room_list = d.get(
        D + "/rooms", params={"purpose": "REPAIR"}, headers=bearer(student)
    )
    assert checked(room_list) == checked(d_room_list)
    assert report["roomId"] in {room["roomId"] for room in room_list.json()["items"]}
    assert m3.get(root + "/rooms", headers=bearer(repair)).status_code == 403
    order = checked(write(m3, root + "/work-orders", student, "report", report), 201)
    detail = root + "/work-orders/" + order["workOrderId"]
    assert checked(m3.get(detail, headers=bearer(student))) == order
    assert m3.get(detail, headers=bearer(tokens["first"])).status_code == 404
    impact = {
        "expectedVersion": order["version"],
        "impact": "NOTICE_ONLY",
        "publicReason": "照明检修",
    }
    assert (
        write(m3, detail + "/resource-impact", student, "denied", impact).status_code
        == 403
    )
    updated = checked(write(m3, detail + "/resource-impact", repair, "notice", impact))
    source = updated["resourceSync"][0]
    assert source["operation"]["status"] == "SUCCEEDED"
    assert (
        checked(m3.get(root + "/operations/notice", headers=bearer(student)))["status"]
        == "SUCCEEDED"
    )
    checked(write(d, D + "/sessions/logout", student, "logout", None))
    assert m3.get(detail, headers=bearer(student)).status_code == 401


@pytest.fixture
def mail_campus(tmp_path, monkeypatch):
    with (
        local_inbox(monkeypatch) as inbox,
        lab(tmp_path, secrets.token_urlsafe(16)) as services,
    ):
        yield *services, inbox


def test_m3_seat_repair_through_independent_recovery(mail_campus, monkeypatch):
    """Known room, M302 onwards. M301/D03 is checked separately."""
    clients, tokens, inbox = mail_campus
    m3, d, m1 = clients["m3"], clients["d"], clients["m1"]
    learner = tokens["learner"]
    start = (reservations.now() + timedelta(days=2)).replace(
        hour=9, minute=0, second=0, microsecond=0
    )
    monkeypatch.setattr(reservations, "now", lambda: start - timedelta(hours=1))
    seat = dict(
        roomId="101",
        seatId="10115",
        startAt=start.isoformat(),
        endAt=(start + timedelta(hours=1)).isoformat(),
    )
    reservation = checked(write(m1, M1 + "/reservations", learner, "book", seat), 201)

    def available(seat_id):
        return checked(
            m1.get(
                M1 + "/availability",
                headers=bearer(learner),
                params=dict(seat, seatId=seat_id),
            )
        )["available"]

    root = "/api/v1/m3/work-orders"
    report = dict(
        roomId="101",
        seatId="10115",
        category="ELECTRICAL",
        title="座位插座破损",
        description="插座外壳破裂，疑似有漏电风险。",
        suspectedSafetyIssue=True,
    )
    order = checked(write(m3, root, learner, "seat-report", report), 201)
    detail = root + "/" + order["workOrderId"]

    def repair_mail():
        return [m for m in inbox.messages if order["workOrderId"] in m.get_content()]

    def expect_mail(subject, recipient):
        end = time.monotonic() + 8
        while time.monotonic() < end:
            matching = [m for m in repair_mail() if str(m["Subject"]) == subject]
            if matching:
                assert [str(m["To"]) for m in matching] == [recipient + "@example.test"]
                assert report["description"] not in matching[0].get_content()
                return
            time.sleep(0.05)
        pytest.fail(f"未收到工单邮件 {subject}")

    def submit(actor, action, **fields):
        body = dict(expectedVersion=order["version"], **fields)
        return write(
            m3, detail + "/" + action, tokens[actor], actor + "-" + action, body
        )

    order = checked(
        submit(
            "dispatcher", "assessment", valid=True, urgency="URGENT", reason="现场核实"
        )
    )
    order = checked(
        submit(
            "repair",
            "resource-impact",
            impact="EMERGENCY_STOP",
            scope="SEAT",
            seatId="10115",
            publicReason="插座检修",
        )
    )
    assert order["resourceSync"][0]["status"] == "ACTIVE"
    booking = M1 + "/reservations/" + reservation["reservationId"]
    eventually(lambda: m1.get(booking, headers=bearer(learner)), "SYSTEM_CANCELLED")
    assert not available("10115") and available("10116")

    technician = bearer(tokens["technician"])
    worker = checked(d.get(D + "/context", headers=technician))["userId"]
    order = checked(
        submit("dispatcher", "assignments", workerId=worker, reason="安排现场检修")
    )
    expect_mail("有新的维修任务", "technician")
    tasks = checked(
        m3.get("/api/v1/m3/tasks", params={"view": "WORK"}, headers=technician)
    )
    assert [row["workOrderId"] for row in tasks["items"]] == [order["workOrderId"]]
    order = checked(submit("technician", "start"))
    expect_mail("报修工单已开始维修", "learner")
    order = checked(submit("technician", "progress", content="已断电拆除损坏插座"))
    order = checked(submit("technician", "finish", result="已更换插座并完成绝缘检查"))
    expect_mail("维修已提交验收", "learner")
    decision = dict(round=order["round"], decision="PASS")
    assert submit("technician", "acceptance", **decision).status_code == 403
    order = checked(submit("reviewer", "acceptance", **decision))
    assert order["status"] == "PENDING_ACCEPTANCE" and not available("10115")
    assert len(repair_mail()) == 3
    assert submit("reviewer", "recovery", reason="复核").status_code == 403
    order = checked(submit("repair", "recovery", reason="现场确认可以安全通电"))
    assert order["status"] == "COMPLETED" and available("10115")
    assert (
        checked(m1.get(booking, headers=bearer(learner)))["status"]
        == "SYSTEM_CANCELLED"
    )
    order = checked(submit("learner", "evaluation", score=5, comment="问题已解决"))
    assert checked(m3.get(detail, headers=bearer(learner)))["evaluation"]["score"] == 5
    expect_mail("报修工单已完成", "learner")
    assert len(repair_mail()) == 4


def test_m3_t38_recovery_keeps_other_repairs_and_room_stop(campus, monkeypatch):
    """Two M3 sources on one seat plus D42. No release may clear a different source."""
    clients, tokens = campus
    m3, d, m1 = clients["m3"], clients["d"], clients["m1"]
    learner = tokens["learner"]
    student = bearer(learner)
    worker = checked(d.get(D + "/context", headers=bearer(tokens["technician"])))[
        "userId"
    ]
    start = (reservations.now() + timedelta(days=2)).replace(
        hour=9, minute=0, second=0, microsecond=0
    )
    monkeypatch.setattr(reservations, "now", lambda: start - timedelta(hours=1))
    seat = dict(
        roomId="101",
        seatId="10115",
        startAt=start.isoformat(),
        endAt=(start + timedelta(hours=1)).isoformat(),
    )
    booking = checked(write(m1, M1 + "/reservations", learner, "original", seat), 201)
    reservation = M1 + "/reservations/" + booking["reservationId"]

    def available(seat_id):
        return checked(
            m1.get(
                M1 + "/availability", headers=student, params=dict(seat, seatId=seat_id)
            )
        )["available"]

    root = "/api/v1/m3/work-orders"

    def advance(order, actor, action, **fields):
        oid = order["workOrderId"]
        return checked(
            write(
                m3,
                f"{root}/{oid}/{action}",
                tokens[actor],
                f"{oid}-{action}",
                dict(expectedVersion=order["version"], **fields),
            )
        )

    def impose(order, fault):
        return advance(
            order,
            "repair",
            "resource-impact",
            scope="SEAT",
            seatId="10115",
            impact="EMERGENCY_STOP",
            publicReason=fault,
        )

    def stop_and_repair(key, fault):
        report = dict(
            roomId="101",
            seatId="10115",
            category="ELECTRICAL",
            title=fault,
            description=f"第十五号座位发现{fault}，请检查并排除隐患。",
            suspectedSafetyIssue=True,
        )
        order = checked(write(m3, root, learner, key, report), 201)
        order = advance(
            order,
            "dispatcher",
            "assessment",
            valid=True,
            urgency="URGENT",
            reason="已到场核实",
        )
        assessed = order
        order = impose(assessed, fault)
        order = advance(
            order, "dispatcher", "assignments", workerId=worker, reason="安排专业检修"
        )
        order = advance(order, "technician", "start")
        order = advance(order, "technician", "finish", result=f"已排除{fault}并复测")
        passed = advance(
            order, "reviewer", "acceptance", round=order["round"], decision="PASS"
        )
        assert passed["status"] == "PENDING_ACCEPTANCE"
        return passed, assessed

    def source(order):
        item = order["resourceSync"][0]
        result = checked(
            d.get(
                "/service/v1/d/restrictions/" + item["restrictionId"],
                headers=bearer(os.environ["M3_D_SERVICE_TOKEN"]),
            )
        )
        assert result["source"] == dict(
            module="M3",
            businessId=order["workOrderId"],
            resourceKey=item["resourceKey"],
        )
        return result

    def recover(order):
        return advance(order, "repair", "recovery", reason="该项隐患已排除")

    a, first_assessment = stop_and_repair("socket", "插座面板破裂")
    eventually(lambda: m1.get(reservation, headers=student), "SYSTEM_CANCELLED")
    b, _ = stop_and_repair("wiring", "供电线路过热")
    first, second = source(a), source(b)
    assert first["restrictionId"] != second["restrictionId"]
    assert first["status"] == second["status"] == "ESTABLISHED"
    assert not available("10115") and available("10116")

    room = D + "/rooms/101"

    def room_status(disabled, version):
        change = dict(disabled=disabled, reason="教室整体检修", expectedVersion=version)
        return checked(
            write(
                d,
                room + "/status",
                tokens["manager"],
                f"room-{disabled}",
                change,
                "PUT",
            )
        )["room"]

    disabled = room_status(True, checked(d.get(room, headers=student))["version"])
    closed = recover(a)
    assert closed["status"] == "COMPLETED"
    assert source(a)["status"] == "RELEASED" and source(b) == second
    assert not available("10115") and not available("10116")
    assert room_status(False, disabled["version"])["disabled"] is False
    assert recover(a) == closed
    assert source(b) == second and not available("10115") and available("10116")
    assert (
        write(m1, M1 + "/reservations", learner, "still-blocked", seat).status_code
        == 409
    )
    assert recover(b)["status"] == "COMPLETED"
    assert source(b)["status"] == "RELEASED" and available("10115")
    assert checked(m1.get(reservation, headers=student))["status"] == "SYSTEM_CANCELLED"
    assert checked(m1.get(M1 + "/eligibility", headers=student))["violationCount"] == 0

    # A delayed retry of the original create may return its historical receipt.
    # Both the current M3 order and D's release must remain unchanged.
    released = source(a)
    replay = impose(first_assessment, "插座面板破裂")
    assert replay["resourceSync"][0]["restrictionId"] == first["restrictionId"]
    assert source(a) == released and available("10115")
    assert checked(m3.get(root + "/" + a["workOrderId"], headers=student)) == closed


def test_m3_t28_withdraw_plan_keeps_work_order_and_adjacent_slots(campus):
    """A future single-seat plan is half-open. Its withdrawal is not a cancellation."""
    clients, tokens = campus
    m3, m1, d = clients["m3"], clients["m1"], clients["d"]
    learner, repair = tokens["learner"], tokens["repair"]
    start = (datetime.now(reservations.CAMPUS) + timedelta(days=1)).replace(
        hour=10, minute=0, second=0, microsecond=0
    )
    hour = timedelta(hours=1)

    def available(seat="10115", at=start):
        params = dict(
            roomId="101",
            seatId=seat,
            startAt=at.isoformat(),
            endAt=(at + hour).isoformat(),
        )
        return checked(
            m1.get(M1 + "/availability", headers=bearer(learner), params=params)
        )["available"]

    assert available()
    root = "/api/v1/m3/work-orders"
    report = dict(
        roomId="101",
        seatId="10115",
        category="LIGHTING",
        title="座位灯架松动",
        description="第十五号座位的灯架螺丝松动，需要检修。",
        suspectedSafetyIssue=False,
    )
    order = checked(write(m3, root, learner, "report", report), 201)
    detail = root + "/" + order["workOrderId"]
    request = dict(
        expectedVersion=order["version"],
        impact="PLANNED_STOP",
        scope="SEAT",
        seatId="10115",
        publicReason="计划检修",
        plannedStartAt=start.isoformat(),
        plannedEndAt=(start + hour).isoformat(),
    )

    def create():
        return checked(write(m3, detail + "/resource-impact", repair, "plan", request))

    plan = create()
    target = plan["resourceSync"][0]["restrictionId"]

    def fact():
        return checked(
            d.get(
                "/service/v1/d/restrictions/" + target,
                headers=bearer(os.environ["M3_D_SERVICE_TOKEN"]),
            )
        )

    assert fact()["status"] == "ESTABLISHED"
    assert not available() and available("10116")
    assert available(at=start - hour) and available(at=start + hour)
    route = detail + "/planned-restrictions/" + target + "/withdraw"
    command = dict(expectedVersion=plan["version"], reason="改用现场检查")
    assert write(m3, route, tokens["dispatcher"], "deny", command).status_code == 403
    assert not available()

    def withdraw():
        return checked(write(m3, route, repair, "withdraw", command))

    # Allow the M3 client to receive a 202 even if the downstream call times out.
    with httpx.Client(base_url=m3.base_url, timeout=15, trust_env=False) as client:
        first = write(client, route, repair, "withdraw", command)
    if first.status_code == 202:
        eventually(
            lambda: m3.get(first.headers["Location"], headers=bearer(repair)),
            "SUCCEEDED",
        )
    else:
        assert first.status_code == 200, first.text
    released = fact()
    result = withdraw()
    assert result["status"] == "SUBMITTED" and result["impact"] == "UNASSESSED"
    assert result["resourceSync"][0]["status"] == "RELEASED"
    assert released["status"] == "RELEASED" and available()
    assert create() == plan and withdraw() == result
    assert checked(m3.get(detail, headers=bearer(learner))) == result
    assert available() and fact() == released


def test_m3_t49_pre_dispatch_correction_releases_only_its_source(campus, monkeypatch):
    clients, tokens = campus
    m3, m1 = clients["m3"], clients["m1"]
    learner = tokens["learner"]
    start = (reservations.now() + timedelta(days=2)).replace(
        hour=10, minute=0, second=0, microsecond=0
    )
    monkeypatch.setattr(reservations, "now", lambda: start - timedelta(hours=1))
    seat = dict(
        roomId="101",
        seatId="10115",
        startAt=start.isoformat(),
        endAt=(start + timedelta(hours=1)).isoformat(),
    )
    reserved = checked(write(m1, M1 + "/reservations", learner, "initial", seat), 201)
    booking = M1 + "/reservations/" + reserved["reservationId"]
    root = "/api/v1/m3/work-orders"

    def available():
        return checked(
            m1.get(M1 + "/availability", params=seat, headers=bearer(learner))
        )["available"]

    def advance(order, actor, route, **body):
        oid = order["workOrderId"]
        return write(
            m3,
            root + "/" + oid + "/" + route,
            tokens[actor],
            oid + "-" + route.replace("/", "-"),
            dict(body, expectedVersion=order["version"]),
        )

    def stop(key):
        order = checked(
            write(
                m3,
                root,
                learner,
                key,
                dict(
                    roomId="101",
                    seatId="10115",
                    title="教室座位插座松动",
                    description="现场反馈座位插座疑似松动。",
                    category="ELECTRICAL",
                    suspectedSafetyIssue=True,
                ),
            ),
            201,
        )
        return checked(
            advance(
                order,
                "repair",
                "resource-impact",
                impact="EMERGENCY_STOP",
                scope="SEAT",
                seatId="10115",
                publicReason="插座核查",
            )
        )

    first, second = stop("first"), stop("second")
    eventually(lambda: m1.get(booking, headers=bearer(learner)), "SYSTEM_CANCELLED")
    for index, order in enumerate((first, second)):
        requested = checked(
            advance(order, "dispatcher", "stop-corrections", reason="报修地点误填")
        )
        assert (
            advance(
                requested,
                "repair",
                "stop-corrections/review",
                approved=True,
                reason="未独立核实",
            ).status_code
            == 403
        )
        reviewed = checked(
            advance(
                requested,
                "reviewer",
                "stop-corrections/review",
                approved=True,
                reason="已到场独立核实位置和安全条件",
            )
        )
        assert not available()
        assert (
            advance(reviewed, "learner", "cancel", reason="提前操作").status_code == 409
        )
        cleared = checked(
            advance(reviewed, "repair", "recovery", reason="确认可以解除本来源")
        )
        assert cleared["stopCorrection"]["state"] == "CLEARED"
        assert cleared["resourceSync"][0]["status"] == "RELEASED"
        assert cleared["status"] == "SUBMITTED" and "acceptances" not in cleared
        assert available() == (index == 1)
        cancelled = checked(
            advance(cleared, "learner", "cancel", reason="报修地点有误")
        )
        assert cancelled["status"] == "CANCELLED"
    assert (
        checked(m1.get(booking, headers=bearer(learner)))["status"]
        == "SYSTEM_CANCELLED"
    )


@pytest.mark.parametrize(
    "create_reaches_d", [False, True], ids=["late-create", "lost-receipt"]
)
def test_m3_t40_unconfirmed_plan_is_fenced_by_real_d(
    campus, monkeypatch, create_reaches_d
):
    """D14 must cover both an unseen create and an already-established plan."""
    clients, tokens = campus
    d, m1, m3 = (clients[name] for name in ("d", "m1", "m3"))
    learner, repair = tokens["learner"], tokens["repair"]
    d_token = os.environ["M3_D_SERVICE_TOKEN"]
    service_root = "/service/v1/d"
    create_path = service_root + "/restrictions"
    start = (datetime.now(reservations.CAMPUS) + timedelta(days=1)).replace(
        hour=10, minute=0, second=0, microsecond=0
    )
    params = dict(
        roomId="101",
        seatId="10115",
        startAt=start.isoformat(),
        endAt=(start + timedelta(hours=1)).isoformat(),
    )
    root = "/api/v1/m3/work-orders"
    report = dict(
        roomId="101",
        seatId="10115",
        category="ELECTRICAL",
        title="座位插座待检修",
        description="插座面板松动，需要安排检修。",
        suspectedSafetyIssue=False,
    )
    order = checked(write(m3, root, learner, "report", report), 201)
    detail = root + "/" + order["workOrderId"]

    def available():
        return checked(
            m1.get(M1 + "/availability", params=params, headers=bearer(learner))
        )["available"]

    real_send = httpx.Client.send
    allow_close_receipt = Event()
    create_requests = []
    close_receipts = []

    def send(client, request, **kwargs):
        # Inject loss only between M3 and D. All D writes and direct probes use real HTTP.
        if (
            client is not d
            and request.url.host == d.base_url.host
            and request.url.port == d.base_url.port
        ):
            path = request.url.path
            if request.method == "POST" and path == create_path:
                response = (
                    real_send(client, request, **kwargs) if create_reaches_d else None
                )
                create_requests.append((request, response))
                raise httpx.ReadTimeout("create receipt unavailable", request=request)
            if request.method == "GET" and any(
                path
                == service_root + "/operations/" + captured.headers["Idempotency-Key"]
                for captured, _ in create_requests
            ):
                raise httpx.ReadTimeout(
                    "create lookup unavailable to M3", request=request
                )
            if request.method == "POST" and path.endswith("/close"):
                response = real_send(client, request, **kwargs)
                close_receipts.append((request.headers["Idempotency-Key"], response))
                if not allow_close_receipt.is_set():
                    raise httpx.ReadTimeout(
                        "close receipt unavailable", request=request
                    )
                return response
        return real_send(client, request, **kwargs)

    assert available()
    monkeypatch.setattr(httpx.Client, "send", send)
    plan = write(
        m3,
        detail + "/resource-impact",
        repair,
        "plan",
        dict(
            expectedVersion=order["version"],
            impact="PLANNED_STOP",
            scope="SEAT",
            seatId="10115",
            publicReason="检修插座",
            plannedStartAt=params["startAt"],
            plannedEndAt=params["endAt"],
        ),
    )
    assert checked(plan, 202)["status"] == "RESULT_UNKNOWN"
    original, receipt = create_requests[0]
    d_key = original.headers["Idempotency-Key"]
    operation_path = service_root + "/operations/" + d_key
    if create_reaches_d:
        restriction = checked(receipt, 201)
        assert (
            checked(d.get(operation_path, headers=bearer(d_token)))["resultId"]
            == restriction["restrictionId"]
        )
        assert not available()
    else:
        assert receipt is None
        assert d.get(operation_path, headers=bearer(d_token)).status_code == 404
        assert available()

    pending = checked(m3.get(detail, headers=bearer(repair)))
    source = pending["resourceSync"][0]
    assert source["status"] == "CREATE_PENDING" and "restrictionId" not in source
    route = detail + "/planned-restrictions/" + source["resourceKey"] + "/withdraw"
    command = dict(expectedVersion=pending["version"], reason="取消原检修窗口")
    withdrawal = write(m3, route, repair, "withdraw", command)
    assert checked(withdrawal, 202)["status"] == "RESULT_UNKNOWN"
    location = withdrawal.headers["Location"]
    assert (
        checked(m3.get(location, headers=bearer(repair)))["status"] == "RESULT_UNKNOWN"
    )
    proof = checked(close_receipts[0][1])
    assert proof["creationRequestId"] == d_key
    assert proof["source"] == dict(
        module="M3", businessId=order["workOrderId"], resourceKey=source["resourceKey"]
    )
    assert proof["creationFenced"] is True and proof["resourceCleared"] is True
    if create_reaches_d:
        fact = checked(
            d.get(
                create_path + "/" + restriction["restrictionId"],
                headers=bearer(d_token),
            )
        )
        assert fact["status"] == "RELEASED"
        assert fact["source"] == proof["source"]
    assert available()
    resolving = checked(m3.get(detail, headers=bearer(learner)))
    assert resolving["resourceSync"][0]["status"] == "RELEASE_PENDING"
    assert (
        write(
            m3,
            detail + "/cancel",
            learner,
            "too-soon",
            dict(expectedVersion=resolving["version"], reason="等待撤回确认"),
        ).status_code
        == 409
    )

    # Deliver the captured D10 after D14, including a retry under a different key.
    for key in (d_key, "different-key-for-same-source"):
        response = d.post(
            create_path,
            content=original.content,
            headers={
                "Authorization": "Bearer " + d_token,
                "Idempotency-Key": key,
                "Content-Type": "application/json",
            },
        )
        assert (
            response.status_code == 409 and response.json()["code"] == "CREATION_CLOSED"
        )
    assert available()

    allow_close_receipt.set()
    eventually(lambda: m3.get(location, headers=bearer(repair)), "SUCCEEDED")
    result = checked(write(m3, route, repair, "withdraw", command))
    assert result["status"] == "SUBMITTED" and result["impact"] == "UNASSESSED"
    assert result["resourceSync"][0]["status"] == "RELEASED"
    assert (
        checked(m3.get(plan.headers["Location"], headers=bearer(repair)))["status"]
        == "FAILED"
    )
    assert len(close_receipts) >= 2
    assert len({key for key, _ in close_receipts}) == 1
    assert all(checked(response) == proof for _, response in close_receipts)
    assert available()


def test_m3_t34_late_stop_retracts_violation_and_requalifies_student(
    tmp_path, monkeypatch
):
    clock = DemoClock()
    day = clock.now().date()
    received_late = Event()
    attempted = Event()
    events = []
    event_path = "/service/v1/m1/restriction-events"
    send = httpx.AsyncClient.send

    async def defer_first_delivery(client, request, **kwargs):
        if request.method == "POST" and request.url.path == event_path:
            events.append(json.loads(request.content))
            attempted.set()
            if not received_late.is_set():
                return httpx.Response(503, request=request)
        return await send(client, request, **kwargs)

    monkeypatch.setattr(httpx.AsyncClient, "send", defer_first_delivery)
    with lab(tmp_path, secrets.token_urlsafe(16), clock=clock) as (clients, tokens):
        m1, m3 = clients["m1"], clients["m3"]
        learner = tokens["learner"]
        student = bearer(learner)
        bookings = M1 + "/reservations"
        orders = "/api/v1/m3/work-orders"
        repair_seat = "10115"

        def at(hour, minute=0):
            return f"{day}T{hour:02d}:{minute:02d}:00+08:00"

        def jump(hour, minute):
            with clock.lock:
                clock.change(
                    dict(
                        action="jump",
                        target=at(hour, minute)[:-6],
                        revision=clock.revision,
                    )
                )

        def slot(seat, hour):
            return dict(roomId="101", seatId=seat, startAt=at(hour), endAt=at(hour + 1))

        def eligibility():
            return checked(m1.get(M1 + "/eligibility", headers=student))

        def violations():
            return checked(m1.get(M1 + "/violations/my", headers=student))["items"]

        old_bookings = [
            checked(
                write(m1, bookings, learner, f"booking-{hour}", slot(seat, hour)), 201
            )
            for seat, hour in (("10113", 9), ("10114", 10), (repair_seat, 11))
        ]
        repair_id = old_bookings[-1]["reservationId"]
        booking = bookings + "/" + repair_id
        order = checked(
            write(
                m3,
                orders,
                learner,
                "report",
                dict(
                    roomId="101",
                    seatId=repair_seat,
                    category="ELECTRICAL",
                    title="插座面板出现电气危险",
                    description="现场确认该插座有烧焦气味。",
                    suspectedSafetyIssue=True,
                ),
            ),
            201,
        )
        jump(11, 12)
        stopped = checked(
            write(
                m3,
                orders + "/" + order["workOrderId"] + "/resource-impact",
                tokens["repair"],
                "confirmed-emergency",
                dict(
                    expectedVersion=order["version"],
                    impact="EMERGENCY_STOP",
                    scope="SEAT",
                    seatId=repair_seat,
                    publicReason="紧急电气检修",
                ),
            )
        )
        assert stopped["resourceSync"][0]["status"] == "ACTIVE"
        assert attempted.wait(8), "未收到 D 向 M1 投递的停用通知"
        event = events[0]
        assert event["source"]["module"] == "M3"
        assert event["source"]["businessId"] == order["workOrderId"]
        assert event["restrictionId"] == stopped["resourceSync"][0]["restrictionId"]
        assert event["effectiveAt"] == at(11, 12)
        assert checked(m1.get(booking, headers=student))["status"] == "RESERVED"

        jump(11, 17)
        eventually(lambda: m1.get(booking, headers=student), "NO_SHOW")
        suspended = eligibility()
        assert suspended["violationCount"] == 3 and not suspended["canCreate"]

        received_late.set()
        cancelled = eventually(
            lambda: m1.get(booking, headers=student), "SYSTEM_CANCELLED"
        )
        assert "维修停用" in cancelled["cancelReason"]
        receipt_path = event_path + "/" + event["eventId"] + "/receipt"
        delivery = bearer(os.environ["D_M1_SERVICE_TOKEN"])
        receipt = eventually(
            lambda: m1.get(receipt_path, headers=delivery), "COMPLETED"
        )
        assert receipt["receivedAt"] == at(11, 17)
        assert len(events) >= 2 and all(attempt == event for attempt in events)

        allowed = eligibility()
        assert allowed["violationCount"] == 2 and allowed["canCreate"]
        history = violations()
        assert len(history) == 3
        assert [item["reservationId"] for item in history if item["corrected"]] == [
            repair_id
        ]

        replay = checked(
            m1.post(
                event_path,
                headers=delivery | {"Idempotency-Key": event["eventId"]},
                json=event,
            )
        )
        assert replay == receipt
        assert checked(m1.get(booking, headers=student)) == cancelled
        assert violations() == history and eligibility() == allowed
        assert (
            checked(
                write(m1, bookings, learner, "eligible-again", slot("10116", 14)), 201
            )["status"]
            == "RESERVED"
        )
