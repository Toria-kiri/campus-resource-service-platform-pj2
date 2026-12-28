"""D-owned account and authorization state; no business-module table access."""

import hashlib
import hmac
import json
import re
import secrets
import sqlite3
import time
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import uuid4

from backend.modules.d import audit
from backend.runtime.delegation import proof_key, signature
from database.migrate import D_MIGRATIONS, check_known_versions, connect_existing

PASSWORD_ROUNDS = 600_000
SESSION_SECONDS = 8 * 60 * 60
STUDENT_ACTIONS = {"M1_RESERVE", "M1_CHECK_IN"}
PERMISSIONS = {
    "M1_REPORT_READ": "按授权教室查询个人预约记录",
    "M1_VIOLATION_READ": "核实有关违约的预约详情",
    "ROOM_CODE_DISPLAY": "展示每日教室签到码",
    "ROOM_MANAGE": "启停及配置教室",
    "M2_APPLY": "申请整间教室",
    "M2_APPROVE_L1": "一级审批",
    "M2_APPROVE_L2": "二级审批",
    "D_AUDIT_READ": "按授权教室只读查询公共审计",
    "M2_AUDIT_READ": "只读审核整室申请历史",
    "M3_REPORT": "提交报修",
    "M3_DISPATCH": "调度工单",
    "M3_WORK": "维修工单",
    "M3_ACCEPT": "验收维修",
    "M3_RESOURCE_CONTROL": "管控维修资源限制",
}


class IdentityError(Exception):
    def __init__(self, status, code, message):
        self.status = status
        self.code = code
        self.message = message


def unauthenticated():
    return IdentityError(401, "UNAUTHENTICATED", "登录凭据无效或已失效")


def forbidden():
    return IdentityError(403, "FORBIDDEN", "没有本次操作的权限")


def conflict():
    return IdentityError(409, "CONFLICT", "请求内容、标识或记录版本冲突")


def unavailable():
    return IdentityError(503, "IDENTITY_DEPENDENCY_UNAVAILABLE", "可信授权依据尚不可用")


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def derive(password, salt):
    return hashlib.pbkdf2_hmac("sha256", password.encode(), salt, PASSWORD_ROUNDS).hex()


def password_hash(password):
    salt = secrets.token_bytes(16)
    return f"{salt.hex()}:{derive(password, salt)}"


def matches(password, encoded):
    salt, expected = encoded.split(":")
    return hmac.compare_digest(derive(password, bytes.fromhex(salt)), expected)


@contextmanager
def transaction(path, *, write=False):
    with closing(connect_existing(path, readonly=not write)) as db:
        db.row_factory = sqlite3.Row
        with db:
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            check_known_versions(db, D_MIGRATIONS)
            yield db


def account_value(row):
    return {
        "userId": row["user_id"],
        "studentNumber": row["student_number"],
        "email": row["registered_email"],
    }


def register(path, key, student_number, password, email):
    encoded = password_hash(password)
    with transaction(path, write=True) as db:
        row = db.execute(
            "SELECT * FROM d_identity_accounts WHERE account=?", (student_number,)
        ).fetchone()
        if row:
            if (
                row["registration_key"] != key
                or row["registered_email"] != email
                or not matches(password, row["password_hash"])
            ):
                raise conflict()
            return account_value(row)
        user_id = uuid4().hex
        db.execute(
            """INSERT INTO d_identity_accounts(
            user_id,account,student_number,display_name,password_hash,email,
            registered_email,registration_key) VALUES (?,?,?,?,?,?,?,?)""",
            (
                user_id,
                student_number,
                student_number,
                student_number,
                encoded,
                email,
                email,
                key,
            ),
        )
        return {"userId": user_id, "studentNumber": student_number, "email": email}


