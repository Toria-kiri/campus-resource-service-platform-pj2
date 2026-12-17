"""Durable D20 delivery of committed M3 commands, separate from their outcomes."""

import json
import sqlite3
import time
from contextlib import closing
from datetime import UTC, datetime
from uuid import uuid4

import httpx

from .models import unavailable


def event(action, room, order_id):
    # No fault text, comments, original request key or user credentials.
    return {
        "businessModule": "M3",
        "businessId": order_id,
        "roomId": room,
        "action": action,
        "occurredAt": datetime.now(UTC).isoformat(),
        "correlationId": uuid4().hex,
    }


def enqueue(db, payload):
    try:
        db.execute(
            "INSERT INTO m3_public_audit(correlation_id,order_id,event) VALUES (?,?,?)",
            (payload["correlationId"], payload["businessId"], json.dumps(payload)),
        )
    except sqlite3.IntegrityError as exc:
        # The order transaction is still open and will roll back on close.
        raise unavailable() from exc


def send_next(store, http, token):
    now = int(time.time())
    with closing(store.connect()) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            """SELECT * FROM m3_public_audit WHERE state='PENDING' AND available_at<=?
               ORDER BY available_at,rowid LIMIT 1""",
            (now,),
        ).fetchone()
        if row is None:
            return False
        cid = row["correlation_id"]
        delay = min(1800, 30 * 2 ** min(row["attempts"], 6))
        db.execute(
            """UPDATE m3_public_audit SET attempts=attempts+1,available_at=?
               WHERE correlation_id=?""",
            (now + delay, cid),
        )

    # Never hold a SQLite transaction while waiting for D. If the process dies
    # after D commits, retry the immutable event with the same request key.
    event_body = json.loads(row["event"])
    status, audit_id, state = None, None, "PENDING"
    try:
        result = http.post(
            "/service/v1/d/audit-events",
            json=event_body,
            headers={
                "Authorization": "Bearer " + token,
                "Idempotency-Key": "m3-audit-" + cid,
            },
        )
        status = result.status_code
        if status == 201:
            receipt = result.json()
            if (
                isinstance(receipt, dict)
                and all(
                    receipt.get(k) == event_body[k]
                    for k in ("businessModule", "businessId", "action", "occurredAt")
                )
                and isinstance(receipt.get("auditId"), str)
                and receipt["auditId"]
                and isinstance(receipt.get("recordedAt"), str)
                and datetime.fromisoformat(receipt["recordedAt"]).tzinfo is not None
            ):
                audit_id, state = receipt["auditId"], "RECORDED"
        elif status in (400, 403, 409, 422):
            state = "FAILED"
    except (httpx.HTTPError, ValueError):
        pass
    with closing(store.connect()) as db, db:
        db.execute(
            """UPDATE m3_public_audit SET state=?,audit_id=?,last_status=?
               WHERE correlation_id=? AND state='PENDING' AND attempts=?""",
            (state, audit_id, status, cid, row["attempts"] + 1),
        )
    return True
