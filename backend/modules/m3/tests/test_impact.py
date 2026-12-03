"""M314/M318 exercised through HTTP with the D contract fixture."""

import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timedelta
from time import monotonic, sleep
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from backend.modules.m3 import impact
from backend.modules.m3.main import BASE
from backend.modules.m3.store import CAMPUS_TIME

HEADERS = {"Origin": "https://campus.test", "X-CSRF-Token": "test-csrf"}
REPORT = {
    "roomId": "101",
    "category": "LIGHTING",
    "title": "后排照明灯闪烁",
    "description": "教室后排灯持续闪烁需要检修",
    "suspectedSafetyIssue": False,
}


def write(c, path, actor, body, key=None):
    return c.post(
        BASE + path,
        headers={
            **HEADERS,
            "Cookie": "campus_session=" + actor,
            "Idempotency-Key": key or uuid4().hex,
        },
        json=body,
    )


def action(c, order, route, actor, key=None, **params):
    return write(
        c,
        "/work-orders/" + order["workOrderId"] + "/" + route,
        actor,
        {"expectedVersion": order["version"], **params},
        key,
    )


def read(c, path, actor):
    return c.get(BASE + path, headers={"Cookie": "campus_session=" + actor})


@pytest.fixture
def flow(env):
    c, d, _ = env
    d.scopes.update(
        {
            "manager": (["M3_DISPATCH"], ["101"]),
            "safety": (["M3_RESOURCE_CONTROL"], ["101"]),
            "worker": (["M3_WORK"], []),
            "outside": (["M3_RESOURCE_CONTROL"], ["102"]),
        }
    )
    d.workers["101"] = [
        {"workerId": "worker", "displayName": "维修员", "eligible": True}
    ]
    created = write(c, "/work-orders", "alice", REPORT, "new")
    assert created.status_code == 201
    return c, d, created.json()


@pytest.mark.parametrize("impact_first", [False, True])
def test_report_to_assigned_without_database_fixture(flow, impact_first):
    c, d, order = flow
    routes = [
        (
            "assessment",
            "manager",
            {"valid": True, "urgency": "NORMAL", "reason": "检查属实"},
        ),
        (
            "resource-impact",
            "safety",
            {"impact": "NOTICE_ONLY", "publicReason": "后排灯维修，其余区域正常使用"},
        ),
    ]
    if impact_first:
        routes.reverse()
    for route, actor, body in routes:
        result = action(c, order, route, actor, key=route, **body)
        assert result.status_code == 200, result.text
        order = result.json()
    assert order["phase"] == "AWAITING_ASSIGNMENT"
    assert order["resourceSync"][0]["status"] == "NONE"
    assigned = action(
        c,
        order,
        "assignments",
        "manager",
        key="assign",
        workerId="worker",
        reason="照明维修",
    ).json()
    assert assigned["status"] == "ASSIGNED" and read(
        c, "/tasks?view=WORK", "worker"
    ).json()["items"] == [assigned]
    assert len(d.calls) == 1
    path, _, payload = d.calls[0]
    assert path.endswith("/maintenance-notices") and set(payload) == {
        "roomId",
        "publicReason",
        "source",
        "delegation",
    }
    for key, op in [
        ("new", "M302"),
        ("assessment", "M306"),
        ("assign", "M309"),
        ("resource-impact", "M314"),
    ]:
        result = read(c, "/operations/" + key, "alice")
        assert (
            result.status_code == 200
            and result.json()["operationType"] == op
            and result.json()["status"] == "SUCCEEDED"
        )
        assert read(c, "/operations/" + key, "bob").status_code == 404


def test_planned_and_emergency_sources_and_timing(flow):
    c, d, order = flow
    start = datetime.now(CAMPUS_TIME) + timedelta(days=1)
    planned = action(
        c,
        order,
        "resource-impact",
        "safety",
        impact="PLANNED_STOP",
        publicReason="设备检修",
        plannedStartAt=start.isoformat(),
        plannedEndAt=(start + timedelta(hours=1)).isoformat(),
    ).json()
    discovered = (datetime.now(CAMPUS_TIME) - timedelta(minutes=30)).isoformat()
    urgent = action(
        c,
        planned,
        "resource-impact",
        "safety",
        impact="EMERGENCY_STOP",
        publicReason="需要临时停用",
        scope="SEAT",
        seatId="10115",
        discoveredAt=discovered,
    )
    assert urgent.status_code == 200, urgent.text
    order = urgent.json()
    assert len({r["resourceKey"] for r in order["resourceSync"]}) == 2
    assert order["resourceSync"][-1]["coordinationId"]
    assert order["urgency"] == "URGENT"
    body = d.calls[-1][2]
    assert (
        body["scope"] == "SEAT" and body["seatId"] == "10115" and body["endAt"] is None
    )
    assert body["effectiveAt"] != discovered and body["kind"] == "EMERGENCY_STOP"
    assert all(call[0].endswith("/restrictions") for call in d.calls)
    assert (
        action(
            c,
            order,
            "resource-impact",
            "safety",
            impact="NOTICE_ONLY",
            publicReason="清除",
        ).status_code
        == 409
    )


