"""RBAC-02 real D loopback HTTP and isolated SQLite upgrade checks."""

import json
import sqlite3
from contextlib import closing
from uuid import uuid4

import pytest

from backend.modules.d.identity import provision_staff, register
from backend.runtime.delegation import reference
from database.migrate import D_MIGRATIONS, migrate
from database.seed_demo import seed
from tests.test_m2_http import PASSWORD, D, bearer, directory_app, login, network, write


@pytest.fixture
def directory(tmp_path, monkeypatch):
    path = tmp_path / "directory.sqlite3"
    monkeypatch.setenv("CAMPUS_ENV", "test")
    monkeypatch.setenv("D_DB_PATH", str(path))
    monkeypatch.setenv("M2_D_SERVICE_TOKEN", "rbac-network")
    migrate(path)
    seed(path)
    ids = {}
    for account, name in [("admin", "管理员"), ("zhang", "张老师"), ("wang", "王老师")]:
        ids[account] = provision_staff(
            path,
            account,
            PASSWORD,
            account + "@example.test",
            name,
            administrator=account == "admin",
        )
    ids["student"] = register(path, "reg", "student", PASSWORD, "student@example.test")[
        "userId"
    ]
    with network(directory_app) as client:
        admin = login(client, "admin")
        teacher = login(client, "zhang")

        def get(url, status=200, **params):
            response = client.get(D + url, headers=bearer(admin), params=params)
            assert response.status_code == status, response.text
            return response.json()

        def put(url, body, status=200, key=None):
            response = write(client, D + url, admin, key or uuid4().hex, body, "PUT")
            assert response.status_code == status, response.text
            return response.json()

        yield client, get, put, teacher, ids, path


def assignment(uid, scopes, version=0):
    return dict(
        subjectId=uid,
        roleIds=list(scopes),
        expectedVersion=version,
        reason="调整分工",
        roleScopes=[
            dict(roleId=k, scope="SELECTED" if v else "ALL", roomIds=v)
            for k, v in scopes.items()
        ],
    )


def test_directory_visibility_and_scope_filter(directory):
    client, get, put, teacher, ids, path = directory
    for endpoint in [
        "/roles",
        "/permissions",
        "/users",
        "/roles/missing/members",
        "/users/missing/effective-access",
        "/role-scope-rooms",
    ]:
        assert client.get(D + endpoint).status_code == 401
        assert client.get(D + endpoint, headers=bearer(teacher)).status_code == 403
    for endpoint in [
        "/roles/missing/members",
        "/users/missing/effective-access",
    ]:
        get(endpoint, 404)
    get("/role-scope-rooms", 404, roleId="missing")
    get("/users", 422, page=0)
    get("/roles", 422, size=101)
    get("/users", 422, keyword="")
    roles = get("/roles")["items"]
    assert len(roles) == 17 and sum(r["protected"] for r in roles) == 2
    assert sum(r["memberCount"] for r in roles) == 2
    assert get("/roles", keyword="一级审批")["items"][0]["roleId"] == "preset.review-l1"
    codes = {c["permission"]: c for c in get("/permissions")["items"]}
    for role in roles:
        for code in role["permissions"]:
            assert role["roleId"] in codes[code]["roleIds"]
            assert codes[code]["assignable"] != role["protected"]
            assert set(codes[code]["requires"]) <= set(role["permissions"])
    assert codes["ROOM_POLICY_EDIT"]["scopeType"] == "GLOBAL"
    assert codes["M2_REVIEW_L1_APPROVE"]["requires"] == ["M2_REVIEW_L1_READ"]
    student = get("/roles/preset.student/members")["items"][0]["account"]
    assert student["userId"] == ids["student"] and student["accountType"] == "STUDENT"
    student_sources = get("/users/" + ids["student"] + "/effective-access")["sources"]
    assert len([s for s in student_sources if s["sourceType"] == "STUDENT"]) == 10
    assert not any(s["permission"] == "M3_REPORT" for s in student_sources)
    assert not any(
        s["permission"] == "D_AUDIT_READ"
        for s in get("/users/" + ids["admin"] + "/effective-access")["sources"]
    )
    rid = "preset.review-l1"
    for who in ("zhang", "wang"):
        uid = ids[who]
        put(
            f"/users/{uid}/roles",
            assignment(uid, {rid: ["202"], "preset.rooms": ["203"]}),
        )
    assert not get("/users", roleId=rid, roomId="203")["items"]
    assert get("/users", keyword="ZHANG", roleId=rid, roomId="202")["items"] == [
        dict(
            account="zhang",
            displayName="张老师",
            userId=ids["zhang"],
            accountType="STAFF",
        )
    ]
    for url, params in [
        ("/users", dict(keyword="老师", roomId="202")),
        ("/roles/" + rid + "/members", {}),
    ]:
        pages = [get(url, page=i, size=1, **params) for i in (1, 2, 3)]
        assert [p["hasMore"] for p in pages] == [True, False, False]
        assert not pages[-1]["items"]
        items = [p["items"][0] for p in pages[:2]]
        if not params:
            assert all(
                i["version"] == 1 and i["assignment"]["roomIds"] == ["202"]
                for i in items
            )
            items = [i["account"] for i in items]
        assert [i["userId"] for i in items] == sorted([ids["zhang"], ids["wang"]])
    assert get("/roles", keyword=rid)["items"][0]["memberCount"] == 2
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("UPDATE d_rooms SET disabled=1 WHERE room_id='101'")
    assert get("/role-scope-rooms", roleId="preset.reporter")["items"][0]["disabled"]
    assert [r["roomId"] for r in get("/role-scope-rooms", roleId=rid)["items"]] == [
        "202",
        "203",
        "301",
        "302",
        "303",
    ]


