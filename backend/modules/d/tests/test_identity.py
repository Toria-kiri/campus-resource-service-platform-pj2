"""Exercise D identity through the actual API and an isolated SQLite database."""

import sqlite3
from contextlib import closing

import pytest
from fastapi.testclient import TestClient

from backend.modules.d.main import app
from database.migrate import migrate
from database.seed_demo import seed

PREFIX = "/api/v1/d"
DEMO_PASSWORD = "synthetic-test-password"


@pytest.fixture
def identity_client(monkeypatch, tmp_path):
    database = tmp_path / "d-test.sqlite3"
    monkeypatch.setenv("CAMPUS_ENV", "test")
    monkeypatch.setenv("D_DB_PATH", str(database))
    migrate(database)
    seed(database)
    with TestClient(app) as client:
        yield client, database


def headers(key, token=None):
    result = {"Idempotency-Key": key}
    if token is not None:
        result["Authorization"] = f"Bearer {token}"
    return result


def register(client, *, key="register-1", number="demo-1", **overrides):
    return client.post(
        PREFIX + "/accounts/students",
        headers=headers(key),
        json={
            "studentNumber": number,
            "password": DEMO_PASSWORD,
            "email": "synthetic@example.test",
            **overrides,
        },
    )


def login(client, *, key="login-1", number="demo-1", password=DEMO_PASSWORD):
    return client.post(
        PREFIX + "/sessions",
        headers=headers(key),
        json={"account": number, "password": password},
    )


def test_registration_login_context_and_logout(identity_client):
    client, database = identity_client
    account = register(client)
    assert account.status_code == 201
    user_id = account.json()["userId"]
    assert register(client).json() == account.json()
    signed_in = login(client)
    assert signed_in.status_code == 200
    assert signed_in.headers["cache-control"] == "no-store"
    token = signed_in.json()["accessToken"]
    assert "set-cookie" not in signed_in.headers
    assert login(client).json() == signed_in.json()
    auth = headers("logout-1", token)
    profile = client.get(PREFIX + "/context", headers=auth)
    assert profile.status_code == 200
    assert profile.json()["userId"] == user_id
    assert len(profile.json()["roomScopes"]) == 9
    assert profile.json()["permissions"] == []

    with closing(sqlite3.connect(database)) as connection:
        assert connection.execute("SELECT count(*) FROM d_id_sessions").fetchone() == (
            1,
        )
        assert connection.execute("SELECT count(*) FROM d_id_users").fetchone() == (1,)
    assert DEMO_PASSWORD.encode() not in database.read_bytes()
    assert token.encode() not in database.read_bytes()

    for _ in range(2):
        assert client.post(PREFIX + "/sessions/logout", headers=auth).json() == {
            "loggedOut": True
        }
    assert client.get(PREFIX + "/context", headers=auth).status_code == 401
    assert login(client).status_code == 409


def test_untrusted_identity_and_conflicting_replays(identity_client):
    client, _ = identity_client
    assert register(client, role="admin").status_code == 422
    assert register(client, email="not-an-email").status_code == 422
    assert register(client).status_code == 201
    assert register(client, number="different-student").status_code == 409
    assert register(client, email="another@example.test").status_code == 409
    assert register(client, key="second-key").status_code == 409
    assert login(client, password="bad-password").status_code == 401
    assert login(client, number="unknown").status_code == 401
    assert client.get(PREFIX + "/context?userId=demo-1").status_code == 401
    assert (
        client.get(PREFIX + "/context", headers=headers("unused", "fake")).status_code
        == 401
    )


def test_identity_migration_preserves_existing_foundation(tmp_path):
    database = tmp_path / "old-d.sqlite3"
    migrate(database, names=("d_001_foundation.sql",))
    with closing(sqlite3.connect(database)) as connection:
        connection.execute(
            "INSERT INTO d_reservation_policy(policy_id,max_hours) VALUES ('M1',3)"
        )
        connection.commit()
    assert migrate(database) == ["d_002_identity.sql"]
    assert migrate(database) == []
    with closing(sqlite3.connect(database)) as connection:
        assert connection.execute(
            "SELECT max_hours FROM d_reservation_policy"
        ).fetchone() == (3,)
        assert connection.execute("SELECT count(*) FROM d_id_users").fetchone() == (0,)