def test_permission_shape_and_version_errors(flow):
    c, d, order = flow

    def send(actor, **changes):
        return action(
            c,
            order,
            "resource-impact",
            actor,
            **{"impact": "NOTICE_ONLY", "publicReason": "提示", **changes},
        )

    assert send("manager").status_code == 403
    assert send("outside").status_code == 404
    for fields in [
        dict(scope="SEAT"),
        dict(seatId="10115"),
        dict(scope="SEAT", seatId=None),
        dict(impact="PLANNED_STOP"),
        dict(discoveredAt="2026-11-30T10:00:00"),
        dict(effectiveAt="2026-11-30T00:00:00Z"),
    ]:
        assert send("safety", **fields).status_code == 422
    assert send("safety", scope="SEAT", seatId="10215").status_code == 400
    assert (
        send(
            "safety",
            impact="PLANNED_STOP",
            plannedStartAt="2000-01-01T12:00:00Z",
            plannedEndAt="2000-01-01T13:00:00Z",
        ).status_code
        == 400
    )
    assert send("safety", expectedVersion=2).json()["code"] == "VERSION_CONFLICT"
    assert not d.calls


def test_terminal_conflict_and_keyed_replay(flow):
    c, d, order = flow
    d.resource_mode = "conflict"
    start = datetime.now(CAMPUS_TIME) + timedelta(days=1)
    fields = dict(
        impact="PLANNED_STOP",
        publicReason="计划维修",
        plannedStartAt=start.isoformat(),
        plannedEndAt=(start + timedelta(hours=1)).isoformat(),
    )
    for _ in range(2):
        rejected = action(c, order, "resource-impact", "safety", key="plan", **fields)
        assert (
            rejected.status_code == 409 and rejected.json()["code"] == "PLAN_CONFLICT"
        )
    assert len(d.calls) == 1
    assert read(c, "/operations/plan", "safety").json()["status"] == "FAILED"
    current = read(c, "/work-orders/" + order["workOrderId"], "alice").json()
    assert current["resourceSync"][0]["status"] == "CREATE_REJECTED"
    assert (
        action(
            c,
            order,
            "resource-impact",
            "safety",
            key="plan",
            **{**fields, "publicReason": "其他"},
        ).json()["code"]
        == "IDEMPOTENCY_CONFLICT"
    )


@pytest.mark.parametrize(
    "mode,hide", [("lost", False), ("wrong", True), ("pending", True)]
)
def test_recovery_without_browser_replay(flow, mode, hide):
    c, d, order = flow
    original = dict(impact="EMERGENCY_STOP", publicReason="临时停用")
    d.resource_mode = mode
    d.hide_operations = hide
    response = action(c, order, "resource-impact", "safety", key="retry", **original)
    assert response.status_code == 202
    assert response.headers["Location"] == response.json()["statusUrl"]
    assert response.json()["status"] in {"IN_FLIGHT", "RESULT_UNKNOWN"}
    assert (
        read(c, "/work-orders/" + order["workOrderId"], "alice").json()["resourceSync"][
            0
        ]["status"]
        == "CREATE_PENDING"
    )
    d.resource_mode = "ok"
    deadline = monotonic() + 9
    while monotonic() < deadline:
        state = read(c, "/operations/retry", "safety").json()["status"]
        if state == "SUCCEEDED":
            break
        sleep(0.15)
    assert state == "SUCCEEDED"
    final = action(c, order, "resource-impact", "safety", key="retry", **original)
    assert (
        final.status_code == 200
        and final.json()["resourceSync"][0]["status"] == "ACTIVE"
    )
    assert len(d.resources) == 1
    assert all(call == d.calls[0] for call in d.calls)
    if hide:
        assert len(d.calls) >= 2


