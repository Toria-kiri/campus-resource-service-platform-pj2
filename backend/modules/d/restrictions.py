"""D maintenance restrictions, notices and trusted stop history."""

import json
from datetime import datetime
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, Request
from pydantic import Field

from . import identity
from .coordination import enqueue
from .identity_api import Input, Key, NonEmpty, RoomId, service
from .occupancy_api import Delegation, Source, Stamp, now, problem, record, source_of

router = APIRouter(prefix="/service/v1/d")


class Notice(Input):
    source: Source
    roomId: RoomId
    publicReason: NonEmpty
    delegation: Delegation


class Stop(Notice):
    kind: Literal["EMERGENCY_STOP", "PLANNED_STOP"]
    effectiveAt: Stamp
    endAt: Stamp | None
    scope: Literal["SEAT", "ROOM"] = "ROOM"
    seatId: NonEmpty | None = None


class Release(Input):
    source: Source
    expectedRevision: int = Field(ge=1)
    releasedAt: Stamp
    recoveryRef: NonEmpty
    delegation: Delegation


class PlanChange(Input):
    source: Source
    expectedRevision: int = Field(ge=1)
    delegation: Delegation


class PlanTarget(Input):
    restrictionId: NonEmpty
    source: Source
    expectedRevision: int = Field(ge=1)


class PlanStart(PlanChange):
    otherPlans: list[PlanTarget] = Field(default_factory=list)


class Reschedule(PlanChange):
    effectiveAt: Stamp
    endAt: Stamp
    publicReason: NonEmpty


class Version(Input):
    expectedVersion: int = Field(ge=1)


class Withdraw(Version):
    source: Source


def require_m3(request, source=None):
    if service(request) != "M3" or (source and source.module != "M3"):
        raise identity.forbidden()


def permission(db, delegation, room, action):
    legacy = "M3_WORK" if action == "M3_START" else "M3_RESOURCE_CONTROL"
    identity.require_resource_action(db, "M3", delegation, room, action, legacy)


def missing():
    problem(404, "NOT_FOUND", "未找到可访问的资源")


def get(db, rid):
    row = db.execute(
        "SELECT * FROM d_restrictions WHERE restriction_id=?", (rid,)
    ).fetchone()
    if not row or not row["business_id"]:
        missing()
    return row


def restriction(row):
    value = dict(
        restrictionId=row["restriction_id"],
        source=dict(
            module=row["source_module"],
            businessId=row["business_id"],
            resourceKey=row["source_id"],
        ),
        roomId=row["room_id"],
        kind=row["kind"],
        effectiveAt=row["starts_at"],
        endAt=row["ends_at"] or None,
        createdAt=row["created_at"],
        releasedAt=row["released_at"],
        publicReason=row["public_reason"],
        status="RELEASED" if row["released_at"] else "ESTABLISHED",
        revision=row["revision"],
        scope="SEAT" if row["seat_id"] else "ROOM",
    )
    if row["coordination_id"]:
        value["coordinationId"] = row["coordination_id"]
    if row["seat_id"]:
        value["seatId"] = row["seat_id"]
    if row["started_at"]:
        value["startedAt"] = row["started_at"]
        value["plannedEndAt"] = row["planned_end_at"]
    return value


def unique_source(db, key):
    if db.execute(
        """SELECT 1 FROM d_restrictions WHERE source_module='M3' AND source_id=?
        UNION ALL SELECT 1 FROM d_notices WHERE resource_key=?""",
        (key, key),
    ).fetchone():
        raise identity.conflict()


def check_plan_conflicts(db, room, seat, start, end=None):
    if db.execute(
        """SELECT 1 FROM d_claims WHERE room_id=? AND status='ACTIVE'
        AND (kind='WHOLE_ROOM' OR ? IS NULL OR seat_id=?)
        AND julianday(ends_at)>julianday(?)
        AND (? IS NULL OR julianday(starts_at)<julianday(?))""",
        (
            room,
            seat,
            seat,
            start.isoformat(),
            end.isoformat() if end else None,
            end.isoformat() if end else None,
        ),
    ).fetchone():
        problem(409, "PLAN_CONFLICT", "施工影响范围与已有预约重叠")


