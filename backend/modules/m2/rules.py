"""M2-R05/R06/R09-R14 date, interval and transition rules."""

from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

try:
    CAMPUS = ZoneInfo("Asia/Shanghai")
except ZoneInfoNotFoundError:
    # Windows installations without tzdata still use current campus UTC+08:00.
    CAMPUS = timezone(timedelta(hours=8), name="Asia/Shanghai")

PENDING = {1: "PENDING_L1", 2: "PENDING_L2"}


class RuleError(Exception):
    def __init__(self, status, code, message):
        self.status = status
        self.code = code
        self.message = message


def now():
    return datetime.now(CAMPUS)


def local(timestamp):
    try:
        value = datetime.fromisoformat(timestamp)
        if value.utcoffset() is not None:
            return value.astimezone(CAMPUS)
    except (ValueError, OverflowError):
        pass
    raise RuleError(422, "INVALID_TIME", "请填写带时区的有效时间戳")


def interval(start_at, end_at):
    start, end = local(start_at), local(end_at)
    if (
        start.date() != end.date()
        or not timedelta(hours=1) <= end - start <= timedelta(hours=8)
        or start.time() < time(7)
        or end.time() > time(22)
        or any(
            t.minute not in (0, 30) or t.second or t.microsecond for t in (start, end)
        )
    ):
        raise RuleError(
            422, "INVALID_TIME", "须同日、整点或半点起止，07:00至22:00内使用1至8小时"
        )
    return start, end


def dates(start, submitted):
    used = start.date()
    if not 3 <= (used - submitted.date()).days <= 7:
        raise RuleError(422, "DATE_WINDOW", "只可申请受理日期后第3至第7天")
    return datetime.combine(used - timedelta(days=1), time(22), CAMPUS)


def deadline(entered, before):
    return min(entered + timedelta(hours=24), before)


def check_room(room, start, end, count):
    if room["disabled"] or room["archived"] or "WHOLE_ROOM" not in room["purposes"]:
        raise RuleError(409, "ROOM_UNAVAILABLE", "该教室当前不支持整室申请")
    if count > room["effectiveCapacity"]:
        raise RuleError(422, "INVALID_PARTICIPANT_COUNT", "人数超过教室有效容量")
    if not any(
        time.fromisoformat(w["start"]) <= start.time()
        and end.time() <= time.fromisoformat(w["end"])
        for w in room["openingWindows"]
    ):
        raise RuleError(409, "ROOM_CLOSED", "申请时段超出教室实际开放时间")


def restriction_facts(value):
    """Compare optional whole-room fields consistently across delivery and lookup."""
    return {"scope": "ROOM", "seatId": None, **value}


def check_decision(value, actor, command, clock):
    if actor == value["applicantId"] or any(
        record["reviewerId"] == actor for record in value["approvalRecords"]
    ):
        raise RuleError(403, "APPROVAL_ISOLATION", "不能审批本人申请或同一申请的两级")
    if value["status"] == "EXPIRED" or (
        value["deadlineAt"] is not None and clock >= local(value["deadlineAt"])
    ):
        raise RuleError(409, "APPROVAL_EXPIRED", "本级审批已经截止")
    if (
        value["status"] != PENDING[command["stage"]]
        or value["version"] != command["expectedVersion"]
    ):
        raise RuleError(409, "STATE_CONFLICT", "审批阶段或版本已变化，请刷新")