def login(path, key, account, password):
    with transaction(path) as db:
        row = db.execute(
            "SELECT user_id,password_hash FROM d_identity_accounts WHERE account=?",
            (account,),
        ).fetchone()
    if row is None:
        # Do comparable work for an unknown account without exposing its existence.
        derive(password, b"campus-invalid-login")
        raise unauthenticated()
    if not matches(password, row["password_hash"]):
        raise unauthenticated()
    user_id = row["user_id"]
    nonce = secrets.token_hex(32)
    token = derive(password, bytes.fromhex(nonce))
    with transaction(path, write=True) as db:
        existing = db.execute(
            "SELECT nonce,expires_at,logout_key FROM d_identity_sessions "
            "WHERE user_id=? AND request_key=?",
            (user_id, key),
        ).fetchone()
        now = int(time.time())
        if existing:
            if existing["logout_key"] is not None or existing["expires_at"] <= now:
                raise unauthenticated()
            nonce, expires = existing["nonce"], existing["expires_at"]
        else:
            expires = now + SESSION_SECONDS
            db.execute(
                "INSERT INTO d_identity_sessions "
                "(token_hash,user_id,request_key,nonce,proof_key,issued_at,expires_at) "
                "VALUES (?,?,?,?,?,?,?)",
                (
                    digest(token),
                    user_id,
                    key,
                    nonce,
                    proof_key(token).hex(),
                    now,
                    expires,
                ),
            )
    if existing:
        token = derive(password, bytes.fromhex(nonce))
    return {
        "userId": user_id,
        "accessToken": token,
        "tokenType": "Bearer",
        "expiresAt": datetime.fromtimestamp(expires, UTC).isoformat(),
    }


def session(db, token, *, logout_key=None):
    row = db.execute(
        """SELECT a.*, s.logout_key, s.expires_at FROM d_identity_sessions s
        JOIN d_identity_accounts a ON a.user_id=s.user_id WHERE s.token_hash=?""",
        (digest(token),),
    ).fetchone()
    if (
        row is None
        or row["expires_at"] <= int(time.time())
        or (row["logout_key"] is not None and row["logout_key"] != logout_key)
    ):
        raise unauthenticated()
    return row


def logout(path, token, key):
    with transaction(path, write=True) as db:
        row = session(db, token, logout_key=key)
        if row["logout_key"] is None:
            db.execute(
                "UPDATE d_identity_sessions SET logout_key=? WHERE token_hash=?",
                (key, digest(token)),
            )
    return {"loggedOut": True}


def public_rooms(db):
    return frozenset(
        row[0] for row in db.execute("SELECT room_id FROM d_rooms WHERE archived=0")
    )


@dataclass(frozen=True)
class Access:
    user_id: str
    identity_admin: bool
    personal_rooms: frozenset[str]
    permission_rooms: dict[str, set[str]]

    def allows(self, permission, room_id):
        if permission in STUDENT_ACTIONS:
            return room_id in self.personal_rooms
        return room_id in self.permission_rooms.get(permission, ())

    def context(self):
        rooms = self.personal_rooms.union(*self.permission_rooms.values())
        return {
            "userId": self.user_id,
            "permissions": sorted(k for k, v in self.permission_rooms.items() if v),
            "roomScopes": sorted(rooms),
            "identityAdmin": self.identity_admin,
            "permissionRooms": {
                action: sorted(scope) for action, scope in self.permission_rooms.items()
            },
        }


def assignment_scopes(row):
    role_ids = json.loads(row["role_ids"])
    scopes = json.loads(row["role_scopes"])
    if any(
        item["scope"] not in {"ALL", "SELECTED"}
        or bool(item["roomIds"]) != (item["scope"] == "SELECTED")
        for item in scopes
    ):
        raise sqlite3.DatabaseError("invalid role scope")
    if [item["roleId"] for item in scopes] != role_ids:
        raise sqlite3.DatabaseError("role scope mismatch")
    return scopes


