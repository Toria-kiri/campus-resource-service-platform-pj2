"""RBAC-03: isolated databases, actual D and business modules over loopback."""

import secrets
import time
from datetime import datetime, timedelta
from uuid import uuid4

import pytest

from backend.modules.m1 import reservations
from tests.course_demo import (
    M1,
    M2,
    D,
    application_body,
    bearer,
    checked,
    eventually,
    lab,
    write,
)


@pytest.fixture
def campus(tmp_path):
    password = secrets.token_urlsafe(16)
    with lab(tmp_path, password) as (clients, tokens):
        d = clients["d"]
        admin = checked(
            write(
                d,
                D + "/sessions",
                "",
                "operator-login",
                dict(account="operator", password=password),
            )
        )["accessToken"]
        ids = {}
        versions = {}

        def save(url, body):
            return checked(write(d, D + url, admin, uuid4().hex, body, "PUT"))

        def role(name, *actions):
            save(
                "/roles/" + name,
                dict(
                    name=name,
                    permissions=list(actions),
                    expectedVersion=0,
                    reason="分工",
                ),
            )

        def assign(name, **scopes):
            if name not in ids:
                uid = checked(d.get(D + "/context", headers=bearer(tokens[name])))[
                    "userId"
                ]
                ids[name] = uid
                save(
                    "/grants/" + name,
                    dict(
                        subjectId=uid,
                        expectedVersion=1,
                        permissions=[],
                        roomIds=[],
                        reason="移除旧权限",
                    ),
                )
            uid = ids[name]
            result = save(
                f"/users/{uid}/roles",
                dict(
                    subjectId=uid,
                    expectedVersion=versions.get(name, 0),
                    reason="测试",
                    roleIds=list(scopes),
                    roleScopes=[
                        dict(roleId=k, scope="SELECTED" if v else "ALL", roomIds=v)
                        for k, v in scopes.items()
                    ],
                ),
            )
            versions[name] = result["version"]
            return uid

        yield clients, tokens, role, assign


def test_review_handover_and_student_number(campus):
    clients, t, role, assign = campus
    m = clients["m2"]
    role("reader", "M2_REVIEW_L1_READ")
    role("approve", "M2_REVIEW_L1_READ", "M2_REVIEW_L1_APPROVE")
    assign("learner", **{"preset.applicant": ["202"], "preset.review-l1": ["202"]})
    assign("first", reader=["202"])
    assign("final", **{"preset.review-l2": ["202"]})

    def get(name, url, **params):
        return m.get(M2 + url, headers=bearer(t[name]), params=params)

    assert [r["roomId"] for r in checked(get("learner", "/rooms"))["items"]] == ["202"]
    body = application_body()
    assert (
        write(
            m, M2 + "/applications", t["learner"], "other", dict(body, roomId="203")
        ).status_code
        == 403
    )
    value = checked(write(m, M2 + "/applications", t["learner"], "new", body), 201)
    url = "/applications/" + value["applicationId"]

    def decide(name, stage=1, decision="APPROVE"):
        return write(
            m,
            M2 + url + "/decisions",
            t[name],
            uuid4().hex,
            dict(
                stage=stage,
                decision=decision,
                comment="测试决定",
                expectedVersion=value["version"],
            ),
        )

    tasks = "/approvals/tasks"
    assert (
        checked(get("first", tasks, stage=1))["items"][0]["applicantStudentNumber"]
        == "learner"
    )
    assert get("first", tasks, roomId="203").status_code == 403
    assert get("final", url).status_code == 404
    assert decide("first").status_code == 403
    assert decide("learner").status_code == 403
    # Both teachers keep their original sessions through the handover.
    assign("first", approve=["202"])
    assign("reviewer")
    assert get("reviewer", tasks, stage=1).status_code == 403
    assert (
        checked(get("first", tasks, stage=1))["items"][0]["applicationId"]
        == value["applicationId"]
    )
    assign("first")
    assert get("first", tasks, stage=1).status_code == 403
    assert get("first", url).status_code == 404
    assert decide("first").status_code == 403
    assign("reviewer", approve=["202"], **{"preset.review-l2": ["202"]})
    assert (
        checked(get("reviewer", tasks, stage=1))["items"][0]["applicationId"]
        == value["applicationId"]
    )
    assert get("reviewer", tasks, roomId="203").status_code == 403
    assert decide("reviewer", decision="REJECT").status_code == 403
    value = checked(decide("reviewer"))
    assert decide("reviewer", 2).status_code == 403
    checked(decide("final", 2), 202)
    eventually(lambda: get("learner", url), "APPROVED")
    assign("learner")
    approved = checked(get("learner", url))
    checked(
        write(
            m,
            M2 + url + "/withdraw",
            t["learner"],
            "withdraw",
            dict(expectedVersion=approved["version"]),
        ),
        202,
    )
    eventually(lambda: get("learner", url), "WITHDRAWN")


