"""D occupancy and recovery through SQLite and HTTP."""

import os
import socket
import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from threading import Barrier, Thread

import httpx
import pytest
import uvicorn
from fastapi.testclient import TestClient

from backend.modules.d.identity import provision_staff
from backend.modules.d.main import app
from backend.modules.d.tests.test_identity import login, mutate
from backend.runtime.delegation import reference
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


ROOT = "/service/v1/d"
CLAIMS = ROOT + "/claims"
OPS = ROOT + "/operations"


def headers(module, key=None):
    result = {"Authorization": "Bearer fixture-" + module}
    if key:
        result["Idempotency-Key"] = key
    return result


def student(client, monkeypatch, name="student"):
    monkeypatch.setenv("M1_D_SERVICE_TOKEN", "fixture-M1")
    result = mutate(
        client,
        "POST",
        "/api/v1/d/accounts/students",
        {
            "studentNumber": name,
            "password": "fixture-password",
            "email": name + "@example.test",
        },
        "register-" + name,
    )
    uid = result.json()["userId"]
    token = login(client, name, "login-" + name)
    client.student_identity = (uid, token)
    return uid, token


def payload(user, source_id, seat_id="10101", start=9, end=10, whole=False):
    uid, token = user
    room = seat_id[:3]
    module, action = ("M2", "M2_APPROVE_L2") if whole else ("M1", "M1_RESERVE")
    body = dict(
        source=dict(module=module, businessId=source_id, resourceKey=source_id),
        roomId=room,
        startAt=f"2030-01-01T{start:02}:00:00+08:00",
        endAt=f"2030-01-01T{end:02}:00:00+08:00",
        delegation=dict(
            actorId=uid, authorizationRef=reference(token, module, uid, action, room)
        ),
    )
    if whole:
        body.update(kind="WHOLE_ROOM", confirmBefore="2029-12-31T22:00:00+08:00")
    else:
        body.update(kind="PERSONAL", subjectId=uid, seatId=seat_id)
    return body


def send(client, body, key):
    return client.post(
        CLAIMS, headers=headers(body["source"]["module"], key), json=body
    )


def claim(client, source_id, seat_id="10101", start=9, end=10):
    return send(
        client,
        payload(client.student_identity, source_id, seat_id, start, end),
        source_id,
    )


@pytest.fixture
def live(monkeypatch, tmp_path):
    path = tmp_path / "live.db"
    monkeypatch.setenv("CAMPUS_ENV", "test")
    monkeypatch.setenv("D_DB_PATH", str(path))
    monkeypatch.setenv("M2_D_SERVICE_TOKEN", "fixture-M2")
    migrate(path)
    seed(path)
    with network() as http:
        student(http, monkeypatch)
        yield http, path


def test_claim_replay_conflict_and_release(live):
    http, _ = live
    data = payload(http.student_identity, "a")
    check = http.post(
        ROOT + "/authorization-checks",
        headers=headers("M1", "verify"),
        json={
            "action": "M1_RESERVE",
            "roomId": "101",
            "delegation": data["delegation"],
        },
    )
    assert check.json()["allowed"] is True
    assert (
        http.post(CLAIMS, json=data, headers={"Idempotency-Key": "a"}).status_code
        == 401
    )
    assert http.post(CLAIMS, json=data, headers=headers("M2", "a")).status_code == 403
    assert send(http, data | {"subjectId": "forged"}, "a").status_code == 403
    assert (
        send(
            http,
            data | {"delegation": data["delegation"] | {"authorizationRef": "invalid"}},
            "a",
        ).status_code
        == 403
    )
    result = send(http, data, "a")
    assert result.status_code == 201, result.text
    value = result.json()
    assert send(http, data, "a").json() == value
    assert send(http, data | {"seatId": "10102"}, "a").status_code == 409
    assert claim(http, "cross", "10201").status_code == 409
    assert claim(http, "next", start=10, end=11).status_code == 201
    url = CLAIMS + "/" + value["claimId"]
    assert http.get(url, headers=headers("M2")).status_code == 404
    assert http.get(OPS + "/a", headers=headers("M2")).status_code == 404
    assert http.get(url, headers=headers("M1")).json() == value
    release = dict(
        source=data["source"],
        expectedRevision=1,
        releaseFrom="2030-01-01T09:20:00+08:00",
        reasonCode="END",
    )

    def update(key, **changes):
        return http.post(
            url + "/release", headers=headers("M1", key), json=release | changes
        )

    assert (
        update("wrong", source=data["source"] | {"businessId": "other"}).status_code
        == 403
    )
    cut = update("cut").json()
    assert cut["effectiveEndAt"] == release["releaseFrom"] and cut["revision"] == 2
    assert cut["plannedEndAt"] == data["endAt"]
    assert update("cut").json() == cut
    assert update("stale").status_code == 409
    assert (
        update("clear", expectedRevision=2, releaseFrom=data["startAt"]).json()[
            "status"
        ]
        == "RELEASED"
    )
    assert (
        http.get(OPS + "/clear", headers=headers("M1")).json()["resultId"]
        == value["claimId"]
    )
    assert claim(http, "new").status_code == 201


def race(*calls):
    ready = Barrier(len(calls))

    def run(fn):
        ready.wait(timeout=5)
        return fn()

    with ThreadPoolExecutor(len(calls)) as pool:
        return list(pool.map(run, calls))


def test_students_race(live, monkeypatch):
    http, _ = live
    first = http.student_identity
    second = student(http, monkeypatch, "second")
    for i, (user, seat) in enumerate([(second, "10101"), (first, "10201")]):
        a, b = f"a{i}", f"b{i}"
        results = race(
            lambda: send(http, payload(first, a, start=9 + i, end=10 + i), a),
            lambda: send(http, payload(user, b, seat, start=9 + i, end=10 + i), b),
        )
        assert sorted(r.status_code for r in results) == [201, 409]


