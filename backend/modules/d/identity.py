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
from backend.modules.d import role_catalog as catalog
from backend.runtime.delegation import proof_key, signature
from database.migrate import D_MIGRATIONS, check_known_versions, connect_existing

PASSWORD_ROUNDS = 600_000
SESSION_SECONDS = 8 * 60 * 60
STUDENT_ACTIONS = catalog.STUDENT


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
    global_permissions: frozenset[str] = frozenset()

    def allows(self, permission, room_id):
        if permission in STUDENT_ACTIONS:
            return room_id in self.personal_rooms
        if permission in {
            "M1_ROOM_REPORT",
            "M1_SEAT_REPORT",
        } and room_id in self.permission_rooms.get("M1_REPORT_READ", ()):
            return True
        return room_id in self.permission_rooms.get(permission, ())

    def context(self):
        rooms = self.personal_rooms.union(*self.permission_rooms.values())
        return {
            "userId": self.user_id,
            "permissions": sorted(
                self.global_permissions
                | {k for k, v in self.permission_rooms.items() if v}
            ),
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


def room_sets(db):
    rows = db.execute(
        "SELECT room_id,supports_personal,supports_whole_room FROM d_rooms WHERE archived=0"
    ).fetchall()
    return {
        "all": {r[0] for r in rows},
        "personal": {r[0] for r in rows if r[1]},
        "whole": {r[0] for r in rows if r[2]},
    }


def applicable(rooms, action):
    if action.startswith("M2_"):
        return rooms["whole"]
    if action.startswith("M1_") or action == "ROOM_CODE_DISPLAY":
        return rooms["personal"]
    return rooms["all"]


def effective_access(db, row):
    """D01/D02 and D54 use the same snapshot, retaining each independent source."""
    rooms = room_sets(db)
    uid = row["user_id"]
    sources = []

    def add(code, kind, source, selected):
        room_ids = (
            []
            if code in catalog.GLOBAL or code in catalog.SYSTEM
            else sorted(applicable(rooms, code).intersection(selected))
        )
        if room_ids or code in catalog.GLOBAL or code in catalog.SYSTEM:
            sources.append(
                dict(
                    permission=code,
                    sourceType=kind,
                    sourceId=source,
                    scopeType=catalog.scope_type(code),
                    roomIds=room_ids,
                )
            )

    add("ROOM_POLICY_READ", "SYSTEM", "public", rooms["all"])
    if row["student_number"] is not None:
        for code in sorted(catalog.STUDENT):
            add(code, "STUDENT", uid, rooms["personal"])
    if row["identity_admin"]:
        for code in sorted(catalog.SYSTEM):
            add(code, "SYSTEM", uid, rooms["all"])
    assigned = db.execute(
        "SELECT role_ids,role_scopes FROM d_identity_assignments WHERE user_id=?",
        (uid,),
    ).fetchone()
    for item in assignment_scopes(assigned) if assigned else ():
        role = db.execute(
            "SELECT permissions FROM d_identity_roles WHERE role_id=? AND enabled=1 AND protected=0",
            (item["roleId"],),
        ).fetchone()
        if role:
            selected = rooms["all"] if item["scope"] == "ALL" else item["roomIds"]
            for code in json.loads(role["permissions"]):
                if code in catalog.ASSIGNABLE:
                    add(code, "ROLE", item["roleId"], selected)
    grants = [
        grant_value(r)
        for r in db.execute(
            "SELECT * FROM d_identity_grants WHERE user_id=? ORDER BY grant_id", (uid,)
        )
    ]
    for grant in grants:
        for code in grant["permissions"]:
            if code in catalog.LEGACY:
                add(code, "GRANT", grant["grantId"], grant["roomIds"])
                # Only the historical D28 bundle implies both owner actions.
                if code == "M3_REPORT":
                    for own in ("M3_CANCEL_OWN", "M3_EVALUATE_OWN"):
                        add(own, "GRANT", grant["grantId"], grant["roomIds"])
    return dict(subjectId=uid, sources=sources, grants=grants)


def access_for(db, row):
    scopes = {}
    personal = set()
    global_permissions = set()
    for entry in effective_access(db, row)["sources"]:
        code = entry["permission"]
        if entry["sourceType"] == "STUDENT":
            personal.update(entry["roomIds"])
        elif entry["sourceType"] != "SYSTEM":
            if code in catalog.GLOBAL:
                global_permissions.add(code)
            else:
                scopes.setdefault(code, set()).update(entry["roomIds"])
    return Access(
        row["user_id"],
        bool(row["identity_admin"]),
        frozenset(personal),
        scopes,
        frozenset(global_permissions),
    )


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
        or (action not in catalog.ASSIGNABLE and action not in STUDENT_ACTIONS)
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


def require_resource_action(db, module, delegation, room, *actions):
    """Accept a legacy or precise proof only for the exact resource operation."""
    for action in actions:
        try:
            principal = delegated_access(
                db,
                module,
                delegation.actorId,
                action,
                room,
                delegation.authorizationRef,
            )
        except IdentityError as error:
            if error.status != 403:
                raise
            continue
        if principal.allows(action, room):
            return
    raise forbidden()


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


def checked_permissions(values, allowed=catalog.ASSIGNABLE):
    if len(set(values)) != len(values) or not set(values) <= allowed:
        raise IdentityError(
            422, "INVALID_PERMISSION", "权限须来自当前权限目录且不得重复"
        )


def expect(previous, expected):
    if (previous["version"] if previous is not None else 0) != expected:
        raise conflict()


def modify(path, token, key, action, target, fields, change):
    from .access_review import impact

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
        if "previewHash" in fields:
            fields = fields.copy()
            expected = fields.pop("previewHash")
            if (
                impact(db, actor, action, target, fields, change)["previewHash"]
                != expected
            ):
                raise conflict()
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
    return dict(
        roleId=row["role_id"],
        name=row["name"],
        permissions=json.loads(row["permissions"]),
        version=row["version"],
        enabled=bool(row["enabled"]),
        protected=bool(row["protected"]),
        description=row["description"],
    )


def require_role(db, role_id):
    row = db.execute(
        "SELECT * FROM d_identity_roles WHERE role_id=?", (role_id,)
    ).fetchone()
    if not row:
        raise IdentityError(404, "ROLE_NOT_FOUND", "角色不存在")
    return role_value(row)


def change_role(db, role_id, data):
    previous = db.execute(
        "SELECT * FROM d_identity_roles WHERE role_id=?", (role_id,)
    ).fetchone()
    if previous and previous["protected"]:
        raise forbidden()
    expect(previous, data["expectedVersion"])
    before = role_value(previous) if previous else None
    codes = data["permissions"]
    checked_permissions(codes)
    for code in codes:
        missing = set(catalog.REQUIRES.get(code, [])) - set(codes)
        if missing:
            raise IdentityError(
                422,
                "MISSING_PERMISSION",
                "请先补选：" + "、".join(catalog.LABELS[c] for c in sorted(missing)),
            )
    if db.execute(
        """SELECT 1 FROM d_identity_accounts a
        JOIN d_identity_assignments s ON s.user_id=a.user_id, json_each(s.role_ids) j
        WHERE a.identity_admin=1 AND j.value=?""",
        (role_id,),
    ).fetchone():
        raise forbidden()
    enabled = data.get("enabled", previous["enabled"] if previous else True)
    description = data.get("description", previous["description"] if previous else "")
    if (
        "ROOM_POLICY_EDIT" in codes
        and db.execute(
            """
        SELECT 1 FROM d_identity_assignments a, json_each(a.role_scopes) j
        WHERE json_extract(j.value,'$.roleId')=? AND json_extract(j.value,'$.scope')='SELECTED'
    """,
            (role_id,),
        ).fetchone()
    ):
        raise IdentityError(
            409, "CONFLICT", "成员仍有限定教室，不能把全局规则修改权加到此角色"
        )
    db.execute(
        """INSERT INTO d_identity_roles(role_id,name,permissions,version,enabled,description)
        VALUES (?,?,?,?,?,?) ON CONFLICT(role_id) DO UPDATE SET name=excluded.name,
        permissions=excluded.permissions,version=excluded.version,
        description=excluded.description,enabled=excluded.enabled""",
        (
            role_id,
            data["name"],
            encode(codes),
            data["expectedVersion"] + 1,
            enabled,
            description,
        ),
    )
    return before, require_role(db, role_id)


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
    rooms = room_sets(db)
    old = {item["roleId"]: item for item in before["roleScopes"]}
    for item in scopes:
        selected = item["roomIds"]
        if (
            bool(selected) != (item["scope"] == "SELECTED")
            or len(set(selected)) != len(selected)
            or not set(selected) <= rooms["all"]
        ):
            raise IdentityError(422, "INVALID_ROOM_SCOPE", "教室范围无效或重复")
        role_id = item["roleId"]
        role = db.execute(
            "SELECT * FROM d_identity_roles WHERE role_id=?", (role_id,)
        ).fetchone()
        if not role:
            raise IdentityError(422, "INVALID_ROLE", "角色不存在")
        if role["protected"]:
            raise forbidden()
        codes = json.loads(role["permissions"])
        checked_permissions(codes)
        if item == old.get(role_id):
            continue
        if selected and "ROOM_POLICY_EDIT" in codes:
            raise IdentityError(
                422, "INVALID_ROOM_SCOPE", "预约时长修改影响全校，必须选择全部范围"
            )
        if selected and any(
            not any(
                room in applicable(rooms, c) for c in codes if c not in catalog.GLOBAL
            )
            for room in selected
        ):
            raise IdentityError(422, "INVALID_ROOM_SCOPE", "所选教室不适用于该角色")
    # A prior D45/D53 preview is stale if its membership or scope has changed.
    new = {item["roleId"]: item for item in scopes}
    db.executemany(
        "UPDATE d_identity_roles SET version=version+1 WHERE role_id=?",
        [(rid,) for rid in old.keys() | new.keys() if old.get(rid) != new.get(rid)],
    )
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
    checked_permissions(data["permissions"], catalog.LEGACY.keys())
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
