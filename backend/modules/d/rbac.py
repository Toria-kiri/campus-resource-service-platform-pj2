"""D-ID role and permission administration with scope-aware authorization."""

import hashlib
import json
import secrets
from dataclasses import dataclass
from uuid import uuid4

from .identity import IdentityError, identity_db, password_hash, read_session

IDENTITY_ADMIN = "IDENTITY_ADMIN"
PERMISSIONS = {
    IDENTITY_ADMIN: "管理 D 账号、角色和授权",
    "ROOM_MANAGE": "启停及配置教室",
    "M2_APPLY": "申请整室预约",
    "M2_APPROVE_L1": "一级审批",
    "M2_APPROVE_L2": "二级审批",
    "M2_AUDIT_READ": "读取授权范围的审批记录",
    "M3_REPORT": "提交报修",
    "M3_DISPATCH": "调度和派工",
    "M3_WORK": "处理维修任务",
    "M3_ACCEPT": "独立验收",
    "M3_RESOURCE_CONTROL": "确认维修资源影响",
}
BOOTSTRAP_ROLE = "d-identity-bootstrap"
EMPTY_CONTEXT = frozenset()


def forbidden():
    return IdentityError(403, "FORBIDDEN", "缺少所需的权限或授权范围")


def invalid():
    return IdentityError(422, "VALIDATION_ERROR", "请求引用了未知权限、角色或教室")


def version_conflict():
    return IdentityError(409, "VERSION_CONFLICT", "版本已经变化，请读取最新状态")


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


@dataclass
class Access:
    global_permissions: set[str]
    scoped_permissions: dict[str, set[str]]
    rooms: set[str]

    def allows(self, permission, room=None):
        return permission in self.global_permissions or (
            room is not None
            and room in self.scoped_permissions.get(permission, EMPTY_CONTEXT)
        )


def account(db, user_id):
    row = db.execute("SELECT * FROM d_id_users WHERE user_id=?", (user_id,)).fetchone()
    if row is None:
        raise IdentityError(404, "USER_NOT_FOUND", "用户不存在")
    return row


def access_for(db, user_id):
    user = account(db, user_id)
    global_permissions = set()
    for row in db.execute(
        """SELECT r.permissions FROM d_id_user_roles AS u
           JOIN d_id_roles AS r USING(role_id) WHERE u.user_id=?""",
        (user_id,),
    ):
        global_permissions.update(json.loads(row["permissions"]))
    scoped = {}
    for row in db.execute(
        "SELECT permissions,rooms FROM d_id_grants WHERE user_id=?", (user_id,)
    ):
        rooms = json.loads(row["rooms"])
        for permission in json.loads(row["permissions"]):
            scoped.setdefault(permission, set()).update(rooms)
    known_rooms = {row[0] for row in db.execute("SELECT room_id FROM d_rooms")}
    rooms = (
        known_rooms
        if user["student_number"] is not None or global_permissions
        else (set().union(*scoped.values()) & known_rooms)
    )
    return Access(global_permissions, scoped, rooms)


def context(path, token):
    with identity_db(path) as db:
        user_id = read_session(db, token)["user_id"]
        access = access_for(db, user_id)
        return {
            "userId": user_id,
            "permissions": sorted(
                access.global_permissions.union(access.scoped_permissions)
            ),
            "roomScopes": sorted(access.rooms),
        }


def require_admin(db, token):
    user_id = read_session(db, token)["user_id"]
    access = access_for(db, user_id)
    # The draft defines no identity-admin user scope mapping. Only unrestricted
    # identity administrators can operate on account-wide roles and email.
    if not access.allows(IDENTITY_ADMIN):
        raise forbidden()
    return user_id, access


def validate_permissions(permissions):
    if not set(permissions) <= PERMISSIONS.keys():
        raise invalid()


def require_global(access, permissions):
    if not set(permissions) <= access.global_permissions:
        raise forbidden()


def check_version(row, expected):
    if (row["version"] if row is not None else 0) != expected:
        raise version_conflict()


