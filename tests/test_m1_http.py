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
from backend.modules.m1 import jobs
from backend.modules.m1 import reservations as rules
from backend.modules.m1.gateway import Gateway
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


def test_background_no_show_releases_and_notifies(setup, monkeypatch):
    path, a, _ = setup
    with network(app) as c:
        for hour, seat in ((9, "10101"), (10, "10102"), (11, "10103")):
            book(c, a, "late-" + str(hour), body(seat, hour=hour))
        future = book(c, a, "future", body("10104", hour=13))
        assert future.status_code == 201
        clock(monkeypatch, START.replace(hour=11, minute=15))

        class Mail:
            def __init__(self):
                self.real = Gateway()
                self.sent = []

            def call(self, path, **kwargs):
                if path == "/notifications":
                    self.sent.append(kwargs["body"])
                    return {"status": "QUEUED"}
                return self.real.call(path, **kwargs)

        jobs.sweep(path, Mail())
        with sqlite3.connect(path) as db:
            statuses = db.execute(
                "SELECT v.status FROM m1_reservations v JOIN m1_requests q "
                "USING(reservation_id) ORDER BY q.starts"
            ).fetchall()
        assert [item[0] for item in statuses] == ["NO_SHOW"] * 3 + ["SYSTEM_CANCELLED"]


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


def clock(monkeypatch, instant):
    from backend.modules.d import checkin_api

    monkeypatch.setattr(rules, "now", lambda: instant)
    monkeypatch.setattr(checkin_api, "now", lambda: instant)


def screen_codes():
    import os
    from pathlib import Path

    from backend.modules.d.identity import provision_staff
    from backend.modules.d.tests.test_identity import login, mutate

    path = Path(os.environ["D_DB_PATH"])
    for name in ("admin", "screen"):
        subject = provision_staff(
            path,
            name,
            "fixture-password",
            name + "@example.test",
            name,
            administrator=name == "admin",
        )
    with httpx.Client(base_url=os.environ["D_BASE_URL"], trust_env=False) as d:
        admin = login(d, "admin", "login-admin")
        screen = login(d, "screen", "login-screen")
        rooms = [str(floor * 100 + num) for floor in range(1, 4) for num in range(1, 4)]
        grant = mutate(
            d,
            "PUT",
            "/api/v1/d/grants/display",
            dict(
                subjectId=subject,
                expectedVersion=0,
                permissions=["ROOM_CODE_DISPLAY"],
                roomIds=rooms,
                reason="test",
            ),
            "grant",
            admin,
        )
        assert grant.status_code == 200
        return [
            d.get(f"/api/v1/d/rooms/{room}/check-in-code", headers=auth(screen)).json()[
                "code"
            ]
            for room in ("101", "102")
        ]


def command(client, token, url, action, key, version=1, **fields):
    return client.post(
        url + "/" + action,
        headers=auth(token) | {"Idempotency-Key": key},
        json=dict(expectedVersion=version, **fields),
    )


def test_cancel_deadline_owner_and_reuse(setup, monkeypatch):
    _, a, b = setup
    with network(app) as c:
        url = BOOK + "/" + book(c, a, "book", body()).json()["reservationId"]
        clock(monkeypatch, START - timedelta(minutes=15, seconds=1))
        assert command(c, b, url, "cancel", "other").status_code == 404
        assert command(c, a, url, "cancel", "book").status_code == 409
        assert command(c, a, url, "cancel", "version", 2).status_code == 409
        assert command(c, a, url, "check-in", "early", code="123456").status_code == 409
        result = command(c, a, url, "cancel", "cancel")
        assert result.status_code == 200 and result.json()["status"] == "CANCELLED"
        assert command(c, a, url, "cancel", "cancel").json() == result.json()
        assert book(c, a, "cancel", body()).status_code == 409
        new = book(c, b, "new", body())
        assert new.status_code == 201
        clock(monkeypatch, START - timedelta(minutes=15))
        assert (
            command(
                c, b, BOOK + "/" + new.json()["reservationId"], "cancel", "late"
            ).status_code
            == 409
        )
        assert (
            c.get(ROOT + "/operations/cancel", headers=auth(a)).json()["status"]
            == "SUCCEEDED"
        )


