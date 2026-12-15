"""Durable create intent, owner-scoped records and D receipt recovery."""

import logging
import re
import sqlite3
from datetime import datetime, time, timedelta, timezone
from urllib.parse import quote
from uuid import uuid4

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator

from .gateway import Unavailable
from .migrate import transaction

CAMPUS = timezone(timedelta(hours=8))
ROOM = r"(101|102|103|201|202|203|301|302|303)"
JOIN = "m1_requests JOIN m1_reservations USING(reservation_id)"


def now():
    return datetime.now(CAMPUS)


class Create(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    roomId: str = Field(pattern=f"^{ROOM}$")
    seatId: str = Field(pattern=f"^{ROOM}(0[1-9]|[1-4][0-9]|50)$")
    startAt: datetime
    endAt: datetime

    @field_validator("startAt", "endAt", mode="before")
    @classmethod
    def timestamp(cls, value):
        if not isinstance(value, str) or not re.fullmatch(
            r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.0+)?(?:Z|[+-]\d\d:\d\d)", value
        ):
            raise ValueError("timestamp")
        try:
            return datetime.fromisoformat(value).astimezone(CAMPUS)
        except OverflowError as error:
            raise ValueError("timestamp") from error


def validate(body, instant, limit, room):
    start, end = body.startAt, body.endAt
    if not body.seatId.startswith(body.roomId):
        raise HTTPException(422, "座位不属于该教室")
    if (
        start <= instant
        or start.date() != end.date()
        or start >= end
        or any(t.minute or t.second for t in (start, end))
    ):
        raise HTTPException(422, "请选择尚未开始的同日整点时段")
    if instant < datetime.combine(start.date() - timedelta(days=1), time(22), CAMPUS):
        raise HTTPException(422, "使用日前一晚22点才开放预约")
    if type(limit) is not int or limit < 1 or room.get("roomId") != body.roomId:
        raise Unavailable()
    if (end - start).total_seconds() > limit * 3600:
        raise HTTPException(422, f"单次最多预约{limit}小时")
    if room["disabled"] or "PERSONAL" not in room["purposes"]:
        raise HTTPException(409, "该教室暂停个人预约")
    if not any(
        time.fromisoformat(w["start"])
        <= start.time()
        < end.time()
        <= time.fromisoformat(w["end"])
        for w in room["openingWindows"]
    ):
        raise HTTPException(422, "预约须在教室开放时间内")


HISTORY = JOIN + " LEFT JOIN m1_violation_corrections USING(reservation_id)"


def qualification(db, actor, month, instant):
    # Unsettled deadlines protect creation without inventing confirmed violations.
    confirmed, overdue = db.execute(
        f"""SELECT count(*) FILTER (WHERE status='NO_SHOW'),
        count(*) FILTER (WHERE status='RESERVED' AND checked_in IS NULL AND starts<=?)
        FROM {HISTORY} WHERE actor=? AND substr(starts,1,7)=? AND corrected_at IS NULL""",
        ((instant - timedelta(minutes=15)).isoformat(), actor, month),
    ).fetchone()
    return confirmed, confirmed + overdue < 3


def eligible(db, actor, month, instant):
    return qualification(db, actor, month, instant)[1]


def request_row(db, actor, key):
    return db.execute(
        "SELECT * FROM m1_requests WHERE actor=? AND request_id=?", (actor, key)
    ).fetchone()


def source(row):
    return dict(
        module="M1", businessId=row["reservation_id"], resourceKey=row["create_id"]
    )


def operation(row):
    key = row["request_id"]
    status = {
        "SENDING": "IN_FLIGHT",
        "UNKNOWN": "RESULT_UNKNOWN",
        "CLOSING": "RESULT_UNKNOWN",
    }.get(row["phase"], row["phase"])
    result = dict(
        module="M1",
        requestId=key,
        status=status,
        operationType=row["action"] if "action" in row.keys() else "M104",
        updatedAt=row["updated"],
        statusUrl="/api/v1/m1/operations/" + quote(key, safe=""),
    )
    if status == "SUCCEEDED":
        result.update(resultId=row["reservation_id"], resultType="Reservation")
    elif status == "FAILED":
        result["error"] = dict(
            code=error_code(row["failure"]), message=row["message"], requestId=key
        )
    return result