def command(path, token, operation, key, body, apply):
    digest = hashlib.sha256(encode(body).encode()).hexdigest()
    with identity_db(path, write=True) as db:
        actor, access = require_admin(db, token)
        prior = db.execute(
            """SELECT request_digest,response FROM d_id_commands
               WHERE actor_id=? AND operation=? AND request_key=?""",
            (actor, operation, key),
        ).fetchone()
        if prior:
            if prior["request_digest"] != digest:
                raise IdentityError(
                    409, "IDEMPOTENCY_CONFLICT", "同一请求编号的内容不同"
                )
            return json.loads(prior["response"])
        response, target, reason, before, after = apply(db, actor, access)
        db.execute(
            """INSERT INTO d_id_commands
               (actor_id,operation,request_key,request_digest,response) VALUES (?,?,?,?,?)""",
            (actor, operation, key, digest, encode(response)),
        )
        db.execute(
            """INSERT INTO d_id_audit_pending
               (actor_id,action,target_id,reason,before_summary,after_summary)
               VALUES (?,?,?,?,?,?)""",
            (
                actor,
                operation.split("/", 1)[0],
                target,
                reason,
                encode(before),
                encode(after),
            ),
        )
        return response


def role_view(row):
    return {
        "roleId": row["role_id"],
        "name": row["name"],
        "permissions": json.loads(row["permissions"]),
        "version": row["version"],
    }


def permissions_page(db):
    return {
        "items": [
            {"permission": code, "description": desc}
            for code, desc in sorted(PERMISSIONS.items())
        ]
    }


def roles_page(db, page, size):
    rows = db.execute(
        "SELECT * FROM d_id_roles ORDER BY role_id LIMIT ? OFFSET ?",
        (size + 1, (page - 1) * size),
    ).fetchall()
    return {
        "items": [role_view(row) for row in rows[:size]],
        "page": page,
        "size": size,
        "hasMore": len(rows) > size,
    }


def change_role(db, actor, access, role_id, body):
    old = db.execute("SELECT * FROM d_id_roles WHERE role_id=?", (role_id,)).fetchone()
    check_version(old, body["expectedVersion"])
    permissions = body["permissions"]
    validate_permissions(permissions)
    before = role_view(old) if old else None
    require_global(
        access, set(permissions) | set(before["permissions"] if before else [])
    )
    if role_id == BOOTSTRAP_ROLE:
        raise forbidden()
    version = body["expectedVersion"] + 1
    db.execute(
        """INSERT INTO d_id_roles (role_id,name,permissions,version) VALUES (?,?,?,?)
           ON CONFLICT(role_id) DO UPDATE SET name=excluded.name,
           permissions=excluded.permissions,version=excluded.version""",
        (role_id, body["name"], encode(sorted(permissions)), version),
    )
    result = {
        "roleId": role_id,
        "name": body["name"],
        "permissions": sorted(permissions),
        "version": version,
    }
    return result, role_id, body["reason"], before, result


def user_roles(db, user_id):
    account(db, user_id)
    assignment = db.execute(
        "SELECT version FROM d_id_role_assignments WHERE user_id=?", (user_id,)
    ).fetchone()
    role_ids = [
        row[0]
        for row in db.execute(
            "SELECT role_id FROM d_id_user_roles WHERE user_id=? ORDER BY role_id",
            (user_id,),
        )
    ]
    return {
        "subjectId": user_id,
        "roleIds": role_ids,
        "version": assignment["version"] if assignment else 0,
    }


def change_user_roles(db, actor, access, user_id, body):
    if user_id != body["subjectId"]:
        raise invalid()
    old = user_roles(db, user_id)
    if old["version"] != body["expectedVersion"]:
        raise version_conflict()
    for role_id in set(old["roleIds"]) | set(body["roleIds"]):
        if role_id == BOOTSTRAP_ROLE:
            raise forbidden()
        row = db.execute(
            "SELECT * FROM d_id_roles WHERE role_id=?", (role_id,)
        ).fetchone()
        if row is None:
            raise invalid()
        require_global(access, json.loads(row["permissions"]))
    version = old["version"] + 1
    db.execute(
        """INSERT INTO d_id_role_assignments (user_id,version) VALUES (?,?)
           ON CONFLICT(user_id) DO UPDATE SET version=excluded.version""",
        (user_id, version),
    )
    db.execute("DELETE FROM d_id_user_roles WHERE user_id=?", (user_id,))
    db.executemany(
        "INSERT INTO d_id_user_roles (user_id,role_id) VALUES (?,?)",
        [(user_id, role_id) for role_id in body["roleIds"]],
    )
    result = {
        "subjectId": user_id,
        "roleIds": sorted(body["roleIds"]),
        "version": version,
    }
    return result, user_id, body["reason"], old, result


