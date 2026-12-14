"""D06 availability tests against SQLite and the HTTP application."""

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
from backend.modules.d.query_api import QueryAccess, query_access
from database.migrate import migrate
from database.seed_demo import seed

ROOMS = frozenset({"101", "102", "103", "201", "202", "203", "301", "302", "303"})


@pytest.fixture
def client(monkeypatch, tmp_path):
    path = tmp_path / "availability.sqlite3"
    for key in list(os.environ):
        if key == "CAMPUS_ENV" or key.endswith(("_DB_PATH", "_BASE_URL")):
            monkeypatch.delenv(key)
    monkeypatch.setenv("CAMPUS_ENV", "test")
    monkeypatch.setenv("D_DB_PATH", str(path))
    migrate(path)
    seed(path)
    app.dependency_overrides[query_access] = lambda: QueryAccess(ROOMS)
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.clear()


def create_claim(path, source, seat_id, key):
    with sqlite3.connect(path) as db:
        db.execute(
            """
            INSERT INTO d_resource_claims(
                claim_id,source,kind,room_id,seat_id,subject_id,
                planned_start_at,planned_end_at,effective_start_at,
                effective_end_at,status,revision
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                key,
                source,
                "PERSONAL",
                "101",
                seat_id,
                "student-1",
                "2030-01-01T09:00:00+08:00",
                "2030-01-01T10:00:00+08:00",
                "2030-01-01T09:00:00+08:00",
                "2030-01-01T10:00:00+08:00",
                "ACTIVE",
                1,
            ),
        )
        db.commit()


def test_seat_and_room_snapshots_are_deidentified(client):
    path = client.app.state.settings.d_database
    create_claim(path, "student-private-source", "10101", "claim-1")

    seat = client.get(
        "/api/v1/d/availability",
        params={
            "roomId": "101",
            "seatId": "10101",
            "startAt": "2030-01-01T09:00:00+08:00",
            "endAt": "2030-01-01T10:00:00+08:00",
        },
    )
    assert seat.status_code == 200
    body = seat.json()
    assert body["available"] is False
    assert body["segments"][0]["kind"] == "PERSONAL"
    assert body["segments"][0]["scope"] == "SEAT"
    assert body["segments"][0]["seatId"] == "10101"
    assert "student-private-source" not in seat.text
    assert "claimId" not in seat.text

    room = client.get(
        "/api/v1/d/availability",
        params={
            "roomId": "101",
            "startAt": "2030-01-01T09:00:00+08:00",
            "endAt": "2030-01-01T10:00:00+08:00",
        },
    )
    assert room.status_code == 200
    assert room.json()["available"] is True
    assert room.json()["segments"] == []


@pytest.mark.parametrize(
    "params",
    [
        {
            "roomId": "101",
            "startAt": "2030-01-01T10:00:00+08:00",
            "endAt": "2030-01-01T09:00:00+08:00",
        },
        {
            "roomId": "101",
            "startAt": "2030-01-01T09:00:00",
            "endAt": "2030-01-01T10:00:00+08:00",
        },
        {
            "roomId": "101",
            "seatId": "10201",
            "startAt": "2030-01-01T09:00:00+08:00",
            "endAt": "2030-01-01T10:00:00+08:00",
        },
    ],
)
def test_invalid_snapshot_requests(client, params):
    response = client.get("/api/v1/d/availability", params=params)
    assert response.status_code == 422


def test_missing_room_and_database_failure(client):
    missing = client.get(
        "/api/v1/d/availability",
        params={
            "roomId": "999",
            "startAt": "2030-01-01T09:00:00+08:00",
            "endAt": "2030-01-01T10:00:00+08:00",
        },
    )
    assert missing.status_code == 422

    client.app.state.settings.d_database.unlink()
    unavailable = client.get(
        "/api/v1/d/availability",
        params={
            "roomId": "101",
            "startAt": "2030-01-01T09:00:00+08:00",
            "endAt": "2030-01-01T10:00:00+08:00",
        },
    )
    assert unavailable.status_code == 503


@contextmanager
def loopback_client():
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


def test_availability_over_real_loopback_http(monkeypatch, tmp_path):
    path = tmp_path / "availability-http.sqlite3"
    monkeypatch.setenv("CAMPUS_ENV", "test")
    monkeypatch.setenv("D_DB_PATH", str(path))
    migrate(path)
    seed(path)
    app.dependency_overrides[query_access] = lambda: QueryAccess(ROOMS)
    try:
        with loopback_client() as http_client:
            response = http_client.get(
                "/api/v1/d/availability",
                params={
                    "roomId": "101",
                    "seatId": "10101",
                    "startAt": "2030-01-01T09:00:00+08:00",
                    "endAt": "2030-01-01T10:00:00+08:00",
                },
                headers={"Authorization": "Bearer invalid"},
            )
            assert response.status_code == 200
            assert response.json()["available"] is True
    finally:
        app.dependency_overrides.clear()