def access_for(db, row):
    allowed_rooms = public_rooms(db)
    user_id = row["user_id"]
    student_rooms = allowed_rooms if row["student_number"] is not None else frozenset()
    scopes = {}
    assigned = db.execute(
        "SELECT role_ids,role_scopes FROM d_identity_assignments WHERE user_id=?",
        (user_id,),
    ).fetchone()
    if assigned:
        for entry in assignment_scopes(assigned):
            role = db.execute(
                "SELECT permissions FROM d_identity_roles WHERE role_id=? AND enabled=1",
                (entry["roleId"],),
            ).fetchone()
            if not role:
                continue
            rooms = allowed_rooms
            if entry["scope"] != "ALL":
                rooms = allowed_rooms.intersection(entry["roomIds"])
            for permission in json.loads(role["permissions"]):
                scopes.setdefault(permission, set()).update(rooms)
    for grant in db.execute(
        "SELECT permissions,room_ids FROM d_identity_grants WHERE user_id=?", (user_id,)
    ):
        for permission in json.loads(grant["permissions"]):
            scopes.setdefault(permission, set()).update(
                allowed_rooms.intersection(json.loads(grant["room_ids"]))
            )
    return Access(user_id, bool(row["identity_admin"]), student_rooms, scopes)


def access(path, token):
    with transaction(path) as db:
        return access_for(db, session(db, token))


def delegated_access(
    db, module, actor, action, room, reference, *, applicant_id=None, audit_binding=None
):
    version, separator, remainder = reference.partition(".")
    selector, separator2, proof = remainder.partition(".")
    if (
        version != "v1"
        or not separator
        or not separator2
        or len(selector) != 64
        or len(proof) != 64
        or not action.startswith(module + "_")
        or (action not in PERMISSIONS and action not in STUDENT_ACTIONS)
    ):
        raise forbidden()
    row = db.execute(
        """SELECT a.*,s.proof_key,s.expires_at,s.logout_key FROM d_identity_sessions s
        JOIN d_identity_accounts a ON a.user_id=s.user_id WHERE s.token_hash=?""",
        (selector,),
    ).fetchone()
    if (
        row is None
        or row["user_id"] != actor
        or row["logout_key"] is not None
        or row["expires_at"] <= int(time.time())
        or not hmac.compare_digest(
            proof.encode(),
            signature(
                bytes.fromhex(row["proof_key"]),
                module,
                actor,
                action,
                room,
                applicant_id=applicant_id,
                audit_binding=audit_binding,
            ).encode(),
        )
    ):
        raise forbidden()
    return access_for(db, row)


def authorize(path, module, actor, action, room, reference, key):
    bind = bool(re.fullmatch(r"audit\.[a-f0-9]{64}", key))
    with transaction(path, write=bind) as db:
        principal = delegated_access(
            db,
            module,
            actor,
            action,
            room,
            reference,
            audit_binding=key if bind else None,
        )
        allowed = principal.allows(action, room)
        if bind and allowed:
            # Keep only the verified facts for deferred delivery. A failed business
            # transaction may leave a binding, but never creates an audit record.
            db.execute(
                """INSERT INTO d_audit_authorizations VALUES (?,?,?,?,?)
                   ON CONFLICT(module,event_hash) DO NOTHING""",
                (module, key, actor, action, room),
            )
            saved = db.execute(
                """SELECT actor_id,permission,room_id FROM d_audit_authorizations
                   WHERE module=? AND event_hash=?""",
                (module, key),
            ).fetchone()
            if tuple(saved) != (actor, action, room):
                raise conflict()
        scope = {
            name: sorted(rooms) for name, rooms in principal.permission_rooms.items()
        }
        if action in STUDENT_ACTIONS:
            scope[action] = sorted(principal.personal_rooms)
        return {
            "allowed": allowed,
            "reasonCode": "ALLOWED" if allowed else "FORBIDDEN",
            "authorizationVersion": digest(encode([actor, scope])),
        }


def applicant_student_numbers(path, items):
    with transaction(path) as db:
        for item in items:
            applicant = item["applicantId"]
            delegation = item["delegation"]
            principal = delegated_access(
                db,
                "M2",
                delegation["actorId"],
                item["action"],
                item["roomId"],
                delegation["authorizationRef"],
                applicant_id=applicant,
            )
            if principal.user_id == applicant or not principal.allows(
                item["action"], item["roomId"]
            ):
                raise forbidden()
        # M2 has checked each application and supplies its recorded applicant ID.
        # Read only the single account field after all delegated checks pass.
        applicants = sorted({item["applicantId"] for item in items})
        placeholders = ",".join("?" for _ in applicants)
        numbers = dict(
            db.execute(
                f"SELECT user_id,student_number FROM d_identity_accounts WHERE user_id IN ({placeholders})",
                applicants,
            )
        )
    return {
        "items": [
            {
                "applicantId": item["applicantId"],
                "studentNumber": numbers.get(item["applicantId"]),
            }
            for item in items
        ]
    }


