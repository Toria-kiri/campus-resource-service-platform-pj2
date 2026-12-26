"""M310–M313 and M316 through the public API and the D HTTP contract."""

import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timedelta
from time import monotonic, sleep

import pytest
from fastapi.testclient import TestClient

from backend.modules.m3 import main
from backend.modules.m3.store import CAMPUS_TIME
from backend.modules.m3.tests.test_impact import REPORT, action, read, write


def staff(d):
    for user, permissions in {
        "dispatch": ["M3_DISPATCH"],
        "worker": ["M3_WORK"],
        "second": ["M3_WORK", "M3_ACCEPT"],
        "review": ["M3_ACCEPT"],
        "safety": ["M3_ACCEPT", "M3_RESOURCE_CONTROL"],
    }.items():
        d.scopes[user] = (permissions, ["101"])
    d.workers["101"] = [
        {"workerId": worker, "displayName": worker, "eligible": True}
        for worker in ["worker", "second"]
    ]


def ok(reply):
    assert reply.status_code == 200, reply.text
    return reply.json()


def assigned(c, impact="NOTICE_ONLY", **assignment):
    order = write(c, "/work-orders", "alice", REPORT).json()
    order = ok(
        action(
            c,
            order,
            "assessment",
            "dispatch",
            valid=True,
            urgency="NORMAL",
            reason="报修属实",
        )
    )
    fields = {}
    if impact == "PLANNED_STOP":
        start = datetime.now(CAMPUS_TIME) + timedelta(days=2)
        fields = {
            "plannedStartAt": start.isoformat(),
            "plannedEndAt": (start + timedelta(hours=1)).isoformat(),
        }
    order = ok(
        action(
            c,
            order,
            "resource-impact",
            "safety",
            impact=impact,
            publicReason="照明检修",
            **fields,
        )
    )
    return ok(
        action(
            c,
            order,
            "assignments",
            "dispatch",
            workerId="worker",
            reason="电工检修",
            **assignment,
        )
    )


def current(c, order, actor="alice"):
    return ok(read(c, "/work-orders/" + order["workOrderId"], actor))


def wait_until(fn):
    deadline = monotonic() + 10
    while monotonic() < deadline:
        if fn():
            return
        sleep(0.1)
    assert fn()


def finished(c, impact="NOTICE_ONLY"):
    order = ok(action(c, assigned(c, impact), "start", "worker"))
    return ok(action(c, order, "finish", "worker", result="已更换故障镇流器"))


def accept(c, order, actor="review", key=None, **fields):
    params = {"round": order["round"], "decision": "PASS", **fields}
    return action(c, order, "acceptance", actor, key=key, **params)


def test_estimate_through_repair_and_return(env):
    c, d, _ = env
    staff(d)
    target = datetime.now(CAMPUS_TIME) + timedelta(hours=6)
    first = target.isoformat()
    updated = (target + timedelta(hours=2)).isoformat()
    order = assigned(c, "EMERGENCY_STOP", estimatedCompletionAt=first)
    assert current(c, order)["estimatedCompletionAt"] == first
    order = ok(action(c, order, "start", "worker"))
    deadline = order["deadlineAt"]
    assert order["estimatedCompletionAt"] == first

    def progress(item, actor="worker", **fields):
        return action(c, item, "progress", actor, content="正在检修", **fields)

    assert progress(order, "second", estimatedCompletionAt=updated).status_code == 403
    saved = ok(progress(order, key="estimate", estimatedCompletionAt=updated))
    assert ok(progress(order, key="estimate", estimatedCompletionAt=updated)) == saved
    assert (
        progress(order, key="estimate", estimatedCompletionAt=first).status_code == 409
    )
    assert progress(order, estimatedCompletionAt=None).status_code == 409
    saved = ok(progress(saved))
    assert current(c, saved)["estimatedCompletionAt"] == updated
    assert saved["deadlineAt"] == deadline and not d.release_calls
    cleared = ok(progress(saved, estimatedCompletionAt=None))
    assert "estimatedCompletionAt" not in current(c, cleared)
    saved = ok(progress(cleared, estimatedCompletionAt=updated))
    done = ok(action(c, saved, "finish", "worker", result="已检修并测试电路"))
    assert "estimatedCompletionAt" not in done and not d.release_calls
    returned = ok(accept(c, done, decision="RETURN", reason="仍存在安全隐患"))
    assert returned["round"] == 2 and "estimatedCompletionAt" not in returned


