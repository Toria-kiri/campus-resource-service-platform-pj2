"""T49: no invented repair, and no terminal decision before source cleanup."""

import sqlite3
from contextlib import closing

import pytest
from fastapi.testclient import TestClient

from backend.modules.m3.tests.test_impact import REPORT, action, read, write
from backend.modules.m3.tests.test_repair import ok, staff, wait_until

REQUEST = "stop-corrections"
REVIEW = REQUEST + "/review"


def detail(c, order, actor="alice"):
    return ok(read(c, "/work-orders/" + order["workOrderId"], actor))


def stopped(c, d):
    staff(d)
    order = write(c, "/work-orders", "alice", REPORT).json()
    return ok(
        action(
            c,
            order,
            "resource-impact",
            "safety",
            impact="EMERGENCY_STOP",
            publicReason="照明回路检修",
        )
    )


def request(c, order):
    return ok(action(c, order, REQUEST, "dispatch", reason="停用地点登记有误"))


def verify(c, order):
    return ok(
        action(c, order, REVIEW, "review", approved=True, reason="现场已核实，无需停用")
    )


def recover(c, order, key="restore"):
    return action(c, order, "recovery", "safety", key=key, reason="已核实该教室安全")


@pytest.mark.parametrize(
    ("route", "actor", "status"),
    [("cancel", "alice", "CANCELLED"), ("reject", "dispatch", "REJECTED")],
)
def test_correction_needs_independent_review_then_explicit_termination(
    env, route, actor, status
):
    c, d, path = env
    order = stopped(c, d)
    assert recover(c, order).status_code == 409
    assert action(c, order, REQUEST, "alice", reason="误判").status_code == 403
    if route == "reject":
        order = ok(
            action(
                c,
                order,
                "assessment",
                "dispatch",
                valid=False,
                urgency="URGENT",
                reason="重复报修",
            )
        )
    asked = request(c, order)
    d.scopes["dispatch"][0].append("M3_ACCEPT")
    d.scopes["alice"][0].append("M3_ACCEPT")
    for who in ("dispatch", "safety", "alice"):
        assert (
            action(c, asked, REVIEW, who, approved=True, reason="自行核实").status_code
            == 403
        )
    d.scopes["alice"][0].remove("M3_ACCEPT")
    assert "requestReason" not in detail(c, asked)["stopCorrection"]
    assert (
        detail(c, asked, "review")["stopCorrection"]["requestReason"]
        == "停用地点登记有误"
    )
    queue = ok(read(c, "/tasks?view=ACCEPTANCE", "review"))
    assert queue["items"][0]["workOrderId"] == order["workOrderId"]
    checked = verify(c, asked)
    assert action(c, checked, route, actor, reason="提前终结").status_code == 409
    assert (
        action(
            c, checked, "assignments", "dispatch", workerId="worker", reason="派单"
        ).status_code
        == 409
    )
    assert action(c, checked, "recovery", "review", reason="未授权").status_code == 403
    assert not d.release_calls
    cleared = ok(recover(c, checked))
    assert ok(recover(c, checked)) == cleared
    assert len(d.release_calls) == 1
    assert cleared["status"] == "SUBMITTED" and cleared["impact"] == "UNASSESSED"
    assert cleared["stopCorrection"]["state"] == "CLEARED"
    assert cleared["resourceSync"][0]["status"] == "RELEASED"
    assert not ({"workerId", "acceptances", "progress"} & cleared.keys())
    done = ok(action(c, cleared, route, actor, reason="已核实误报"))
    assert done["status"] == status
    with closing(sqlite3.connect(path)) as db:
        assert db.execute(
            "SELECT count(*) FROM m3_dispatch_events WHERE operation IN ('M319','M320','M315')"
        ).fetchone() == (3,)
        assert db.execute(
            "SELECT count(*) FROM m3_repair_mail WHERE event='COMPLETE'"
        ).fetchone() == (0,)


def test_decline_assignment_and_stale_review(env):
    c, d, _ = env
    order = stopped(c, d)
    order = ok(
        action(
            c,
            order,
            "assessment",
            "dispatch",
            valid=True,
            urgency="URGENT",
            reason="核实故障",
        )
    )
    asked = request(c, order)
    declined = ok(
        action(c, asked, REVIEW, "review", approved=False, reason="仍有触电风险")
    )
    assert declined["stopCorrection"]["state"] == "DECLINED"
    assert recover(c, declined).status_code == 409
    assert (
        action(c, asked, REVIEW, "review", approved=True, reason="过期").status_code
        == 409
    )
    assigned = ok(
        action(
            c, declined, "assignments", "dispatch", workerId="worker", reason="处理故障"
        )
    )
    assert action(c, assigned, REQUEST, "dispatch", reason="更正").status_code == 409
    assert not d.release_calls


def test_new_stop_invalidates_correction(env):
    c, d, _ = env
    order = verify(c, request(c, stopped(c, d)))
    added = ok(
        action(
            c,
            order,
            "resource-impact",
            "safety",
            impact="EMERGENCY_STOP",
            scope="SEAT",
            seatId="10115",
            publicReason="另一处隐患",
        )
    )
    assert added["stopCorrection"]["state"] == "SUPERSEDED"
    assert recover(c, added).status_code == 409
    assert not d.release_calls


def test_rejected_release_stays_blocked_and_may_retry(env):
    c, d, _ = env
    order = verify(c, request(c, stopped(c, d)))
    d.release_mode = "conflict"
    assert recover(c, order).status_code == 409
    failed = detail(c, order)
    assert failed["stopCorrection"]["state"] == "VERIFIED"
    assert failed["resourceSync"][0]["status"] == "ACTIVE"
    assert action(c, failed, "cancel", "alice", reason="仍未解除").status_code == 409
    d.release_mode = "ok"
    assert ok(recover(c, failed, "retry"))["stopCorrection"]["state"] == "CLEARED"


def test_restart_recovers_lost_release_without_marking_complete(service_env):
    app, d, _ = service_env
    with closing(TestClient(app)) as c:
        order = verify(c, request(c, stopped(c, d)))
        d.release_mode = "lost"
        assert recover(c, order).status_code == 202
        pending = detail(c, order)
        assert pending["stopCorrection"]["state"] == "RELEASING"
        assert action(c, pending, "cancel", "alice", reason="未核实").status_code == 409
    with TestClient(app) as c:
        wait_until(lambda: detail(c, order)["stopCorrection"]["state"] == "CLEARED")
        assert detail(c, order)["status"] == "SUBMITTED"
        assert ok(read(c, "/operations/restore", "safety"))["status"] == "SUCCEEDED"
        assert len(d.release_calls) == 1


def test_new_hazard_during_uncertain_release_survives_restart(service_env):
    app, d, _ = service_env
    with closing(TestClient(app)) as c:
        order = verify(c, request(c, stopped(c, d)))
        d.release_mode = "lost"
        assert recover(c, order).status_code == 202
        pending = detail(c, order)
        d.release_mode = "ok"
        added = ok(
            action(
                c,
                pending,
                "resource-impact",
                "safety",
                impact="EMERGENCY_STOP",
                scope="SEAT",
                seatId="10115",
                publicReason="新隐患",
            )
        )
        assert added["stopCorrection"]["state"] == "SUPERSEDED"
    with TestClient(app) as c:
        wait_until(lambda: detail(c, order)["resourceSync"][0]["status"] == "RELEASED")
        current = detail(c, order)
        assert current["resourceSync"][1]["status"] == "ACTIVE"
        assert recover(c, current, "obsolete").status_code == 409
        assert action(c, current, "cancel", "alice", reason="误停用").status_code == 409