def provision_staff(
    path, account, password, email, display_name, *, administrator=False
):
    encoded = password_hash(password)
    user_id = uuid4().hex
    with transaction(path, write=True) as db:
        if db.execute(
            "SELECT 1 FROM d_identity_accounts WHERE account=?", (account,)
        ).fetchone():
            raise conflict()
        if (
            administrator
            and db.execute(
                "SELECT 1 FROM d_identity_accounts WHERE identity_admin=1"
            ).fetchone()
        ):
            raise conflict()
        db.execute(
            """INSERT INTO d_identity_accounts(
            user_id,account,display_name,password_hash,email,identity_admin) VALUES (?,?,?,?,?,?)""",
            (user_id, account, display_name, encoded, email, int(administrator)),
        )
    return user_id


def require_admin(db, token):
    actor = session(db, token)
    if not actor["identity_admin"]:
        raise forbidden()
    return actor["user_id"]


def require_account(db, user_id):
    row = db.execute(
        "SELECT * FROM d_identity_accounts WHERE user_id=?", (user_id,)
    ).fetchone()
    if row is None:
        raise IdentityError(404, "USER_NOT_FOUND", "账号不存在")
    return row


def checked_permissions(values):
    if len(set(values)) != len(values) or not set(values) <= PERMISSIONS.keys():
        raise IdentityError(
            422, "INVALID_PERMISSION", "权限须来自当前权限目录且不得重复"
        )


def expect(previous, expected):
    if (previous["version"] if previous is not None else 0) != expected:
        raise conflict()


def modify(path, token, key, action, target, fields, change):
    with transaction(path, write=True) as db:
        actor = require_admin(db, token)
        scope = (actor, action, target, key)
        fingerprint = digest(encode(fields))
        saved = db.execute(
            """SELECT input_digest,after_value FROM d_identity_changes
            WHERE actor_id=? AND action=? AND target_id=? AND request_key=?""",
            scope,
        ).fetchone()
        if saved:
            if saved["input_digest"] != fingerprint:
                raise conflict()
            return json.loads(saved["after_value"])
        if action in {"grant", "assignment"} and fields["subjectId"] == actor:
            raise forbidden()
        before, after = change(db, target, fields)
        db.execute(
            """INSERT INTO d_identity_changes(actor_id,action,target_id,request_key,input_digest,
            before_value,after_value,reason) VALUES (?,?,?,?,?,?,?,?)""",
            (
                *scope,
                fingerprint,
                encode(before),
                encode(after),
                fields.get("reason", "维护通知邮箱"),
            ),
        )
        audit.administrative(
            db,
            actor,
            action,
            target,
            before,
            after,
            fields.get("reason", "维护通知邮箱"),
        )
        return after


def role_value(row):
    return {
        "roleId": row["role_id"],
        "name": row["name"],
        "permissions": json.loads(row["permissions"]),
        "version": row["version"],
    }


def change_role(db, role_id, data):
    checked_permissions(data["permissions"])
    previous = db.execute(
        "SELECT * FROM d_identity_roles WHERE role_id=?", (role_id,)
    ).fetchone()
    if previous and previous["protected"]:
        raise forbidden()
    expect(previous, data["expectedVersion"])
    version = data["expectedVersion"] + 1
    db.execute(
        """INSERT INTO d_identity_roles(role_id,name,permissions,version) VALUES (?,?,?,?)
        ON CONFLICT(role_id) DO UPDATE SET name=excluded.name,
        permissions=excluded.permissions,version=excluded.version""",
        (role_id, data["name"], encode(data["permissions"]), version),
    )
    return (role_value(previous) if previous else None), {
        "roleId": role_id,
        "name": data["name"],
        "permissions": data["permissions"],
        "version": version,
    }


