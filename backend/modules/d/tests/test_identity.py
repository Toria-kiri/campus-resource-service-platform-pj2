"""A09/A13: exercise actual D identity routes against an isolated database."""

import sqlite3
from contextlib import closing

import pytest
from fastapi.testclient import TestClient

from backend.modules.d.identity import provision_staff
from backend.modules.d.main import app
from backend.runtime.delegation import reference
from database.migrate import migrate
from database.seed_demo import seed


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


def mutate(client, method, path, data, key, token=None):
    headers = {"Idempotency-Key": key}
    if token is not None:
        headers.update(bearer(token))
    return client.request(method, path, headers=headers, json=data)


def login(client, account, key):
    response = mutate(
        client,
        "POST",
        "/api/v1/d/sessions",
        {"account": account, "password": "fixture-password"},
        key,
    )
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    return response.json()["accessToken"]


@pytest.fixture
def directory(monkeypatch, tmp_path):
    path = tmp_path / "identity.sqlite3"
    monkeypatch.setenv("CAMPUS_ENV", "test")
    monkeypatch.setenv("D_DB_PATH", str(path))
    monkeypatch.setenv("M2_D_SERVICE_TOKEN", "fixture-m2")
    monkeypatch.setenv("M3_D_SERVICE_TOKEN", "fixture-m3")
    monkeypatch.setenv("D_M3_DISPATCH_ROOMS", "101")
    migrate(path, names=("d_001_foundation.sql",))
    assert migrate(path) == [
        "d_002_identity.sql",
        "d_003_configuration_audit.sql",
        "d_004_occupancy.sql",
        "d_005_claim_recovery.sql",
        "d_006_restrictions.sql",
        "d_007_room_codes.sql",
        "d_008_notifications.sql",
        "d_009_audit.sql",
        "d_010_planned_work.sql",
        "d_011_role_scopes.sql",
        "d_012_role_templates.sql",
    ]
    assert migrate(path) == []
    seed(path)
    provision_staff(
        path,
        "admin",
        "fixture-password",
        "admin@example.test",
        "身份管理员",
        administrator=True,
    )
    payload = {
        "studentNumber": "fixture-student",
        "email": "student@example.test",
        "password": "fixture-password",
    }
    with TestClient(app) as client:
        forged = mutate(
            client,
            "POST",
            "/api/v1/d/accounts/students",
            {**payload, "role": "admin"},
            "forged",
        )
        assert forged.status_code == 422
        first = mutate(
            client, "POST", "/api/v1/d/accounts/students", payload, "register"
        )
        assert first.status_code == 201
        assert (
            mutate(
                client, "POST", "/api/v1/d/accounts/students", payload, "register"
            ).json()
            == first.json()
        )
        assert (
            mutate(
                client,
                "POST",
                "/api/v1/d/accounts/students",
                {**payload, "email": "changed@example.test"},
                "register",
            ).status_code
            == 409
        )
        yield client, path, first.json()["userId"]


def test_credential_lifecycle_and_real_room_queries(directory):
    client, path, uid = directory
    student = login(client, "fixture-student", "login")
    assert login(client, "fixture-student", "login") == student
    assert (
        client.get("/api/v1/d/context", headers=bearer(student)).json()["userId"] == uid
    )
    assert (
        client.get(
            "/api/v1/d/rooms?purpose=PERSONAL", headers=bearer(student)
        ).status_code
        == 200
    )
    assert (
        client.get(
            "/api/v1/d/rooms?purpose=WHOLE_ROOM", headers=bearer(student)
        ).status_code
        == 403
    )
    assert (
        client.get("/api/v1/d/permissions", headers=bearer(student)).status_code == 403
    )
    assert (
        mutate(
            client, "POST", "/api/v1/d/sessions/logout", None, "logout", student
        ).status_code
        == 200
    )
    assert (
        mutate(
            client, "POST", "/api/v1/d/sessions/logout", None, "logout", student
        ).status_code
        == 200
    )
    assert client.get("/api/v1/d/context", headers=bearer(student)).status_code == 401
    with closing(sqlite3.connect(path)) as db:
        password_hash = db.execute(
            "SELECT password_hash FROM d_identity_accounts WHERE user_id=?", (uid,)
        ).fetchone()[0]
        stored_token = db.execute(
            "SELECT token_hash FROM d_identity_sessions"
        ).fetchone()[0]
        assert password_hash != "fixture-password"
        assert stored_token != student


