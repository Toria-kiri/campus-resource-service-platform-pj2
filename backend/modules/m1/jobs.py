"""Durable M1 reminder, no-show and monthly cleanup worker."""

import logging
import sqlite3
from datetime import timedelta

from fastapi import HTTPException

from . import reservations as r
from .gateway import Unavailable
from .migrate import transaction


def notification(d, row, kind):
    titles = {
        "BEFORE_START": "Reservation starts soon",
        "UNCHECKED_REMINDER": "Please check in",
        "NO_SHOW": "Reservation cancelled after missed check-in",
        "SYSTEM_CANCELLED": "Reservation cancelled by system",
    }
    key = f"M1-{kind}-{row['reservation_id']}"
    return d.call(
        "/notifications",
        key=key,
        body={
            "eventKey": key,
            "recipientId": row["actor"],
            "businessModule": "M1",
            "businessId": row["reservation_id"],
            "kind": kind,
            "publicReason": "study room reservation",
            "title": titles[kind],
            "content": titles[kind] + " Check the reservation page for details.",
        },
    )


def release(d, row, key, reason, release_from):
    return d.call(
        f"/claims/{row['claim_id']}/release",
        key=key,
        body={
            "source": r.source(row),
            "expectedRevision": row["revision"],
            "releaseFrom": release_from,
            "reasonCode": reason,
        },
    )


def event(db, row, kind, stamp):
    key = f"M1-{kind}-{row['reservation_id']}"
    db.execute(
        """INSERT OR IGNORE INTO m1_background_events
        (event_key,reservation_id,actor,kind,state,created,updated)
        VALUES (?,?,?,?,?,?,?)""",
        (key, row["reservation_id"], row["actor"], kind, "PENDING", stamp, stamp),
    )
    return key


def send(path, d, item, row):
    try:
        notification(d, row, item["kind"])
        state = "SENT"
    except (Unavailable, HTTPException, sqlite3.Error):
        state = "UNKNOWN"
    with transaction(path, True) as db:
        db.execute(
            "UPDATE m1_background_events SET state=?,updated=? WHERE event_key=?",
            (state, r.now().isoformat(), item["event_key"]),
        )


def create_due(path, now):
    with transaction(path, True) as db:
        rows = db.execute(
            "SELECT * FROM m1_requests JOIN m1_reservations USING(reservation_id) WHERE status='RESERVED'"
        ).fetchall()
        for row in rows:
            start = r.datetime.fromisoformat(row["starts"])
            if now >= start + timedelta(minutes=15):
                event(db, row, "NO_SHOW", now.isoformat())
            elif now >= start + timedelta(minutes=10):
                event(db, row, "UNCHECKED_REMINDER", now.isoformat())
            elif now >= start - timedelta(minutes=15):
                event(db, row, "BEFORE_START", now.isoformat())


def no_show(path, d, row, item):
    release_from = (
        r.datetime.fromisoformat(row["starts"]) + timedelta(minutes=15)
    ).isoformat()
    try:
        result = release(d, row, item["event_key"], "NO_SHOW", release_from)
        if result.get("revision") != row["revision"] + 1:
            return
    except (Unavailable, HTTPException, sqlite3.Error):
        return
    with transaction(path, True) as db:
        changed = db.execute(
            """UPDATE m1_reservations SET status='NO_SHOW',
            cancel_reason='NO_SHOW',revision=?,version=version+1
            WHERE reservation_id=? AND status='RESERVED' AND version=?""",
            (result["revision"], row["reservation_id"], row["version"]),
        )
        if changed.rowcount:
            db.execute(
                "UPDATE m1_background_events SET updated=? WHERE event_key=?",
                (r.now().isoformat(), item["event_key"]),
            )
    if changed.rowcount:
        send(path, d, item, row)
        cleanup(path, d, row)


def cleanup(path, d, row):
    with transaction(path) as db:
        count = db.execute(
            """SELECT count(*) FROM m1_requests JOIN m1_reservations USING(reservation_id)
            WHERE actor=? AND substr(starts,1,7)=? AND status='NO_SHOW'""",
            (row["actor"], row["starts"][:7]),
        ).fetchone()[0]
        if count < 3:
            return
        rows = db.execute(
            """SELECT * FROM m1_requests JOIN m1_reservations USING(reservation_id)
            WHERE actor=? AND status IN ('RESERVED','CHECKED_IN') AND reservation_id<>?""",
            (row["actor"], row["reservation_id"]),
        ).fetchall()
    for candidate in rows:
        key = f"M1-SYSTEM_CANCELLED-{candidate['reservation_id']}"
        try:
            cut = (
                r.datetime.fromisoformat(candidate["starts"])
                if candidate["status"] == "RESERVED"
                else r.now()
            ).isoformat()
            result = release(d, candidate, key, "SYSTEM_CANCELLED", cut)
            if result.get("revision") != candidate["revision"] + 1:
                continue
            with transaction(path, True) as db:
                changed = db.execute(
                    """UPDATE m1_reservations SET status='SYSTEM_CANCELLED',
                    cancel_reason='THIRD_NO_SHOW',revision=?,version=version+1
                    WHERE reservation_id=? AND status IN ('RESERVED','CHECKED_IN')""",
                    (result["revision"], candidate["reservation_id"]),
                ).rowcount
                if changed:
                    item = {"event_key": key, "kind": "SYSTEM_CANCELLED"}
                    event(db, candidate, "SYSTEM_CANCELLED", r.now().isoformat())
            if changed:
                send(path, d, item, candidate)
        except (Unavailable, HTTPException, sqlite3.Error):
            logging.getLogger(__name__).warning("M1 cleanup pending")


def sweep(path, d):
    try:
        create_due(path, r.now())
        with transaction(path) as db:
            pending = db.execute("""SELECT e.*,q.*,v.status,v.claim_id,v.revision,v.version
                FROM m1_background_events e JOIN m1_requests q USING(reservation_id)
                JOIN m1_reservations v USING(reservation_id)
                WHERE e.state IN ('PENDING','UNKNOWN') ORDER BY e.created""").fetchall()
        for item in pending:
            if item["kind"] == "NO_SHOW" and item["status"] == "RESERVED":
                no_show(path, d, item, item)
            elif item["kind"] != "NO_SHOW" and item["status"] == "RESERVED":
                send(path, d, item, item)
    except (Unavailable, HTTPException, sqlite3.Error, OSError):
        logging.getLogger(__name__).warning("M1 background work pending")
