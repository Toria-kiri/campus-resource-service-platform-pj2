"""M1 + D real HTTP on loopback, with separate SQLite files."""

import socket
import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime, timedelta
from threading import Thread

import httpx
import pytest
import uvicorn

from backend.modules.d.main import app as directory
from backend.modules.d.tests.test_occupancy import student
from backend.modules.m1 import reservations as rules
from backend.modules.m1.main import app
from backend.modules.m1.migrate import migrate
from database.migrate import migrate as migrate_d
from database.seed_demo import seed


@contextmanager
def network(app, bound=None):
    with bound or socket.socket() as listener:
        if bound is None:
            listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
        server = uvicorn.Server(
            uvicorn.Config(app, log_level="error", access_log=False)
        )
        worker = Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        worker.start()
        try:
            limit = time.monotonic() + 10
            while not server.started:
                assert worker.is_alive() and time.monotonic() < limit, "服务未启动"
                time.sleep(0.02)
            with httpx.Client(
                base_url=f"http://127.0.0.1:{port}", timeout=5, trust_env=False
            ) as client:
                yield client
        finally:
            server.should_exit = True
            worker.join(timeout=10)
            assert not worker.is_alive(), "回环服务未停止"


def eventually(read, wanted):
    deadline = time.monotonic() + 8
    while True:
        response = read()
        assert response.status_code == 200, response.text
        result = response.json()
        if result["status"] == wanted:
            return result
        assert time.monotonic() < deadline, result
        time.sleep(0.04)


ROOT = "/api/v1/m1"
BOOK = ROOT + "/reservations"
START = datetime(2035, 1, 2, 9, tzinfo=rules.CAMPUS)


def body(seat="10101", hour=9, length=1):
    start = START.replace(hour=hour)
    return dict(
        roomId=seat[:3],
        seatId=seat,
        startAt=start.isoformat(),
        endAt=(start + timedelta(hours=length)).isoformat(),
    )


def auth(token):
    return {"Authorization": "Bearer " + token}


def book(client, token, key, data):
    return client.post(BOOK, json=data, headers=auth(token) | {"Idempotency-Key": key})


@pytest.fixture
def setup(tmp_path, monkeypatch, request):
    path = tmp_path / "m1.db"
    dpath = tmp_path / "d.db"
    monkeypatch.setenv("CAMPUS_ENV", "test")
    monkeypatch.setenv("M1_DB_PATH", str(path))
    monkeypatch.setenv("D_DB_PATH", str(dpath))
    monkeypatch.setattr(rules, "now", lambda: START - timedelta(hours=11))
    migrate_d(dpath)
    seed(dpath)
    assert migrate(path)
    assert not migrate(path)
    with network(getattr(request, "param", directory)) as d:
        monkeypatch.setenv("D_BASE_URL", str(d.base_url).rstrip("/"))
        _, a = student(d, monkeypatch, "alice")
        _, b = student(d, monkeypatch, "bob")
        yield path, a, b


def test_queries_create_replay_and_privacy(setup, monkeypatch):
    path, a, b = setup
    with network(app) as client:

        def get(url, **params):
            response = client.get(ROOT + url, params=params, headers=auth(a))
            assert response.status_code == 200, response.text
            return response.json()

        assert client.get(ROOT + "/rooms").status_code == 401
        rooms = get("/rooms")["items"]
        assert len(rooms) == 9
        assert not get("/rooms", building="missing")["items"]
        assert len(get("/rooms/101/seats", hasSocket="false", size=100)["items"]) == 30
        assert len(get("/rooms/101/seats", hasSocket="true", size=100)["items"]) == 20
        assert get("/availability", **body())["available"]
        result = book(client, a, "original", body())
        assert result.status_code == 201, result.text
        rid = result.json()["reservationId"]
        assert book(client, a, "original", body()).json() == result.json()
        assert book(client, a, "original", body("10102")).status_code == 409
        assert book(client, b, "other", body()).status_code == 409
        assert book(client, a, "cross", body("10201")).status_code == 409
        snap = get("/availability", **body())
        assert (
            not snap["available"]
            and rid not in str(snap)
            and "subjectId" not in str(snap)
        )
        assert book(client, a, "next", body(hour=10, length=4)).status_code == 201
        assert get("/reservations/my", size=1)["hasMore"]
        assert get("/reservations/my", page=2, size=1, status="RESERVED")["items"] == [
            result.json()
        ]
        assert not get("/reservations/my", dateFrom="2035-01-03")["items"]
        assert get("/reservations/" + rid) == result.json()
        assert get("/operations/original")["resultId"] == rid
        for url in [BOOK + "/" + rid, ROOT + "/operations/original"]:
            assert client.get(url, headers=auth(b)).status_code == 404
        assert not client.get(BOOK + "/my", headers=auth(b)).json()["items"]
        monkeypatch.setattr(
            rules, "now", lambda: START - timedelta(hours=11, seconds=1)
        )
        assert book(client, b, "early", body("10103")).status_code == 422
        monkeypatch.setattr(rules, "now", lambda: START)
        cases = [
            body("10103"),
            body(hour=10, length=5),
            body(hour=21, length=2),
            body(hour=10) | {"roomId": "102"},
            body(hour=10) | {"subjectId": "alice"},
            body(hour=10) | {"startAt": "2035-01-02T10:01:00+08:00"},
        ]
        for i, data in enumerate(cases):
            assert book(client, a, "bad" + str(i), data).status_code == 422
    assert not migrate(path)


