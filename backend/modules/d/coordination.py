"""Durable, recipient-specific D stop events. Network calls run outside transactions."""

import asyncio
import json
import logging
import os
import sqlite3
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from uuid import uuid4

import httpx

from database.migrate import MigrationError

from . import identity


def enqueue(db, row, coordination, recorded):
    recipients = ("M1",) if row["seat_id"] else ("M1", "M2")
    for recipient in recipients:
        eid = str(uuid4())
        event = dict(
            eventId=eid,
            eventType="RELEASED" if row["released_at"] else "ESTABLISHED",
            restrictionId=row["restriction_id"],
            revision=row["revision"],
            source=dict(
                module=row["source_module"],
                businessId=row["business_id"],
                resourceKey=row["source_id"],
            ),
            roomId=row["room_id"],
            effectiveAt=row["starts_at"],
            endAt=row["released_at"] or None,
            recordedAt=recorded,
            publicReason=row["public_reason"],
            recipientModule=recipient,
            coordinationId=coordination,
            scope="SEAT" if row["seat_id"] else "ROOM",
        )
        if row["seat_id"]:
            event["seatId"] = row["seat_id"]
        db.execute(
            """INSERT INTO d_stop_events(event_id,coordination_id,restriction_id,recipient,snapshot,updated_at)
            VALUES(?,?,?,?,?,?)""",
            (
                eid,
                coordination,
                row["restriction_id"],
                recipient,
                identity.encode(event),
                recorded,
            ),
        )


def admin_transition(db, room, disabled, when, coordination=None):
    coordination = coordination or str(uuid4())
    if disabled:
        rid = str(uuid4())
        db.execute(
            """INSERT INTO d_restrictions(restriction_id,source_module,source_id,business_id,room_id,
            starts_at,ends_at,kind,public_reason,created_at,coordination_id)
            VALUES(?,'D',?,?,?,?,'','EMERGENCY_STOP','管理员停用教室',?,?)""",
            (rid, rid, coordination, room, when, when, coordination),
        )
    else:
        active = db.execute(
            "SELECT restriction_id FROM d_restrictions WHERE room_id=? AND source_module='D' AND status='ACTIVE'",
            (room,),
        ).fetchone()
        if not active:
            return None
        rid = active[0]
        db.execute(
            """UPDATE d_restrictions SET status='RELEASED',released_at=?,revision=revision+1,
            coordination_id=? WHERE restriction_id=?""",
            (when, coordination, rid),
        )
    row = db.execute(
        "SELECT * FROM d_restrictions WHERE restriction_id=?", (rid,)
    ).fetchone()
    enqueue(db, row, coordination, when)
    return coordination


def pending(path, module):
    with identity.transaction(path) as db:
        return db.execute(
            """SELECT * FROM d_stop_events WHERE recipient=?
        AND (receipt IS NULL OR json_extract(receipt,'$.status')!='COMPLETED')
        ORDER BY julianday(updated_at),event_id LIMIT 20""",
            (module,),
        ).fetchall()


def save_receipt(path, row, receipt):
    with identity.transaction(path, write=True) as db:
        db.execute(
            """UPDATE d_stop_events SET receipt=coalesce(?,receipt),updated_at=?
            WHERE event_id=? AND receipt IS ?""",
            (
                identity.encode(receipt) if receipt else None,
                datetime.now(UTC).isoformat(),
                row["event_id"],
                row["receipt"],
            ),
        )


async def deliver(http, base, token, row):
    module = row["recipient"]
    eid = row["event_id"]
    url = base.rstrip("/") + "/service/v1/" + module.lower() + "/restriction-events"
    headers = {"Authorization": "Bearer " + token}
    if row["receipt"]:
        response = await http.get(url + "/" + eid + "/receipt", headers=headers)
    if not row["receipt"] or response.status_code == 404:
        response = await http.post(
            url,
            headers=headers | {"Idempotency-Key": eid},
            json=json.loads(row["snapshot"]),
        )
    response.raise_for_status()
    value = response.json()
    if (
        not isinstance(value, dict)
        or value.get("eventId") != eid
        or value.get("module") != module
        or value.get("status") not in ("ACCEPTED", "PROCESSING", "FAILED", "COMPLETED")
    ):
        raise ValueError("invalid receipt")
    for name in ("receivedAt", "updatedAt"):
        if datetime.fromisoformat(str(value.get(name))).tzinfo is None:
            raise ValueError("invalid receipt time")
    return {
        k: value[k] for k in ("eventId", "module", "receivedAt", "updatedAt", "status")
    }


async def run(path, module, base, token):
    async with httpx.AsyncClient(timeout=3, trust_env=False) as http:
        while True:
            try:
                for row in await asyncio.to_thread(pending, path, module):
                    try:
                        receipt = await deliver(http, base, token, row)
                    except (httpx.HTTPError, ValueError):
                        receipt = None
                    await asyncio.to_thread(save_receipt, path, row, receipt)
            except (sqlite3.Error, OSError, MigrationError):
                logging.getLogger(__name__).warning(
                    "D coordination storage unavailable"
                )
            await asyncio.sleep(1)


@asynccontextmanager
async def delivery_worker(path):
    tasks = []
    for module in ("M1", "M2"):
        token = os.getenv(f"D_{module}_SERVICE_TOKEN")
        base = os.getenv(f"{module}_BASE_URL")
        if token and base:
            tasks.append(asyncio.create_task(run(path, module, base, token)))
    try:
        yield
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