def test_reservation_reads_and_stop_summary(campus, monkeypatch):
    clients, t, role, assign = campus
    m, d = clients["m1"], clients["d"]
    start = datetime.fromisoformat(application_body()["startAt"])
    monkeypatch.setattr(reservations, "now", lambda: start - timedelta(hours=1))
    slot = dict(
        roomId="202",
        seatId="20215",
        startAt=start.isoformat(),
        endAt=(start + timedelta(hours=1)).isoformat(),
    )
    order = checked(write(m, M1 + "/reservations", t["learner"], "seat", slot), 201)
    url = M1 + "/reservations/" + order["reservationId"]
    role("reader", "M1_ROOM_REPORT", "ROOM_DISABLE", "ROOM_STOP_READ")
    role("seat", "M1_SEAT_REPORT", "M1_REPORT_DETAIL")
    assign("manager", reader=["202"], seat=["203"])
    headers = bearer(t["manager"])

    def report(**fields):
        return m.get(
            M1 + "/reports/reservations",
            headers=headers,
            params=dict(
                roomId="202", dateFrom=start.date(), dateTo=start.date(), **fields
            ),
        )

    assert checked(report())["items"][0]["reservationId"] == order["reservationId"]
    assert report(seatId="20215").status_code == 403
    assert m.get(url, headers=headers).status_code == 404
    assign("manager", seat=["202"])
    assert report().status_code == 403
    assert checked(report(seatId="20215"))["items"]
    assert checked(m.get(url, headers=headers))["allowedActions"] == ["VIEW"]
    assert (
        write(
            m, url + "/cancel", t["manager"], "bad", dict(expectedVersion=1)
        ).status_code
        == 404
    )
    assign("manager", reader=["202"])
    room = D + "/rooms/202"
    version = checked(d.get(room, headers=bearer(t["learner"])))["version"]

    def toggle(disabled, version):
        return write(
            d,
            room + "/status",
            t["manager"],
            uuid4().hex,
            dict(expectedVersion=version, disabled=disabled, reason="测试停用"),
            "PUT",
        )

    result = checked(toggle(True, version))
    assert toggle(False, result["room"]["version"]).status_code == 403
    key = result["coordinationId"]
    progress = room + "/stop-progress/" + key
    assert d.get(progress, headers=bearer(t["learner"])).status_code == 403
    assert d.get(room + "/stop-progress/missing", headers=headers).status_code == 404
    assert d.get(progress.replace("202", "203", 1), headers=headers).status_code == 403
    deadline = time.monotonic() + 15
    while True:
        summary = checked(d.get(progress, headers=headers))
        assert set(summary) == {"roomId", "coordinationId", "coordinationStatus"}
        if summary["coordinationStatus"] == "COMPLETED":
            break
        assert time.monotonic() < deadline
        time.sleep(0.1)
    assert (
        checked(m.get(url, headers=bearer(t["learner"])))["status"]
        == "SYSTEM_CANCELLED"
    )
    assign("manager")
    assert d.get(progress, headers=headers).status_code == 403


