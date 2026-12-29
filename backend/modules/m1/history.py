"""Scoped M1 read models. D remains authoritative for permissions and availability."""

from datetime import datetime, timedelta

from fastapi import HTTPException

from . import reservations as r
from .migrate import database_path, transaction


def records(first, last, status, page, size, *, actor=None, room=None, seat=None):
    if first and last and first > last:
        raise HTTPException(422, "开始日期不能晚于结束日期")
    if actor is None and not room:
        raise HTTPException(403, "缺少查询范围")
    if seat and not seat.startswith(room):
        raise HTTPException(422, "座位不属于指定教室")
    clauses = []
    params = []
    for clause, value in [
        ("actor=?", actor),
        ("room=?", room),
        ("seat=?", seat),
        ("substr(starts,1,10)>=?", first),
        ("substr(starts,1,10)<=?", last),
        ("status=?", status),
    ]:
        if value is not None:
            clauses.append(clause)
            params.append(str(value))
    with transaction(database_path()) as db:
        rows = db.execute(
            f"""SELECT * FROM {r.JOIN} WHERE {" AND ".join(clauses)}
            ORDER BY starts DESC,reservation_id LIMIT ? OFFSET ?""",
            (*params, size + 1, (page - 1) * size),
        ).fetchall()
        items = [r.reservation(row, db, readonly=actor is None) for row in rows[:size]]
    return dict(items=items, page=page, size=size, hasMore=len(rows) > size)


def detail(session, rid):
    d, actor, token = session
    with transaction(database_path()) as db:
        row = db.execute(
            f"SELECT * FROM {r.HISTORY} WHERE reservation_id=?", (rid,)
        ).fetchone()
        if row and row["actor"] == actor:
            return r.reservation(row, db)
        if not row:
            raise HTTPException(404, "未找到预约")
    actions = ["M1_REPORT_DETAIL"]
    if row["status"] == "NO_SHOW" or row["corrected_at"]:
        actions.append("M1_VIOLATION_READ")
    for action in actions:
        try:
            d.delegation(token, actor, row["room"], action)
            break
        except HTTPException as error:
            if error.status_code != 403:
                raise
    else:
        raise HTTPException(404, "未找到预约")
    with transaction(database_path()) as db:
        current = db.execute(
            f"""SELECT * FROM {r.HISTORY} WHERE reservation_id=? AND room=?
            AND (?='M1_REPORT_DETAIL' OR status='NO_SHOW' OR corrected_at IS NOT NULL)""",
            (rid, row["room"], action),
        ).fetchone()
        return r.reservation(current, db, readonly=True)


def eligibility(session):
    d, actor, token = session
    # D03 PERSONAL filters out staff who only have report permissions.
    try:
        personal = d.call("/rooms", user=token, params=dict(purpose="PERSONAL", size=1))
        authorized = bool(personal.get("items"))
    except HTTPException as error:
        if error.status_code != 403:
            raise
        authorized = False
    with transaction(database_path()) as db:
        instant = r.now()
        month = instant.strftime("%Y-%m")
        confirmed, eligible = r.qualification(db, actor, month, instant)
        cleanup = db.execute(
            "SELECT progress FROM m1_month_cleanup WHERE actor=? AND month=?",
            (actor, month),
        ).fetchone()
    return dict(
        month=month,
        violationCount=confirmed,
        canCreate=authorized and eligible,
        cancellationProgress=cleanup["progress"] if cleanup else "NONE",
        asOf=instant.isoformat(),
    )


def violations(actor, month, page, size):
    if month and month.startswith("0000"):
        raise HTTPException(422, "月份不正确")
    with transaction(database_path()) as db:
        rows = db.execute(
            f"""SELECT * FROM {r.HISTORY} WHERE actor=? AND (status='NO_SHOW' OR corrected_at IS NOT NULL)
            AND (? IS NULL OR substr(starts,1,7)=?)
            ORDER BY starts DESC,reservation_id LIMIT ? OFFSET ?""",
            (actor, month, month, size + 1, (page - 1) * size),
        ).fetchall()
    items = []
    for row in rows[:size]:
        deadline = datetime.fromisoformat(row["starts"]) + timedelta(minutes=15)
        item = dict(
            violationId=row["reservation_id"],
            reservationId=row["reservation_id"],
            month=row["starts"][:7],
            occurredAt=deadline.isoformat(),
            corrected=row["corrected_at"] is not None,
            correctionReason=row["reason"],
        )
        if item["corrected"]:
            item.update(
                correctedBy=row["corrected_by"], correctedAt=row["corrected_at"]
            )
        items.append(item)
    return dict(items=items, page=page, size=size, hasMore=len(rows) > size)