def test_repair_room_scope_before_filtering_and_pagination(directory):
    client, _, uid = directory
    admin = login(client, "admin", "login-admin")
    student = bearer(login(client, "fixture-student", "login-student"))
    rooms = "/api/v1/d/rooms?purpose=REPAIR"
    assert client.get(rooms, headers=student).status_code == 403
    grant = {
        "subjectId": uid,
        "expectedVersion": 0,
        "permissions": ["M3_REPORT"],
        "roomIds": ["101", "303"],
        "reason": "限定可报修教室",
    }
    url = "/api/v1/d/grants/repair"
    assert mutate(client, "PUT", url, grant, "grant", admin).status_code == 200

    def query(**params):
        response = client.get(
            "/api/v1/d/rooms",
            headers=student,
            params={"purpose": "REPAIR", "size": 1, **params},
        )
        assert response.status_code == 200
        return response.json()

    first, last = query(), query(page=2)
    assert first["hasMore"] and first["items"][0]["roomId"] == "101"
    assert not last["hasMore"] and last["items"][0]["roomId"] == "303"
    assert query(building=last["items"][0]["building"])["items"] == last["items"]
    assert query(building="不存在的楼栋")["items"] == []
    grant.update(expectedVersion=1, permissions=[])
    assert mutate(client, "PUT", url, grant, "revoke", admin).status_code == 200
    assert client.get(rooms, headers=student).status_code == 403


def test_scoped_grant_revocation_and_worker_directory(directory):
    client, _, uid = directory
    admin = login(client, "admin", "login-admin")
    student = login(client, "fixture-student", "login-student")
    d28 = "/api/v1/d/grants/scoped"
    grant = {
        "subjectId": uid,
        "expectedVersion": 0,
        "permissions": ["M2_APPLY", "M3_WORK"],
        "roomIds": ["101", "202"],
        "reason": "授权自习室101和可整室申请的202",
    }
    assert mutate(client, "PUT", d28, grant, "student", student).status_code == 403
    added = mutate(client, "PUT", d28, grant, "add", admin)
    assert added.status_code == 200
    assert mutate(client, "PUT", d28, grant, "add", admin).json() == added.json()
    rooms = client.get("/api/v1/d/rooms?purpose=WHOLE_ROOM", headers=bearer(student))
    assert rooms.status_code == 200
    assert [room["roomId"] for room in rooms.json()["items"]] == ["202"]

    action = "M2_APPLY"
    check = {
        "delegation": {
            "actorId": uid,
            "authorizationRef": reference(student, "M2", uid, action, "202"),
        },
        "action": action,
        "roomId": "202",
    }
    d02 = "/service/v1/d/authorization-checks"
    assert mutate(client, "POST", d02, check, "ordinary", student).status_code == 401
    assert mutate(client, "POST", d02, check, "other", "fixture-m3").status_code == 403
    assert (
        mutate(
            client, "POST", d02, {**check, "roomId": "203"}, "scope", "fixture-m2"
        ).status_code
        == 403
    )
    assert (
        mutate(client, "POST", d02, check, "ok", "fixture-m2").json()["allowed"] is True
    )

    workers = "/service/v1/d/maintenance-workers?roomId="
    assert (
        client.get(workers + "101", headers=bearer("fixture-m3")).json()["items"][0][
            "workerId"
        ]
        == uid
    )
    assert client.get(workers + "202", headers=bearer("fixture-m3")).status_code == 403
    assert (
        mutate(
            client,
            "PUT",
            d28,
            {**grant, "expectedVersion": 1, "permissions": []},
            "revoke",
            admin,
        ).status_code
        == 200
    )
    assert (
        mutate(client, "POST", d02, check, "after-removal", "fixture-m2").json()[
            "allowed"
        ]
        is False
    )
    assert (
        client.get(
            "/api/v1/d/rooms?purpose=WHOLE_ROOM", headers=bearer(student)
        ).status_code
        == 403
    )


def test_versioned_role_email_and_audit_record(directory):
    client, path, uid = directory
    admin = login(client, "admin", "login-admin")
    role = "/api/v1/d/roles/reviewer"
    payload = {
        "name": "审批人",
        "permissions": ["M2_APPROVE_L1"],
        "expectedVersion": 0,
        "reason": "授权",
    }
    assert mutate(client, "PUT", role, payload, "role", admin).status_code == 200
    assert mutate(client, "PUT", role, payload, "stale", admin).status_code == 409
    roles = f"/api/v1/d/users/{uid}/roles"
    assignment = {
        "subjectId": uid,
        "roleIds": ["reviewer"],
        "expectedVersion": 0,
        "reason": "配置角色",
    }
    assert mutate(client, "PUT", roles, assignment, "assign", admin).json()[
        "roleIds"
    ] == ["reviewer"]
    assert client.get(roles, headers=bearer(admin)).json()["version"] == 1
    email = f"/api/v1/d/users/{uid}/email"
    assert (
        mutate(
            client,
            "PATCH",
            email,
            {"expectedVersion": 1, "email": "new@example.test"},
            "email",
            admin,
        ).json()["version"]
        == 2
    )
    with closing(sqlite3.connect(path)) as db:
        rows = db.execute(
            "SELECT action,before_value,after_value FROM d_identity_changes"
        ).fetchall()
    assert {row[0] for row in rows} == {"role", "assignment", "email"}
    assert all("fixture-password" not in row[2] for row in rows)