def assignment(db, user_id):
    require_account(db, user_id)
    row = db.execute(
        "SELECT role_ids,role_scopes,version FROM d_identity_assignments WHERE user_id=?",
        (user_id,),
    ).fetchone()
    return {
        "subjectId": user_id,
        "roleIds": json.loads(row["role_ids"]) if row else [],
        "roleScopes": assignment_scopes(row) if row else [],
        "version": row["version"] if row else 0,
    }


def change_assignment(db, user_id, data):
    if data["subjectId"] != user_id:
        raise IdentityError(422, "INVALID_SUBJECT", "路径与授权对象必须一致")
    before = assignment(db, user_id)
    expect(before, data["expectedVersion"])
    role_ids = data["roleIds"]
    if "roleScopes" not in data:
        if any(item["scope"] != "ALL" for item in before["roleScopes"]):
            raise conflict()
        scopes = [dict(roleId=rid, scope="ALL", roomIds=[]) for rid in role_ids]
    else:
        scopes = data["roleScopes"]
        if scopes is None or [item["roleId"] for item in scopes] != role_ids:
            raise IdentityError(422, "INVALID_ROLE", "范围与角色列表必须一一对应")
    rooms = public_rooms(db)
    for item in scopes:
        selected = item["roomIds"]
        if (
            bool(selected) != (item["scope"] == "SELECTED")
            or len(set(selected)) != len(selected)
            or not set(selected) <= rooms
        ):
            raise IdentityError(422, "INVALID_ROOM_SCOPE", "教室范围无效或重复")
        role_id = item["roleId"]
        if not db.execute(
            "SELECT 1 FROM d_identity_roles WHERE role_id=?", (role_id,)
        ).fetchone():
            raise IdentityError(422, "INVALID_ROLE", "角色不存在")
    version = before["version"] + 1
    db.execute(
        """INSERT INTO d_identity_assignments(user_id,role_ids,role_scopes,version) VALUES (?,?,?,?)
        ON CONFLICT(user_id) DO UPDATE SET role_ids=excluded.role_ids,
        role_scopes=excluded.role_scopes,version=excluded.version""",
        (user_id, encode(role_ids), encode(scopes), version),
    )
    return before, {
        "subjectId": user_id,
        "roleIds": role_ids,
        "roleScopes": scopes,
        "version": version,
    }


def grant_value(row):
    return {
        "grantId": row["grant_id"],
        "subjectId": row["user_id"],
        "permissions": json.loads(row["permissions"]),
        "roomIds": json.loads(row["room_ids"]),
        "version": row["version"],
    }


def change_grant(db, grant_id, data):
    subject = data["subjectId"]
    require_account(db, subject)
    checked_permissions(data["permissions"])
    rooms = data["roomIds"]
    if len(set(rooms)) != len(rooms) or not set(rooms) <= public_rooms(db):
        raise IdentityError(422, "INVALID_ROOM_SCOPE", "教室范围无效或重复")
    previous = db.execute(
        "SELECT * FROM d_identity_grants WHERE grant_id=?", (grant_id,)
    ).fetchone()
    expect(previous, data["expectedVersion"])
    if previous and previous["user_id"] != subject:
        raise conflict()
    version = data["expectedVersion"] + 1
    db.execute(
        """INSERT INTO d_identity_grants(grant_id,user_id,permissions,room_ids,version)
        VALUES (?,?,?,?,?) ON CONFLICT(grant_id) DO UPDATE SET permissions=excluded.permissions,
        room_ids=excluded.room_ids,version=excluded.version""",
        (grant_id, subject, encode(data["permissions"]), encode(rooms), version),
    )
    return (grant_value(previous) if previous else None), {
        "grantId": grant_id,
        "subjectId": subject,
        "permissions": data["permissions"],
        "roomIds": rooms,
        "version": version,
    }


def change_email(db, user_id, data):
    row = require_account(db, user_id)
    if row["email_version"] != data["expectedVersion"]:
        raise conflict()
    version = row["email_version"] + 1
    db.execute(
        "UPDATE d_identity_accounts SET email=?,email_version=? WHERE user_id=?",
        (data["email"], version, user_id),
    )
    return (
        {"userId": user_id, "email": row["email"], "version": row["email_version"]},
        {"userId": user_id, "email": data["email"], "version": version},
    )
