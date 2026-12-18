"""D07-D09, D13-D14. Serialize resource decisions and their receipts in SQLite."""

import json
from datetime import datetime, time, timedelta, timezone
from typing import Annotated, Literal
from urllib.parse import quote
from uuid import uuid4

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import AwareDatetime, BeforeValidator, Field

from . import identity
from .identity_api import Input, Key, NonEmpty, RoomId, service

router = APIRouter(prefix="/service/v1/d")
CAMPUS = timezone(timedelta(hours=8))


def timestamp(value):
    if not isinstance(value, str) or "T" not in value:
        raise ValueError("Expected timestamp")
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        raise ValueError("Timestamp requires offset")
    try:
        return parsed.astimezone(CAMPUS)
    except OverflowError as error:
        raise ValueError("Timestamp outside supported range") from error


Stamp = Annotated[AwareDatetime, BeforeValidator(timestamp)]


class Source(Input):
    module: Literal["M1", "M2", "M3", "D"]
    businessId: NonEmpty
    resourceKey: NonEmpty


class Delegation(Input):
    actorId: NonEmpty
    authorizationRef: NonEmpty


class Create(Input):
    source: Source
    roomId: RoomId
    startAt: Stamp
    endAt: Stamp
    delegation: Delegation


class Personal(Create):
    kind: Literal["PERSONAL"]
    subjectId: NonEmpty
    seatId: NonEmpty


class Whole(Create):
    kind: Literal["WHOLE_ROOM"]
    confirmBefore: Stamp


class Release(Input):
    source: Source
    expectedRevision: int = Field(ge=1)
    releaseFrom: Stamp
    reasonCode: str


class Close(Input):
    source: Source
    reason: str


def now():
    return datetime.now(CAMPUS)


def caller(request, source=None):
    module = service(request)
    if module not in ("M1", "M2") or (source and module != source.module):
        raise identity.forbidden()
    return module


def problem(status, code, message):
    raise identity.IdentityError(status, code, message)


def conflict():
    problem(409, "RESOURCE_CONFLICT", "资源或个人时间已有冲突")


def operation(db, module, key):
    return db.execute(
        "SELECT * FROM d_resource_requests WHERE module=? AND request_id=?",
        (module, key),
    ).fetchone()


def source_of(row):
    return {
        "module": row["module"],
        "businessId": row["business_id"],
        "resourceKey": row["resource_key"],
    }


def response_for(result):
    if "error" in result:
        return JSONResponse(result["error"], status_code=result.get("errorStatus", 409))
    return result


def record(db, key, action, body, execute, target=None):
    source = body.source
    module = source.module
    digest = identity.digest(
        identity.encode([action, target, body.model_dump(mode="json")])
    )
    old = operation(db, module, key)
    fence = db.execute(
        """SELECT * FROM d_resource_requests WHERE module=? AND
        (closed_request=? OR (closed_request IS NOT NULL AND resource_key=?))""",
        (module, key, source.resourceKey),
    ).fetchone()
    if fence and (action in {"D07", "D10", "D15"} or fence["closed_request"] == key):
        problem(409, "CREATION_CLOSED", "该创建请求或来源已经封存")
    if old:
        if old["digest"] != digest:
            raise identity.conflict()
        return response_for(json.loads(old["result"]))
    if db.execute(
        "SELECT 1 FROM d_claim_operations WHERE operation_key=?", (key,)
    ).fetchone():
        raise identity.conflict()
    try:
        result = execute()
    except identity.IdentityError as error:
        # Only definitive pre-insert rejections are safe to commit.
        create_rejected = action in {"D07", "D10"} and error.code in {
            "PLAN_CONFLICT",
            "RESOURCE_CONFLICT",
            "APPROVAL_EXPIRED",
        }
        withdrawal_rejected = (
            module == "M3"
            and action in {"D12", "D14"}
            and error.code == "STATE_CONFLICT"
        )
        plan_rejected = action in {"D50", "D51"} and error.code in {
            "FORBIDDEN",
            "NOT_FOUND",
            "STATE_CONFLICT",
            "PLAN_CONFLICT",
            "VERSION_CONFLICT",
            "VALIDATION_ERROR",
        }
        if not (create_rejected or withdrawal_rejected or plan_rejected):
            raise
        result = {"error": dict(code=error.code, message=error.message, requestId=key)}
        if plan_rejected:
            result["errorStatus"] = error.status
    db.execute(
        """INSERT INTO d_resource_requests(module,request_id,action,business_id,
       resource_key,digest,result,recorded_at,closed_request) VALUES(?,?,?,?,?,?,?,?,?)""",
        (
            module,
            key,
            action,
            source.businessId,
            source.resourceKey,
            digest,
            identity.encode(result),
            now().isoformat(),
            target if action == "D14" and "error" not in result else None,
        ),
    )
    return response_for(result)