def establish(db, b):
    permission(
        db, b.delegation, b.roomId, "M3_PLAN" if b.kind == "PLANNED_STOP" else "M3_STOP"
    )
    unique_source(db, b.source.resourceKey)
    if (b.scope == "SEAT") != bool(b.seatId) or (
        b.scope == "ROOM" and "seatId" in b.model_fields_set
    ):
        problem(422, "VALIDATION_ERROR", "座位范围不匹配")
    if (
        b.seatId
        and not db.execute(
            "SELECT 1 FROM d_seats WHERE room_id=? AND seat_id=? AND archived=0",
            (b.roomId, b.seatId),
        ).fetchone()
    ):
        problem(422, "VALIDATION_ERROR", "座位不属于教室")
    clock = now()
    coordination = None
    if b.kind == "PLANNED_STOP":
        if not b.endAt or not clock < b.effectiveAt < b.endAt:
            problem(422, "VALIDATION_ERROR", "计划须为未来有效区间")
        check_plan_conflicts(db, b.roomId, b.seatId, b.effectiveAt, b.endAt)
    else:
        if b.endAt or b.effectiveAt > clock:
            problem(422, "VALIDATION_ERROR", "紧急停用需已生效且没有结束时间")
        coordination = str(uuid4())
    rid = str(uuid4())
    db.execute(
        """INSERT INTO d_restrictions(restriction_id,source_module,source_id,business_id,room_id,seat_id,
        starts_at,ends_at,kind,public_reason,created_at,coordination_id) VALUES(?,'M3',?,?,?,?,?,?,?,?,?,?)""",
        (
            rid,
            b.source.resourceKey,
            b.source.businessId,
            b.roomId,
            b.seatId,
            b.effectiveAt.isoformat(),
            b.endAt.isoformat() if b.endAt else "",
            b.kind,
            b.publicReason,
            clock.isoformat(),
            coordination,
        ),
    )
    row = get(db, rid)
    if coordination:
        enqueue(db, row, coordination, clock.isoformat())
    return restriction(row)


@router.post("/restrictions", operation_id="D10", status_code=201)
def create(request: Request, body: Stop, key: Key):
    require_m3(request, body.source)
    with identity.transaction(request.app.state.settings.d_database, write=True) as db:
        return record(db, key, "D10", body, lambda: establish(db, body))


@router.get("/restrictions/{restrictionId}", operation_id="D11")
def read(request: Request, restrictionId: str):
    module = service(request)
    with identity.transaction(request.app.state.settings.d_database) as db:
        row = get(db, restrictionId)
        if (
            module != row["source_module"]
            and not db.execute(
                "SELECT 1 FROM d_stop_events WHERE restriction_id=? AND recipient=?",
                (restrictionId, module),
            ).fetchone()
        ):
            missing()
        return restriction(row)


def finish(db, row, when, ref):
    emergency = row["kind"] == "EMERGENCY_STOP"
    started = row["started_at"] or (row["starts_at"] if emergency else None)
    if when > now() or (started and when <= datetime.fromisoformat(started)):
        problem(422, "VALIDATION_ERROR", "恢复时间无效")
    cid = str(uuid4()) if emergency else None
    rid = row["restriction_id"]
    db.execute(
        """UPDATE d_restrictions SET status='RELEASED',released_at=?,revision=revision+1,
        coordination_id=?,recovery_ref=? WHERE restriction_id=?""",
        (when.isoformat(), cid, ref, rid),
    )
    updated = get(db, rid)
    if cid:
        enqueue(db, updated, cid, now().isoformat())
    return restriction(updated)


@router.post("/restrictions/{restrictionId}/release", operation_id="D12")
def release(request: Request, restrictionId: str, body: Release, key: Key):
    require_m3(request, body.source)
    with identity.transaction(request.app.state.settings.d_database, write=True) as db:

        def apply():
            row = get(db, restrictionId)
            if restriction(row)["source"] != body.source.model_dump():
                raise identity.forbidden()
            withdrawing = row[
                "kind"
            ] == "PLANNED_STOP" and body.releasedAt < datetime.fromisoformat(
                row["starts_at"]
            )
            permission(
                db,
                body.delegation,
                row["room_id"],
                "M3_PLAN" if withdrawing else "M3_RESTORE",
            )
            if row["revision"] != body.expectedRevision or row["released_at"]:
                problem(409, "VERSION_CONFLICT", "限制版本已变化")
            if row["kind"] == "PLANNED_STOP":
                start = datetime.fromisoformat(row["starts_at"])
                # A pre-start decision cannot withdraw the plan once D reaches its start.
                if body.releasedAt < start <= now():
                    problem(409, "STATE_CONFLICT", "计划已生效，须经安全确认后解除")
            return finish(db, row, body.releasedAt, body.recoveryRef)

        return record(db, key, "D12", body, apply, restrictionId)