def test_estimate_time_validation_and_reassignment(env):
    c, d, _ = env
    staff(d)
    target = datetime.now(CAMPUS_TIME) + timedelta(days=1)
    order = assigned(c, estimatedCompletionAt=target.isoformat())

    def reassign(**fields):
        return action(
            c,
            order,
            "assignments",
            "dispatch",
            workerId="second",
            reason="换班",
            **fields,
        )

    for value, status in [
        ("2026-12-24T10:00:00", 422),
        ("2099-02-30T13:00:00Z", 400),
        ("2099-12-31T13:00:00+08:90", 422),
        (order["createdAt"], 400),
    ]:
        assert reassign(estimatedCompletionAt=value).status_code == status
    assert current(c, order)["version"] == order["version"]
    second = ok(reassign())
    assert "estimatedCompletionAt" not in second
    assert second["deadlineAt"] == order["deadlineAt"]
    working = ok(action(c, second, "start", "second"))
    assert (
        action(
            c,
            working,
            "progress",
            "second",
            content="复查",
            estimatedCompletionAt=order["createdAt"],
        ).status_code
        == 400
    )
    assert current(c, working)["version"] == working["version"]
    updated = ok(
        action(
            c,
            working,
            "progress",
            "second",
            content="复查",
            estimatedCompletionAt="2099-01-01T20:00:00Z",
        )
    )
    assert updated["estimatedCompletionAt"] == "2099-01-02T04:00:00+08:00"


def test_repair_return_and_evaluation(env):
    c, d, _ = env
    staff(d)
    order = assigned(c)
    assert (
        action(c, order, "finish", "worker", result="提前申请验收").status_code == 409
    )
    assert action(c, order, "start", "second").status_code == 403
    assert action(c, order, "evaluation", "alice", score=5).status_code == 409
    order = ok(action(c, order, "start", "worker"))
    assert order["phase"] == "REPAIR"
    assert action(c, order, "progress", "worker", content="  ").status_code == 422
    progress = ok(
        action(
            c, order, "progress", "worker", key="progress", content="  已经定位故障  "
        )
    )
    assert progress["progress"][-1]["content"] == "已经定位故障"
    assert (
        ok(
            action(
                c,
                order,
                "progress",
                "worker",
                key="progress",
                content="  已经定位故障  ",
            )
        )
        == progress
    )
    assert action(c, progress, "finish", "worker", result="短").status_code == 422
    done = ok(
        action(c, progress, "finish", "worker", key="finish", result="完成第一次维修")
    )
    assert (
        ok(
            action(
                c, progress, "finish", "worker", key="finish", result="完成第一次维修"
            )
        )
        == done
    )
    assert done["phase"] == "ACCEPTANCE" and not d.release_calls
    assert accept(c, done, decision="RETURN", reason="短").status_code == 422
    repair = ok(accept(c, done, decision="RETURN", reason="仍然存在闪烁现象"))
    assert repair["round"] == 2 and repair["status"] == "IN_PROGRESS"
    done = ok(action(c, repair, "finish", "worker", result="更换镇流器后复测正常"))
    closed = ok(accept(c, done, key="final"))
    assert closed["status"] == "COMPLETED" and closed["deadlineAt"] is None
    assert [a["decision"] for a in closed["acceptances"]] == ["RETURN", "PASS"]
    assert [p["round"] for p in closed["progress"]] == [1, 1, 2]
    assert len(d.release_calls) == 1 and d.release_calls[0][0].endswith("/retract")
    assert read(c, "/operations/final", "alice").json()["operationType"] == "M313"
    for score in [0, 6, True, "3"]:
        assert action(c, closed, "evaluation", "alice", score=score).status_code == 422
    assert action(c, closed, "evaluation", "bob", score=4).status_code == 404
    assert action(c, closed, "evaluation", "dispatch", score=4).status_code == 403
    scored = ok(
        action(
            c, closed, "evaluation", "alice", key="score", score=5, comment="处理及时"
        )
    )
    assert scored["evaluation"]["score"] == 5 and scored["status"] == "COMPLETED"
    assert (
        ok(
            action(
                c,
                closed,
                "evaluation",
                "alice",
                key="score",
                score=5,
                comment="处理及时",
            )
        )
        == scored
    )
    assert (
        action(c, scored, "evaluation", "alice", score=3).json()["code"]
        == "ALREADY_EVALUATED"
    )
    assert "evaluation" not in current(c, order, "worker")
    assert "evaluation" not in ok(read(c, "/tasks?view=WORK", "worker"))["items"][0]
    assert current(c, order, "review")["evaluation"] == scored["evaluation"]