def claim_row(db, module, cid):
    row = db.execute(
        "SELECT * FROM d_claims WHERE source_module=? AND claim_id=?", (module, cid)
    ).fetchone()
    if not row:
        problem(404, "NOT_FOUND", "未找到可访问的占用")
    if not row["business_id"]:
        problem(409, "LEGACY_CLAIM", "旧占用需要核实来源")
    return row


def project(row):
    status = "ESTABLISHED"
    if row["status"] == "RELEASED":
        status = "RELEASED"
    elif datetime.fromisoformat(row["ends_at"]) <= now():
        status = "EXPIRED"
    result = dict(
        claimId=row["claim_id"],
        source=dict(
            module=row["source_module"],
            businessId=row["business_id"],
            resourceKey=row["source_id"],
        ),
        kind=row["kind"],
        roomId=row["room_id"],
        plannedStartAt=row["starts_at"],
        plannedEndAt=row["planned_end"],
        effectiveStartAt=row["starts_at"],
        effectiveEndAt=row["ends_at"],
        revision=row["revision"],
        status=status,
    )
    if row["kind"] == "PERSONAL":
        result.update(subjectId=row["subject_id"], seatId=row["seat_id"])
    else:
        result["confirmedAt"] = row["created_at"]
    return result


def authorize(db, b):
    personal = isinstance(b, Personal)
    module = b.source.module
    if module != ("M1" if personal else "M2"):
        raise identity.forbidden()
    action = "M1_RESERVE" if personal else "M2_APPROVE_L2"
    actor = b.delegation.actorId
    access = identity.delegated_access(
        db, module, actor, action, b.roomId, b.delegation.authorizationRef
    )
    if (personal and actor != b.subjectId) or not access.allows(action, b.roomId):
        raise identity.forbidden()


