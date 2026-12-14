"""D06 read-only availability projection over D resource facts."""

import hashlib
import json
import sqlite3
from contextlib import closing
from datetime import UTC, datetime

from database.migrate import check_ready, connect_existing


def parse_timestamp(value):
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as error:
        raise ValueError("时间必须是带时区的 ISO-8601 时间") from error
    if parsed.tzinfo is None:
        raise ValueError("时间必须包含时区")
    return parsed


def _segment(start, end, kind, reason, scope="ROOM", seat_id=None):
    result = {
        "startAt": start,
        "endAt": end,
        "kind": kind,
        "publicReason": reason,
        "blocking": True,
    }
    if scope == "SEAT":
        result["scope"] = scope
        result["seatId"] = seat_id
    return result


def query(path, room_id, seat_id, start_at, end_at):
    start = parse_timestamp(start_at)
    end = parse_timestamp(end_at)
    if start >= end:
        raise ValueError("开始时间必须早于结束时间")
    check_ready(path)
    with closing(connect_existing(path, readonly=True)) as db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN")
        segments = []
        room = db.execute(
            "SELECT * FROM d_rooms WHERE room_id=?", (room_id,)
        ).fetchone()
        if room is None:
            raise LookupError("ROOM_NOT_FOUND")
        if room["disabled"] or room["archived"]:
            segments.append(_segment(start_at, end_at, "DISABLED", "教室停用"))
        if seat_id is not None:
            seat = db.execute(
                "SELECT * FROM d_seats WHERE seat_id=? AND room_id=?",
                (seat_id, room_id),
            ).fetchone()
            if seat is None:
                raise LookupError("SEAT_NOT_FOUND")
            if seat["disabled"] or seat["archived"]:
                segments.append(
                    _segment(start_at, end_at, "DISABLED", "座位停用", "SEAT", seat_id)
                )

        rows = db.execute(
            """
            SELECT kind,seat_id,starts_at,ends_at,NULL AS reason FROM d_claims
            WHERE room_id=:room AND status='ACTIVE'
              AND (kind='WHOLE_ROOM' OR seat_id=:seat)
            UNION ALL
            SELECT 'RESTRICTION',seat_id,starts_at,ends_at,public_reason FROM d_restrictions
            WHERE status='ACTIVE' AND source_module!='D' AND (room_id=:room OR (room_id IS NULL AND seat_id=:seat))
              AND (seat_id IS NULL OR seat_id=:seat)
            UNION ALL
            SELECT 'NOTICE',NULL,created_at,NULL,public_reason FROM d_notices
            WHERE room_id=:room AND withdrawn_at IS NULL
        """,
            {"room": room_id, "seat": seat_id},
        )
        reasons = {
            "WHOLE_ROOM": "整室占用",
            "PERSONAL": "个人占用",
            "RESTRICTION": "维修停用",
        }
        for row in rows:
            left = parse_timestamp(row["starts_at"])
            right = parse_timestamp(row["ends_at"]) if row["ends_at"] else None
            if left >= end or (right and right <= start):
                continue
            kind = row["kind"]
            target = None if kind == "WHOLE_ROOM" else row["seat_id"]
            segments.append(
                _segment(
                    left.astimezone(UTC).isoformat(),
                    right.astimezone(UTC).isoformat() if right else None,
                    kind,
                    row["reason"] or reasons[kind],
                    "SEAT" if target else "ROOM",
                    target,
                )
            )
            if kind == "NOTICE":
                segments[-1]["blocking"] = False
        segments.sort(
            key=lambda item: (
                parse_timestamp(item["startAt"]),
                item["kind"],
                item["endAt"] or "",
                item["publicReason"],
            )
        )
        digest = hashlib.sha256(json.dumps(segments, sort_keys=True).encode()).digest()
        return {
            "roomId": room_id,
            **({"seatId": seat_id} if seat_id is not None else {}),
            "startAt": start_at,
            "endAt": end_at,
            "available": not any(item["blocking"] for item in segments),
            "asOf": datetime.now(UTC).isoformat(),
            "resourceRevision": int.from_bytes(digest[:6]) + 1,
            "segments": segments,
        }
