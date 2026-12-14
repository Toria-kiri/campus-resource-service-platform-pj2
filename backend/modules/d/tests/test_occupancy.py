"""D07-D09 occupancy behavior against the real SQLite database."""

import os
import socket
import sqlite3
import time
from contextlib import contextmanager
from threading import Thread

import httpx
import pytest
import uvicorn
from fastapi.testclient import TestClient

from backend.modules.d.main import app
from database.migrate import migrate
from database.seed_demo import seed


@pytest.fixture
def client(monkeypatch, tmp_path):
    path = tmp_path / "occupancy.sqlite3"
    for key in list(os.environ):
        if key == "CAMPUS_ENV" or key.endswith(("_DB_PATH", "_BASE_URL")):
            monkeypatch.delenv(key)
    monkeypatch.setenv("CAMPUS_ENV", "test")
    monkeypatch.setenv("D_DB_PATH", str(path))
    migrate(path)
    seed(path)
    with TestClient(app) as test_client:
        yield test_client


def claim(client, source_id, *, kind="PERSONAL", seat_id="10101", key=None):
    return client.post(
        "/service/v1/d/claims",
        headers={"Idempotency-Key": key or source_id},
        json={
            "sourceModule": "M1",
            "sourceId": source_id,
            "kind": kind,
            "roomId": "101",
            "seatId": seat_id if kind == "PERSONAL" else None,
            "startsAt": "2030-01-01T09:00:00+08:00",
            "endsAt": "2030-01-01T10:00:00+08:00",
        },
    )


def test_claim_replay_conflict_and_release(client):
    first = claim(client, "reservation-1")
    assert first.status_code == 201
    claim_id = first.json()["claimId"]
    replay = claim(client, "reservation-1")
    assert replay.status_code == 201
    assert replay.json()["claimId"] == claim_id
    conflict = claim(client, "reservation-2")
    assert conflict.status_code == 409

    fetched = client.get(f"/service/v1/d/claims/{claim_id}")
    assert fetched.status_code == 200
    assert fetched.json()["claimId"] == claim_id

    released = client.post(
        f"/service/v1/d/claims/{claim_id}/release",
        headers={"Idempotency-Key": "release-1"},
        json={},
    )
    assert released.status_code == 200
    assert released.json()["status"] == "RELEASED"
    after_release = claim(client, "reservation-2")
    assert after_release.status_code == 201


def test_whole_room_conflicts_with_personal_claim(client):
    personal = claim(client, "reservation-personal", seat_id="10102")
    assert personal.status_code == 201
    whole = claim(client, "application-1", kind="WHOLE_ROOM", key="whole-1")
    assert whole.status_code == 409


def test_database_contains_only_canonical_occupancy_tables(client):
    path = client.app.state.settings.d_database
    with sqlite3.connect(path) as db:
        tables = {
            row[0]
            for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
    assert "d_claims" in tables
    assert "d_claim_operations" in tables
    assert "d_resource_claims" not in tables
    assert "d_resource_operations" not in tables


@contextmanager
def network():
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
        server = uvicorn.Server(
            uvicorn.Config(app, log_level="error", access_log=False)
        )
        worker = Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        worker.start()
        try:
            deadline = time.monotonic() + 10
            while not server.started:
                assert worker.is_alive() and time.monotonic() < deadline
                time.sleep(0.02)
            with httpx.Client(
                base_url=f"http://127.0.0.1:{port}", timeout=5, trust_env=False
            ) as http_client:
                yield http_client
        finally:
            server.should_exit = True
            worker.join(timeout=10)


def test_claims_over_real_loopback_http(monkeypatch, tmp_path):
    path = tmp_path / "occupancy-http.sqlite3"
    monkeypatch.setenv("CAMPUS_ENV", "test")
    monkeypatch.setenv("D_DB_PATH", str(path))
    migrate(path)
    seed(path)
    with network() as http_client:
        response = http_client.post(
            "/service/v1/d/claims",
            headers={"Idempotency-Key": "http-claim-1"},
            json={
                "sourceModule": "M1",
                "sourceId": "http-reservation-1",
                "kind": "PERSONAL",
                "roomId": "101",
                "seatId": "10103",
                "startsAt": "2030-01-01T09:00:00+08:00",
                "endsAt": "2030-01-01T10:00:00+08:00",
            },
        )
        assert response.status_code == 201
        claim_id = response.json()["claimId"]
        fetched = http_client.get(f"/service/v1/d/claims/{claim_id}")
        assert fetched.status_code == 200
        assert fetched.json()["claimId"] == claim_id