def test_checkin_finish_and_actual_release(setup, monkeypatch):
    _, a, b = setup
    with network(app) as c:
        data = body(length=4)
        url = BOOK + "/" + book(c, a, "book", data).json()["reservationId"]
        clock(monkeypatch, START - timedelta(minutes=15))
        code, wrong = screen_codes()
        assert command(c, b, url, "check-in", "owner", code=code).status_code == 404
        assert command(c, a, url, "check-in", "format", code="01234").status_code == 422
        assert command(c, a, url, "check-in", "wrong", code=wrong).status_code == 422
        assert command(c, a, url, "check-in", "wrong", code=code).status_code == 409
        assert c.get(url, headers=auth(a)).json()["status"] == "RESERVED"
        with ThreadPoolExecutor(2) as pool:
            replies = list(
                pool.map(
                    lambda key: command(c, a, url, "check-in", key, code=code),
                    ["same", "same"],
                )
            )
        assert all(x.status_code == 200 for x in replies)
        record = replies[0].json()
        assert record == replies[1].json() and record["version"] == 2
        assert record["checkedInAt"] == rules.now().isoformat() and "code" not in record
        assert command(c, a, url, "finish", "early", 2).status_code == 409
        assert command(c, a, url, "cancel", "cancel", 2).status_code == 409
        clock(monkeypatch, START.replace(hour=11, minute=10))
        result = command(c, a, url, "finish", "end", 2)
        assert result.status_code == 200, result.text
        assert result.json()["status"] == "EARLY_FINISHED"
        assert result.json()["actualEndAt"] == rules.now().isoformat()
        assert result.json()["endAt"] == data["endAt"]
        snapshot = c.get(ROOT + "/availability", params=data, headers=auth(a)).json()
        assert datetime.fromisoformat(snapshot["segments"][0]["endAt"]) == rules.now()
        assert book(c, b, "reuse", body(hour=12)).status_code == 201


def test_deadline_and_natural_completion(setup, monkeypatch):
    _, a, b = setup
    with network(app) as c:
        url = BOOK + "/" + book(c, a, "book", body()).json()["reservationId"]
        other = BOOK + "/" + book(c, b, "book", body("10102")).json()["reservationId"]
        clock(monkeypatch, START.replace(minute=14, second=59))
        code, _ = screen_codes()
        assert command(c, a, url, "check-in", "ok", code=code).status_code == 200
        for sec in (0, 1):
            clock(monkeypatch, START.replace(minute=15, second=sec))
            assert (
                command(
                    c, b, other, "check-in", "late" + str(sec), code=code
                ).status_code
                == 409
            )
        clock(monkeypatch, START.replace(hour=10))
        assert command(c, a, url, "finish", "too-late", 2).status_code == 409
        record = eventually(lambda: c.get(url, headers=auth(a)), "COMPLETED")
        assert record["actualEndAt"] == record["endAt"] and record["version"] == 3
        assert c.get(other, headers=auth(b)).json()["status"] != "COMPLETED"


def test_pending_release_recovered_after_restart(setup, monkeypatch):
    path, a, _ = setup
    with network(app) as c:
        url = BOOK + "/" + book(c, a, "book", body()).json()["reservationId"]
        with sqlite3.connect(path) as db:
            db.execute("""CREATE TRIGGER fail_cancel BEFORE UPDATE OF status ON m1_reservations
            WHEN NEW.status='CANCELLED' BEGIN SELECT RAISE(ABORT,'failure'); END""")
        result = command(c, a, url, "cancel", "pending")
        assert result.status_code == 202
        assert result.json()["status"] == "RESULT_UNKNOWN"
        assert command(c, a, url, "cancel", "second").status_code == 409
        snapshot = c.get(url, headers=auth(a)).json()
        assert snapshot["status"] == "RESERVED" and snapshot["allowedActions"] == [
            "VIEW"
        ]
        assert snapshot["resourceOperation"]["requestId"] == "pending"
        assert c.get(ROOT + "/availability", headers=auth(a), params=body()).json()[
            "available"
        ]
    clock(monkeypatch, START)
    with sqlite3.connect(path) as db:
        db.execute("DROP TRIGGER fail_cancel")
    with network(app) as c:
        eventually(
            lambda: c.get(result.headers["Location"], headers=auth(a)), "SUCCEEDED"
        )
        assert c.get(url, headers=auth(a)).json()["status"] == "CANCELLED"


