"""Public recovery and plan withdrawal, including asynchronous D confirmation."""

from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from backend.modules.m3.store import CAMPUS_TIME
from backend.modules.m3.tests.test_impact import REPORT, action, read, write
from backend.modules.m3.tests.test_repair import (
    accept,
    current,
    finished,
    ok,
    staff,
    wait_until,
)


def plan(c, order=None):
    if order is None:
        order = write(c, "/work-orders", "alice", REPORT).json()
    start = datetime.now(CAMPUS_TIME) + timedelta(hours=4)
    return action(
        c,
        order,
        "resource-impact",
        "safety",
        impact="PLANNED_STOP",
        publicReason="电路计划检修",
        plannedStartAt=start.isoformat(),
        plannedEndAt=(start + timedelta(hours=1)).isoformat(),
    )


def withdraw(c, order, target, actor="safety", key="withdraw"):
    return action(
        c,
        order,
        "planned-restrictions/" + target + "/withdraw",
        actor,
        key=key,
        reason="改用现场检查",
    )


def test_separate_safety_confirmation(env):
    c, d, _ = env
    staff(d)
    d.scopes["control"] = (["M3_RESOURCE_CONTROL"], ["101"])
    done = finished(c, "EMERGENCY_STOP")
    assert action(c, done, "recovery", "control", reason="已经安全").status_code == 409
    passed = ok(accept(c, done))
    assert action(c, passed, "recovery", "review", reason="已核实").status_code == 403
    assert (
        action(c, done, "recovery", "control", reason="已核实").json()["code"]
        == "VERSION_CONFLICT"
    )
    reply = action(c, passed, "recovery", "control", key="recover", reason="已现场核实")
    closed = ok(reply)
    assert (
        closed["status"] == "COMPLETED"
        and closed["acceptances"] == passed["acceptances"]
    )
    assert d.release_calls[0][2]["delegation"]["actorId"] == "control"
    assert (
        ok(action(c, passed, "recovery", "control", key="recover", reason="已现场核实"))
        == closed
    )
    assert ok(read(c, "/operations/recover", "review"))["operationType"] == "M315"
    assert len(d.release_calls) == 1


def test_new_hazard_keeps_old_pass_from_authorizing_recovery(env):
    c, d, _ = env
    staff(d)
    passed = ok(accept(c, finished(c, "EMERGENCY_STOP")))
    d.resource_mode = "pending"
    assert (
        action(
            c,
            passed,
            "resource-impact",
            "safety",
            impact="EMERGENCY_STOP",
            scope="SEAT",
            seatId="10115",
            publicReason="新隐患",
        ).status_code
        == 202
    )
    assert (
        action(
            c, current(c, passed), "recovery", "safety", reason="旧核实意见"
        ).status_code
        == 409
    )
    assert not d.release_calls


def test_withdraw_only_own_source_and_leave_order_open(env):
    c, d, _ = env
    staff(d)
    planned = ok(plan(c))
    other = ok(plan(c))
    target = planned["resourceSync"][0]["restrictionId"]
    other_id = other["resourceSync"][0]["restrictionId"]
    assert withdraw(c, other, target).status_code == 404
    assert withdraw(c, planned, target, actor="dispatch").status_code == 403
    after = ok(withdraw(c, planned, target))
    assert (after["status"], after["impact"], after["resourceSync"][0]["status"]) == (
        "SUBMITTED",
        "UNASSESSED",
        "RELEASED",
    )
    assert ok(withdraw(c, planned, target)) == after
    assert withdraw(c, planned, other_id).json()["code"] == "IDEMPOTENCY_CONFLICT"
    assert current(c, other)["resourceSync"][0]["status"] == "ACTIVE"
    assert ok(read(c, "/operations/withdraw", "alice"))["operationType"] == "M317"
    assert (
        ok(action(c, after, "cancel", "alice", reason="无需再维修"))["status"]
        == "CANCELLED"
    )


def test_changed_d_facts_and_emergency_id_cannot_withdraw(env):
    c, d, _ = env
    staff(d)
    planned = ok(plan(c))
    target = planned["resourceSync"][0]["restrictionId"]
    fact = next(iter(d.resources.values()))
    fact["effectiveAt"] = (datetime.now(CAMPUS_TIME) - timedelta(minutes=1)).isoformat()
    assert withdraw(c, planned, target).status_code == 409
    assert current(c, planned)["resourceSync"][0]["status"] == "ACTIVE"
    assert not d.release_calls
    urgent = ok(
        action(
            c,
            current(c, planned),
            "resource-impact",
            "safety",
            impact="EMERGENCY_STOP",
            publicReason="立即停用",
        )
    )
    assert (
        withdraw(
            c, urgent, urgent["resourceSync"][-1]["restrictionId"], key="bad-target"
        ).status_code
        == 409
    )


@pytest.mark.parametrize("mode", ["incomplete", "lost"])
def test_unknown_create_needs_matching_fence_proof_after_restart(service_env, mode):
    asgi, d, _ = service_env
    staff(d)
    with TestClient(asgi) as c:
        order = write(c, "/work-orders", "alice", REPORT).json()
        d.resource_mode = "pending"
        creation = plan(c, order)
        assert creation.status_code == 202
        pending = current(c, order)
        target = pending["resourceSync"][0]["resourceKey"]
        d.close_mode = mode
        reply = withdraw(c, pending, target)
        assert reply.status_code == 202 and reply.headers["Location"].endswith(
            "/withdraw"
        )
        assert current(c, order)["resourceSync"][0]["status"] == "RELEASE_PENDING"
        assert (
            action(
                c, current(c, order), "cancel", "alice", reason="提前取消"
            ).status_code
            == 409
        )
    d.close_mode = "ok"
    d.resource_mode = "ok"
    with TestClient(asgi) as c:
        wait_until(lambda: current(c, order)["resourceSync"][0]["status"] == "RELEASED")
        assert ok(read(c, "/operations/withdraw", "alice"))["status"] == "SUCCEEDED"
        assert (
            ok(read(c, "/operations/" + creation.json()["requestId"], "alice"))[
                "status"
            ]
            == "FAILED"
        )
        assert current(c, order)["status"] == "SUBMITTED"
        assert len(set(call[1] for call in d.close_calls)) == 1
        assert {call[0] for call in d.close_calls} == d.fenced == {d.calls[0][1]}


def test_late_withdraw_does_not_overwrite_new_emergency(env):
    c, d, _ = env
    staff(d)
    planned = ok(plan(c))
    target = planned["resourceSync"][0]["restrictionId"]
    d.release_mode = "lost"
    assert withdraw(c, planned, target).status_code == 202
    now = current(c, planned)
    ok(
        action(
            c,
            now,
            "resource-impact",
            "safety",
            impact="EMERGENCY_STOP",
            publicReason="紧急漏电",
        )
    )
    wait_until(lambda: current(c, planned)["resourceSync"][0]["status"] == "RELEASED")
    after = current(c, planned)
    assert (
        after["impact"] == "EMERGENCY_STOP"
        and after["resourceSync"][-1]["status"] == "ACTIVE"
    )
    assert after["status"] == "SUBMITTED"
