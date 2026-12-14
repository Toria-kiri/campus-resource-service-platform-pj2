"""D06 read-only availability projection over D resource facts."""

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


def _claim_segment(row, seat_id):
    if row["kind"] == "WHOLE_ROOM":
        return _segment(
            row["effective_start_at"],
            row["effective_end_at"],
            "WHOLE_ROOM",
            "整室占用",
        )
    if seat_id is None or row["seat_id"] != seat_id:
        return None
    return _segment(
        row["effective_start_at"],
        row["effective_end_at"],
        "PERSONAL",
        "个人占用",
        "SEAT",
        row["seat_id"],
    )


def query(path, room_id, seat_id, start_at, end_at):
    start = parse_timestamp(start_at)
    end = parse_timestamp(end_at)
    if start >= end:
        raise ValueError("开始时间必须早于结束时间")
    check_ready(path)
    with closing(connect_existing(path, readonly=True)) as db:
        db.row_factory = sqlite3.Row
        if (
            db.execute("SELECT 1 FROM d_rooms WHERE room_id=?", (room_id,)).fetchone()
            is None
        ):
            raise LookupError("ROOM_NOT_FOUND")
        if (
            seat_id is not None
            and db.execute(
                "SELECT 1 FROM d_seats WHERE seat_id=? AND room_id=?",
                (seat_id, room_id),
            ).fetchone()
            is None
        ):
            raise LookupError("SEAT_NOT_FOUND")

        rows = db.execute(
            """
            SELECT kind,seat_id,effective_start_at,effective_end_at
            FROM d_resource_claims
            WHERE room_id=? AND status='ACTIVE'
              AND effective_start_at<? AND effective_end_at>?
            ORDER BY effective_start_at,effective_end_at,claim_id
            """,
            (room_id, end.isoformat(), start.isoformat()),
        ).fetchall()
        segments = []
        for row in rows:
            segment = _claim_segment(row, seat_id)
            if segment is not None:
                segments.append(segment)

        # d_resource_claims is the current D07-D09 source. Restrictions will
        # be added by D10-D12. Keep this query explicit so no other module's
        # tables or private repair records leak into the public snapshot.
        segments.sort(key=lambda item: (item["startAt"], item["endAt"] or ""))
        return {
            "roomId": room_id,
            **({"seatId": seat_id} if seat_id is not None else {}),
            "startAt": start_at,
            "endAt": end_at,
            "available": not segments,
            "asOf": datetime.now(UTC).isoformat(),
            "resourceRevision": max(1, len(segments)),
            "segments": segments,
        }