def test_stop_only_blocks_affected_seat_and_late_verification(setup, monkeypatch):
    import os
    from pathlib import Path

    from backend.modules.d.identity import provision_staff
    from backend.modules.d.tests.test_identity import login, mutate
    from backend.modules.d.tests.test_restrictions import NOTICE, STOP, post, stop
    from backend.modules.m1 import lifecycle
    from backend.runtime.delegation import reference

    _, a, b = setup
    monkeypatch.setenv("M3_D_SERVICE_TOKEN", "fixture-M3")
    with (
        network(app) as c,
        httpx.Client(base_url=os.environ["D_BASE_URL"], trust_env=False) as d,
    ):
        first = BOOK + "/" + book(c, a, "book", body()).json()["reservationId"]
        second = BOOK + "/" + book(c, b, "book", body("10102")).json()["reservationId"]
        clock(monkeypatch, START)
        code, _ = screen_codes()
        uid = provision_staff(
            Path(os.environ["D_DB_PATH"]),
            "repair",
            "fixture-password",
            "repair@example.test",
            "Repair",
        )
        admin = login(d, "admin", "admin-maint")
        token = login(d, "repair", "repair-login")
        assert (
            mutate(
                d,
                "PUT",
                "/api/v1/d/grants/repair",
                dict(
                    subjectId=uid,
                    expectedVersion=0,
                    permissions=["M3_RESOURCE_CONTROL"],
                    roomIds=["101"],
                    reason="test",
                ),
                "grant-repair",
                admin,
            ).status_code
            == 200
        )
        delegation = dict(
            actorId=uid,
            authorizationRef=reference(token, "M3", uid, "M3_RESOURCE_CONTROL", "101"),
        )
        notice = stop(delegation, "notice")
        for field in ("kind", "effectiveAt", "endAt"):
            notice.pop(field)
        assert post(d, NOTICE, notice, "notice").status_code == 201
        assert post(d, STOP, stop(delegation, "halt", "10101"), "halt").status_code in (
            201,
            202,
        )
        assert command(c, a, first, "check-in", "blocked", code=code).status_code == 409
        assert c.get(first, headers=auth(a)).json()["status"] == "RESERVED"
        assert command(c, b, second, "check-in", "ok", code=code).status_code == 200
        assert command(c, b, second, "finish", "at-start", 2).status_code == 200
        third = (
            BOOK
            + "/"
            + book(c, a, "later", body("10103", hour=10)).json()["reservationId"]
        )
        clock(monkeypatch, START.replace(hour=10, minute=14, second=59))
        real_verify = lifecycle.verify

        def delayed(*args):
            day = real_verify(*args)
            monkeypatch.setattr(rules, "now", lambda: START.replace(hour=10, minute=15))
            return day

        monkeypatch.setattr(lifecycle, "verify", delayed)
        assert command(c, a, third, "check-in", "late", code=code).status_code == 409
        assert c.get(third, headers=auth(a)).json()["checkedInAt"] is None


def test_finish_retries_use_original_time_even_after_end(setup, monkeypatch):
    path, a, _ = setup
    with network(app) as c:
        url = BOOK + "/" + book(c, a, "book", body()).json()["reservationId"]
        clock(monkeypatch, START)
        code, _ = screen_codes()
        assert command(c, a, url, "check-in", "in", code=code).status_code == 200
        clock(monkeypatch, START.replace(minute=37, second=16))
        cut = rules.now()
        with sqlite3.connect(path) as db:
            db.execute("""CREATE TRIGGER fail_finish BEFORE UPDATE OF status ON m1_reservations
                WHEN NEW.status='EARLY_FINISHED' BEGIN SELECT RAISE(ABORT,'failure'); END""")
        pending = command(c, a, url, "finish", "out", 2)
        assert pending.status_code == 202
    clock(monkeypatch, START.replace(hour=11))
    with sqlite3.connect(path) as db:
        db.execute("DROP TRIGGER fail_finish")
    with network(app) as c:
        eventually(
            lambda: c.get(pending.headers["Location"], headers=auth(a)), "SUCCEEDED"
        )
        record = command(c, a, url, "finish", "out", 2).json()
        assert record["status"] == "EARLY_FINISHED"
        assert record["actualEndAt"] == cut.isoformat()
        assert record["version"] == 3
        assert command(c, a, url, "finish", "out", 3).status_code == 409


