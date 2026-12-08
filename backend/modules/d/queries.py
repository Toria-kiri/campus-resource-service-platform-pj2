"""Read-only D master-data queries; no initialization or availability decisions."""

import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path

from database.migrate import (
    D_MIGRATIONS,
    check_known_versions,
    check_ready,
    connect_existing,
)


class RoomNotFound(LookupError):
    """The authorized room does not exist."""


class QueryPolicyUnavailable(RuntimeError):
    """A contract filter needs provider/caller clarification before use."""


@contextmanager
def snapshot(path: Path):
    # Refuse missing/old/newer schemas without creating or upgrading anything.
    check_ready(path)
    with closing(connect_existing(path, readonly=True)) as db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN")
        check_known_versions(db, D_MIGRATIONS)
        yield db


def room_value(db, row):
    windows = db.execute(
        "SELECT start_time,end_time FROM d_room_opening_windows WHERE room_id=?",
        (row["room_id"],),
    ).fetchall()
    if not windows:
        raise sqlite3.DatabaseError("Room opening configuration is missing")
    purposes = []
    if row["supports_personal"]:
        purposes.append("PERSONAL")
    if row["supports_whole_room"]:
        purposes.append("WHOLE_ROOM")
    return {
        "roomId": row["room_id"],
        "code": row["code"],
        "name": row["name"],
        "building": row["building"],
        "capacity": row["capacity"],
        # Static capacity only: individual maintenance does not reduce this value.
        "effectiveCapacity": row["capacity"],
        "purposes": purposes,
        "openingWindows": [
            {"start": w["start_time"], "end": w["end_time"]} for w in windows
        ],
        "disabled": bool(row["disabled"]),
        "archived": bool(row["archived"]),
        "version": row["version"],
    }


def page_value(rows, page, size):
    return {
        "items": rows[:size],
        "page": page,
        "size": size,
        "hasMore": len(rows) > size,
    }


def offset(page, size):
    # The contract has no page maximum; SQLite binds signed 64-bit integers.
    return min((page - 1) * size, 2**63 - 1)


def list_rooms(path, *, room_ids, purpose=None, building=None, page=1, size=20):
    if purpose == "REPAIR":
        raise QueryPolicyUnavailable(
            "REPAIR用途筛选尚需确认，不能推定全部教室支持该用途"
        )
    ids = sorted(room_ids)
    where = ["r.room_id IN (" + ",".join("?" for _ in ids) + ")"]
    values = list(ids)
    if purpose == "PERSONAL":
        where.append("r.supports_personal=1")
    elif purpose == "WHOLE_ROOM":
        where.append("r.supports_whole_room=1")
    if building is not None:
        where.append("r.building=?")
        values.append(building)
    with snapshot(path) as db:
        rows = db.execute(
            "SELECT r.* FROM d_rooms r WHERE "
            + " AND ".join(where)
            + " ORDER BY r.room_id LIMIT ? OFFSET ?",
            (*values, size + 1, offset(page, size)),
        ).fetchall()
        return page_value([room_value(db, r) for r in rows], page, size)


def require_room(db, room_id):
    row = db.execute("SELECT * FROM d_rooms WHERE room_id=?", (room_id,)).fetchone()
    if row is None:
        raise RoomNotFound
    return row


def get_room(path, room_id):
    with snapshot(path) as db:
        return room_value(db, require_room(db, room_id))


def list_seats(path, room_id, *, has_socket=None, page=1, size=20):
    where, values = ["room_id=?"], [room_id]
    if has_socket is not None:
        where.append("has_socket=?")
        values.append(int(has_socket))
    with snapshot(path) as db:
        require_room(db, room_id)
        rows = db.execute(
            "SELECT * FROM d_seats WHERE "
            + " AND ".join(where)
            + " ORDER BY code,seat_id LIMIT ? OFFSET ?",
            (*values, size + 1, offset(page, size)),
        ).fetchall()
        items = [
            {
                "seatId": r["seat_id"],
                "roomId": r["room_id"],
                "code": r["code"],
                "hasSocket": bool(r["has_socket"]),
                "disabled": bool(r["disabled"]),
                "archived": bool(r["archived"]),
                "version": r["version"],
            }
            for r in rows
        ]
        return page_value(items, page, size)