def change_grant(db, actor, access, grant_id, body):
    user_id = body["subjectId"]
    account(db, user_id)
    permissions, rooms = sorted(set(body["permissions"])), sorted(set(body["roomIds"]))
    validate_permissions(permissions)
    old = db.execute(
        "SELECT * FROM d_id_grants WHERE grant_id=?", (grant_id,)
    ).fetchone()
    check_version(old, body["expectedVersion"])
    if old and old["user_id"] != user_id:
        raise version_conflict()
    if (permissions and not rooms) or not set(rooms) <= {
        row[0] for row in db.execute("SELECT room_id FROM d_rooms")
    }:
        raise invalid()
    before = None
    if old:
        before = {
            "permissions": json.loads(old["permissions"]),
            "roomIds": json.loads(old["rooms"]),
        }
    for grants, scope in [(permissions, rooms)] + (
        [(before["permissions"], before["roomIds"])] if before else []
    ):
        if any(
            not access.allows(permission, room)
            for permission in grants
            for room in scope
        ):
            raise forbidden()
    version = body["expectedVersion"] + 1
    db.execute(
        """INSERT INTO d_id_grants (grant_id,user_id,permissions,rooms,version)
           VALUES (?,?,?,?,?) ON CONFLICT(grant_id) DO UPDATE SET
           permissions=excluded.permissions,rooms=excluded.rooms,version=excluded.version""",
        (grant_id, user_id, encode(permissions), encode(rooms), version),
    )
    result = {
        "grantId": grant_id,
        "subjectId": user_id,
        "permissions": permissions,
        "roomIds": rooms,
        "version": version,
    }
    return result, user_id, body["reason"], before, result


def change_email(db, actor, access, user_id, body):
    user = account(db, user_id)
    old_version = user["email_version"]
    if old_version != body["expectedVersion"]:
        raise version_conflict()
    version = old_version + 1
    db.execute(
        "UPDATE d_id_users SET email=?,email_version=? WHERE user_id=?",
        (body["email"], version, user_id),
    )
    result = {"userId": user_id, "email": body["email"], "version": version}
    # The addresses are delivery data, not audit payload.
    return (
        result,
        user_id,
        "维护通知邮箱",
        {"version": old_version},
        {"version": version},
    )


def provision(path, login_name, email, password, display_name, *, identity_admin=False):
    salt = secrets.token_bytes(16)
    digest = password_hash(password, salt)
    user_id = uuid4().hex
    with identity_db(path, write=True) as db:
        if db.execute(
            "SELECT 1 FROM d_id_users WHERE account=?", (login_name,)
        ).fetchone():
            raise IdentityError(409, "ACCOUNT_EXISTS", "该账号已经存在")
        db.execute(
            """INSERT INTO d_id_users
               (user_id,account,email,password_salt,password_hash,display_name)
               VALUES (?,?,?,?,?,?)""",
            (user_id, login_name, email, salt, digest, display_name),
        )
        if identity_admin:
            db.execute(
                """INSERT INTO d_id_roles (role_id,name,permissions,version)
                   VALUES (?,?,?,1) ON CONFLICT(role_id) DO NOTHING""",
                (BOOTSTRAP_ROLE, "显式初始化身份管理员", encode(sorted(PERMISSIONS))),
            )
            db.execute(
                "INSERT INTO d_id_role_assignments (user_id,version) VALUES (?,1)",
                (user_id,),
            )
            db.execute(
                "INSERT INTO d_id_user_roles (user_id,role_id) VALUES (?,?)",
                (user_id, BOOTSTRAP_ROLE),
            )
    return user_id
