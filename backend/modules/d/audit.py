"""D-owned append-only evidence. Public projections follow AuditRecord exactly."""

import hashlib
import json
import re
from datetime import UTC, datetime
from uuid import uuid4

# Summarize only fields managed by these operations, never the original request,
# credentials, mailbox, room details or coordination response.
ADMIN_FIELDS = {
    "role": ("permissions", "name", "version", "enabled"),
    "grant": ("permissions", "roomIds", "version"),
    "assignment": ("roleIds", "roleScopes", "version"),
    "email": ("version",),
    "reservation-policy": ("maxHours", "version"),
    "opening-window": ("openingWindows", "version"),
    "room-status": ("disabled", "version"),
}
PRIVATE = re.compile(
    r"password|passwd|secret|token|bearer|authorization|cookie|credential|"
    r"密码|口令|令牌|动态码|签到码|验证码|故障描述|@|[{}\r\n]|\d{4,}|[A-Za-z0-9_-]{28,}",
    re.I,
)


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def append(db, actor, event, request_hash, event_hash):
    record = {k: v for k, v in event.items() if k not in ("roomId", "correlationId")}
    record.update(auditId=uuid4().hex, recordedAt=datetime.now(UTC).isoformat())
    db.execute(
        """INSERT INTO d_audit_events
           (audit_id,module,actor_id,room_id,correlation_id,request_hash,event_hash,record)
           VALUES (?,?,?,?,?,?,?,?)""",
        (
            record["auditId"],
            record["businessModule"],
            actor,
            event.get("roomId"),
            event["correlationId"],
            request_hash,
            event_hash,
            json.dumps(record, ensure_ascii=False),
        ),
    )
    return record


def summary(value):
    if isinstance(value, str):
        return safe_id(value)
    if isinstance(value, list):
        # Role IDs are arbitrary administrator input. Use stable pseudonyms for
        # opaque or private values, never pass through a raw object.
        if value and isinstance(value[0], dict):
            if "roleId" in value[0]:
                return ", ".join(
                    safe_id(item["roleId"])
                    + "="
                    + ("ALL" if item["scope"] == "ALL" else "/".join(item["roomIds"]))
                    for item in value
                )
            return ", ".join(f"{w['start']}-{w['end']}" for w in value)
        return ", ".join(safe_id(item) for item in sorted(value))
    return value


def safe_id(value):
    if PRIVATE.search(value) or not re.fullmatch(r"[\w.:-]{1,100}", value):
        return "ref-" + digest(value)[:16]
    return value


def administrative(db, actor, action, target, before, after, reason):
    """Run inside the original D mutation; retries return before this point."""
    if action == "room-status":
        after = after["room"]
    changes = [
        {
            "field": field,
            "before": summary((before or {}).get(field)),
            "after": summary(after.get(field)),
        }
        for field in ADMIN_FIELDS[action]
    ]
    event = {
        "businessModule": "D",
        "businessId": safe_id(target),
        "action": action,
        "occurredAt": datetime.now(UTC).isoformat(),
        "correlationId": uuid4().hex,
        "reason": reason
        if len(reason) <= 160 and not PRIVATE.search(reason)
        else "已隐藏敏感或过长的原因",
        "changes": changes,
    }
    if action in ("opening-window", "room-status"):
        event["roomId"] = target
    append(db, actor, event, digest(event["correlationId"]), digest(json.dumps(event)))
