"""D18/D19. Reserve the event durably before handing it off to SMTP."""

from datetime import UTC, datetime
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, Request
from pydantic import Field, field_validator

from . import identity, mail
from .identity_api import Input, Key, NonEmpty, db_path, service

router = APIRouter(prefix="/service/v1/d/notifications")
KINDS = {
    "M1": {
        "BEFORE_START",
        "UNCHECKED_REMINDER",
        "NO_SHOW",
        "SYSTEM_CANCELLED",
        "VIOLATION_CORRECTED",
    },
    "M2": {
        "APPROVAL_RESULT",
        "APPROVAL_EXPIRED",
        "APPROVAL_REMINDER",
        "APPLICATION_CHANGED",
        "SYSTEM_CANCELLED",
    },
    "M3": {"REPAIR_ASSIGNED", "REPAIR_STATUS_CHANGED"},
}


class NotificationCreate(Input):
    eventKey: NonEmpty
    recipientId: NonEmpty
    businessModule: Literal["M1", "M2", "M3"]
    businessId: NonEmpty
    kind: NonEmpty
    publicReason: str = ""
    title: str = Field(min_length=1, max_length=100, pattern=r"^[^\r\n]+$")
    content: str = Field(min_length=1, max_length=1000)

    @field_validator("kind")
    @classmethod
    def known_kind(cls, value):
        if not any(value in kinds for kinds in KINDS.values()):
            raise ValueError("未知通知类型")
        return value


def receipt(row):
    status = row["status"]
    return {
        "notificationId": row["notification_id"],
        "eventKey": row["event_key"],
        "status": "DELIVERED" if status == "ACCEPTED" else status,
        "updatedAt": row["updated_at"],
        "channels": [
            {
                "channel": "EMAIL",
                "status": status,
                "attempts": row["attempts"],
                "updatedAt": row["updated_at"],
            }
        ],
    }


@router.post("", operation_id="D18", status_code=201)
def notify(request: Request, body: NotificationCreate, key: Key):
    module = service(request)
    if module != body.businessModule or body.kind not in KINDS[module]:
        raise identity.forbidden()
    path = db_path(request)
    digest = identity.digest(identity.encode(body.model_dump(exclude_unset=True)))
    with identity.transaction(path, write=True) as db:
        binding = db.execute(
            "SELECT event_key FROM d_notification_requests WHERE module=? AND request_key=?",
            (module, key),
        ).fetchone()
        if binding and binding["event_key"] != body.eventKey:
            raise identity.conflict()
        existing = db.execute(
            "SELECT * FROM d_notifications WHERE module=? AND event_key=?",
            (module, body.eventKey),
        ).fetchone()
        if existing and existing["payload_digest"] != digest:
            raise identity.conflict()
        if not existing:
            recipient = identity.require_account(db, body.recipientId)["email"]
            config = mail.configured_mailbox(request.app.state.settings.environment)
            notification_id = uuid4().hex
            db.execute(
                """INSERT INTO d_notifications
                (notification_id,module,event_key,payload_digest,status,attempts,updated_at)
                VALUES (?,?,?,?,?,?,?)""",
                (
                    notification_id,
                    module,
                    body.eventKey,
                    digest,
                    "DELIVERY_UNKNOWN" if config else "FAILED",
                    int(config is not None),
                    datetime.now(UTC).isoformat(),
                ),
            )
        if not binding:
            db.execute(
                "INSERT INTO d_notification_requests(module,request_key,event_key) VALUES (?,?,?)",
                (module, key, body.eventKey),
            )
        if existing:
            return receipt(existing)

    # No write lock while the server responds. A crash leaves an unknown outcome,
    # never an invitation to issue another SMTP command for the same event.
    if config:
        status = mail.deliver(config, recipient, body.title, body.content)
        with identity.transaction(path, write=True) as db:
            db.execute(
                "UPDATE d_notifications SET status=?,updated_at=? WHERE notification_id=?",
                (status, datetime.now(UTC).isoformat(), notification_id),
            )
    return lookup(path, module, notification_id)


def lookup(path, module, notification_id):
    with identity.transaction(path) as db:
        row = db.execute(
            "SELECT * FROM d_notifications WHERE module=? AND notification_id=?",
            (module, notification_id),
        ).fetchone()
    if not row:
        raise identity.IdentityError(404, "NOTIFICATION_NOT_FOUND", "通知不存在")
    return receipt(row)


@router.get("/{notificationId}", operation_id="D19")
def notification(request: Request, notificationId: NonEmpty):
    return lookup(db_path(request), service(request), notificationId)