def test_live_edit_pause_replay_and_sources(directory):
    client, get, put, teacher, ids, path = directory
    uid = ids["zhang"]
    url = f"/users/{uid}/roles"
    action = "M2_REVIEW_L1_READ"

    def allows(code, room):
        proof = reference(teacher, "M2", uid, code, room)
        response = write(
            client,
            "/service/v1/d/authorization-checks",
            "rbac-network",
            uuid4().hex,
            dict(
                action=code,
                roomId=room,
                delegation=dict(actorId=uid, authorizationRef=proof),
            ),
        )
        assert response.status_code == 200
        return response.json()["allowed"]

    role = dict(
        name="交接",
        description="临时授权",
        permissions=[action],
        expectedVersion=0,
        reason="新建",
    )
    put("/roles/temp", role)
    scopes = {"temp": ["202"], "preset.rooms": ["203"], "preset.reports": ["203"]}
    put(url, assignment(uid, scopes))
    assert (
        allows(action, "202")
        and not allows(action, "203")
        and not allows("M2_APPROVE_L1", "202")
    )
    changed = dict(
        name="交接",
        permissions=[action, "M1_ROOM_REPORT"],
        expectedVersion=1,
        reason="增加查询",
    )
    put("/roles/temp", changed, 409)
    version = get("/roles", keyword="交接")["items"][0]["version"]
    result = put("/roles/temp", dict(changed, expectedVersion=version))
    assert result["description"] == "临时授权"

    def context():
        return client.get(D + "/context", headers=bearer(teacher)).json()[
            "permissionRooms"
        ]

    assert context()["M1_ROOM_REPORT"] == ["202", "203"]
    assert context()["ROOM_DISABLE"] == ["203"]
    pause = dict(
        changed, expectedVersion=result["version"], enabled=False, reason="停用"
    )
    paused = put("/roles/temp", pause, key="pause")
    assert not paused["enabled"] and not allows(action, "202")
    assert context()["M1_ROOM_REPORT"] == ["203"]
    assert get(url)["roleScopes"] == assignment(uid, scopes)["roleScopes"]
    assert put("/roles/temp", pause, key="pause") == paused
    put("/roles/temp", dict(pause, enabled=True), 409, key="pause")
    put("/roles/temp", pause, 409)
    preserved = put("/roles/temp", dict(changed, expectedVersion=paused["version"]))
    assert not preserved["enabled"]
    put(
        "/roles/temp", dict(changed, expectedVersion=preserved["version"], enabled=True)
    )
    assert allows(action, "202")
    assert len(get("/roles/temp/members")["items"]) == 1
    with closing(sqlite3.connect(path)) as db:
        records = [
            json.loads(r[0]) for r in db.execute("SELECT record FROM d_audit_events")
        ]
    assert (
        sum(
            dict(field="enabled", before=True, after=False) in r["changes"]
            for r in records
        )
        == 1
    )


