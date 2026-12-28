"""RBAC-01: upgrade an actual D database and check grants over loopback HTTP."""

import json
import sqlite3
from contextlib import closing

import pytest

from backend.modules.d.identity import provision_staff
from backend.runtime.delegation import reference
from database.migrate import D_MIGRATIONS, CodeVersionTooOld, migrate
from database.seed_demo import seed
from tests.test_m2_http import PASSWORD, D, bearer, directory_app, login, network, write


@pytest.mark.parametrize("roles", [["review"], [], ["missing"], ["review", "review"]])
def test_assignment_upgrade(tmp_path, roles):
    path = tmp_path / "old.sqlite3"
    old = D_MIGRATIONS[:10]
    migrate(path, names=old)
    uid = provision_staff(path, "staff", PASSWORD, "staff@example.test", "staff")
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("""INSERT INTO d_identity_roles(role_id,name,permissions,version)
            VALUES ('review','review','["M2_APPROVE_L1"]',4)""")
        db.execute(
            """INSERT INTO d_identity_assignments(user_id,role_ids,version)
            VALUES (?,?,7)""",
            (uid, json.dumps(roles)),
        )
        db.execute(
            """INSERT INTO d_identity_grants(grant_id,user_id,permissions,room_ids,version)
            VALUES ('limited',?,'["M3_REPORT"]','["203"]',2)""",
            (uid,),
        )
    if "missing" in roles or len(roles) != len(set(roles)):
        with pytest.raises(sqlite3.IntegrityError):
            migrate(path)
        with closing(sqlite3.connect(path)) as db:
            assert "enabled" not in {
                r[1] for r in db.execute("PRAGMA table_info(d_identity_roles)")
            }
            assert db.execute(
                "SELECT count(*) FROM d_foundation_migrations"
            ).fetchone()[0] == len(old)
            assert db.execute("SELECT role_ids FROM d_identity_assignments").fetchone()[
                0
            ] == json.dumps(roles)
        return
    assert migrate(path) == list(D_MIGRATIONS[10:])
    assert not migrate(path)
    with pytest.raises(CodeVersionTooOld):
        migrate(path, names=old)
    with closing(sqlite3.connect(path)) as db:
        scopes, version = db.execute(
            "SELECT role_scopes,version FROM d_identity_assignments"
        ).fetchone()
        assert version == 7
        assert json.loads(scopes) == [
            dict(roleId=rid, scope="ALL", roomIds=[]) for rid in roles
        ]
        assert db.execute(
            "SELECT enabled,protected,version FROM d_identity_roles WHERE role_id='review'"
        ).fetchone() == (1, 0, 4)
        assert db.execute(
            "SELECT room_ids,version FROM d_identity_grants"
        ).fetchone() == ('["203"]', 2)


def test_scoped_roles_over_http(tmp_path, monkeypatch):
    path = tmp_path / "directory.sqlite3"
    monkeypatch.setenv("CAMPUS_ENV", "test")
    monkeypatch.setenv("D_DB_PATH", str(path))
    monkeypatch.setenv("M2_D_SERVICE_TOKEN", "rbac-test-service")
    migrate(path)
    seed(path)
    provision_staff(
        path, "admin", PASSWORD, "admin@example.test", "admin", administrator=True
    )
    uid = provision_staff(path, "zhang", PASSWORD, "zhang@example.test", "Zhang")
    wang_id = provision_staff(path, "wang", PASSWORD, "wang@example.test", "Wang")
    with network(directory_app) as client:
        admin = login(client, "admin")
        teacher = login(client, "zhang")
        wang = login(client, "wang")
        roles = ["review", "manage"]
        for rid, code in zip(roles, ["M2_APPROVE_L1", "ROOM_MANAGE"], strict=True):
            body = dict(name=rid, permissions=[code], expectedVersion=0, reason="role")
            assert (
                write(client, D + "/roles/" + rid, admin, rid, body, "PUT").status_code
                == 200
            )
        url = f"{D}/users/{uid}/roles"
        scopes = [
            dict(roleId="review", scope="SELECTED", roomIds=["202"]),
            dict(roleId="manage", scope="SELECTED", roomIds=["203"]),
        ]
        legacy = dict(subjectId=uid, roleIds=roles, reason="scope", expectedVersion=0)
        payload = dict(legacy, roleScopes=scopes)

        def assign(key, body):
            return write(client, url, admin, key, body, "PUT")

        assert write(client, url, teacher, "self", payload, "PUT").status_code == 403
        for i, bad in enumerate([[], ["202", "202"], ["999"]]):
            invalid = [dict(scopes[0], roomIds=bad), scopes[1]]
            assert (
                assign(f"bad-{i}", dict(payload, roleScopes=invalid)).status_code == 422
            )
        assert (
            assign("reversed", dict(payload, roleScopes=scopes[::-1])).status_code
            == 422
        )
        assert assign("assign", payload).status_code == 200
        assert assign("assign", payload).json()["version"] == 1
        assert assign("stale", payload).status_code == 409
        assert assign("legacy", dict(legacy, expectedVersion=1)).status_code == 409
        assert client.get(url, headers=bearer(admin)).json()["roleScopes"] == scopes
        context = client.get(D + "/context", headers=bearer(teacher)).json()
        assert context["permissionRooms"] == {
            "M2_APPROVE_L1": ["202"],
            "ROOM_MANAGE": ["203"],
        }

        def allows(room, token=teacher, actor=uid):
            action = "M2_APPROVE_L1"
            delegation = dict(
                actorId=actor,
                authorizationRef=reference(token, "M2", actor, action, room),
            )
            check = dict(delegation=delegation, action=action, roomId=room)
            return write(
                client,
                "/service/v1/d/authorization-checks",
                "rbac-test-service",
                "check-" + room,
                check,
            ).json()["allowed"]

        assert allows("202") and not allows("203")
        assert (
            assign(
                "revoke",
                dict(
                    payload,
                    expectedVersion=1,
                    roleIds=["manage"],
                    roleScopes=scopes[1:],
                ),
            ).status_code
            == 200
        )
        assert not allows("202")
        assert not allows("202", wang, wang_id)
        handover = dict(
            subjectId=wang_id,
            roleIds=["review"],
            roleScopes=scopes[:1],
            expectedVersion=0,
            reason="handover",
        )
        assert (
            write(
                client, f"{D}/users/{wang_id}/roles", admin, "handover", handover, "PUT"
            ).status_code
            == 200
        )
        assert allows("202", wang, wang_id)
        assert not allows("203", wang, wang_id)
        assert not allows("202")
        assert client.get(D + "/context", headers=bearer(teacher)).json()[
            "permissions"
        ] == ["ROOM_MANAGE"]
    with closing(sqlite3.connect(path)) as db:
        entries = [
            json.loads(r[0])
            for r in db.execute("SELECT record FROM d_audit_events ORDER BY rowid")
        ]
    assignments = [r for r in entries if r["action"] == "assignment"]
    assert len(assignments) == 3
    change = next(c for c in assignments[1]["changes"] if c["field"] == "roleScopes")
    assert "review=202" in change["before"] and "review=202" not in change["after"]
