"""Owner-only reservation actions. No HTTP inside a SQLite transaction."""

import hmac
import logging
import sqlite3
from datetime import datetime
from uuid import uuid4

from fastapi import HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from backend.runtime.delegation import reference

from . import reservations as r
from .gateway import Unavailable
from .migrate import transaction


class VersionCommand(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    expectedVersion: int = Field(ge=1)


class CheckIn(VersionCommand):
    code: str = Field(pattern=r"^[0-9]{6}$", repr=False)


def owned(db, actor, rid):
    row = db.execute(
        f"SELECT * FROM {r.JOIN} WHERE actor=? AND reservation_id=?", (actor, rid)
    ).fetchone()
    if not row:
        raise HTTPException(404, "未找到本人预约")
    return row


def validate(db, row, version, action, instant):
    if r.stopping(db, row["reservation_id"]):
        raise HTTPException(409, "该预约正在办理停用取消")
    if row["version"] != version:
        raise HTTPException(409, "预约已变更，请刷新后重试")
    if db.execute(
        "SELECT 1 FROM m1_actions WHERE reservation_id=? AND phase='UNKNOWN'",
        (row["reservation_id"],),
    ).fetchone():
        raise HTTPException(409, "前一次操作仍在确认，请先查看操作结果")
    if action not in r.allowed(row, instant):
        raise HTTPException(
            409,
            {
                "CANCEL": "仅可在开始前超过15分钟取消未签到的预约",
                "CHECK_IN": "仅未签到预约可在开始前15分钟至开始后15分钟之前签到",
                "FINISH": "仅已签到且已开始、未结束的预约可以提前结束",
            }[action],
        )


def previous(db, actor, rid, key, action, fingerprint):
    old = r.action_row(db, actor, key)
    if r.request_row(db, actor, key) or (
        old
        and (
            old["reservation_id"] != rid
            or old["action"] != action
            or not hmac.compare_digest(old["fingerprint"], fingerprint)
        )
    ):
        raise HTTPException(409, "同一请求编号不能用于不同操作或内容")
    return old


def save(db, row, key, action, fingerprint, instant, phase="UNKNOWN", error=None):
    stamp = instant.isoformat()
    db.execute(
        """INSERT INTO m1_actions(actor,request_id,reservation_id,action,fingerprint,version,d_key,revision,accepted,updated,phase,failure,message)
    VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            row["actor"],
            key,
            row["reservation_id"],
            action,
            fingerprint,
            row["version"],
            uuid4().hex,
            row["revision"],
            stamp,
            stamp,
            phase,
            error.status_code if error else None,
            error.detail if error else None,
        ),
    )
    return r.action_row(db, row["actor"], key)


def response(db, op):
    if op["phase"] == "FAILED":
        raise HTTPException(op["failure"], op["message"])
    if op["phase"] == "SUCCEEDED":
        return r.detail(db, op["actor"], op["reservation_id"])
    status = r.operation(op)
    return JSONResponse(
        status, status_code=202, headers={"Location": status["statusUrl"]}
    )


def verify(d, token, row, code):
    actor, room = row["actor"], row["room"]
    proof = reference(token, "M1", actor, "M1_CHECK_IN", room)
    result = d.call(
        "/check-in-code-verifications",
        body=dict(
            roomId=room,
            reservationId=row["reservation_id"],
            code=code,
            delegation=dict(actorId=actor, authorizationRef=proof),
        ),
    )
    if result.get("roomId") != room or not result.get("verificationRef"):
        raise Unavailable()
    if result.get("valid") is not True:
        raise HTTPException(422, "教室码不正确或已失效")
    try:
        verified = datetime.fromisoformat(result["verifiedAt"])
        if verified.tzinfo is None:
            raise Unavailable()
    except (KeyError, ValueError, TypeError) as exc:
        raise Unavailable() from exc
    claim = d.call("/claims/" + row["claim_id"])
    expected = dict(
        claimId=row["claim_id"],
        source=r.source(row),
        subjectId=actor,
        kind="PERSONAL",
        roomId=room,
        seatId=row["seat"],
        effectiveStartAt=row["starts"],
        effectiveEndAt=row["ends"],
        revision=row["revision"],
        status="ESTABLISHED",
    )
    if any(claim.get(k) != v for k, v in expected.items()):
        raise HTTPException(409, "预约对应的座位占用已变更")
    # The student's own PERSONAL segment makes available=false even in a valid room.
    snapshot = d.call(
        "/availability",
        user=token,
        params=dict(
            roomId=room, seatId=row["seat"], startAt=row["starts"], endAt=row["ends"]
        ),
    )
    segments = snapshot.get("segments")
    if (
        snapshot.get("roomId") != room
        or snapshot.get("seatId") != row["seat"]
        or not isinstance(segments, list)
        or not all(isinstance(s, dict) for s in segments)
    ):
        raise Unavailable()
    if any(s.get("kind") not in ("PERSONAL", "NOTICE") for s in segments):
        raise HTTPException(409, "教室或座位受到限制，无法签到")
    if not any(s.get("kind") == "PERSONAL" for s in segments):
        raise HTTPException(409, "该座位已无有效占用")
    return verified.astimezone(r.CAMPUS).date()


def check_in(path, session, rid, key, body):
    d, actor, token = session
    if not d.service:
        raise Unavailable()
    # No plaintext code, user token or delegation in M1 storage.
    fingerprint = hmac.digest(
        d.service.encode(),
        f"M108:{actor}:{rid}:{key}:{body.expectedVersion}:{body.code}".encode(),
        "sha256",
    ).hex()
    with transaction(path) as db:
        old = previous(db, actor, rid, key, "M108", fingerprint)
        if old:
            return response(db, old)
        row = owned(db, actor, rid)
        validate(db, row, body.expectedVersion, "CHECK_IN", r.now())
    try:
        day = verify(d, token, row, body.code)
    except HTTPException as error:
        with transaction(path, True) as db:
            if not previous(db, actor, rid, key, "M108", fingerprint):
                save(db, row, key, "M108", fingerprint, r.now(), "FAILED", error)
        raise
    with transaction(path, True) as db:
        old = previous(db, actor, rid, key, "M108", fingerprint)
        if old:
            return response(db, old)
        row = owned(db, actor, rid)
        instant = r.now()
        validate(db, row, body.expectedVersion, "CHECK_IN", instant)
        if day != instant.date():
            raise HTTPException(409, "已跨日，请输入今天的教室码")
        db.execute(
            """UPDATE m1_reservations SET checked_in=?,status='CHECKED_IN',version=version+1 WHERE reservation_id=?""",
            (instant.isoformat(), rid),
        )
        save(db, row, key, "M108", fingerprint, instant, "SUCCEEDED")
        return r.detail(db, actor, rid)


def release(path, d, op):
    actor, rid = op["actor"], op["reservation_id"]
    with transaction(path) as db:
        row = owned(db, actor, rid)
    cancel = op["action"] == "M107"
    cut = row["starts"] if cancel else op["accepted"]
    try:
        result = d.call(
            "/claims/" + row["claim_id"] + "/release",
            key=op["d_key"],
            body=dict(
                source=r.source(row),
                expectedRevision=op["revision"],
                releaseFrom=cut,
                reasonCode="CANCELLED" if cancel else "EARLY_FINISHED",
            ),
        )
    except HTTPException as error:
        with transaction(path, True) as db:
            db.execute(
                """UPDATE m1_actions SET phase='FAILED',updated=?,failure=?,message=?
                WHERE d_key=? AND phase='UNKNOWN'""",
                (
                    r.now().isoformat(),
                    error.status_code,
                    "D 拒绝释放本次占用，请刷新预约状态",
                    op["d_key"],
                ),
            )
        return
    expected = dict(
        source=r.source(row),
        claimId=row["claim_id"],
        kind="PERSONAL",
        roomId=row["room"],
        seatId=row["seat"],
        subjectId=actor,
        plannedStartAt=row["starts"],
        plannedEndAt=row["ends"],
        effectiveStartAt=row["starts"],
        effectiveEndAt=cut,
        revision=op["revision"] + 1,
    )
    if any(result.get(k) != v for k, v in expected.items()) or result.get(
        "status"
    ) not in (("RELEASED",) if cut == row["starts"] else ("ESTABLISHED", "EXPIRED")):
        raise Unavailable()
    with transaction(path, True) as db:
        current = r.action_row(db, actor, op["request_id"])
        if current["phase"] != "UNKNOWN":
            return
        changed = db.execute(
            """UPDATE m1_reservations SET status=?,actual_end=?,cancel_reason=?,revision=?,version=version+1
            WHERE reservation_id=? AND version=?""",
            (
                "CANCELLED" if cancel else "EARLY_FINISHED",
                None if cancel else cut,
                "本人取消" if cancel else None,
                result["revision"],
                rid,
                op["version"],
            ),
        )
        if changed.rowcount != 1:
            raise Unavailable()
        db.execute(
            "UPDATE m1_actions SET phase='SUCCEEDED',updated=? WHERE d_key=?",
            (r.now().isoformat(), op["d_key"]),
        )


def change(path, session, rid, key, body, action):
    d, actor, token = session
    fingerprint = str(body.expectedVersion)
    # No network wait while holding the SQLite write lock. Recheck below.
    with transaction(path) as db:
        old = previous(db, actor, rid, key, action, fingerprint)
        if old:
            return response(db, old)
        room = owned(db, actor, rid)["room"]
    d.delegation(token, actor, room, "M1_CANCEL" if action == "M107" else "M1_END")
    with transaction(path, True) as db:
        old = previous(db, actor, rid, key, action, fingerprint)
        if old:
            return response(db, old)
        row = owned(db, actor, rid)
        instant = r.now()
        validate(
            db,
            row,
            body.expectedVersion,
            "CANCEL" if action == "M107" else "FINISH",
            instant,
        )
        op = save(db, row, key, action, fingerprint, instant)
    try:
        release(path, d, op)
    except (Unavailable, sqlite3.Error):
        return response(None, op)
    with transaction(path) as db:
        return response(db, r.action_row(db, actor, key))


def sweep(path, d):
    with transaction(path, True) as db:
        # A pending D09 must retain the original early finish time even after end.
        db.execute(
            """UPDATE m1_reservations SET status='COMPLETED',version=version+1,
            actual_end=(SELECT ends FROM m1_requests q WHERE q.reservation_id=m1_reservations.reservation_id)
            WHERE status='CHECKED_IN' AND reservation_id IN
            (SELECT reservation_id FROM m1_requests WHERE ends<=?)
            AND reservation_id NOT IN (SELECT reservation_id FROM m1_actions WHERE phase='UNKNOWN')""",
            (r.now().isoformat(),),
        )
        pending = db.execute(
            "SELECT * FROM m1_actions WHERE phase='UNKNOWN'"
        ).fetchall()
    for op in pending:
        try:
            release(path, d, op)
        except (Unavailable, sqlite3.Error):
            logging.getLogger(__name__).warning("M1 释放占用尚未确认，将按原编号重试")
