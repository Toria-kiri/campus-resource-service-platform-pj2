"""Verify service caller identity and current delegated user authority for D02."""

import hashlib
import hmac
import os
import secrets
from datetime import UTC, datetime

from . import identity, rbac

SERVICES = ("M1", "M2", "M3")
REFERENCE_SECONDS = 5 * 60


def service_for(token):
    credentials = {
        name: value
        for name in SERVICES
        if (value := os.environ.get(f"D_{name}_SERVICE_TOKEN"))
    }
    if any(
        len(value) < 32 or not value.isascii() or any(c.isspace() for c in value)
        for value in credentials.values()
    ) or len(set(credentials.values())) != len(credentials):
        raise identity.IdentityError(
            503, "SERVICE_IDENTITY_UNAVAILABLE", "D 服务身份配置不可用"
        )
    # Compare bytes so malformed incoming credentials are rejected without a type error.
    supplied = token.encode()
    service = next(
        (
            service
            for service, value in credentials.items()
            if hmac.compare_digest(supplied, value.encode())
        ),
        None,
    )
    if service is None:
        raise identity.unauthorized()
    return service


def action_for(service, action):
    # Bind checks to the calling module. No public mapping for M1's delegated
    # action names is agreed in this snapshot, so unmatched actions fail closed.
    return action in rbac.PERMISSIONS and action.startswith(service + "_")


def issue_reference(path, user_token, service, action, room_id):
    """D-side issuance primitive. External delivery needs a reviewed caller flow."""
    if service not in SERVICES or not action_for(service, action):
        raise rbac.forbidden()
    reference = secrets.token_urlsafe(32)
    with identity.identity_db(path, write=True) as db:
        session = identity.read_session(db, user_token)
        access = rbac.access_for(db, session["user_id"])
        if room_id not in access.rooms or not access.allows(action, room_id):
            raise rbac.forbidden()
        expires = min(
            session["expires_at"],
            int(datetime.now(UTC).timestamp()) + REFERENCE_SECONDS,
        )
        db.execute(
            """INSERT INTO d_id_delegations
               (ref_digest,session_digest,service,action,room_id,expires_at)
               VALUES (?,?,?,?,?,?)""",
            (
                identity.token_digest(reference),
                session["token_digest"],
                service,
                action,
                room_id,
                expires,
            ),
        )
    return reference


def check(path, service, key, body):
    delegation = body["delegation"]
    actor, action, room = delegation["actorId"], body["action"], body["roomId"]
    digest = hashlib.sha256(rbac.encode(body).encode()).hexdigest()
    with identity.identity_db(path, write=True) as db:
        binding = db.execute(
            """SELECT d.service,d.action,d.room_id,d.expires_at,
                      s.user_id,s.logout_key,s.expires_at AS session_expires
               FROM d_id_delegations AS d JOIN d_id_sessions AS s
               ON d.session_digest=s.token_digest WHERE d.ref_digest=?""",
            (identity.token_digest(delegation["authorizationRef"]),),
        ).fetchone()
        now = int(datetime.now(UTC).timestamp())
        if (
            not binding
            or binding["user_id"] != actor
            or binding["service"] != service
            or binding["action"] != action
            or binding["room_id"] != room
            or binding["logout_key"] is not None
            or min(binding["expires_at"], binding["session_expires"]) <= now
        ):
            raise rbac.forbidden()
        prior = db.execute(
            "SELECT request_digest FROM d_id_service_checks WHERE service=? AND request_key=?",
            (service, key),
        ).fetchone()
        if prior and prior["request_digest"] != digest:
            raise identity.IdentityError(
                409, "IDEMPOTENCY_CONFLICT", "同一请求编号的内容不同"
            )
        if not prior:
            db.execute(
                "INSERT INTO d_id_service_checks (service,request_key,request_digest) VALUES (?,?,?)",
                (service, key, digest),
            )
        access = rbac.access_for(db, actor)
        allowed = (
            action_for(service, action)
            and room in access.rooms
            and access.allows(action, room)
        )
        current = {
            "actor": actor,
            "service": service,
            "action": action,
            "room": room,
            "global": sorted(access.global_permissions),
            "scope": sorted(access.scoped_permissions.get(action, ())),
        }
        return {
            "allowed": allowed,
            "reasonCode": "AUTHORIZED" if allowed else "FORBIDDEN",
            "authorizationVersion": hashlib.sha256(
                rbac.encode(current).encode()
            ).hexdigest(),
        }