REPORT = ROOT + "/reports/reservations"
VIOLATIONS = ROOT + "/violations/my"
ELIGIBILITY = ROOT + "/eligibility"


def test_history_rebook_and_privacy(setup):
    _, a, b = setup
    with network(app) as c:
        old = book(c, a, "first", body()).json()
        url = BOOK + "/" + old["reservationId"]
        assert command(c, a, url, "cancel", "cancel").status_code == 200
        query = dict(
            dateFrom="2035-01-02", dateTo="2035-01-02", status="CANCELLED", size=1
        )
        history = c.get(BOOK + "/my", params=query, headers=auth(a)).json()
        assert history["items"][0]["reservationId"] == old["reservationId"]
        assert not c.get(BOOK + "/my", params=query, headers=auth(b)).json()["items"]
        assert c.get(url, headers=auth(b)).status_code == 404
        original = c.get(url, headers=auth(a)).json()
        changed = body(original["seatId"], hour=10)
        assert book(c, b, "taken", changed).status_code == 201
        assert book(c, a, "conflict", changed).status_code == 409
        new = book(c, a, "retry", body(original["seatId"], hour=11)).json()
        assert (
            new["reservationId"] != old["reservationId"] and new["status"] == "RESERVED"
        )
        assert c.get(url, headers=auth(a)).json() == original
        assert (
            c.get(
                BOOK + "/my",
                params=dict(dateFrom="2035-01-03", dateTo="2035-01-02"),
                headers=auth(a),
            ).status_code
            == 422
        )
        assert (
            c.get(BOOK + "/my", params=dict(size=101), headers=auth(a)).status_code
            == 422
        )


def test_eligibility_corrections_and_paging(setup, monkeypatch):
    path, a, b = setup
    with network(app) as c:
        for route in (
            ELIGIBILITY,
            VIOLATIONS,
            REPORT + "?roomId=101&dateFrom=2035-01-02&dateTo=2035-01-02",
        ):
            assert c.get(route).status_code == 401
        clock(monkeypatch, START.replace(hour=8))
        ids = [
            book(c, a, str(h), body(hour=h)).json()["reservationId"]
            for h in (9, 10, 11)
        ]
        clock(monkeypatch, START.replace(hour=12))

        def qualification():
            return c.get(ELIGIBILITY, headers=auth(a)).json()

        pending = qualification()
        assert not pending["canCreate"] and pending["violationCount"] == 0
        assert c.get(VIOLATIONS, headers=auth(a)).json()["items"] == []
        # Simulate outputs of the later timeout and correction jobs in isolated M1 only.
        with sqlite3.connect(path) as db:
            db.execute("UPDATE m1_reservations SET status='NO_SHOW'")
            db.execute("""INSERT INTO m1_month_cleanup(actor,month,progress)
                SELECT actor,'2035-01','PROCESSING' FROM m1_requests LIMIT 1""")
        result = qualification()
        assert result["violationCount"] == 3 and not result["canCreate"]
        assert result["cancellationProgress"] == "PROCESSING"
        assert book(c, a, "blocked", body(hour=13)).status_code == 403
        assert c.get(VIOLATIONS, headers=auth(b)).json()["items"] == []
        assert c.get(BOOK + "/" + ids[0], headers=auth(b)).status_code == 404
        with sqlite3.connect(path) as db:
            db.execute(
                "UPDATE m1_reservations SET status='SYSTEM_CANCELLED' WHERE reservation_id=?",
                (ids[2],),
            )
            db.execute(
                """INSERT INTO m1_violation_corrections(reservation_id,corrected_at,corrected_by,reason)
            VALUES (?,'2035-01-02T11:17:00+08:00','M114','maintenance')""",
                (ids[2],),
            )
            db.execute("UPDATE m1_month_cleanup SET progress='COMPLETED'")
        result = qualification()
        assert (
            result["violationCount"] == 2
            and result["canCreate"]
            and result["cancellationProgress"] == "COMPLETED"
        )
        assert book(c, a, "allowed", body(hour=13)).status_code == 201
        first = c.get(
            VIOLATIONS, params=dict(month="2035-01", size=2), headers=auth(a)
        ).json()
        assert first["hasMore"] and first["items"][0]["correctedBy"] == "M114"
        assert first["items"][0]["occurredAt"] == "2035-01-02T11:15:00+08:00"
        assert first["items"][0]["correctionReason"] == "maintenance"
        second = c.get(VIOLATIONS, params=dict(page=2, size=2), headers=auth(a)).json()
        assert not second["hasMore"] and second["items"][0]["reservationId"] == ids[0]
        assert not c.get(
            VIOLATIONS, params=dict(month="2035-02"), headers=auth(a)
        ).json()["items"]
        assert (
            c.get(VIOLATIONS, params=dict(month="2035-13"), headers=auth(a)).status_code
            == 422
        )
        clock(monkeypatch, START.replace(month=2))
        assert (
            qualification()["violationCount"] == 0
            and qualification()["cancellationProgress"] == "NONE"
        )