def error_code(status):
    return {
        400: "BAD_REQUEST",
        401: "UNAUTHENTICATED",
        403: "FORBIDDEN",
        404: "NOT_FOUND",
        409: "CONFLICT",
        422: "VALIDATION_ERROR",
    }.get(status, "DEPENDENCY_UNAVAILABLE")


def stopping(db, rid):
    return (
        db.execute(
            "SELECT 1 FROM m1_stop_targets WHERE reservation_id=? AND done=0", (rid,)
        ).fetchone()
        is not None
    )


def allowed(row, instant):
    actions = ["VIEW"]
    start = datetime.fromisoformat(row["starts"])
    margin = timedelta(minutes=15)
    if row["status"] == "RESERVED":
        if instant < start - margin:
            actions.append("CANCEL")
        elif instant < start + margin:
            actions.append("CHECK_IN")
    elif row["status"] == "CHECKED_IN" and start <= instant < datetime.fromisoformat(
        row["ends"]
    ):
        actions.append("FINISH")
    return actions


def action_row(db, actor, key):
    return db.execute(
        "SELECT * FROM m1_actions WHERE actor=? AND request_id=?", (actor, key)
    ).fetchone()


def reservation(row, db, *, readonly=False):
    if row is None:
        raise HTTPException(404, "未找到本人预约")
    result = dict(
        reservationId=row["reservation_id"],
        roomId=row["room"],
        seatId=row["seat"],
        startAt=row["starts"],
        endAt=row["ends"],
        status=row["status"],
        version=row["version"],
        checkedInAt=row["checked_in"],
        actualEndAt=row["actual_end"],
        cancelReason=row["cancel_reason"],
        allowedActions=allowed(row, now()),
    )
    if readonly or stopping(db, row["reservation_id"]):
        result["allowedActions"] = ["VIEW"]
        return result
    pending = db.execute(
        "SELECT * FROM m1_actions WHERE reservation_id=? AND phase='UNKNOWN'",
        (row["reservation_id"],),
    ).fetchone()
    if pending:
        result.update(allowedActions=["VIEW"], resourceOperation=operation(pending))
    return result


def detail(db, actor, rid):
    return reservation(
        db.execute(
            f"SELECT * FROM {JOIN} WHERE actor=? AND reservation_id=?", (actor, rid)
        ).fetchone(),
        db,
    )


def transition(db, row, phase, failure=None, message=None):
    db.execute(
        """UPDATE m1_requests SET phase=?,updated=?,failure=?,message=?
    WHERE reservation_id=? AND phase=?""",
        (
            phase,
            now().isoformat(),
            failure,
            message,
            row["reservation_id"],
            row["phase"],
        ),
    )


def finish(path, row, claim):
    expected = dict(
        source=source(row),
        kind="PERSONAL",
        subjectId=row["actor"],
        roomId=row["room"],
        seatId=row["seat"],
        plannedStartAt=row["starts"],
        plannedEndAt=row["ends"],
        effectiveStartAt=row["starts"],
        effectiveEndAt=row["ends"],
        status="ESTABLISHED",
    )
    if (
        not claim.get("claimId")
        or type(claim.get("revision")) is not int
        or any(claim.get(k) != v for k, v in expected.items())
    ):
        raise Unavailable()
    with transaction(path, True) as db:
        current = request_row(db, row["actor"], row["request_id"])
        if current["phase"] not in ("SENDING", "UNKNOWN"):
            return
        instant = now()
        if instant >= datetime.fromisoformat(row["starts"]) or not eligible(
            db, row["actor"], row["created"][:7], instant
        ):
            transition(db, current, "CLOSING")
            return
        db.execute(
            "INSERT INTO m1_reservations(reservation_id,claim_id,revision,status) VALUES (?,?,?,'RESERVED')",
            (row["reservation_id"], claim["claimId"], claim["revision"]),
        )
        transition(db, current, "SUCCEEDED")