def test_whole_room_conflicts_with_personal_claim(live):
    http, path = live
    provision_staff(
        path,
        "admin",
        "fixture-password",
        "admin@example.test",
        "Admin",
        administrator=True,
    )
    admin = login(http, "admin", "admin-login")
    reviewer = provision_staff(
        path, "review", "fixture-password", "review@example.test", "Reviewer"
    )
    token = login(http, "review", "review-login")
    whole = payload((reviewer, token), "whole", "20201", whole=True)
    assert send(http, whole, "w").status_code == 403
    assert (
        mutate(
            http,
            "PUT",
            "/api/v1/d/grants/review",
            dict(
                subjectId=reviewer,
                roomIds=["202"],
                permissions=["M2_APPROVE_L2"],
                expectedVersion=0,
                reason="review",
            ),
            "grant",
            admin,
        ).status_code
        == 200
    )
    assert (
        send(http, whole | {"confirmBefore": whole["startAt"]}, "wrong").status_code
        == 422
    )
    early = whole | dict(
        startAt="2020-01-01T09:00:00+08:00",
        endAt="2020-01-01T10:00:00+08:00",
        confirmBefore="2019-12-31T22:00:00+08:00",
    )
    assert send(http, early, "expired").json()["code"] == "APPROVAL_EXPIRED"
    results = race(lambda: send(http, whole, "w"), lambda: claim(http, "p", "20202"))
    assert sorted(r.status_code for r in results) == [201, 409]
    adjacent = payload((reviewer, token), "later", "20201", 10, 11, True)
    assert send(http, adjacent, "later").json()["confirmedAt"]
    assert claim(http, "blocked", "20203", 10, 11).status_code == 409


def test_claims_over_real_loopback_http(live):
    http, _ = live
    data = payload(http.student_identity, "late")

    def seal(key="seal"):
        return http.post(
            OPS + "/late/close",
            headers=headers("M1", key),
            json=dict(source=data["source"], reason="timeout"),
        )

    assert http.get(OPS + "/late", headers=headers("M1")).status_code == 404
    assert seal().json()["creationFenced"]
    assert seal().json()["resourceCleared"]
    assert send(http, data, "late").status_code == 409
    assert send(http, data, "changed").status_code == 409
    assert (
        http.get(OPS + "/late", headers=headers("M1")).json()["status"] == "CANCELLED"
    )
    data = payload(http.student_identity, "race")
    results = race(
        lambda: send(http, data, "race"),
        lambda: http.post(
            OPS + "/race/close",
            headers=headers("M1", "close2"),
            json=dict(source=data["source"], reason="cancel"),
        ),
    )
    assert results[0].status_code in (201, 409)
    assert results[1].json()["resourceCleared"]
    assert send(http, data, "race").status_code == 409
    assert claim(http, "after").status_code == 201


def test_restart_recovery(monkeypatch, tmp_path):
    path = tmp_path / "restart.db"
    monkeypatch.setenv("D_DB_PATH", str(path))
    monkeypatch.setenv("CAMPUS_ENV", "test")
    migrate(path)
    seed(path)
    with network() as http:
        data = payload(student(http, monkeypatch), "lost")
        assert send(http, data, "lost").status_code == 201
    with network() as http:
        op = http.get(OPS + "/lost", headers=headers("M1")).json()
        assert op["status"] == "SUCCEEDED" and op["source"] == data["source"]
        assert send(http, data, "lost").json()["claimId"] == op["resultId"]
        assert http.post(
            OPS + "/lost/close",
            headers=headers("M1", "close"),
            json=dict(source=data["source"], reason="timeout"),
        ).json()["resourceCleared"]
        assert (
            http.get(CLAIMS + "/" + op["resultId"], headers=headers("M1")).json()[
                "status"
            ]
            == "RELEASED"
        )


def test_rejected_request_is_final_and_failed_receipt_rolls_back(live):
    http, path = live
    data = payload(http.student_identity, "original")
    with sqlite3.connect(path) as db:
        db.execute(
            "CREATE TRIGGER fail BEFORE INSERT ON d_resource_requests BEGIN SELECT RAISE(ABORT,'failed'); END"
        )
        assert send(http, data, "original").status_code == 503
        assert db.execute("SELECT count(*) FROM d_claims").fetchone()[0] == 0
        db.execute("DROP TRIGGER fail")
    assert send(http, data, "original").status_code == 201
    assert claim(http, "rejected").status_code == 409
    assert (
        http.get(OPS + "/rejected", headers=headers("M1")).json()["status"] == "FAILED"
    )
    assert (
        http.post(
            OPS + "/original/close",
            headers=headers("M1", "closed"),
            json=dict(source=data["source"], reason="timeout"),
        ).status_code
        == 200
    )
    assert claim(http, "rejected").status_code == 409
    assert claim(http, "fresh").status_code == 201


def test_http_timeout_while_writer_is_busy(live):
    http, path = live
    data = payload(http.student_identity, "timeout")
    with sqlite3.connect(path) as writer:
        writer.execute("BEGIN IMMEDIATE")
        with pytest.raises(httpx.ReadTimeout):
            http.post(
                CLAIMS,
                headers=headers("M1", "timeout"),
                json=data,
                timeout=httpx.Timeout(5, read=0.15),
            )
    result = send(http, data, "timeout")
    assert result.status_code == 201
    receipt = http.get(OPS + "/timeout", headers=headers("M1")).json()
    assert receipt["resultId"] == result.json()["claimId"]
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT count(*) FROM d_claims").fetchone() == (1,)