def unopened_plan(db, restriction_id, body, action):
    row = get(db, restriction_id)
    if restriction(row)["source"] != body.source.model_dump():
        raise identity.forbidden()
    permission(db, body.delegation, row["room_id"], action)
    if row["revision"] != body.expectedRevision:
        problem(409, "VERSION_CONFLICT", "限制版本已变化")
    if row["kind"] != "PLANNED_STOP" or row["released_at"] or row["started_at"]:
        problem(409, "STATE_CONFLICT", "只能操作尚未开工的有效计划")
    return row


@router.post("/restrictions/{restrictionId}/start", operation_id="D50")
def start_plan(request: Request, restrictionId: str, body: PlanStart, key: Key):
    require_m3(request, body.source)
    with identity.transaction(request.app.state.settings.d_database, write=True) as db:

        def apply():
            primary = unopened_plan(db, restrictionId, body, "M3_START")
            rows = [primary]
            ids = {restrictionId}
            for target in body.otherPlans:
                if (
                    target.restrictionId in ids
                    or target.source.module != "M3"
                    or target.source.businessId != body.source.businessId
                ):
                    problem(409, "STATE_CONFLICT", "施工来源必须属于同一工单且不得重复")
                row = unopened_plan(
                    db,
                    target.restrictionId,
                    PlanChange(
                        source=target.source,
                        expectedRevision=target.expectedRevision,
                        delegation=body.delegation,
                    ),
                    "M3_START",
                )
                if row["room_id"] != primary["room_id"]:
                    raise identity.forbidden()
                ids.add(target.restrictionId)
                rows.append(row)
            clock = now()
            for row in rows:
                if not (
                    datetime.fromisoformat(row["starts_at"])
                    <= clock
                    < datetime.fromisoformat(row["ends_at"])
                ):
                    problem(409, "STATE_CONFLICT", "仅能在获准施工窗口内开工")
                check_plan_conflicts(db, row["room_id"], row["seat_id"], clock)
            # Every source is validated before any source gets an indefinite hold.
            facts = []
            for row in rows:
                rid = row["restriction_id"]
                db.execute(
                    """UPDATE d_restrictions SET planned_end_at=ends_at, ends_at='',
                    started_at=?, revision=revision+1 WHERE restriction_id=?""",
                    (clock.isoformat(), rid),
                )
                facts.append(restriction(get(db, rid)))
            result = facts[0]
            if len(facts) > 1:
                result["otherRestrictions"] = facts[1:]
            return result

        return record(db, key, "D50", body, apply, restrictionId)


@router.post("/restrictions/{restrictionId}/reschedule", operation_id="D51")
def reschedule_plan(request: Request, restrictionId: str, body: Reschedule, key: Key):
    require_m3(request, body.source)
    with identity.transaction(request.app.state.settings.d_database, write=True) as db:

        def apply():
            row = unopened_plan(db, restrictionId, body, "M3_PLAN")
            clock = now()
            if (
                datetime.fromisoformat(row["starts_at"])
                <= clock
                < datetime.fromisoformat(row["ends_at"])
            ):
                problem(409, "STATE_CONFLICT", "生效窗口不能通过改期解除")
            if not clock < body.effectiveAt < body.endAt:
                problem(422, "VALIDATION_ERROR", "请指定尚未开始的有效计划区间")
            check_plan_conflicts(
                db, row["room_id"], row["seat_id"], body.effectiveAt, body.endAt
            )
            db.execute(
                """UPDATE d_restrictions SET starts_at=?, ends_at=?,
                public_reason=?, revision=revision+1 WHERE restriction_id=?""",
                (
                    body.effectiveAt.isoformat(),
                    body.endAt.isoformat(),
                    body.publicReason,
                    restrictionId,
                ),
            )
            return restriction(get(db, restrictionId))

        return record(db, key, "D51", body, apply, restrictionId)


