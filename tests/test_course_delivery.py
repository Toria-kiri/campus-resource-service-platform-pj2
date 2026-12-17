"""Real service calls. Clocks advance only inside the disposable test environment."""

import os
import secrets
import sqlite3
import time
from contextlib import closing
from datetime import datetime, timedelta

import pytest

from backend.modules.m1 import reservations
from backend.runtime.delegation import reference
from tests.course_demo import M1, D, approve, checked, lab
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
    assert room_list.status_code == d_room_list.status_code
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