def check_room(db, b):
    room = db.execute(
        """SELECT * FROM d_rooms JOIN d_room_opening_windows USING(room_id)
       WHERE room_id=?""",
        (b.roomId,),
    ).fetchone()
    if not room or room["disabled"] or room["archived"]:
        conflict()
    start, end = b.startAt, b.endAt
    if start >= end or start.date() != end.date():
        problem(422, "INVALID_INTERVAL", "请使用同日有效时段")
    if start.time() < time.fromisoformat(
        room["start_time"]
    ) or end.time() > time.fromisoformat(room["end_time"]):
        conflict()
    seat = None
    subject = None
    if isinstance(b, Personal):
        seat, subject = b.seatId, b.subjectId
        if (
            not room["supports_personal"]
            or not db.execute(
                "SELECT 1 FROM d_seats WHERE room_id=? AND seat_id=? AND disabled=0 AND archived=0",
                (b.roomId, seat),
            ).fetchone()
        ):
            conflict()
        if any(t.minute or t.second or t.microsecond for t in (start, end)):
            problem(422, "INVALID_INTERVAL", "个人预约须整点起止")
    elif not room["supports_whole_room"]:
        conflict()
    params = dict(
        room=b.roomId,
        seat=seat,
        subject=subject,
        start=start.isoformat(),
        end=end.isoformat(),
    )
    if db.execute(
        """SELECT 1 FROM d_restrictions WHERE status='ACTIVE'
        AND (room_id=:room OR (room_id IS NULL AND seat_id=:seat))
        AND (seat_id IS NULL OR seat_id=:seat)
        AND julianday(starts_at)<julianday(:end) AND (ends_at='' OR julianday(ends_at)>julianday(:start))""",
        params,
    ).fetchone():
        conflict()
    rows = db.execute(
        """SELECT * FROM d_claims WHERE status='ACTIVE' AND (
        (room_id=:room AND (kind='WHOLE_ROOM' OR :seat IS NULL OR seat_id=:seat))
        OR (:subject IS NOT NULL AND kind='PERSONAL' AND (subject_id=:subject OR subject_id IS NULL)))""",
        params,
    )
    for row in rows:
        left = datetime.fromisoformat(row["starts_at"])
        right = datetime.fromisoformat(row["ends_at"])
        if left.tzinfo is None or right.tzinfo is None:
            problem(409, "LEGACY_CLAIM", "旧占用需要核实时区")
        if left < end and right > start:
            if not row["business_id"] and row["kind"] == "PERSONAL":
                problem(409, "LEGACY_CLAIM", "重叠的旧占用需要核实学生归属")
            conflict()


