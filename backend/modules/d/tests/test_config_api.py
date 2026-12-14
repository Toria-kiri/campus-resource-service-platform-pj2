"""D40-D43 through real HTTP and isolated SQLite."""

import sqlite3
from contextlib import closing

import pytest

from backend.modules.d.identity import provision_staff
from backend.modules.d.tests.test_availability import ROOMS, loopback_client
from backend.modules.d.tests.test_identity import bearer, login, mutate
from backend.modules.d.tests.test_occupancy import claim
from database.migrate import migrate
from database.seed_demo import seed

POLICY = "/api/v1/d/reservation-policy"
ROOM = "/api/v1/d/rooms/101"
STATUS = ROOM + "/status"
WINDOW = ROOM + "/opening-windows"
STOP = {"expectedVersion": 1, "disabled": True, "reason": "inspection"}


@pytest.fixture
def live(tmp_path, monkeypatch):
    path = tmp_path / "config.sqlite3"
    monkeypatch.setenv("D_DB_PATH", str(path))
    monkeypatch.setenv("CAMPUS_ENV", "test")
    migrate(path)
    seed(path)
    provision_staff(
        path,
        "admin",
        "fixture-password",
        "admin@example.test",
        "Admin",
        administrator=True,
    )
    uid = provision_staff(
        path,
        "operator",
        "fixture-password",
        "operator@example.test",
        "Operator",
    )
    with loopback_client() as client:
        admin = login(client, "admin", "admin-login")
        token = login(client, "operator", "operator-login")

        def grant(rooms, version):
            result = mutate(
                client,
                "PUT",
                "/api/v1/d/grants/config",
                {
                    "subjectId": uid,
                    "expectedVersion": version,
                    "roomIds": rooms,
                    "permissions": ["ROOM_MANAGE"] if rooms else [],
                    "reason": "fixture",
                },
                f"grant-{version}",
                admin,
            )
            assert result.status_code == 200, result.text

        yield client, token, grant, path


def test_policy_scope_and_replay(live):
    client, token, grant, path = live
    assert client.get(POLICY).status_code == 401
    assert client.get(POLICY, headers=bearer(token)).json() == {
        "maxHours": 4,
        "version": 1,
    }
    assert mutate(client, "PUT", STATUS, STOP, "stop", token).status_code == 403
    grant(["101"], 0)
    assert (
        mutate(
            client, "PUT", STATUS.replace("101", "102"), STOP, "other", token
        ).status_code
        == 403
    )
    change = {"maxHours": 2, "expectedVersion": 1, "reason": "new limit"}

    def put(key, **kwargs):
        return mutate(client, "PUT", POLICY, change | kwargs, key, token)

    assert put("scope").status_code == 403
    grant(sorted(ROOMS), 1)
    previous = client.post(
        "/service/v1/d/claims",
        headers={"Idempotency-Key": "long"},
        json={
            "sourceModule": "M1",
            "sourceId": "long",
            "roomId": "101",
            "kind": "PERSONAL",
            "seatId": "10101",
            "startsAt": "2030-01-01T09:00:00+08:00",
            "endsAt": "2030-01-01T13:00:00+08:00",
        },
    )
    assert previous.status_code == 201
    assert put("bad", maxHours=0).status_code == 422
    assert put("new").json() == {"maxHours": 2, "version": 2}
    assert put("new").json() == client.get(POLICY, headers=bearer(token)).json()
    assert put("new", maxHours=3).status_code == 409
    assert put("stale").status_code == 409
    saved = client.get("/service/v1/d/claims/" + previous.json()["claimId"]).json()
    assert saved["endsAt"] == previous.json()["endsAt"]
    assert saved["status"] == "ACTIVE"
    seed(path)
    assert client.get(POLICY, headers=bearer(token)).json()["maxHours"] == 2
    grant([], 2)
    assert put("new").status_code == 403


def test_opening_protects_claim_in_campus_time(live):
    client, token, grant, _ = live
    grant(["101"], 0)
    assert claim(client, "existing").status_code == 201

    def change(start, end, key):
        return mutate(
            client,
            "PUT",
            WINDOW,
            {
                "expectedVersion": 1,
                "openingWindows": [{"start": start, "end": end}],
                "reason": "adjust",
            },
            key,
            token,
        )

    assert change("22:00", "08:00", "invalid").status_code == 422
    assert change("09:00", "09:59", "conflict").status_code == 409
    response = change("09:00", "10:00", "exact")
    assert response.status_code == 200, response.text
    assert response.json()["version"] == 2
    assert response.json()["capacity"] == 50
    assert response.json()["openingWindows"] == [{"start": "09:00", "end": "10:00"}]
    assert (
        client.post(
            "/service/v1/d/claims",
            headers={"Idempotency-Key": "early"},
            json={
                "sourceModule": "M1",
                "sourceId": "early",
                "roomId": "101",
                "kind": "PERSONAL",
                "seatId": "10102",
                "startsAt": "2030-01-01T08:00:00+08:00",
                "endsAt": "2030-01-01T09:00:00+08:00",
            },
        ).status_code
        == 409
    )
    assert mutate(client, "PUT", STATUS, STOP, "old", token).status_code == 409


def test_stop_resume_and_preserve_other_sources(live):
    client, token, grant, path = live
    grant(["101"], 0)
    assert claim(client, "existing").status_code == 201

    def stop():
        return mutate(client, "PUT", STATUS, STOP, "stop", token)

    result = stop().json()
    assert result["room"]["disabled"] and result["coordinationId"]
    assert result["coordinationStatus"] == "PROCESSING"
    snapshot = client.get(
        "/api/v1/d/availability",
        headers=bearer(token),
        params={
            "roomId": "101",
            "seatId": "10102",
            "startAt": "2030-01-01T09:00:00+08:00",
            "endAt": "2030-01-01T10:00:00+08:00",
        },
    ).json()
    assert not snapshot["available"]
    assert snapshot["segments"][0]["kind"] == "DISABLED"
    assert stop().json() == result
    assert claim(client, "other", seat_id="10102").status_code == 409
    with closing(sqlite3.connect(path)) as db, db:
        assert db.execute("SELECT status FROM d_claims").fetchone() == ("ACTIVE",)
        assert db.execute(
            "SELECT count(*) FROM d_configuration_changes WHERE action='room-status'"
        ).fetchone() == (1,)
        db.execute("""INSERT INTO d_restrictions(restriction_id,source_module,source_id,room_id,seat_id,starts_at,ends_at)
        VALUES('r','M3','ticket','101','10102','2030-01-01T01:00:00Z','2030-01-01T02:00:00Z')""")
    resumed = mutate(
        client,
        "PUT",
        STATUS,
        STOP | {"expectedVersion": 2, "disabled": False},
        "resume",
        token,
    ).json()
    assert resumed["room"]["disabled"] is False
    assert resumed["coordinationStatus"] == "NOT_NEEDED"
    assert stop().json() == result
    assert claim(client, "repair", seat_id="10102").status_code == 409
    assert claim(client, "free", seat_id="10103").status_code == 201


def test_failed_record_rolls_back_stop(live):
    client, token, grant, path = live
    grant(["101"], 0)
    with closing(sqlite3.connect(path)) as db:
        db.execute(
            "CREATE TRIGGER fail BEFORE INSERT ON d_configuration_changes BEGIN SELECT RAISE(ABORT,'failed'); END"
        )
        assert mutate(client, "PUT", STATUS, STOP, "stop", token).status_code == 503
        assert db.execute(
            "SELECT disabled,version FROM d_rooms WHERE room_id='101'"
        ).fetchone() == (0, 1)