def test_direct_grants_do_not_override_role_scope(directory):
    client, get, put, teacher, ids, _ = directory
    uid = ids["zhang"]
    put(f"/users/{uid}/roles", assignment(uid, {"preset.codes": ["202"]}))
    grant = dict(
        subjectId=uid,
        permissions=["ROOM_CODE_DISPLAY"],
        roomIds=["202", "203"],
        expectedVersion=0,
        reason="旧授权",
    )
    put("/grants/old", grant)

    def sources():
        access = get(f"/users/{uid}/effective-access")
        return [
            (r["sourceType"], r["roomIds"])
            for r in access["sources"]
            if r["permission"] == "ROOM_CODE_DISPLAY"
        ]

    assert sources() == [("ROLE", ["202"]), ("GRANT", ["202", "203"])]
    put("/grants/old", dict(grant, expectedVersion=1, roomIds=["203"]))
    assert sources() == [("ROLE", ["202"]), ("GRANT", ["203"])]
    put("/grants/old", dict(grant, expectedVersion=2, permissions=[], roomIds=[]))
    assert sources() == [("ROLE", ["202"])]
    assert get(f"/users/{uid}/effective-access")["grants"][0]["version"] == 3
    assert client.get(D + "/context", headers=bearer(teacher)).json()[
        "permissionRooms"
    ] == {"ROOM_CODE_DISPLAY": ["202"]}


def test_protected_roles_prerequisites_and_global_scope(directory):
    _, get, put, _, ids, _ = directory
    uid = ids["zhang"]
    role = dict(name="普通", permissions=[], expectedVersion=0, reason="校验")
    for code in [
        "D_ROLE_EDIT",
        "M1_RESERVE",
        "unknown",
        "M3_FINISH",
        "ROOM_WINDOW_EDIT",
        "M2_REVIEW_L2_APPROVE",
        "M3_ASSIGN",
    ]:
        put("/roles/bad", dict(role, permissions=[code]), 422)
    for rid in ("preset.student", "preset.admin"):
        put("/roles/" + rid, dict(role, expectedVersion=1), 403)
        put(f"/users/{uid}/roles", assignment(uid, {rid: []}), 403)
    for rid, room in [("preset.policy", "202"), ("preset.review-l1", "101")]:
        put(f"/users/{uid}/roles", assignment(uid, {rid: [room]}), 422)
    admin = ids["admin"]
    put(f"/users/{admin}/roles", assignment(admin, {"preset.rooms": []}), 403)
    grant = dict(
        subjectId=admin,
        permissions=["ROOM_MANAGE"],
        roomIds=["101"],
        expectedVersion=0,
        reason="越权",
    )
    put("/grants/self", grant, 403)
    put("/grants/bad", dict(grant, subjectId=uid, permissions=["D_ROLE_EDIT"]), 422)
    put(f"/users/{uid}/roles", assignment(uid, {"preset.rooms": ["203"]}))
    current = get("/roles", keyword="教室管理员")["items"][0]
    put(
        "/roles/preset.rooms",
        dict(
            role, expectedVersion=current["version"], permissions=["ROOM_POLICY_EDIT"]
        ),
        409,
    )
    put(f"/users/{uid}/roles", assignment(uid, {"preset.policy": []}, 1))
    policy = next(
        s
        for s in get(f"/users/{uid}/effective-access")["sources"]
        if s["permission"] == "ROOM_POLICY_EDIT"
    )
    assert policy["scopeType"] == "GLOBAL" and not policy["roomIds"]