def establish(db, b):
    authorize(db, b)
    check_room(db, b)
    source = b.source
    if db.execute(
        "SELECT 1 FROM d_claims WHERE source_module=? AND source_id=?",
        (source.module, source.resourceKey),
    ).fetchone():
        raise identity.conflict()
    cid = str(uuid4())
    confirmed = now()
    if isinstance(b, Whole):
        deadline = datetime.combine(
            b.startAt.date() - timedelta(days=1), time(22), CAMPUS
        )
        if deadline != b.confirmBefore:
            problem(422, "INVALID_DEADLINE", "审批截止时间不匹配")
        if confirmed >= deadline:
            problem(409, "APPROVAL_EXPIRED", "已过审批截止时间")
    elif b.startAt <= confirmed:
        problem(422, "INVALID_INTERVAL", "占用开始时间已过")
    db.execute(
        """INSERT INTO d_claims(claim_id,source_module,source_id,business_id,
        kind,room_id,seat_id,subject_id,starts_at,ends_at,planned_end,created_at)
        VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            cid,
            source.module,
            source.resourceKey,
            source.businessId,
            b.kind,
            b.roomId,
            getattr(b, "seatId", None),
            getattr(b, "subjectId", None),
            b.startAt.isoformat(),
            b.endAt.isoformat(),
            b.endAt.isoformat(),
            confirmed.isoformat(),
        ),
    )
    return project(claim_row(db, source.module, cid))


@router.post("/claims", status_code=201, operation_id="D07")
def create_claim(request: Request, body: Personal | Whole, key: Key):
    caller(request, body.source)
    with identity.transaction(request.app.state.settings.d_database, write=True) as db:
        return record(db, key, "D07", body, lambda: establish(db, body))


@router.get("/claims/{claimId}", operation_id="D08")
def get_claim(request: Request, claimId: str):
    module = caller(request)
    with identity.transaction(request.app.state.settings.d_database) as db:
        return project(claim_row(db, module, claimId))


def shorten(db, row, cut):
    start = datetime.fromisoformat(row["starts_at"])
    end = datetime.fromisoformat(row["ends_at"])
    cut = max(start, cut)
    if cut < end:
        db.execute(
            """UPDATE d_claims SET ends_at=?,status=?,released_at=?,revision=revision+1
        WHERE claim_id=?""",
            (
                cut.isoformat(),
                "RELEASED" if cut == start else "ACTIVE",
                now().isoformat(),
                row["claim_id"],
            ),
        )
    return project(claim_row(db, row["source_module"], row["claim_id"]))


@router.post("/claims/{claimId}/release", operation_id="D09")
def release_claim(request: Request, claimId: str, body: Release, key: Key):
    module = caller(request, body.source)
    with identity.transaction(request.app.state.settings.d_database, write=True) as db:

        def release():
            row = claim_row(db, module, claimId)
            if project(row)["source"] != body.source.model_dump():
                raise identity.forbidden()
            if row["revision"] != body.expectedRevision:
                raise identity.conflict()
            return shorten(db, row, body.releaseFrom)

        return record(db, key, "D09", body, release, claimId)


@router.get("/operations/{requestId}", operation_id="D13")
def get_operation(request: Request, requestId: str):
    module = service(request)
    with identity.transaction(request.app.state.settings.d_database) as db:
        row = operation(db, module, requestId)
        if not row:
            row = db.execute(
                "SELECT * FROM d_resource_requests WHERE module=? AND closed_request=?",
                (module, requestId),
            ).fetchone()
            if not row:
                problem(404, "NOT_FOUND", "未找到可访问的操作")
        cancelled = row["closed_request"] == requestId
        result = json.loads(row["result"])
        value = dict(
            requestId=requestId,
            module="D",
            operationType=("CREATE" if module == "M3" else "D07")
            if cancelled
            else row["action"],
            source=source_of(row),
            status="CANCELLED" if cancelled else "SUCCEEDED",
            updatedAt=row["recorded_at"],
            statusUrl="/service/v1/d/operations/" + quote(requestId, safe=""),
        )
        if "error" in result:
            value.update(status="FAILED", error=result["error"])
        elif not cancelled and "restrictionId" in result:
            value.update(resultId=result["restrictionId"], resultType="Restriction")
        elif not cancelled and "noticeId" in result:
            value.update(resultId=result["noticeId"], resultType="Notice")
        elif not cancelled:
            value.update(
                resultId=result.get("claimId", result.get("creationRequestId")),
                resultType="Claim" if "claimId" in result else "CloseResult",
            )
        return value


@router.post("/operations/{requestId}/close", operation_id="D14")
def close(request: Request, requestId: str, body: Close, key: Key):
    module = service(request)
    if module != body.source.module:
        raise identity.forbidden()
    with identity.transaction(request.app.state.settings.d_database, write=True) as db:

        def seal():
            source = body.source.model_dump()
            original = operation(db, module, requestId)
            if (
                key == requestId
                or db.execute(
                    "SELECT 1 FROM d_claim_operations WHERE operation_key=?",
                    (requestId,),
                ).fetchone()
            ):
                raise identity.conflict()
            if db.execute(
                """SELECT 1 FROM d_resource_requests WHERE module=? AND closed_request IS NOT NULL
                 AND (closed_request=? OR resource_key=?)""",
                (module, requestId, body.source.resourceKey),
            ).fetchone():
                raise identity.conflict()
            closed = now()
            if module == "M3":
                from .restrictions import close_maintenance

                close_maintenance(db, original, body.source, closed)
            elif original:
                if original["action"] != "D07" or source_of(original) != source:
                    raise identity.conflict()
                cid = json.loads(original["result"]).get("claimId")
                if cid:
                    shorten(db, claim_row(db, module, cid), closed)
                elif db.execute(
                    "SELECT 1 FROM d_claims WHERE source_module=? AND source_id=?",
                    (module, body.source.resourceKey),
                ).fetchone():
                    raise identity.conflict()
            elif db.execute(
                "SELECT 1 FROM d_claims WHERE source_module=? AND source_id=?",
                (module, body.source.resourceKey),
            ).fetchone():
                raise identity.conflict()
            return dict(
                creationRequestId=requestId,
                source=source,
                creationFenced=True,
                resourceCleared=True,
                closedAt=closed.isoformat(),
            )

        return record(db, key, "D14", body, seal, requestId)