def test_report_room_scope_revocation_and_review(setup):
    import os
    from pathlib import Path

    from backend.modules.d.identity import provision_staff
    from backend.modules.d.tests.test_identity import login, mutate

    path, a, b = setup
    with (
        network(app) as c,
        httpx.Client(base_url=os.environ["D_BASE_URL"], trust_env=False) as d,
    ):
        rid = book(c, a, "a", body()).json()["reservationId"]
        other = book(c, b, "b", body("10102")).json()["reservationId"]
        assert book(c, b, "other", body("10201", hour=10)).status_code == 201
        for name in ("admin", "viewer"):
            uid = provision_staff(
                Path(os.environ["D_DB_PATH"]),
                name,
                "fixture-password",
                name + "@example.test",
                name,
                administrator=name == "admin",
            )
        admin = login(d, "admin", "admin")
        viewer = login(d, "viewer", "viewer")

        def grant(permissions, version):
            result = mutate(
                d,
                "PUT",
                "/api/v1/d/grants/view",
                dict(
                    subjectId=uid,
                    expectedVersion=version,
                    permissions=permissions,
                    roomIds=["101"],
                    reason="test",
                ),
                "scope" + str(version),
                admin,
            )
            assert result.status_code == 200, result.text

        def report(token=viewer, **filters):
            params = dict(
                roomId="101", dateFrom="2035-01-02", dateTo="2035-01-02", size=1
            )
            return c.get(REPORT, headers=auth(token), params=params | filters)

        assert report(a).status_code == report(admin).status_code == 403
        grant(["M1_REPORT_READ"], 0)
        assert not c.get(ELIGIBILITY, headers=auth(viewer)).json()["canCreate"]
        assert report(roomId="102").status_code == 403
        assert report(seatId="10201").status_code == 422
        assert report(dateTo="2035-01-01").status_code == 422
        assert report(status="UNKNOWN").status_code == 422
        assert report(status="CANCELLED").json()["items"] == []
        assert report(seatId="10101").json()["items"][0]["reservationId"] == rid
        first, second = report().json(), report(page=2).json()
        assert first["hasMore"] and not second["hasMore"]
        assert {row["reservationId"] for row in first["items"] + second["items"]} == {
            rid,
            other,
        }
        assert first["items"][0]["allowedActions"] == ["VIEW"]
        assert "actor" not in str(first) and "total" not in first
        with sqlite3.connect(path) as db:
            db.execute(
                "UPDATE m1_reservations SET status='NO_SHOW' WHERE reservation_id=?",
                (rid,),
            )
        assert c.get(BOOK + "/" + rid, headers=auth(viewer)).status_code == 404
        grant(["M1_VIOLATION_READ"], 1)
        assert report().status_code == 403
        assert (
            c.get(BOOK + "/" + rid, headers=auth(viewer)).json()["status"] == "NO_SHOW"
        )
        assert c.get(BOOK + "/" + other, headers=auth(viewer)).status_code == 404
        grant([], 2)
        assert c.get(BOOK + "/" + rid, headers=auth(viewer)).status_code == 404


