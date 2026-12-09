"""Exercise D identity through the actual API and an isolated SQLite database."""

import sqlite3
from contextlib import closing

import pytest
from fastapi.testclient import TestClient

from backend.modules.d.identity import identity_db
from backend.modules.d.main import app
from backend.modules.d.rbac import IDENTITY_ADMIN, access_for, provision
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
    register_key = "request-" + "a" * 256
    account = register(client, key=register_key)
    assert account.status_code == 201
    user_id = account.json()["userId"]
    assert register(client, key=register_key).json() == account.json()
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
    assert migrate(database) == [
        "d_002_identity.sql",
        "d_003_identity_authorization.sql",
        "d_004_identity_delegation.sql",
    ]
    assert migrate(database) == []
    with closing(sqlite3.connect(database)) as connection:
        assert connection.execute(
            "SELECT max_hours FROM d_reservation_policy"
        ).fetchone() == (3,)
        assert connection.execute("SELECT count(*) FROM d_id_users").fetchone() == (0,)


def test_role_and_grant_writes_enforce_scope_version_and_replay(identity_client):
    client, database = identity_client
    student = register(client).json()["userId"]
    student_token = login(client).json()["accessToken"]
    assert (
        client.get(
            PREFIX + "/permissions", headers=headers("read", student_token)
        ).status_code
        == 403
    )
    admin = provision(
        database,
        "audit-admin",
        "admin@example.test",
        DEMO_PASSWORD,
        "合成管理员",
        identity_admin=True,
    )
    admin_token = login(client, number="audit-admin").json()["accessToken"]

    def write(to, key, body, token=admin_token, method="PUT"):
        return client.request(
            method, PREFIX + to, headers=headers(key, token), json=body
        )

    catalogue = client.get(
        PREFIX + "/permissions", headers=headers("read", admin_token)
    )
    assert catalogue.status_code == 200
    assert IDENTITY_ADMIN in {item["permission"] for item in catalogue.json()["items"]}
    assert (
        client.get(
            PREFIX + "/roles?size=1", headers=headers("read", admin_token)
        ).json()["items"][0]["version"]
        == 1
    )
    role = {
        "name": "一级审批人",
        "permissions": ["M2_APPROVE_L1"],
        "expectedVersion": 0,
        "reason": "测试审批职责",
    }
    create = write("/roles/reviewer", "create-role", role)
    assert create.status_code == 200
    assert create.json()["version"] == 1
    assert write("/roles/reviewer", "create-role", role).json() == create.json()
    assert (
        write("/roles/reviewer", "create-role", role | {"name": "不同名称"}).status_code
        == 409
    )
    assert write("/roles/reviewer", "stale-create", role).status_code == 409
    assert (
        write(
            "/roles/unknown", "unknown", role | {"permissions": ["UNKNOWN"]}
        ).status_code
        == 422
    )

    assignment_path = f"/users/{student}/roles"
    assignment = {
        "subjectId": student,
        "roleIds": ["reviewer"],
        "expectedVersion": 0,
        "reason": "测试角色分配",
    }
    assert (
        client.get(
            PREFIX + assignment_path, headers=headers("read", admin_token)
        ).status_code
        == 404
    )
    assert (
        write(
            assignment_path, "mismatched", assignment | {"subjectId": admin}
        ).status_code
        == 422
    )
    assigned = write(assignment_path, "assign-role", assignment)
    assert assigned.status_code == 200
    assert (
        client.get(
            PREFIX + assignment_path, headers=headers("read", admin_token)
        ).json()
        == assigned.json()
    )
    assert write(assignment_path, "stale-assignment", assignment).status_code == 409
    assert (
        write(
            assignment_path,
            "bootstrap",
            assignment
            | {
                "expectedVersion": 1,
                "roleIds": ["d-identity-bootstrap"],
            },
        ).status_code
        == 403
    )

    grant = {
        "expectedVersion": 0,
        "subjectId": student,
        "roomIds": ["101"],
        "permissions": ["M2_APPROVE_L2"],
        "reason": "测试教室范围",
    }
    assert write("/grants/room-101", "grant", grant).status_code == 200
    assert (
        write(
            "/grants/unknown", "unknown-room", grant | {"roomIds": ["999"]}
        ).status_code
        == 422
    )
    assert (
        write("/grants/abuse", "student-grant", grant, token=student_token).status_code
        == 403
    )
    with identity_db(database) as db:
        access = access_for(db, student)
        assert access.allows("M2_APPROVE_L1", "102")
        assert access.allows("M2_APPROVE_L2", "101")
        assert not access.allows("M2_APPROVE_L2", "102")
        assert db.execute("SELECT count(*) FROM d_id_audit_pending").fetchone()[0] == 3

    mail = {"expectedVersion": 1, "email": "new-address@example.test"}
    changed_email = write(
        f"/users/{student}/email", "modify-email", mail, method="PATCH"
    )
    assert changed_email.status_code == 200
    assert changed_email.json() == {
        "userId": student,
        "email": mail["email"],
        "version": 2,
    }
    assert (
        write(f"/users/{student}/email", "modify-email", mail, method="PATCH").json()
        == changed_email.json()
    )
    with identity_db(database) as db:
        audit = db.execute(
            "SELECT actor_id,after_summary FROM d_id_audit_pending WHERE action='D39'"
        ).fetchall()
        assert len(audit) == 1
        assert audit[0]["actor_id"] == admin
        assert mail["email"] not in audit[0]["after_summary"]