def test_upgrade_collision_and_indirect_self_grant(tmp_path, monkeypatch):
    path = tmp_path / "directory.sqlite3"
    monkeypatch.setenv("D_DB_PATH", str(path))
    monkeypatch.setenv("CAMPUS_ENV", "test")
    migrate(path, names=D_MIGRATIONS[:11])
    uid = provision_staff(
        path, "admin", PASSWORD, "admin@example.test", "Admin", administrator=True
    )
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("""INSERT INTO d_identity_roles(role_id,name,permissions,version)
            VALUES ('preset.admin','最高管理员','["M3_REPORT"]',7)""")
        db.execute(
            """INSERT INTO d_identity_assignments(user_id,role_ids,role_scopes,version)
            VALUES (?, '["preset.admin"]','[{"roleId":"preset.admin","scope":"ALL","roomIds":[]}]',2)""",
            (uid,),
        )
    assert migrate(path) == list(D_MIGRATIONS[11:])
    assert migrate(path) == []
    seed(path)
    with network(directory_app) as client:
        token = login(client, "admin")
        roles = client.get(D + "/roles", headers=bearer(token)).json()["items"]
        assert len(roles) == 18
        old = next(r for r in roles if r["roleId"] == "preset.admin")
        assert not old["protected"] and old["version"] == 7
        assert client.get(D + "/context", headers=bearer(token)).json()[
            "permissions"
        ] == ["M3_REPORT"]
        assert (
            write(
                client,
                D + "/roles/preset.admin",
                token,
                "edit",
                dict(
                    name="old",
                    permissions=["ROOM_MANAGE"],
                    expectedVersion=7,
                    reason="自授权",
                ),
                "PUT",
            ).status_code
            == 403
        )


def test_audit_failure_rolls_back_role_and_assignment_versions(directory):
    _, get, put, _, ids, path = directory
    uid = ids["wang"]
    data = assignment(uid, {"preset.rooms": ["202"]})
    url = f"/users/{uid}/roles"
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("""CREATE TRIGGER fail_audit BEFORE INSERT ON d_audit_events
            BEGIN SELECT RAISE(ABORT,'injected'); END""")
    put(url, data, 503, key="retry")
    assert get("/permission-changes")["items"] == []
    assert get("/roles", keyword="preset.rooms")["items"][0]["version"] == 1
    get(url, 404)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("DROP TRIGGER fail_audit")
    assert put(url, data, key="retry")["version"] == 1
    assert get("/roles", keyword="preset.rooms")["items"][0]["version"] == 2