CALLBACK = "/service/v1/m1/restriction-events"
D_AUTH = auth("fixture-callback")


@pytest.fixture
def maintenance(setup, monkeypatch):
    import os
    from pathlib import Path

    from backend.modules.d import restrictions
    from backend.modules.d.tests.test_restrictions import setup_operator

    monkeypatch.setenv("D_M1_SERVICE_TOKEN", "fixture-callback")
    monkeypatch.setenv("M3_D_SERVICE_TOKEN", "fixture-M3")
    monkeypatch.setattr(restrictions, "now", lambda: rules.now())
    dpath = Path(os.environ["D_DB_PATH"])
    with httpx.Client(base_url=os.environ["D_BASE_URL"], trust_env=False) as d:
        operator = setup_operator(d, dpath)
        with network(app) as c:
            yield *setup, c, d, operator, dpath


def snapshots(path):
    import json

    with sqlite3.connect(path) as db:
        return [
            json.loads(x[0])
            for x in db.execute(
                "SELECT snapshot FROM d_stop_events WHERE recipient='M1' ORDER BY rowid"
            )
        ]


def deliver(c, event, token=D_AUTH):
    return c.post(
        CALLBACK, json=event, headers=token | {"Idempotency-Key": event["eventId"]}
    )


def receipt_url(event):
    return CALLBACK + "/" + event["eventId"] + "/receipt"


@pytest.mark.parametrize("seconds,expected", [(720, 2), (900, 2), (901, 3)])
def test_stop_late_correction(maintenance, monkeypatch, seconds, expected):
    from backend.modules.d.tests.test_restrictions import STOP, post, stop

    path, a, b, c, d, operator, dpath = maintenance
    for hour in (9, 10, 11, 14):
        assert (
            book(c, a, str(hour), body("1010" + str(hour - 8), hour)).status_code == 201
        )
    other = book(c, b, "other", body("10104", 12)).json()["reservationId"]
    third = START.replace(hour=11)
    clock(monkeypatch, third + timedelta(minutes=17))
    jobs.sweep(path, app.state.d)
    assert not c.get(ELIGIBILITY, headers=auth(a)).json()["canCreate"]
    payload = stop(operator, "work", "10103") | dict(
        effectiveAt=(third + timedelta(seconds=seconds)).isoformat()
    )
    res = post(d, STOP, payload, "work")
    assert res.status_code == 201, res.text
    event = snapshots(dpath)[0]
    url = receipt_url(event)
    assert c.get(url).status_code == 401
    assert c.get(url, headers=D_AUTH).status_code == 404
    assert deliver(c, event, auth(a)).status_code == 401
    assert deliver(c, event | dict(recipientModule="M2")).status_code == 403
    assert deliver(c, event | dict(seatId="10104")).status_code == 409
    accepted = deliver(c, event)
    assert accepted.status_code == 202, accepted.text
    eventually(lambda: c.get(url, headers=D_AUTH), "COMPLETED")
    assert deliver(c, event).status_code == 200
    assert deliver(c, event | dict(roomId="102")).status_code == 409
    with sqlite3.connect(path) as db:
        notices = db.execute(
            "SELECT event_key FROM m1_background_events WHERE event_key LIKE 'M1-VIOLATION_CORRECTED-%'"
        ).fetchall()
        assert len(notices) == 3 - expected
    eligibility = c.get(ELIGIBILITY, headers=auth(a)).json()
    assert eligibility["violationCount"] == expected
    assert eligibility["canCreate"] == (expected < 3)
    violations = c.get(VIOLATIONS, headers=auth(a)).json()["items"]
    assert (
        len(violations) == 3 and sum(v["corrected"] for v in violations) == 3 - expected
    )
    assert c.get(BOOK + "/" + other, headers=auth(b)).json()["status"] == "RESERVED"
    with sqlite3.connect(path) as db:
        assert db.execute(
            "SELECT status FROM m1_requests JOIN m1_reservations USING(reservation_id) WHERE seat='10106'"
        ).fetchone() == ("SYSTEM_CANCELLED",)
    assert book(c, a, "again", body("10201", 15)).status_code == (
        201 if expected == 2 else 403
    )


