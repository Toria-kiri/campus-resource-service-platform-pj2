"""M3-local SQLite storage for intake and immutable creation receipts."""

import hashlib
import json
import os
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

from .models import ApiError, Report

MIGRATION = (
    Path(__file__).resolve().parents[3] / "database/migrations/m3_001_intake.sql"
)
CAMPUS_TIME = timezone(timedelta(hours=8))


def database_path() -> Path:
    return Path(os.environ.get("M3_DB_PATH", "tmp/m3/db.sqlite3"))


def migrate(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path)) as db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS m3_migrations (name TEXT PRIMARY KEY)")
        if not db.execute(
            "SELECT 1 FROM m3_migrations WHERE name=?", (MIGRATION.name,)
        ).fetchone():
            # execute individually to preserve the transaction (executescript commits).
            for statement in MIGRATION.read_text(encoding="utf-8").split(";"):
                if statement.strip():
                    db.execute(statement)
            db.execute("INSERT INTO m3_migrations VALUES (?)", (MIGRATION.name,))
        db.commit()


class Store:
    def __init__(self, path: Path):
        self.path = path

    def connect(self):
        db = sqlite3.connect(self.path.resolve().as_uri() + "?mode=rw", uri=True)
        db.execute("PRAGMA foreign_keys=ON")
        return db

    @staticmethod
    def replay(db, actor, key, fingerprint):
        row = db.execute(
            "SELECT payload_hash, original_result FROM m3_create_requests WHERE actor=? AND request_key=?",
            (actor, key),
        ).fetchone()
        if not row:
            return None
        if row[0] != fingerprint:
            raise ApiError(409, "IDEMPOTENCY_CONFLICT", "同一幂等键已绑定其他报修内容")
        return json.loads(row[1])

    def previous(self, actor, key, fingerprint):
        with closing(self.connect()) as db:
            return self.replay(db, actor, key, fingerprint)

    def create(self, actor: str, key: str, report: Report, fingerprint: str):
        with closing(self.connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            existing = self.replay(db, actor, key, fingerprint)
            if existing:
                return existing
            now = datetime.now(CAMPUS_TIME)
            urgent = report.suspectedSafetyIssue
            deadline = now + timedelta(minutes=15 if urgent else 120)
            order = {
                **report.model_dump(exclude_unset=True),
                "title": report.title.strip(),
                "description": report.description.strip(),
                "workOrderId": uuid4().hex,
                "status": "SUBMITTED",
                "version": 1,
                "urgency": "URGENT" if urgent else "NORMAL",
                "impact": "UNASSESSED",
                "phase": "AWAITING_ASSESSMENT",
                "round": 1,
                "deadlineAt": deadline.isoformat(),
                "resourceSync": [],
                "createdAt": now.isoformat(timespec="microseconds"),
            }
            document = json.dumps(order, ensure_ascii=False)
            db.execute(
                "INSERT INTO m3_work_orders(id,reporter,room,status,created_at,document) VALUES (?,?,?,?,?,?)",
                (
                    order["workOrderId"],
                    actor,
                    report.roomId,
                    order["status"],
                    order["createdAt"],
                    document,
                ),
            )
            db.execute(
                "INSERT INTO m3_create_requests VALUES (?,?,?,?,?)",
                (actor, key, fingerprint, order["workOrderId"], document),
            )
            db.commit()
            return order

    def mine(self, actor, start, end, room, status, page, size):
        conditions = ["reporter=?"]
        args = [actor]
        for clause, value in (
            ("substr(created_at,1,10)>=?", start),
            ("substr(created_at,1,10)<=?", end),
            ("room=?", room),
            ("status=?", status),
        ):
            if value is not None:
                conditions.append(clause)
                args.append(str(value))
        with closing(self.connect()) as db:
            rows = db.execute(
                "SELECT document FROM m3_work_orders WHERE "
                + " AND ".join(conditions)
                + " ORDER BY created_at DESC, id DESC LIMIT ? OFFSET ?",
                (*args, size + 1, min((page - 1) * size, 2**63 - 1)),
            ).fetchall()
        return {
            "items": [json.loads(row[0]) for row in rows[:size]],
            "page": page,
            "size": size,
            "hasMore": len(rows) > size,
        }

    def detail(self, order_id):
        with closing(self.connect()) as db:
            row = db.execute(
                "SELECT reporter,document FROM m3_work_orders WHERE id=?", (order_id,)
            ).fetchone()
        return (row[0], json.loads(row[1])) if row else None


def payload_hash(report: Report) -> str:
    wire = json.dumps(report.model_dump(exclude_unset=True), sort_keys=True)
    return hashlib.sha256(wire.encode()).hexdigest()


if __name__ == "__main__":
    migrate(database_path())
