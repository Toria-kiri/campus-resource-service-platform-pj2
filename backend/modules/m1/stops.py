"""Authenticated D stop callbacks and recoverable, source-scoped cancellation."""

import hmac
import json
import logging
import os
from datetime import datetime, timedelta
from typing import Annotated, Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from . import jobs
from . import reservations as r
from .gateway import Unavailable
from .migrate import database_path, transaction


def authenticate(request: Request):
    secret = os.getenv("D_M1_SERVICE_TOKEN", "")
    if not secret.strip() or secret == os.getenv("M1_D_SERVICE_TOKEN"):
        raise Unavailable()
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not hmac.compare_digest(
        secret.encode(), token.encode()
    ):
        raise HTTPException(401, "无法核实 D 服务身份")


router = APIRouter(
    prefix="/service/v1/m1/restriction-events", dependencies=[Depends(authenticate)]
)
Id = Annotated[str, Field(min_length=1, pattern=r"^[^/\s]+$")]


class Source(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    module: Literal["D", "M3"]
    businessId: str
    resourceKey: str


class Stop(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    eventId: Id
    eventType: Literal["ESTABLISHED", "RELEASED"]
    restrictionId: Id
    revision: int = Field(ge=1)
    source: Source
    recipientModule: str
    coordinationId: Id
    roomId: str
    scope: Literal["SEAT", "ROOM"] = "ROOM"
    seatId: str | None = None
    effectiveAt: str
    endAt: str | None
    recordedAt: str
    publicReason: str


def local(value):
    instant = datetime.fromisoformat(value)
    if not instant.tzinfo:
        raise ValueError
    return instant.astimezone(r.CAMPUS)


def receipt(row):
    if not row:
        raise HTTPException(404, "未找到停用回执")
    return dict(
        eventId=row["event_id"],
        module="M1",
        status=row["status"],
        receivedAt=row["received"],
        updatedAt=row["updated"],
    )


@router.get("/{eventId}/receipt", operation_id="M115")
def read(eventId: Id):
    with transaction(database_path()) as db:
        return receipt(
            db.execute("SELECT * FROM m1_stops WHERE event_id=?", (eventId,)).fetchone()
        )


def verified_end(d, event, body):
    trusted = d.call("/restriction-events/" + quote(event.eventId, safe=""))
    trusted.setdefault("scope", "ROOM")
    if trusted != body:
        raise HTTPException(409, "停用内容与 D 历史不一致")
    # An old ESTABLISHED snapshot has no end, even after D has reopened the room.
    current = d.call("/restrictions/" + quote(event.restrictionId, safe=""))
    if (
        any(
            current.get(k) != body.get(k)
            for k in (
                "source",
                "restrictionId",
                "roomId",
                "seatId",
                "effectiveAt",
                "scope",
            )
        )
        or current.get("kind") != "EMERGENCY_STOP"
        or current.get("status") not in ("ESTABLISHED", "RELEASED")
        or current.get("revision", 0) < event.revision
    ):
        raise Unavailable()
    end = current.get("releasedAt")
    if bool(end) != (current["status"] == "RELEASED") or (
        event.eventType == "RELEASED" and (not end or end != event.endAt)
    ):
        raise Unavailable()
    return local(end) if end else None


def target(row, start, end):
    planned = local(row["starts"])
    if start >= local(row["actual_end"] or row["ends"]) or (
        end and (end <= planned or end <= local(row["created"]))
    ):
        return False
    deadline = planned + timedelta(minutes=15)
    if row["status"] in ("RESERVED", "NO_SHOW") and start > deadline:
        return False
    return True


def replay(db, eid, key, snapshot):
    prior = db.execute(
        "SELECT event_id FROM m1_stop_keys WHERE request_key=?", (key,)
    ).fetchone()
    row = db.execute("SELECT * FROM m1_stops WHERE event_id=?", (eid,)).fetchone()
    if (prior and prior[0] != eid) or (row and row["snapshot"] != snapshot):
        raise HTTPException(409, "请求编号或事件编号已绑定其他内容")
    if row:
        db.execute(
            "INSERT OR IGNORE INTO m1_stop_keys(request_key,event_id) VALUES (?,?)",
            (key, eid),
        )
        return receipt(row)


@router.post("", operation_id="M114")
def accept(
    event: Stop,
    request: Request,
    response: Response,
    key: Annotated[Id, Header(alias="Idempotency-Key")],
):
    if event.recipientModule != "M1":
        raise HTTPException(403, "事件接收方不是 M1")
    if (
        (event.scope == "SEAT") != bool(event.seatId)
        or event.eventId in (".", "..")
        or event.restrictionId in (".", "..")
    ):
        raise HTTPException(422, "请检查停用范围和编号")
    body = event.model_dump()
    if event.seatId is None:
        del body["seatId"]
    snapshot = json.dumps(body, sort_keys=True)
    path = database_path()
    eid = event.eventId
    with transaction(path, True) as db:
        old = replay(db, eid, key, snapshot)
        if old:
            response.status_code = 200 if old["status"] == "COMPLETED" else 202
            return old
        # Never include bookings made after a concurrent reopening during D11.
        last = db.execute("SELECT max(rowid) FROM m1_requests").fetchone()[0] or 0
    try:
        start = local(event.effectiveAt)
        local(event.recordedAt)
        end = verified_end(request.app.state.d, event, body)
    except (ValueError, OverflowError, TypeError) as exc:
        raise HTTPException(422, "无法核实停用时间") from exc
    stamp = r.now().isoformat()
    with transaction(path, True) as db:
        old = replay(db, eid, key, snapshot)
        if old:
            response.status_code = 200 if old["status"] == "COMPLETED" else 202
            return old
        db.execute(
            "INSERT INTO m1_stops(event_id,snapshot,received,updated,status) VALUES (?,?,?,?,'PROCESSING')",
            (eid, snapshot, stamp, stamp),
        )
        db.execute(
            "INSERT INTO m1_stop_keys(request_key,event_id) VALUES (?,?)", (key, eid)
        )
        rows = db.execute(
            """SELECT q.*,v.status,v.actual_end FROM m1_requests q
          LEFT JOIN m1_reservations v USING(reservation_id)
          WHERE q.rowid<=? AND room=? AND (? IS NULL OR seat=?)
          AND (phase IN ('UNKNOWN','SENDING','CLOSING') OR status IN
          ('RESERVED','CHECKED_IN','NO_SHOW','COMPLETED','EARLY_FINISHED')
          OR (status='SYSTEM_CANCELLED' AND v.actual_end IS NOT NULL))""",
            (last, event.roomId, event.seatId, event.seatId),
        ).fetchall()
        for row in rows:
            if not target(row, start, end):
                continue
            if row["phase"] in ("UNKNOWN", "SENDING"):
                r.transition(db, row, "CLOSING")
            db.execute(
                "INSERT INTO m1_stop_targets(event_id,reservation_id,cut) VALUES (?,?,?)",
                (
                    eid,
                    row["reservation_id"],
                    max(start, local(row["starts"])).isoformat(),
                ),
            )
    response.status_code = 202
    return read(eid)


def clear(d, row):
    claim = d.call("/claims/" + quote(row["claim_id"], safe=""))
    expected = dict(
        source=r.source(row),
        claimId=row["claim_id"],
        subjectId=row["actor"],
        roomId=row["room"],
        seatId=row["seat"],
        kind="PERSONAL",
        plannedStartAt=row["starts"],
        plannedEndAt=row["ends"],
    )

    def checked(value):
        if (
            any(value.get(k) != v for k, v in expected.items())
            or type(value.get("revision")) is not int
            or value.get("status") not in ("ESTABLISHED", "RELEASED", "EXPIRED")
        ):
            raise Unavailable()
        return local(value["effectiveEndAt"])

    if checked(claim) > local(row["cut"]):
        revision = claim["revision"]
        key = f"stop-{row['event_id']}-{row['reservation_id']}-{revision}"
        claim = jobs.release(
            d, dict(row, revision=revision), key, "SYSTEM_CANCELLED", row["cut"]
        )
        if checked(claim) > local(row["cut"]) or claim["revision"] != revision + 1:
            raise Unavailable()
    return claim["revision"]


def advance(path, d, eid, rid, reason):
    with transaction(path) as db:
        row = db.execute(
            """SELECT q.*,v.*,t.event_id,t.cut FROM m1_stop_targets t
            JOIN m1_requests q USING(reservation_id) LEFT JOIN m1_reservations v USING(reservation_id)
            WHERE t.event_id=? AND t.reservation_id=? AND t.done=0 AND q.phase IN ('FAILED','SUCCEEDED')
            AND NOT EXISTS (SELECT 1 FROM m1_actions WHERE reservation_id=t.reservation_id AND phase='UNKNOWN')""",
            (eid, rid),
        ).fetchone()
    if not row:
        return
    change = row["status"] not in (None, "CANCELLED") and (
        not row["actual_end"] or local(row["actual_end"]) > local(row["cut"])
    )
    if row["status"] == "SYSTEM_CANCELLED" and not row["actual_end"]:
        change = False
    if change:
        revision = clear(d, row)
    with transaction(path, True) as db:
        if change:
            stamp = r.now().isoformat()
            changed = db.execute(
                """UPDATE m1_reservations SET status='SYSTEM_CANCELLED',cancel_reason=?,
                actual_end=?,revision=?,version=version+1 WHERE reservation_id=? AND version=?""",
                (
                    reason,
                    row["cut"] if row["checked_in"] else None,
                    revision,
                    rid,
                    row["version"],
                ),
            )
            if not changed.rowcount:
                return
            if row["status"] == "NO_SHOW":
                db.execute(
                    """INSERT INTO m1_violation_corrections(reservation_id,corrected_at,corrected_by,reason)
                    VALUES (?,?,?,?)""",
                    (rid, stamp, "M114", reason),
                )
            db.execute(
                """UPDATE m1_background_events SET state='FAILED',error='STOPPED',updated=?
                WHERE reservation_id=? AND state IN ('PENDING','UNKNOWN') AND kind!='SYSTEM_CANCELLED'""",
                (stamp, rid),
            )
            jobs.event(
                db, row, "SYSTEM_CANCELLED", stamp, corrected=row["status"] == "NO_SHOW"
            )
        db.execute(
            "UPDATE m1_stop_targets SET done=1 WHERE event_id=? AND reservation_id=?",
            (eid, rid),
        )


def sweep(path, d):
    with transaction(path) as db:
        events = db.execute(
            "SELECT * FROM m1_stops WHERE status='PROCESSING' ORDER BY received"
        ).fetchall()
    for event in events:
        eid = event["event_id"]
        body = json.loads(event["snapshot"])
        reason = "管理员停用教室" if body["source"]["module"] == "D" else "维修停用"
        with transaction(path) as db:
            targets = db.execute(
                "SELECT reservation_id FROM m1_stop_targets WHERE event_id=? AND done=0",
                (eid,),
            ).fetchall()
        for row in targets:
            try:
                advance(path, d, eid, row[0], reason + "，不计违约")
            except (
                Unavailable,
                HTTPException,
                ValueError,
                TypeError,
                KeyError,
                OverflowError,
            ):
                logging.getLogger(__name__).warning("M1 停用清理待核实")
        with transaction(path, True) as db:
            db.execute(
                """UPDATE m1_stops SET status='COMPLETED',updated=? WHERE event_id=?
                AND NOT EXISTS (SELECT 1 FROM m1_stop_targets WHERE event_id=? AND done=0)""",
                (r.now().isoformat(), eid, eid),
            )
