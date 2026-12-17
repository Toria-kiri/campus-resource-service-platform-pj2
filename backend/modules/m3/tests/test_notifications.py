"""M3-FLOW / D18. Run the mail worker explicitly to control delivery order."""

import json
from contextlib import closing

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.modules.m3 import notifications
from backend.modules.m3.store import Store, migrate
from backend.modules.m3.tests.test_impact import REPORT, action, write
from backend.modules.m3.tests.test_repair import accept, assigned, finished, ok, staff


@pytest.fixture
def repairs(service_env):
    app, d, path = service_env
    staff(d)
    client = TestClient(app)  # No lifespan threads; exercise send_next directly.
    with closing(client):
        yield client, Store(path)


def records(store):
    with closing(store.connect()) as db:
        return db.execute(
            """SELECT event,recipient,state,attempts,notification_id
               FROM m3_repair_mail ORDER BY rowid"""
        ).fetchall()


def receipt(request, status="DELIVERED"):
    body = json.loads(request.content)
    assert request.url.path == "/service/v1/d/notifications"
    assert request.headers["Authorization"] == "Bearer test-service"
    assert request.headers["Idempotency-Key"] == body["eventKey"]
    assert body["businessModule"] == "M3"
    assert REPORT["description"] not in request.content.decode()
    assert REPORT["title"] not in request.content.decode()
    stamp = "2026-12-17T08:00:00+08:00"
    channel = "ACCEPTED" if status == "DELIVERED" else status
    return httpx.Response(
        201,
        json={
            "eventKey": body["eventKey"],
            "notificationId": "receipt-" + body["eventKey"],
            "status": status,
            "updatedAt": stamp,
            "channels": [
                dict(channel="EMAIL", status=channel, attempts=1, updatedAt=stamp)
            ],
        },
    )


def send(store, transport=receipt):
    with httpx.Client(
        base_url="http://d.test", transport=httpx.MockTransport(transport)
    ) as http:
        return notifications.send_next(store, http, "test-service")


def test_reassignment_suppresses_superseded_worker_and_replay(repairs):
    c, store = repairs
    order = assigned(c)

    def reassign():
        return ok(
            action(
                c,
                order,
                "assignments",
                "dispatch",
                key="change",
                workerId="second",
                reason="换班",
            )
        )

    changed = reassign()
    assert reassign() == changed
    migrate(store.path)
    assert len(records(store)) == 2
    captured = []

    def deliver(request):
        captured.append(json.loads(request.content))
        return receipt(request)

    send(store, deliver)
    send(store, deliver)
    assert [r[:3] for r in records(store)] == [
        ("ASSIGN", "worker", "SKIPPED"),
        ("ASSIGN", "second", "DELIVERED"),
    ]
    assert [(b["recipientId"], b["kind"]) for b in captured] == [
        ("second", "REPAIR_ASSIGNED")
    ]


def test_return_suppresses_previous_round_and_failure_does_not_block_closure(repairs):
    c, store = repairs
    done = finished(c)
    rework = ok(accept(c, done, decision="RETURN", reason="现场还存在闪烁问题"))

    def rejected(request):
        assert "闪烁问题" not in request.content.decode()
        return receipt(request, "FAILED")

    for _ in range(4):
        send(store, rejected)
    rows = records(store)
    assert [row[2] for row in rows] == ["SKIPPED"] * 3 + ["FAILED"]
    assert rows[-1][:2] == ("RETURN", "worker")
    assert not send(store)
    finished_again = ok(
        action(c, rework, "finish", "worker", result="再次检查并更换灯管")
    )
    closed = ok(accept(c, finished_again, key="close"))
    assert closed["status"] == "COMPLETED"
    assert ok(accept(c, finished_again, key="close")) == closed
    assert [r[0] for r in records(store)].count("COMPLETE") == 1
    send(store)
    send(store)
    assert records(store)[-1][:3] == ("COMPLETE", "alice", "DELIVERED")


@pytest.mark.parametrize("result", ["lost", "wrong-event", "unknown"])
def test_lost_response_reuses_key_and_mismatched_receipt_never_confirms(
    repairs, result
):
    c, store = repairs
    order = write(c, "/work-orders", "alice", REPORT).json()
    rejected = ok(action(c, order, "reject", "dispatch", reason="重复报修"))
    requests = []

    def respond(request):
        assert "重复报修" not in request.content.decode()
        requests.append(request.content)
        if result == "unknown":
            return receipt(request, "DELIVERY_UNKNOWN")
        if len(requests) == 1:
            raise httpx.ReadTimeout("lost", request=request)
        if result == "wrong-event":
            return httpx.Response(
                201, json={**receipt(request).json(), "eventKey": "wrong"}
            )
        return receipt(request)

    assert send(store, respond)
    assert not send(store, respond)
    assert store.detail(rejected["workOrderId"])[1]["status"] == "REJECTED"
    if result != "unknown":
        with closing(store.connect()) as db, db:
            db.execute("UPDATE m3_repair_mail SET available_at=0")
        assert send(Store(store.path), respond)
        assert requests[0] == requests[1]
    state = "DELIVERED" if result == "lost" else "DELIVERY_UNKNOWN"
    assert records(store)[0][:4] == ("REJECT", "alice", state, len(requests))
    assert not send(store, respond)


def test_claim_survives_interruption_and_does_not_send_a_stale_assignment(repairs):
    c, store = repairs
    order = assigned(c)
    leased, ready = notifications.claim(store)
    assert ready and leased["recipient"] == "worker"
    assert not send(Store(store.path))
    ok(
        action(
            c, order, "assignments", "dispatch", workerId="second", reason="紧急换班"
        )
    )
    with closing(store.connect()) as db, db:
        db.execute("UPDATE m3_repair_mail SET available_at=0")

    def only_new(request):
        assert json.loads(request.content)["recipientId"] == "second"
        return receipt(request)

    assert send(store, only_new)
    assert send(store, only_new)
    assert [r[1:4] for r in records(store)] == [
        ("worker", "DELIVERY_UNKNOWN", 1),
        ("second", "DELIVERED", 1),
    ]