def test_admin_preview_history_and_replay(directory):
    client, get, put, teacher, ids, path = directory
    admin = login(client, "admin")
    uid = ids["zhang"]
    change = assignment(uid, {"preset.review-l1": ["202"]})
    url = "/users/" + uid + "/roles"

    def preview(change, token=admin, status=200):
        res = write(
            client,
            D + "/permission-preview",
            token,
            uuid4().hex,
            dict(targetId=uid, change=change),
        )
        assert res.status_code == status, res.text
        return res.json()

    preview(change, teacher, 403)
    assert (
        client.get(D + "/permission-changes", headers=bearer(teacher)).status_code
        == 403
    )
    assert client.get(D + "/permission-changes").status_code == 401
    get("/audit-events", 403)
    get("/permission-changes", 422, dateFrom="2026-12-03", dateTo="2026-12-01")
    result = preview(change)
    assert {"permission": "M2_REVIEW_L1_READ", "roomIds": ["202"]} in result["members"][
        0
    ]["added"]
    assert not get("/permission-changes")["items"]
    get(url, 404)
    confirmed = dict(change, previewHash=result["previewHash"])
    put(url, dict(confirmed, reason="更换原因"), 409)
    with closing(sqlite3.connect(path)) as db:
        count = db.execute("SELECT count(*) FROM d_audit_events").fetchone()[0]
        first = put(url, confirmed, key="save-preview")
        assert put(url, confirmed, key="save-preview") == first
        assert (
            db.execute("SELECT count(*) FROM d_audit_events").fetchone()[0] == count + 1
        )
    assert (
        len(get("/permission-changes", keyword="zhang", action="assignment")["items"])
        == 1
    )
    assert not get("/permission-changes", subjectId=ids["wang"])["items"]
    later = assignment(uid, {"preset.review-l1": ["203"]}, 1)
    later["reason"] = "密码 123456"
    later["previewHash"] = preview(later)["previewHash"]
    put(url, later)
    page = get("/permission-changes", size=1)
    assert page["hasMore"]
    record = page["items"][0]
    assert "202" in str(record["before"]) and "203" in str(record["after"])
    assert "123456" not in str(page) and "@" not in str(page) and uid not in str(page)
    assert (
        get("/permission-changes", size=1, page=2)["items"][0]["reason"] == "调整分工"
    )


def test_preview_rechecks_independent_sources_and_role_members(directory):
    client, get, put, _, ids, _ = directory
    admin = login(client, "admin")
    rid = "scoped"
    uid = ids["zhang"]

    def preview(target, change, status=200):
        res = write(
            client,
            D + "/permission-preview",
            admin,
            uuid4().hex,
            dict(targetId=target, change=change),
        )
        assert res.status_code == status, res.text
        return res.json()

    role = dict(
        name="测试角色", permissions=["M3_REPORT"], reason="创建", expectedVersion=0
    )
    put("/roles/" + rid, role)
    put("/users/" + uid + "/roles", assignment(uid, {rid: ["202"]}))
    update = dict(role, expectedVersion=2, enabled=False)
    proposal = preview(rid, update)
    assert proposal["members"][0]["removed"] == [
        dict(permission="M3_REPORT", roomIds=["202"])
    ]
    grant = dict(
        subjectId=uid,
        permissions=["M3_REPORT"],
        roomIds=["202"],
        expectedVersion=0,
        reason="旧授权",
    )
    preview("legacy", grant, 403)
    put("/grants/legacy", grant)
    put("/roles/" + rid, dict(update, previewHash=proposal["previewHash"]), 409)
    actual = preview(rid, update)
    assert not actual["members"][0]["removed"]
    assert (
        dict(permission="M3_REPORT", roomIds=["202"])
        in actual["members"][0]["retained"]
    )
    put("/roles/" + rid, dict(update, previewHash=actual["previewHash"]))
    revoke = dict(grant, expectedVersion=1, permissions=[], roomIds=[])
    token = preview("legacy", revoke)["previewHash"]
    put("/grants/legacy", dict(revoke, previewHash=token))
    assert not any(
        s["permission"] == "M3_REPORT"
        for s in get("/users/" + uid + "/effective-access")["sources"]
    )


def test_history_preserves_name_at_assignment_time(directory):
    _, get, put, _, ids, _ = directory
    role = dict(
        name="原岗位", permissions=["M1_ROOM_REPORT"], reason="创建", expectedVersion=0
    )
    put("/roles/sample", role)
    put(
        "/users/" + ids["wang"] + "/roles", assignment(ids["wang"], {"sample": ["202"]})
    )
    put("/roles/sample", dict(role, name="新岗位", expectedVersion=2))
    item = get("/permission-changes", keyword="wang")["items"][0]
    assert item["after"] == ["原岗位 · 202"]
    day = item["occurredAt"][:10]
    assert get("/permission-changes", dateFrom=day, dateTo=day, action="assignment")[
        "items"
    ] == [item]