def test_transferred_participants_and_concurrent_reviews(env):
    c, d, _ = env
    staff(d)
    d.scopes["worker"][0].append("M3_ACCEPT")
    working = ok(action(c, assigned(c), "start", "worker"))
    transferred = ok(
        action(
            c,
            working,
            "assignments",
            "dispatch",
            workerId="second",
            reason="换班",
            handoverNote="已排除电源故障",
        )
    )
    assert transferred["deadlineAt"] == working["deadlineAt"]
    assert action(c, working, "progress", "worker", content="旧写入").status_code == 403
    done = ok(action(c, transferred, "finish", "second", result="照明已经恢复正常"))
    for worker in ("worker", "second"):
        assert accept(c, done, worker).json()["code"] == "SELF_ACCEPTANCE_FORBIDDEN"

    def submit(decision):
        return accept(c, done, decision=decision, reason="核实设备运行条件")

    with ThreadPoolExecutor(max_workers=2) as pool:
        replies = list(pool.map(submit, ["PASS", "RETURN"]))
    assert sorted(r.status_code for r in replies) == [200, 409]
    assert len(current(c, done)["acceptances"]) == 1


def test_plan_and_emergency_guards(env):
    c, d, _ = env
    staff(d)
    assert action(c, assigned(c, "PLANNED_STOP"), "start", "worker").status_code == 409
    order = assigned(c, "EMERGENCY_STOP")
    fact = list(d.resources.values())[-1]
    fact["status"] = "RELEASED"
    assert (
        action(c, order, "start", "worker").json()["code"]
        == "RESTRICTION_NOT_CONFIRMED"
    )
    fact["status"] = "ESTABLISHED"
    working = ok(action(c, order, "start", "worker"))
    done = ok(action(c, working, "finish", "worker", result="修复故障并完成安全检测"))
    for snapshot, hours in [(working, 4), (done, 2)]:
        remaining = datetime.fromisoformat(snapshot["deadlineAt"]) - datetime.now(
            CAMPUS_TIME
        )
        assert timedelta(hours=hours, seconds=-10) < remaining <= timedelta(hours=hours)
    assert accept(c, done, confirmSafetyRecovery=True).status_code == 403
    tech = ok(accept(c, done))
    assert tech["status"] == "PENDING_ACCEPTANCE" and not d.release_calls
    assert fact["status"] == "ESTABLISHED"


def queue_stop_with_busy_writer(c, order, path, monkeypatch, key, fields):
    process = main.process

    def contend_for_write(*args):
        # Another SQLite writer wins the lease transaction after M314 commits.
        with closing(sqlite3.connect(path)) as writer:
            writer.execute("BEGIN IMMEDIATE")
            process(*args)

    with monkeypatch.context() as patch:
        patch.setattr(main, "process", contend_for_write)
        reply = action(c, order, "resource-impact", "safety", key=key, **fields)
    assert reply.status_code == 202
    queued = reply.json()
    assert queued["status"] == "QUEUED"
    assert reply.headers["Location"] == queued["statusUrl"]
    return queued


