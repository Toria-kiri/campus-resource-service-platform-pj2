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
        "VIOLATION_CORRECTED": "停用期间的未签到违约已撤销",
    }
    reason = "study room reservation"
    content = titles[kind] + " Check the reservation page for details."
    if kind == "VIOLATION_CORRECTED" or (
        kind == "SYSTEM_CANCELLED"
        and row["cancel_reason"] != "THIRD_NO_SHOW"
        and row["cancel_reason"]
    ):
        reason = row["cancel_reason"]
        if kind == "SYSTEM_CANCELLED":
            titles[kind] = "自习座位预约因停用取消"
        content = f"{row['room']} 教室 {row['seat'][-2:]} 号座位，{reason}。请在我的预约中查看详情。"
        if kind == "VIOLATION_CORRECTED":
            content += "已重新计算当月预约资格，已取消的预约不会自动恢复。"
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
            "publicReason": reason,
            "title": titles[kind],
            "content": content,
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


def event(db, row, kind, stamp, *, corrected=False):
    # A correction is a system cancellation locally, with a distinct D18 notice.
    notice = "VIOLATION_CORRECTED" if corrected else kind
    key = f"M1-{notice}-{row['reservation_id']}"
    db.execute(
        """INSERT OR IGNORE INTO m1_background_events
        (event_key,reservation_id,actor,kind,state,created,updated)
        VALUES (?,?,?,?,?,?,?)""",
        (key, row["reservation_id"], row["actor"], kind, "PENDING", stamp, stamp),
    )
    return key


def send(path, d, item, row):
    try:
        kind = item["kind"]
        if item["event_key"].startswith("M1-VIOLATION_CORRECTED-"):
            kind = "VIOLATION_CORRECTED"
        result = notification(d, row, kind)
        if kind in ("SYSTEM_CANCELLED", "VIOLATION_CORRECTED") and (
            result.get("eventKey") != f"M1-{kind}-{row['reservation_id']}"
            or result.get("status") not in ("QUEUED", "DELIVERED")
        ):
            raise Unavailable()
        state = "SENT"
    except (Unavailable, HTTPException, sqlite3.Error):
        state = "UNKNOWN"
    with transaction(path, True) as db:
        db.execute(
            "UPDATE m1_background_events SET state=?,updated=? WHERE event_key=?",
            (state, r.now().isoformat(), item["event_key"]),
        )


def due_kind(start, now):
    delta = now - start
    if delta >= timedelta(minutes=15):
        return "NO_SHOW"
    if delta >= timedelta(minutes=10):
        return "UNCHECKED_REMINDER"
    if -timedelta(minutes=15) <= delta < timedelta(0):
        return "BEFORE_START"
    return None


def create_due(path, now):
    with transaction(path, True) as db:
        rows = db.execute(
            "SELECT * FROM m1_requests JOIN m1_reservations USING(reservation_id) WHERE status='RESERVED'"
        ).fetchall()
        for row in rows:
            start = r.datetime.fromisoformat(row["starts"])
            if kind := due_kind(start, now):
                event(db, row, kind, now.isoformat())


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
        if r.stopping(db, row["reservation_id"]):
            return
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
        with transaction(path) as db:
            if r.stopping(db, candidate["reservation_id"]):
                continue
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
            pending = db.execute("""SELECT e.*,q.*,v.status,v.claim_id,v.revision,v.version,v.cancel_reason
                FROM m1_background_events e JOIN m1_requests q USING(reservation_id)
                JOIN m1_reservations v USING(reservation_id)
                WHERE e.state IN ('PENDING','UNKNOWN')
                AND NOT EXISTS (SELECT 1 FROM m1_stop_targets t WHERE t.reservation_id=e.reservation_id AND t.done=0)
                ORDER BY q.starts,e.created""").fetchall()
        for item in pending:
            if (
                item["kind"] == "SYSTEM_CANCELLED"
                and item["status"] == "SYSTEM_CANCELLED"
            ):
                if item["state"] == "PENDING" or r.now() - r.datetime.fromisoformat(
                    item["updated"]
                ) >= timedelta(minutes=1):
                    send(path, d, item, item)
                continue
            with transaction(path) as db:
                if (
                    r.stopping(db, item["reservation_id"])
                    or db.execute(
                        "SELECT status FROM m1_reservations WHERE reservation_id=?",
                        (item["reservation_id"],),
                    ).fetchone()[0]
                    != "RESERVED"
                ):
                    continue
            if item["kind"] == "NO_SHOW" and item["status"] == "RESERVED":
                no_show(path, d, item, item)
            elif item["kind"] == due_kind(
                r.datetime.fromisoformat(item["starts"]), r.now()
            ):
                send(path, d, item, item)
    except (Unavailable, HTTPException, sqlite3.Error, OSError):
        logging.getLogger(__name__).warning("M1 background work pending")
