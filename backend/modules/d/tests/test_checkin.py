"""D-R06: real HTTP, real D identity and isolated SQLite."""

import sqlite3
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

import pytest

from backend.modules.d import checkin_api as api
from backend.modules.d.identity import provision_staff
from backend.modules.d.tests.test_identity import bearer, login, mutate
from backend.modules.d.tests.test_occupancy import headers, network, student
from backend.runtime.delegation import reference
from database.migrate import migrate
from database.seed_demo import seed

VERIFY = "/service/v1/d/check-in-code-verifications"
DISPLAY = "/api/v1/d/rooms/{}/check-in-code"


@pytest.fixture
def live(tmp_path, monkeypatch):
    db = tmp_path / "checkin.sqlite3"
    monkeypatch.setenv("CAMPUS_ENV", "test")
    monkeypatch.setenv("D_DB_PATH", str(db))
    monkeypatch.setenv("M2_D_SERVICE_TOKEN", "fixture-M2")
    migrate(db)
    seed(db)
    for user in ("admin", "screen"):
        subject = provision_staff(
            db,
            user,
            "fixture-password",
            user + "@example.test",
            user,
            administrator=user == "admin",
        )
    with network() as client:
        student(client, monkeypatch)
        admin = login(client, "admin", "admin")
        screen = login(client, "screen", "screen")

        def grant(rooms, version):
            response = mutate(
                client,
                "PUT",
                "/api/v1/d/grants/display",
                {
                    "subjectId": subject,
                    "expectedVersion": version,
                    "permissions": ["ROOM_CODE_DISPLAY"],
                    "roomIds": list(rooms),
                    "reason": "display",
                },
                "grant-" + str(version),
                admin,
            )
            assert response.status_code == 200, response.text

        grant(api.ROOMS, 0)
        yield client, bearer(screen), db, grant


def payload(client, code, room="101", action="M1_CHECK_IN"):
    uid, token = client.student_identity
    return {
        "roomId": room,
        "reservationId": "reservation-1",
        "code": code,
        "delegation": {
            "actorId": uid,
            "authorizationRef": reference(token, "M1", uid, action, room),
        },
    }


def test_midnight_and_retries(live, monkeypatch):
    client, screen, db, _ = live

    def clock(value):
        monkeypatch.setattr(api, "now", lambda: datetime.fromisoformat(value))

    clock("2026-12-31T23:59:59+08:00")

    def display(room):
        result = client.get(DISPLAY.format(room), headers=screen)
        assert (
            result.status_code == 200 and result.headers["cache-control"] == "no-store"
        )
        data = result.json()
        assert (
            data["roomId"] == room and len(data["code"]) == 6 and data["code"].isdigit()
        )
        return data

    with ThreadPoolExecutor(4) as pool:
        reads = list(pool.map(display, ["101"] * 4))
    assert all(r == reads[0] for r in reads)
    assert reads[0]["validDate"] == "2026-12-31"
    assert reads[0]["expiresAt"] == "2027-01-01T00:00:00+08:00"
    old = {display(room)["code"] for room in api.ROOMS}
    assert len(old) == 9
    code = reads[0]["code"]

    def check(key, room="101"):
        return client.post(
            VERIFY, headers=headers("M1", key), json=payload(client, code, room)
        )

    for i in range(6):
        assert check(f"wrong-{i}", "102").json()["valid"] is False
    with ThreadPoolExecutor(4) as pool:
        replies = list(pool.map(check, ["same"] * 4))
    first = replies[0].json()
    assert first["valid"] is True and first["roomId"] == "101"
    assert set(first) == {"valid", "roomId", "verificationRef", "verifiedAt"}
    assert all(r.status_code == 200 and r.json() == first for r in replies)
    changed = dict(payload(client, code), reservationId="another")
    assert (
        client.post(VERIFY, headers=headers("M1", "same"), json=changed).status_code
        == 409
    )
    clock("2027-01-01T00:00:00+08:00")
    assert check("same").status_code == 409
    assert check("expired").json()["valid"] is False
    assert old.isdisjoint(display(room)["code"] for room in api.ROOMS)
    with sqlite3.connect(db) as conn:
        assert conn.execute("SELECT count(*) FROM d_code_checks").fetchone() == (8,)


def test_permissions_validation_and_failure(live):
    client, screen, db, grant = live
    path = DISPLAY.format("101")
    assert client.get(path).status_code == 401
    assert (
        client.get(path, headers=bearer(client.student_identity[1])).status_code == 403
    )
    assert client.get(DISPLAY.format("999"), headers=screen).status_code == 422
    grant(["101"], 1)
    assert client.get(path, headers=screen).status_code == 403
    data = payload(client, "000123")
    assert client.post(VERIFY, json=data, headers=headers("M1")).status_code == 422
    assert (
        client.post(VERIFY, json=data, headers={"Idempotency-Key": "x"}).status_code
        == 401
    )
    assert client.post(VERIFY, json=data, headers=headers("M2", "x")).status_code == 403
    wrong = payload(client, "000123", action="M1_RESERVE")
    assert (
        client.post(VERIFY, json=wrong, headers=headers("M1", "x")).status_code == 403
    )
    assert (
        client.post(
            VERIFY, json=dict(data, roomId="102"), headers=headers("M1", "x")
        ).status_code
        == 403
    )
    for code in ["01234", "1234567", "１２３４５６", "12a345", 123456]:
        response = client.post(
            VERIFY, json=dict(data, code=code), headers=headers("M1", "000123")
        )
        assert response.status_code == 422 and str(code) not in response.text
        assert response.headers["cache-control"] == "no-store"
    with sqlite3.connect(db) as conn:
        assert conn.execute("SELECT count(*) FROM d_code_days").fetchone() == (0,)
        conn.execute("""CREATE TRIGGER fail BEFORE INSERT ON d_code_checks
            BEGIN SELECT RAISE(ABORT,'failure'); END""")
    assert client.post(VERIFY, json=data, headers=headers("M1", "x")).status_code == 503
    with sqlite3.connect(db) as conn:
        assert conn.execute("SELECT count(*) FROM d_code_days").fetchone() == (0,)
        conn.execute("DROP TRIGGER fail")
    assert client.post(VERIFY, json=data, headers=headers("M1", "x")).status_code == 200


def test_leading_zero_and_session_revocation(live, monkeypatch):
    monkeypatch.setattr(
        api, "now", lambda: datetime.fromisoformat("2026-12-14T09:00:00+08:00")
    )
    client, screen, db, _ = live
    # Select a real seed with a leading zero, without replacing code generation.
    for i in range(1000):
        seed_bytes = i.to_bytes(32, "big")
        values = api.codes(seed_bytes)
        if values["101"].startswith("0") and len(set(values.values())) == 9:
            break
    with sqlite3.connect(db) as conn:
        conn.execute(
            "INSERT INTO d_code_days(day,seed) VALUES (?,?)",
            (api.now().date().isoformat(), seed_bytes),
        )
    code = client.get(DISPLAY.format("101"), headers=screen).json()["code"]
    assert code.startswith("0") and len(code) == 6
    data = payload(client, code)
    auth = headers("M1", "check")
    assert client.post(VERIFY, json=data, headers=auth).json()["valid"] is True
    changed = dict(data, code="1" + code[1:])
    assert client.post(VERIFY, json=changed, headers=auth).status_code == 409
    assert (
        mutate(
            client,
            "POST",
            "/api/v1/d/sessions/logout",
            None,
            "logout",
            client.student_identity[1],
        ).status_code
        == 200
    )
    assert client.post(VERIFY, json=data, headers=auth).status_code == 403