def test_queued_stop_survives_restart_before_first_delivery(service_env, monkeypatch):
    asgi, d, path = service_env
    staff(d)
    fields = {"impact": "EMERGENCY_STOP", "publicReason": "漏电需停用"}
    key = "queued-stop"
    receipt_path = "/operations/" + key
    # Keep the recovery worker stopped until the second application lifespan.
    with closing(TestClient(asgi)) as c:
        created = write(c, "/work-orders", "alice", REPORT)
        assert created.status_code == 201
        assessed = ok(
            action(
                c,
                created.json(),
                "assessment",
                "dispatch",
                valid=True,
                urgency="NORMAL",
                reason="已核实漏电",
            )
        )
        queued = queue_stop_with_busy_writer(
            c, assessed, path, monkeypatch, key, fields
        )
        assert ok(read(c, receipt_path, "safety")) == queued
        pending = current(c, assessed)
        (sync,) = pending["resourceSync"]
        assert sync["status"] == "CREATE_PENDING" and sync["operation"] == queued
        assigned_order = ok(
            action(
                c,
                pending,
                "assignments",
                "dispatch",
                workerId="worker",
                reason="安排电工检修",
            )
        )
        blocked = action(c, assigned_order, "start", "worker")
        assert blocked.status_code == 409
        assert blocked.json()["code"] == "RESTRICTION_NOT_CONFIRMED"
        assert (
            action(
                c, assigned_order, "finish", "worker", result="尝试提前完工"
            ).status_code
            == 409
        )
        assert current(c, assessed)["status"] == "ASSIGNED"
        assert not d.calls
        with closing(sqlite3.connect(path)) as db:
            (delivery_key,) = db.execute(
                "SELECT d_request FROM m3_resource_operations WHERE actor=? AND request_key=?",
                ("safety", key),
            ).fetchone()

    with TestClient(asgi) as c:
        wait_until(lambda: ok(read(c, receipt_path, "safety"))["status"] == "SUCCEEDED")
        restored = current(c, assessed)
        (active,) = restored["resourceSync"]
        assert active["status"] == "ACTIVE"
        assert active["operation"]["source"] == queued["source"]
        replay = action(c, assessed, "resource-impact", "safety", key=key, **fields)
        assert ok(replay)["resourceSync"][0]["restrictionId"] == active["restrictionId"]
        ((route, sent_key, payload),) = d.calls
        assert route.endswith("/restrictions") and sent_key == delivery_key
        assert payload["source"] == queued["source"]
        assert ok(action(c, restored, "start", "worker"))["phase"] == "REPAIR"


def test_acceptance_waits_for_queued_stop(service_env, monkeypatch):
    asgi, d, path = service_env
    staff(d)
    with closing(TestClient(asgi)) as c:
        done = finished(c, "NOTICE_ONLY")
        queue_stop_with_busy_writer(
            c,
            done,
            path,
            monkeypatch,
            "late-stop",
            {"impact": "EMERGENCY_STOP", "publicReason": "验收前发现漏电"},
        )
        reply = accept(
            c, current(c, done), "safety", key="pass", confirmSafetyRecovery=True
        )
        assert reply.status_code == 202
        assert current(c, done)["status"] == "PENDING_ACCEPTANCE"
        assert ok(read(c, "/operations/late-stop", "safety"))["status"] == "QUEUED"
        assert not d.release_calls
        assert all(route.endswith("/maintenance-notices") for route, _, _ in d.calls)

    with TestClient(asgi) as c:
        wait_until(lambda: current(c, done)["status"] == "COMPLETED")
        for key in ("late-stop", "pass"):
            assert ok(read(c, "/operations/" + key, "safety"))["status"] == "SUCCEEDED"


@pytest.mark.parametrize("impact", ["NOTICE_ONLY", "EMERGENCY_STOP"])
def test_restart_confirms_release_by_original_operation(service_env, impact):
    asgi, d, _ = service_env
    staff(d)
    with TestClient(asgi) as c:
        other = assigned(c, impact)
        other_fact = next(iter(d.resources.values()))
        done = finished(c, impact)
        d.release_mode = "lost"
        d.hide_operations = True
        reply = accept(
            c,
            done,
            "safety",
            key="release",
            confirmSafetyRecovery=impact == "EMERGENCY_STOP",
        )
        d.hide_operations = False
        assert reply.status_code == 202 and reply.headers["Location"].endswith(
            "/release"
        )
        assert current(c, done)["status"] == "PENDING_ACCEPTANCE"
    with TestClient(asgi) as c:
        wait_until(lambda: current(c, done)["status"] == "COMPLETED")
        assert ok(read(c, "/operations/release", "safety"))["status"] == "SUCCEEDED"
        assert current(c, other)["status"] == "ASSIGNED"
        assert len(d.release_inputs) == 1
        if impact == "EMERGENCY_STOP":
            call = d.release_calls[0][2]
            assert call["source"]["businessId"] == done["workOrderId"]
            assert call["recoveryRef"] and call["delegation"]["actorId"] == "safety"
            assert other_fact["status"] == "ESTABLISHED"
        else:
            assert other_fact["active"] is True


