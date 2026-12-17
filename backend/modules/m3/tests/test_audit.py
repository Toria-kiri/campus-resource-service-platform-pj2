"""M3-R24: exercise the real outbox without starting background threads."""

import json
import sqlite3
from contextlib import closing

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.modules.m3 import audit
from backend.modules.m3.store import Store, migrate
from backend.modules.m3.tests.test_dispatch import REPORT
from backend.modules.m3.tests.test_impact import write


def snapshot(store):
    with closing(store.connect()) as db:
        return db.execute(
            "SELECT state,attempts,audit_id,last_status FROM m3_public_audit"
        ).fetchall()


def test_audit_retry_after_restart_and_wrong_receipt(service_env):
    app, _, path = service_env
    with closing(TestClient(app)) as client:
        order = write(client, "/work-orders", "alice", REPORT).json()
    store = Store(path)
    assert snapshot(store) == [("PENDING", 0, None, None)]
    calls = []

    def respond(request):
        assert request.url.path == "/service/v1/d/audit-events"
        assert request.headers["authorization"] == "Bearer demo-service"
        body = json.loads(request.content)
        assert body["businessId"] == order["workOrderId"]
        assert REPORT["description"] not in request.content.decode()
        calls.append((request.headers["idempotency-key"], body))
        # Network I/O must not retain a write lock.
        with closing(sqlite3.connect(path, timeout=0)) as db:
            db.execute("BEGIN IMMEDIATE")
        if len(calls) == 1:
            raise httpx.ReadTimeout("lost receipt")
        receipt = {
            k: body[k] for k in ("action", "businessId", "businessModule", "occurredAt")
        }
        if len(calls) == 2:
            receipt.update(businessId="another-order")
        return httpx.Response(
            201, json=dict(receipt, auditId="ack", recordedAt="2026-12-17T02:00:00Z")
        )

    with httpx.Client(
        base_url="http://d.test", transport=httpx.MockTransport(respond)
    ) as http:
        assert audit.send_next(store, http, "demo-service")
        assert not audit.send_next(store, http, "demo-service")
        assert snapshot(store) == [("PENDING", 1, None, None)]
        migrate(path)
        store = Store(path)
        for _ in range(2):
            with closing(store.connect()) as db, db:
                db.execute("UPDATE m3_public_audit SET available_at=0")
            assert audit.send_next(store, http, "demo-service")
            if len(calls) == 2:
                assert snapshot(store) == [("PENDING", 2, None, 201)]
        assert not audit.send_next(store, http, "demo-service")
    assert calls[0] == calls[1] == calls[2]
    assert snapshot(store) == [("RECORDED", 3, "ack", 201)]


def test_audit_enqueue_failure_rolls_back_intake(service_env):
    app, _, path = service_env
    store = Store(path)
    with closing(store.connect()) as db, db:
        db.execute(
            "CREATE TRIGGER fail_audit BEFORE INSERT ON m3_public_audit BEGIN SELECT RAISE(ABORT,'failed'); END"
        )
    with closing(TestClient(app, raise_server_exceptions=False)) as client:
        result = write(client, "/work-orders", "alice", REPORT)
        assert result.status_code == 503
        assert result.json()["code"] == "DEPENDENCY_UNAVAILABLE"
    with closing(store.connect()) as db:
        for table in ("m3_work_orders", "m3_request_receipts", "m3_public_audit"):
            assert db.execute("SELECT count(*) FROM " + table).fetchone()[0] == 0


@pytest.mark.parametrize("status", [403, 409, 422])
def test_audit_refusal_stops_automatic_retry(service_env, status):
    app, _, path = service_env
    with closing(TestClient(app)) as client:
        assert write(client, "/work-orders", "alice", REPORT).status_code == 201
    store = Store(path)
    with httpx.Client(
        base_url="http://d.test",
        transport=httpx.MockTransport(lambda _: httpx.Response(status)),
    ) as http:
        assert audit.send_next(store, http, "demo-service")
        assert not audit.send_next(store, http, "demo-service")
    assert snapshot(store) == [("FAILED", 1, None, status)]