def notice(db, nid):
    row = db.execute("SELECT * FROM d_notices WHERE notice_id=?", (nid,)).fetchone()
    if not row:
        missing()
    return dict(
        noticeId=nid,
        source=dict(
            module="M3", businessId=row["business_id"], resourceKey=row["resource_key"]
        ),
        roomId=row["room_id"],
        publicReason=row["public_reason"],
        active=row["withdrawn_at"] is None,
        version=row["version"],
    )


@router.post("/maintenance-notices", operation_id="D15", status_code=201)
def publish(request: Request, body: Notice, key: Key):
    require_m3(request, body.source)
    with identity.transaction(request.app.state.settings.d_database, write=True) as db:

        def apply():
            permission(db, body.delegation, body.roomId, "M3_STOP")
            unique_source(db, body.source.resourceKey)
            nid = str(uuid4())
            db.execute(
                """INSERT INTO d_notices(notice_id,business_id,resource_key,room_id,public_reason,created_at)
                VALUES(?,?,?,?,?,?)""",
                (
                    nid,
                    body.source.businessId,
                    body.source.resourceKey,
                    body.roomId,
                    body.publicReason,
                    now().isoformat(),
                ),
            )
            return notice(db, nid)

        return record(db, key, "D15", body, apply)


def withdraw(db, nid):
    db.execute(
        "UPDATE d_notices SET withdrawn_at=?,version=version+1 WHERE notice_id=? AND withdrawn_at IS NULL",
        (now().isoformat(), nid),
    )
    return notice(db, nid)


@router.post("/maintenance-notices/{noticeId}/retract", operation_id="D16")
def retract(request: Request, noticeId: str, body: Version, key: Key):
    require_m3(request)
    with identity.transaction(request.app.state.settings.d_database, write=True) as db:
        current = notice(db, noticeId)

        def apply():
            if current["version"] != body.expectedVersion or not current["active"]:
                problem(409, "VERSION_CONFLICT", "提示版本已变化")
            return withdraw(db, noticeId)

        return record(
            db,
            key,
            "D16",
            Withdraw(source=current["source"], expectedVersion=body.expectedVersion),
            apply,
            noticeId,
        )


def close_maintenance(db, original, source, clock):
    if original and (
        original["action"] not in ("D10", "D15")
        or source_of(original) != source.model_dump()
    ):
        raise identity.conflict()
    result = json.loads(original["result"]) if original else {}
    if "noticeId" in result:
        withdraw(db, result["noticeId"])
    elif "restrictionId" in result:
        row = get(db, result["restrictionId"])
        if not row["released_at"]:
            if row["kind"] != "PLANNED_STOP" or clock >= datetime.fromisoformat(
                row["starts_at"]
            ):
                problem(409, "STATE_CONFLICT", "已生效停用须经安全确认后解除")
            finish(db, row, clock, "D14")
    else:
        unique_source(db, source.resourceKey)


def events(db, module, clause, key):
    rows = db.execute(
        """SELECT e.* FROM d_stop_events e JOIN d_restrictions r USING(restriction_id)
        WHERE (e.recipient=? OR r.source_module=?) AND """
        + clause,
        (module, module, key),
    ).fetchall()
    if not rows:
        missing()
    return rows


@router.get("/coordination/{coordinationId}", operation_id="D30")
def progress(request: Request, coordinationId: str):
    module = service(request)
    with identity.transaction(request.app.state.settings.d_database) as db:
        rows = events(db, module, "e.coordination_id=?", coordinationId)
        return dict(
            coordinationId=coordinationId,
            restrictionId=rows[0]["restriction_id"],
            receipts=[json.loads(r["receipt"]) for r in rows if r["receipt"]],
            updatedAt=max((r["updated_at"] for r in rows), key=datetime.fromisoformat),
        )


@router.get("/restriction-events/{eventId}", operation_id="D31")
def history(request: Request, eventId: str):
    module = service(request)
    with identity.transaction(request.app.state.settings.d_database) as db:
        return json.loads(events(db, module, "e.event_id=?", eventId)[0]["snapshot"])