def test_new_hazard_supersedes_outstanding_release(env):
    c, d, _ = env
    staff(d)
    done = finished(c, "EMERGENCY_STOP")
    d.release_mode = "lost"
    d.hide_operations = True
    assert (
        accept(c, done, "safety", key="old", confirmSafetyRecovery=True).status_code
        == 202
    )
    before = current(c, done)
    d.resource_mode = "pending"
    new = action(
        c,
        before,
        "resource-impact",
        "safety",
        key="new-hazard",
        impact="EMERGENCY_STOP",
        publicReason="复查时发现新隐患",
    )
    assert new.status_code == 202
    assert current(c, done)["status"] == "PENDING_ACCEPTANCE"
    assert ok(read(c, "/operations/old", "safety"))["status"] == "FAILED"
    d.hide_operations = False
    d.resource_mode = "ok"
    wait_until(lambda: current(c, done)["status"] == "IN_PROGRESS")
    wait_until(lambda: current(c, done)["resourceSync"][0]["status"] == "RELEASED")
    reopened = current(c, done)
    assert reopened["round"] == 2 and reopened["acceptances"][0]["decision"] == "PASS"
    assert [s["status"] for s in reopened["resourceSync"]] == ["RELEASED", "ACTIVE"]
    assert ok(read(c, "/tasks?view=ACCEPTANCE", "review"))["items"] == []
    assert len(d.release_inputs) == 1


def test_release_rejection_is_terminal(env):
    c, d, _ = env
    staff(d)
    done = finished(c, "EMERGENCY_STOP")
    d.release_mode = "conflict"
    assert (
        accept(c, done, "safety", key="reject", confirmSafetyRecovery=True).status_code
        == 409
    )
    receipt = ok(read(c, "/operations/reject", "safety"))
    assert (
        receipt["status"] == "FAILED" and receipt["error"]["code"] == "VERSION_CONFLICT"
    )
    after = current(c, done)
    assert (
        after["status"] == "PENDING_ACCEPTANCE"
        and after["resourceSync"][0]["status"] == "ACTIVE"
    )


def test_same_order_notice_and_restriction_both_cleared(env):
    c, d, _ = env
    staff(d)
    order = assigned(c)
    order = ok(
        action(
            c,
            order,
            "resource-impact",
            "safety",
            impact="EMERGENCY_STOP",
            publicReason="检修发现漏电",
        )
    )
    order = ok(action(c, order, "start", "worker"))
    done = ok(action(c, order, "finish", "worker", result="已消除漏电隐患"))
    reply = accept(c, done, "safety", key="both", confirmSafetyRecovery=True)
    assert reply.status_code in {200, 202}
    wait_until(lambda: current(c, done)["status"] == "COMPLETED")
    assert {call[0].rsplit("/", 1)[-1] for call in d.release_calls} == {
        "release",
        "retract",
    }
    assert [s["status"] for s in current(c, done)["resourceSync"]] == [
        "NONE",
        "RELEASED",
    ]
    assert all(
        s["operation"]["status"] == "SUCCEEDED"
        for s in current(c, done)["resourceSync"]
    )


def test_rejected_stop_can_be_replaced_in_same_scope(env):
    c, d, _ = env
    staff(d)
    order = assigned(c)
    fields = {"impact": "EMERGENCY_STOP", "publicReason": "重新确认漏电隐患"}
    d.resource_mode = "conflict"
    assert action(c, order, "resource-impact", "safety", **fields).status_code == 409
    order = current(c, order)
    assert action(c, order, "start", "worker").status_code == 409
    d.resource_mode = "ok"
    order = ok(action(c, order, "resource-impact", "safety", **fields))
    order = ok(action(c, order, "start", "worker"))
    done = ok(action(c, order, "finish", "worker", result="修复电源后检测正常"))
    assert accept(c, done, "safety", confirmSafetyRecovery=True).status_code in {
        200,
        202,
    }
    wait_until(lambda: current(c, order)["status"] == "COMPLETED")
    assert len(d.release_inputs) == 2