@pytest.mark.parametrize("d11_fact", ["backdated", "missing"])
def test_emergency_reconciliation_preserves_four_times(
    service_env, monkeypatch, d11_fact
):
    asgi, d, path = service_env
    d.scopes["safety"] = (["M3_RESOURCE_CONTROL"], ["101"])
    now = datetime.now(CAMPUS_TIME)
    discovered = (now - timedelta(hours=1)).isoformat()
    d.clock = (now + timedelta(minutes=2)).isoformat()
    delivery_clock = 1000
    monkeypatch.setattr(impact, "time", lambda: delivery_clock)
    d.resource_mode = "lost"
    with closing(TestClient(asgi)) as c:
        created = write(c, "/work-orders", "alice", REPORT)
        assert created.status_code == 201
        order = created.json()

        def confirm(**extra):
            return action(
                c,
                order,
                "resource-impact",
                "safety",
                key="four-times",
                impact="EMERGENCY_STOP",
                publicReason="绝缘检修",
                discoveredAt=discovered,
                **extra,
            )

        assert confirm(effectiveAt=discovered).status_code == 422
        assert not d.calls
        assert confirm().status_code == 202
        ((_, d_key, payload),) = d.calls
        original = d.resources[d_key]
        restriction = original["restrictionId"]
        # D10 retains its original receipt even if the current D11 fact disagrees or is missing.
        d.resource_mode = "ok"
        d.restriction_reads[restriction] = (
            {**original, "effectiveAt": discovered} if d11_fact == "backdated" else None
        )
        delivery_clock += 3
        unresolved = confirm()
        assert unresolved.status_code == 202
        assert unresolved.json()["status"] == "RESULT_UNKNOWN"
        assert (
            read(c, "/operations/four-times", "safety").json()["status"]
            == "RESULT_UNKNOWN"
        )
        current = read(c, "/work-orders/" + order["workOrderId"], "alice").json()
        assert current["resourceSync"][0]["status"] == "CREATE_PENDING"
        del d.restriction_reads[restriction]
        delivery_clock += 3
        assert confirm().json()["resourceSync"][0]["status"] == "ACTIVE"
        assert (
            read(c, "/operations/four-times", "safety").json()["status"] == "SUCCEEDED"
        )
        assert len(d.calls) == 1

    with closing(sqlite3.connect(path)) as db:
        saved_discovery, confirmation, request, result = db.execute(
            "SELECT discovered_at, confirmed_at, request_body, d_result "
            "FROM m3_resource_operations WHERE d_request=?",
            (d_key,),
        ).fetchone()
    assert saved_discovery == discovered
    assert json.loads(request)["effectiveAt"] == payload["effectiveAt"] == confirmation
    fact = json.loads(result)
    assert fact["createdAt"] == d.clock and fact["effectiveAt"] == confirmation
    assert (
        datetime.fromisoformat(discovered)
        < datetime.fromisoformat(confirmation)
        < datetime.fromisoformat(d.clock)
    )


def test_concurrent_impact_retries(flow):
    c, d, order = flow

    def confirm(_):
        return action(
            c,
            order,
            "resource-impact",
            "safety",
            key="same",
            impact="NOTICE_ONLY",
            publicReason="照明检修",
        )

    with ThreadPoolExecutor(max_workers=4) as pool:
        replies = list(pool.map(confirm, range(8)))
    assert all(r.status_code in {200, 202} for r in replies)
    assert (
        confirm(None).status_code == 200 and len(d.resources) == 1 and len(d.calls) == 1
    )


def test_restart_reconciles_old_notice_without_overwriting_new_stop(service_env):
    asgi, d, _ = service_env
    d.scopes["safety"] = (["M3_RESOURCE_CONTROL"], ["101"])
    with TestClient(asgi) as first:
        order = write(first, "/work-orders", "alice", REPORT).json()
        d.resource_mode = "lost"
        pending = action(
            first,
            order,
            "resource-impact",
            "safety",
            key="old",
            impact="NOTICE_ONLY",
            publicReason="等待检修",
        )
        assert pending.status_code == 202
        order = read(first, "/work-orders/" + order["workOrderId"], "alice").json()
        d.resource_mode = "ok"
        current = action(
            first,
            order,
            "resource-impact",
            "safety",
            key="new",
            impact="EMERGENCY_STOP",
            publicReason="发现安全隐患",
        )
        assert current.status_code == 200 and len(d.calls) == 2
        stop_id = current.json()["resourceSync"][1]["restrictionId"]
    # A fresh application lifespan reopens the same durable DB; no submission is replayed by a user.
    with TestClient(asgi) as restarted:
        deadline = monotonic() + 9
        while monotonic() < deadline:
            if (
                read(restarted, "/operations/old", "safety").json()["status"]
                == "SUCCEEDED"
            ):
                break
            sleep(0.15)
        current = read(
            restarted, "/work-orders/" + order["workOrderId"], "alice"
        ).json()
        old, new = current["resourceSync"]
        assert old["status"] == "NONE" and old["operation"]["status"] == "SUCCEEDED"
        assert new["status"] == "ACTIVE" and new["restrictionId"] == stop_id
        assert current["impact"] == "EMERGENCY_STOP" and len(d.resources) == 2


def test_cross_actor_request_id_visibility(flow):
    c, _, order = flow
    other = write(c, "/work-orders", "bob", REPORT, "new")
    assert other.status_code == 201
    assert (
        read(c, "/operations/new", "alice").json()["resultId"] == order["workOrderId"]
    )
    assert (
        read(c, "/operations/new", "bob").json()["resultId"]
        == other.json()["workOrderId"]
    )
    assert read(c, "/operations/new", "manager").status_code == 409
    assert read(c, "/operations/new", "outside").status_code == 404