def create(path, d, actor, token, key, body):
    data = body.model_dump(mode="json")
    fields = (body.roomId, body.seatId, data["startAt"], data["endAt"])

    def replay(db):
        if action_row(db, actor, key):
            raise HTTPException(409, "该请求编号已用于其他操作")
        old = request_row(db, actor, key)
        if old and tuple(old[k] for k in ("room", "seat", "starts", "ends")) != fields:
            raise HTTPException(409, "同一请求编号不能更换预约内容")
        return old

    with transaction(path) as db:
        if replay(db):
            return
    delegation = d.delegation(token, actor, body.roomId)
    room = d.call("/rooms/" + body.roomId, user=token)
    limit = d.call("/reservation-policy", user=token).get("maxHours")
    with transaction(path, True) as db:
        if replay(db):
            return
        instant = now()
        stamp = instant.isoformat()
        db.execute(
            """INSERT INTO m1_requests(actor,request_id,reservation_id,create_id,close_id,room,seat,starts,ends,created,updated,phase)
        VALUES(?,?,?,?,?,?,?,?,?,?,?,'SENDING')""",
            (
                actor,
                key,
                uuid4().hex,
                uuid4().hex,
                uuid4().hex,
                *fields,
                stamp,
                stamp,
            ),
        )
        row = request_row(db, actor, key)
        try:
            validate(body, instant, limit, room)
            if not eligible(db, actor, stamp[:7], instant):
                raise HTTPException(403, "本月未签到已达三次或仍待核实")
        except HTTPException as error:
            transition(db, row, "FAILED", error.status_code, error.detail)
            return
    try:
        claim = d.call(
            "/claims",
            key=row["create_id"],
            body=dict(
                **data,
                kind="PERSONAL",
                subjectId=actor,
                delegation=delegation,
                source=source(row),
            ),
        )
        finish(path, row, claim)
    except HTTPException as error:
        with transaction(path, True) as db:
            transition(db, row, "FAILED", error.status_code, error.detail)
    except (Unavailable, sqlite3.Error):
        with transaction(path, True) as db:
            transition(db, row, "UNKNOWN")


def recover(path, d, row):
    url = "/operations/" + row["create_id"]
    if row["phase"] == "CLOSING":
        result = d.call(
            url + "/close",
            key=row["close_id"],
            body=dict(source=source(row), reason="M1_CREATE_UNCONFIRMED"),
        )
        if (
            result.get("creationRequestId") == row["create_id"]
            and result.get("source") == source(row)
            and result.get("creationFenced") is True
            and result.get("resourceCleared") is True
        ):
            with transaction(path, True) as db:
                transition(db, row, "FAILED", 409, "本次预约未能确认，原占用已清理")
        return
    try:
        receipt = d.call(url)
    except HTTPException as error:
        if error.status_code != 404:
            raise
        # Never conclude failure from 404. Seal the original before releasing the caller.
        with transaction(path, True) as db:
            transition(db, row, "CLOSING")
        return
    if (
        receipt.get("source") != source(row)
        or receipt.get("requestId") != row["create_id"]
        or receipt.get("operationType") != "D07"
        or receipt.get("module") != "D"
    ):
        raise Unavailable()
    if receipt["status"] == "SUCCEEDED":
        cid = receipt["resultId"]
        claim = d.call("/claims/" + quote(cid, safe=""))
        if claim.get("claimId") != cid:
            raise Unavailable()
        if claim.get("source") == source(row) and claim.get("status") in (
            "RELEASED",
            "EXPIRED",
        ):
            with transaction(path, True) as db:
                transition(db, row, "CLOSING")
        else:
            finish(path, row, claim)
    elif receipt["status"] in ("FAILED", "CANCELLED"):
        with transaction(path, True) as db:
            transition(db, row, "FAILED", 409, "资源占用请求未成功")


def sweep(path, d):
    with transaction(path) as db:
        rows = db.execute(
            """SELECT * FROM m1_requests WHERE phase IN ('UNKNOWN','CLOSING')
            OR (phase='SENDING' AND updated<?) ORDER BY updated""",
            ((now() - timedelta(seconds=15)).isoformat(),),
        ).fetchall()
    for row in rows:
        try:
            recover(path, d, row)
        except (
            HTTPException,
            Unavailable,
            sqlite3.Error,
            KeyError,
            TypeError,
            ValueError,
        ):
            logging.getLogger(__name__).warning("M1 预约恢复暂未完成，将重试")