def test_race_and_overdue_eligibility(setup, monkeypatch):
    _, a, b = setup
    with network(app) as client, ThreadPoolExecutor(2) as workers:
        results = list(
            workers.map(lambda token: book(client, token, "race", body()), [a, b])
        )
        assert sorted(r.status_code for r in results) == [201, 409]
        winner = (a, b)[0 if results[0].status_code == 201 else 1]
        for h in (10, 11):
            assert book(client, winner, str(h), body(hour=h)).status_code == 201
        monkeypatch.setattr(rules, "now", lambda: START.replace(hour=11, minute=15))
        assert book(client, winner, "late", body(hour=13)).status_code == 403


def test_recover_after_failed_save_and_restart(setup):
    path, a, _ = setup
    with sqlite3.connect(path) as db:
        db.execute("""CREATE TRIGGER fault BEFORE INSERT ON m1_reservations
        BEGIN SELECT RAISE(ABORT,'fault'); END""")
    with network(app) as client:
        result = book(client, a, "lost", body())
        assert result.status_code == 202, result.text
        url = result.headers["Location"]
        assert result.json()["status"] == "RESULT_UNKNOWN"
        assert not client.get(BOOK + "/my", headers=auth(a)).json()["items"]
    with sqlite3.connect(path) as db:
        db.execute("DROP TRIGGER fault")
    with network(app) as client:
        op = eventually(lambda: client.get(url, headers=auth(a)), "SUCCEEDED")
        assert book(client, a, "lost", body()).json()["reservationId"] == op["resultId"]
        assert len(client.get(BOOK + "/my", headers=auth(a)).json()["items"]) == 1


async def outage(scope, receive, send):
    """Drop only D07 replies. For seat 02 simulate failure before D receives it."""
    if scope["type"] != "http" or scope["path"] != "/service/v1/d/claims":
        return await directory(scope, receive, send)
    from starlette.requests import Request
    from starlette.responses import Response

    request = Request(scope, receive)
    data = await request.json()
    if data["seatId"] == "10101":

        async def discard(message):
            pass

        await directory(scope, replay_body(await request.body()), discard)
    await Response(status_code=503)(scope, receive, send)


def replay_body(body_bytes):
    sent = False

    async def read():
        nonlocal sent
        if sent:
            import asyncio

            await asyncio.Event().wait()
        sent = True
        return dict(type="http.request", body=body_bytes, more_body=False)

    return read


@pytest.mark.parametrize("setup", [outage], indirect=True)
def test_unknown_result_and_fencing(setup):
    path, a, b = setup
    with network(app) as client:
        lost = book(client, a, "lost", body())
        missing = book(client, b, "missing", body("10102"))
        assert lost.status_code == missing.status_code == 202
        eventually(
            lambda: client.get(lost.headers["Location"], headers=auth(a)), "SUCCEEDED"
        )
        eventually(
            lambda: client.get(missing.headers["Location"], headers=auth(b)), "FAILED"
        )
        assert book(client, b, "missing", body("10102")).status_code == 409
        assert book(client, a, "lost", body()).status_code == 201
        with sqlite3.connect(path) as db:
            key = db.execute(
                "SELECT create_id FROM m1_requests WHERE request_id='missing'"
            ).fetchone()[0]
        import os

        result = httpx.get(
            os.environ["D_BASE_URL"] + "/service/v1/d/operations/" + key,
            headers=auth("fixture-M1"),
            trust_env=False,
        )
        assert result.json()["status"] == "CANCELLED"


def test_changed_policy_only_applies_to_new_requests(setup):
    import os
    from pathlib import Path

    from backend.modules.d.identity import provision_staff
    from backend.modules.d.tests.test_identity import login, mutate

    _, a, _ = setup
    path = Path(os.environ["D_DB_PATH"])
    for name in ("admin", "manager"):
        subject = provision_staff(
            path,
            name,
            "fixture-password",
            name + "@example.test",
            name,
            administrator=name == "admin",
        )
    with (
        network(app) as client,
        httpx.Client(base_url=os.environ["D_BASE_URL"], trust_env=False) as d,
    ):
        original = book(client, a, "before", body(length=3))
        assert original.status_code == 201
        admin = login(d, "admin", "login-admin")
        manager = login(d, "manager", "login-manager")
        rooms = client.get(ROOT + "/rooms", headers=auth(a)).json()["items"]
        grant = mutate(
            d,
            "PUT",
            "/api/v1/d/grants/manage",
            dict(
                subjectId=subject,
                expectedVersion=0,
                permissions=["ROOM_MANAGE"],
                roomIds=[room["roomId"] for room in rooms],
                reason="test",
            ),
            "grant",
            admin,
        )
        assert grant.status_code == 200
        policy = "/api/v1/d/reservation-policy"
        version = d.get(policy, headers=auth(a)).json()["version"]
        result = mutate(
            d,
            "PUT",
            policy,
            dict(maxHours=1, expectedVersion=version, reason="test"),
            "policy",
            manager,
        )
        assert result.status_code == 200, result.text
        assert book(client, a, "before", body(length=3)).json() == original.json()
        assert book(client, a, "after", body(hour=13, length=2)).status_code == 422
        assert book(client, manager, "staff", body(hour=13)).status_code == 403
        assert book(client, a, "allowed", body(hour=13)).status_code == 201