def test_stop_released_before_established(maintenance, monkeypatch):
    from backend.modules.d.tests.test_restrictions import STOP, post, stop

    path, a, _, c, d, operator, dpath = maintenance
    ids = [
        book(c, a, str(hour), body(hour=hour)).json()["reservationId"]
        for hour in (9, 10)
    ]
    clock(monkeypatch, START + timedelta(minutes=13))
    payload = stop(operator, "repair", "10101") | dict(effectiveAt=START.isoformat())
    rid = post(d, STOP, payload, "repair").json()["restrictionId"]
    release = dict(
        source=payload["source"],
        expectedRevision=1,
        releasedAt=rules.now().isoformat(),
        recoveryRef="safe",
        delegation=operator,
    )
    assert post(d, STOP + "/" + rid + "/release", release, "restore").status_code == 200
    for event in reversed(snapshots(dpath)):
        assert deliver(c, event).status_code == 202
        eventually(lambda: c.get(receipt_url(event), headers=D_AUTH), "COMPLETED")
    assert [
        c.get(BOOK + "/" + rid, headers=auth(a)).json()["status"] for rid in ids
    ] == ["SYSTEM_CANCELLED", "RESERVED"]
    with sqlite3.connect(path) as db:
        assert (
            db.execute(
                "SELECT count(*) FROM m1_background_events WHERE kind='SYSTEM_CANCELLED'"
            ).fetchone()[0]
            == 1
        )


def test_stop_admin_release_response_lost(maintenance, monkeypatch):
    from backend.modules.d.tests.test_config_api import STATUS, STOP
    from backend.modules.d.tests.test_identity import login, mutate
    from backend.modules.m1.gateway import Unavailable

    path, a, b, c, d, _, dpath = maintenance
    ids = [
        book(c, user, "one", body(seat)).json()["reservationId"]
        for user, seat in [(a, "10101"), (b, "10102")]
    ]
    token = login(d, "repair", "room-manager")
    res = mutate(d, "PUT", STATUS, STOP, "disable", token)
    assert res.status_code in (200, 202), res.text
    event = snapshots(dpath)[0]
    original = app.state.d.call

    def lose(url, **kwargs):
        result = original(url, **kwargs)
        if url.endswith("/release"):
            raise Unavailable()
        return result

    from backend.modules.m1 import stops

    with monkeypatch.context() as patch:
        patch.setattr(app.state.d, "call", lose)
        assert deliver(c, event).status_code == 202
        stops.sweep(path, app.state.d)
        assert (
            c.get(receipt_url(event), headers=D_AUTH).json()["status"] == "PROCESSING"
        )
    eventually(lambda: c.get(receipt_url(event), headers=D_AUTH), "COMPLETED")
    for user, rid in zip((a, b), ids, strict=True):
        value = c.get(BOOK + "/" + rid, headers=auth(user)).json()
        assert (
            value["status"] == "SYSTEM_CANCELLED" and "管理员" in value["cancelReason"]
        )
    with sqlite3.connect(dpath) as db:
        assert (
            db.execute("SELECT status,revision FROM d_claims").fetchall()
            == [("RELEASED", 2)] * 2
        )


@pytest.mark.parametrize("setup", [outage], indirect=True)
def test_stop_inflight(maintenance, monkeypatch):
    from backend.modules.d.tests.test_restrictions import STOP, post, stop

    _, a, _, c, d, operator, dpath = maintenance
    with monkeypatch.context() as patch:
        patch.setattr(rules, "sweep", lambda *_: None)
        lost = book(c, a, "lost", body())
        assert lost.status_code == 202
        payload = stop(operator, "repair", "10101") | dict(
            effectiveAt=rules.now().isoformat()
        )
        assert post(d, STOP, payload, "repair").status_code == 201
        event = snapshots(dpath)[0]
        assert deliver(c, event).status_code == 202
        assert (
            c.get(receipt_url(event), headers=D_AUTH).json()["status"] == "PROCESSING"
        )
    eventually(lambda: c.get(receipt_url(event), headers=D_AUTH), "COMPLETED")
    assert c.get(lost.headers["Location"], headers=auth(a)).json()["status"] == "FAILED"
    assert not c.get(BOOK + "/my", headers=auth(a)).json()["items"]
    with sqlite3.connect(dpath) as db:
        assert db.execute("SELECT status FROM d_claims").fetchone() == ("RELEASED",)