def test_limited_identity_admin_cannot_delegate_beyond_permissions(identity_client):
    client, database = identity_client
    provision(
        database,
        "root",
        "root@example.test",
        DEMO_PASSWORD,
        "合成初始管理员",
        identity_admin=True,
    )
    restricted_id = provision(
        database, "limited", "limited@example.test", DEMO_PASSWORD, "合成受限管理员"
    )
    root_token = login(client, number="root").json()["accessToken"]
    restricted_token = login(client, number="limited").json()["accessToken"]
    assert (
        client.put(
            PREFIX + "/roles/limited",
            headers=headers("create-limited", root_token),
            json={
                "name": "有限身份管理",
                "permissions": [IDENTITY_ADMIN],
                "expectedVersion": 0,
                "reason": "演示",
            },
        ).status_code
        == 200
    )
    assert (
        client.put(
            PREFIX + f"/users/{restricted_id}/roles",
            headers=headers("assign-limited", root_token),
            json={
                "subjectId": restricted_id,
                "roleIds": ["limited"],
                "expectedVersion": 0,
                "reason": "演示",
            },
        ).status_code
        == 200
    )
    assert (
        client.put(
            PREFIX + "/roles/escalation",
            headers=headers("blocked", restricted_token),
            json={
                "name": "额外权限",
                "permissions": ["M3_WORK"],
                "expectedVersion": 0,
                "reason": "测试",
            },
        ).status_code
        == 403
    )


def test_service_delegation_is_actor_module_action_room_and_session_bound(
    identity_client, monkeypatch
):
    from backend.modules.d.delegation import issue_reference

    client, database = identity_client
    monkeypatch.setenv("D_M1_SERVICE_TOKEN", "a" * 32)
    monkeypatch.setenv("D_M2_SERVICE_TOKEN", "b" * 32)
    monkeypatch.setenv("D_M3_SERVICE_TOKEN", "c" * 32)
    admin = provision(
        database,
        "approver",
        "approver@example.test",
        DEMO_PASSWORD,
        "合成身份管理员",
        identity_admin=True,
    )
    target = register(client).json()["userId"]
    admin_token = login(client, number="approver").json()["accessToken"]
    user_token = login(client).json()["accessToken"]
    target_grant = {
        "expectedVersion": 0,
        "subjectId": target,
        "permissions": ["M2_APPROVE_L1"],
        "roomIds": ["101"],
        "reason": "验证点位限定",
    }
    grant_path = PREFIX + "/grants/delegation-101"
    assert (
        client.put(
            grant_path, headers=headers("grant", admin_token), json=target_grant
        ).status_code
        == 200
    )
    reference = issue_reference(database, user_token, "M2", "M2_APPROVE_L1", "101")
    body = {
        "delegation": {"actorId": target, "authorizationRef": reference},
        "action": "M2_APPROVE_L1",
        "roomId": "101",
    }

    def verify(payload, key="check", token="b" * 32):
        return client.post(
            "/service/v1/d/authorization-checks",
            headers=headers(key, token),
            json=payload,
        )

    allowed = verify(body)
    assert allowed.status_code == 200 and allowed.json()["allowed"] is True
    assert verify(body).json() == allowed.json()
    assert verify(body, token=user_token).status_code == 401
    assert verify(body, token="c" * 32).status_code == 403
    assert verify(body | {"roomId": "102"}).status_code == 403
    assert verify(body | {"action": "M2_APPROVE_L2"}).status_code == 403
    assert (
        verify(
            body | {"delegation": {"actorId": admin, "authorizationRef": reference}}
        ).status_code
        == 403
    )
    other = issue_reference(database, user_token, "M2", "M2_APPROVE_L1", "101")
    assert (
        verify(
            body | {"delegation": {"actorId": target, "authorizationRef": other}}
        ).status_code
        == 409
    )

    assert (
        client.put(
            grant_path,
            headers=headers("revoke", admin_token),
            json=target_grant | {"permissions": [], "expectedVersion": 1},
        ).status_code
        == 200
    )
    denied = verify(body)
    assert denied.status_code == 200 and denied.json()["allowed"] is False
    assert (
        denied.json()["authorizationVersion"] != allowed.json()["authorizationVersion"]
    )
    assert (
        client.post(
            PREFIX + "/sessions/logout", headers=headers("logout", user_token)
        ).status_code
        == 200
    )
    assert verify(body).status_code == 403

    # A trusted M3 service is still not proof of an authorized human dispatcher.
    workers = "/service/v1/d/maintenance-workers?roomId=101"
    assert client.get(workers, headers=headers("workers", "b" * 32)).status_code == 403
    worker_denial = client.get(workers, headers=headers("workers", "c" * 32))
    assert worker_denial.status_code == 503
    assert worker_denial.json()["code"] == "DISPATCH_AUTHORIZATION_UNAVAILABLE"