def test_dispatch_worker_accept_and_release(campus):
    clients, t, role, assign = campus
    m = clients["m3"]
    role("dispatch", "M3_DISPATCH_READ", "M3_ASSESS", "M3_ASSIGN")
    role("submit", "M3_REPORT")
    assign("learner", submit=["101"])
    role("stop", "M3_STOP")
    role("restore", "M3_RESTORE")
    role("accept", "M3_ACCEPT_READ", "M3_ACCEPT_PASS")
    assign("dispatcher", dispatch=["101"])
    assign("repair", stop=["101"], restore=["102"])
    role("observer", "M3_WORK_READ")
    worker = assign("technician", observer=["101"])
    assign("reviewer", accept=["101"])
    root = "/api/v1/m3/work-orders"
    report = dict(
        roomId="101",
        seatId="10115",
        category="ELECTRICAL",
        title="座位插座破损",
        description="插座外壳破裂，疑似有漏电风险。",
        suspectedSafetyIssue=True,
    )
    order = checked(write(m, root, t["learner"], "report", report), 201)
    url = root + "/" + order["workOrderId"]

    def act(name, route, **fields):
        return write(
            m,
            url + "/" + route,
            t[name],
            uuid4().hex,
            dict(expectedVersion=order["version"], **fields),
        )

    assert act("learner", "cancel", reason="已恢复").status_code == 403
    order = checked(
        act("dispatcher", "assessment", valid=True, urgency="URGENT", reason="现场核实")
    )
    order = checked(
        act(
            "repair",
            "resource-impact",
            impact="EMERGENCY_STOP",
            scope="SEAT",
            seatId="10115",
            publicReason="插座检修",
        )
    )
    assert (
        act("dispatcher", "assignments", workerId=worker, reason="只读人员").status_code
        == 400
    )
    assign("technician", **{"preset.worker": ["101"]})
    order = checked(
        act("dispatcher", "assignments", workerId=worker, reason="安排检修")
    )
    assert (
        act("dispatcher", "assignments", workerId=worker, reason="改派测试").status_code
        == 403
    )
    headers = bearer(t["technician"])

    def tasks():
        return checked(
            m.get("/api/v1/m3/tasks", headers=headers, params=dict(view="WORK", size=1))
        )["items"]

    assert tasks()[0]["workOrderId"] == order["workOrderId"]
    assign("technician", **{"preset.worker": ["102"], "preset.codes": ["101"]})
    assert not tasks()
    assert m.get(url, headers=headers).status_code == 404
    assert act("technician", "start").status_code == 404
    assign("technician", **{"preset.worker": ["101"], "preset.acceptance": ["101"]})
    order = checked(act("technician", "start"))
    order = checked(act("technician", "progress", content="已断电拆除损坏插座"))
    order = checked(act("technician", "finish", result="已更换插座并完成绝缘检查"))
    assert (
        act(
            "technician", "acceptance", round=order["round"], decision="PASS"
        ).status_code
        == 403
    )
    assert (
        act(
            "reviewer",
            "acceptance",
            round=order["round"],
            decision="RETURN",
            reason="需要重新检查线路",
        ).status_code
        == 403
    )
    order = checked(
        act("reviewer", "acceptance", round=order["round"], decision="PASS")
    )
    assert act("repair", "recovery", reason="复核").status_code == 403
    assign("repair", restore=["101"])
    order = checked(act("repair", "recovery", reason="现场确认可以安全通电"))
    assert order["status"] == "COMPLETED"
    assert act("learner", "evaluation", score=5).status_code == 403
    assign("learner", **{"preset.reporter": ["101"]})
    assert checked(act("learner", "evaluation", score=5))["evaluation"]["score"] == 5


def test_policy_and_window_permissions_do_not_imply_each_other(campus):
    clients, t, role, assign = campus
    d = clients["d"]
    headers = bearer(t["manager"])
    policy = D + "/reservation-policy"
    room = D + "/rooms/202"
    role("window", "ROOM_CONFIG_READ", "ROOM_WINDOW_EDIT")
    assign("manager", window=["202"])
    current = checked(d.get(policy, headers=headers))
    body = dict(maxHours=3, expectedVersion=current["version"], reason="规则测试")

    def put(path, data):
        return write(d, path, t["manager"], uuid4().hex, data, "PUT")

    assert put(policy, body).status_code == 403
    window = dict(
        expectedVersion=1,
        reason="开放测试",
        openingWindows=[dict(start="08:00", end="21:00")],
    )
    assert put(D + "/rooms/203/opening-windows", window).status_code == 403
    assert (
        checked(put(room + "/opening-windows", window))["openingWindows"]
        == window["openingWindows"]
    )
    assign("manager", **{"preset.policy": []})
    assert checked(put(policy, body))["maxHours"] == 3
    assert put(room + "/opening-windows", window).status_code == 403