def test_stop_real_delivery_and_checked_in(tmp_path, monkeypatch):
    from backend.modules.d import restrictions
    from backend.modules.d.identity import provision_staff
    from backend.modules.d.tests.test_identity import login, mutate
    from backend.modules.d.tests.test_restrictions import STOP, post, stop
    from backend.runtime.delegation import reference

    dpath = tmp_path / "directory.db"
    path = tmp_path / "seat.db"
    monkeypatch.setenv("CAMPUS_ENV", "test")
    monkeypatch.setenv("D_DB_PATH", str(dpath))
    monkeypatch.setenv("M1_DB_PATH", str(path))
    monkeypatch.setenv("D_M1_SERVICE_TOKEN", "fixture-callback")
    monkeypatch.setenv("M3_D_SERVICE_TOKEN", "fixture-M3")
    monkeypatch.setattr(restrictions, "now", lambda: rules.now())
    migrate_d(dpath)
    seed(dpath)
    migrate(path)
    clock(monkeypatch, START - timedelta(hours=1))
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        monkeypatch.setenv(
            "M1_BASE_URL", f"http://127.0.0.1:{listener.getsockname()[1]}"
        )
        with network(directory) as d:
            monkeypatch.setenv("D_BASE_URL", str(d.base_url).rstrip("/"))
            _, a = student(d, monkeypatch, "alice")
            with network(app, listener) as c:
                url = BOOK + "/" + book(c, a, "book", body()).json()["reservationId"]
                clock(monkeypatch, START)
                code, _ = screen_codes()
                assert (
                    command(c, a, url, "check-in", "in", code=code).status_code == 200
                )
                uid = provision_staff(
                    dpath, "repair", "fixture-password", "repair@example.test", "Repair"
                )
                admin = login(d, "admin", "admin-grant")
                token = login(d, "repair", "operator")
                assert (
                    mutate(
                        d,
                        "PUT",
                        "/api/v1/d/grants/repair",
                        dict(
                            subjectId=uid,
                            expectedVersion=0,
                            permissions=["M3_RESOURCE_CONTROL"],
                            roomIds=["101"],
                            reason="test",
                        ),
                        "repair-grant",
                        admin,
                    ).status_code
                    == 200
                )
                operator = dict(
                    actorId=uid,
                    authorizationRef=reference(
                        token, "M3", uid, "M3_RESOURCE_CONTROL", "101"
                    ),
                )
                clock(monkeypatch, START + timedelta(minutes=25))
                for minute in (22, 18):
                    key = f"repair-{minute}"
                    when = START + timedelta(minutes=minute)
                    payload = stop(operator, key, "10101") | dict(
                        effectiveAt=when.isoformat()
                    )
                    fact = post(d, STOP, payload, key).json()
                    deadline = time.monotonic() + 10
                    while True:
                        result = d.get(
                            "/service/v1/d/coordination/" + fact["coordinationId"],
                            headers=auth("fixture-M1"),
                        ).json()
                        if (
                            result["receipts"]
                            and result["receipts"][0]["status"] == "COMPLETED"
                        ):
                            break
                        assert time.monotonic() < deadline, result
                        time.sleep(0.1)
                    value = c.get(url, headers=auth(a)).json()
                    assert value["status"] == "SYSTEM_CANCELLED"
                    assert value["checkedInAt"] == START.isoformat()
                    assert value["actualEndAt"] == when.isoformat()
                with sqlite3.connect(path) as db:
                    assert (
                        db.execute(
                            "SELECT count(*) FROM m1_background_events WHERE kind='SYSTEM_CANCELLED'"
                        ).fetchone()[0]
                        == 1
                    )
