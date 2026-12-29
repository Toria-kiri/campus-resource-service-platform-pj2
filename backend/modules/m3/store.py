"""M3-local SQLite storage for intake and immutable creation receipts."""

import hashlib
import json
import os
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path

from pydantic import BaseModel

from . import audit, correction, notifications, plan_work
from .cleanup import start_cleanup
from .dispatch import conflict, transition
from .models import ApiError, Report, not_found
from .overdue import CAMPUS_TIME, record_due_stage
from .repair import accept, evaluate, perform
from .withdraw import start_withdraw

MIGRATION_DIR = Path(__file__).resolve().parents[3] / "database/migrations"


def database_path() -> Path:
    return Path(os.environ.get("M3_DB_PATH", "tmp/m3/db.sqlite3"))


def migrate(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path)) as db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS m3_migrations (name TEXT PRIMARY KEY)")
        for name in (
            "m3_001_intake.sql",
            "m3_002_dispatch.sql",
            "m3_003_resource_impact.sql",
            "m3_004_acceptance.sql",
            "m3_005_recovery_withdraw.sql",
            "m3_006_overdue_scan.sql",
            "m3_007_repair_mail.sql",
            "m3_008_public_audit.sql",
            "m3_009_planned_work.sql",
        ):
            if db.execute(
                "SELECT 1 FROM m3_migrations WHERE name=?", (name,)
            ).fetchone():
                continue
            for statement in (
                (MIGRATION_DIR / name).read_text(encoding="utf-8").split(";")
            ):
                if statement.strip():
                    db.execute(statement)
            db.execute("INSERT INTO m3_migrations VALUES (?)", (name,))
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
            "SELECT payload_hash, original_result FROM m3_request_receipts WHERE actor=? AND request_key=?",
            (actor, key),
        ).fetchone()
        if not row:
            return None
        if row[0] != fingerprint:
            raise ApiError(
                409, "IDEMPOTENCY_CONFLICT", "同一幂等键已绑定其他操作或内容"
            )
        return json.loads(row[1])

    def previous(self, actor, key, fingerprint):
        with closing(self.connect()) as db:
            return self.replay(db, actor, key, fingerprint)

    def create(self, actor: str, key: str, report: Report, fingerprint: str, event):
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
                "workOrderId": event["businessId"],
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
                "INSERT INTO m3_request_receipts VALUES (?,?,?,?,?)",
                (actor, key, fingerprint, order["workOrderId"], document),
            )
            audit.enqueue(db, event)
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
        return self._page(conditions, args, page, size)

    def tasks(self, context, view, filters, overdue, page, size):
        if view == "WORK":
            conditions = [
                "json_extract(document,'$.workerId')=?",
                "room IN (SELECT value FROM json_each(?))",
            ]
            args = [context.userId, json.dumps(context.roomScopes)]
        else:
            conditions = ["room IN (SELECT value FROM json_each(?))"]
            args = [json.dumps(context.roomScopes)]
            if view == "ACCEPTANCE":
                conditions.append(
                    "(status='PENDING_ACCEPTANCE' OR (status='SUBMITTED' AND "
                    "json_extract(document,'$.stopCorrection.state') IN ('REQUESTED','VERIFIED','RELEASING')))"
                )
        columns = {
            "roomId": "room",
            "status": "status",
            "urgency": "json_extract(document,'$.urgency')",
            "impact": "json_extract(document,'$.impact')",
            "suspectedSafetyIssue": "json_extract(document,'$.suspectedSafetyIssue')",
        }
        for name, value in filters.items():
            if value is not None:
                conditions.append(columns[name] + "=?")
                args.append(value)
        if overdue is not None:
            # M3 writes deadlines in campus local time with an explicit +08:00 offset.
            conditions.append(
                "(json_extract(document,'$.deadlineAt') IS NOT NULL AND json_extract(document,'$.deadlineAt') <= ?) = ?"
            )
            args.extend(
                [datetime.now(CAMPUS_TIME).isoformat(timespec="microseconds"), overdue]
            )
        sort = "created_at DESC, id DESC"
        if view == "DISPATCH":
            sort = (
                "(status='SUBMITTED' AND json_extract(document,'$.suspectedSafetyIssue')=1) DESC, "
                + sort
            )
        return self._page(
            conditions, args, page, size, sort=sort, worker_view=view == "WORK"
        )

    def _page(
        self,
        conditions,
        args,
        page,
        size,
        *,
        sort="created_at DESC, id DESC",
        worker_view=False,
    ):
        with closing(self.connect()) as db:
            rows = db.execute(
                "SELECT document FROM m3_work_orders WHERE "
                + " AND ".join(conditions)
                + " ORDER BY "
                + sort
                + " LIMIT ? OFFSET ?",
                (*args, size + 1, min((page - 1) * size, 2**63 - 1)),
            ).fetchall()
        items = [json.loads(row[0]) for row in rows[:size]]
        if worker_view:
            for item in items:
                item.pop("evaluation", None)
        return {
            "items": items,
            "page": page,
            "size": size,
            "hasMore": len(rows) > size,
        }

    def emergency_keys(self, order_id):
        with closing(self.connect()) as db:
            return {
                key
                for (key,) in db.execute(
                    """SELECT resource_key FROM m3_resource_operations
                WHERE order_id=? AND json_extract(request_body,'$.kind')='EMERGENCY_STOP'""",
                    (order_id,),
                )
            }

    def correction_notes(self, order):
        with closing(self.connect()) as db:
            return correction.evidence(db, order)

    def termination_reason(self, order):
        operation = {"REJECTED": "M307", "CANCELLED": "M308"}.get(order["status"])
        if not operation:
            return None
        with closing(self.connect()) as db:
            row = db.execute(
                """SELECT json_extract(command, '$.reason') FROM m3_dispatch_events
                   WHERE order_id=? AND version=? AND operation=?""",
                (order["workOrderId"], order["version"], operation),
            ).fetchone()
        return row[0] if row else None

    def detail(self, order_id):
        with closing(self.connect()) as db:
            row = db.execute(
                "SELECT reporter,document FROM m3_work_orders WHERE id=?", (order_id,)
            ).fetchone()
        return (row[0], json.loads(row[1])) if row else None

    def apply(
        self,
        order_id,
        operation,
        command,
        actor,
        key,
        fingerprint,
        reference=None,
        restriction_id=None,
        *,
        event,
    ):
        with closing(self.connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            previous = self.replay(db, actor, key, fingerprint)
            if previous is not None:
                return previous
            row = db.execute(
                "SELECT document FROM m3_work_orders WHERE id=?", (order_id,)
            ).fetchone()
            if row is None:
                raise not_found()
            order = json.loads(row[0])
            if order["version"] != command.expectedVersion:
                raise ApiError(409, "VERSION_CONFLICT", "工单版本已更新，请刷新")
            if plan_work.pending_on(db, order_id):
                raise conflict("已有在途计划操作，请先核实原请求")
            assessment = db.execute(
                "SELECT command FROM m3_dispatch_events WHERE order_id=? AND operation='M306' ORDER BY version DESC LIMIT 1",
                (order_id,),
            ).fetchone()
            last_valid = json.loads(assessment[0])["valid"] if assessment else None
            now = datetime.now(CAMPUS_TIME)
            old_worker = order.get("workerId")
            record_due_stage(db, order, now)
            event_round = order["round"]
            if correction.state(order) in correction.OPEN and operation in {
                "M306",
                "M309",
                "M317",
            }:
                raise conflict("误停用更正处理中，请先核实更正结果")
            if operation in {"M319", "M320"}:
                correction.decide(db, order, operation, command, actor, now)
            elif operation in {"M310", "M311", "M312"}:
                perform(order, operation, command, actor, now)
            elif operation == "M313":
                accept(db, order, command, actor, now)
            elif operation == "M316":
                evaluate(order, command, now)
            elif operation not in {"M315", "M317"}:
                transition(order, operation, command, last_valid, now)
            if operation == "M315" and order["status"] == "SUBMITTED":
                if correction.state(order) != "VERIFIED":
                    raise conflict("派单前恢复须先由独立验收人员核实误停用")
                correction.check_stop(order)
                order["stopCorrection"]["state"] = "RELEASING"
            order["version"] += 1
            document = json.dumps(order, ensure_ascii=False)
            db.execute(
                "UPDATE m3_work_orders SET status=?, document=? WHERE id=?",
                (order["status"], document, order_id),
            )
            db.execute(
                "INSERT INTO m3_dispatch_events VALUES (?,?,?,?,?,?,?,?)",
                (
                    order_id,
                    order["version"],
                    operation,
                    actor,
                    now.isoformat(),
                    event_round,
                    command.model_dump_json(exclude_unset=True),
                    old_worker,
                ),
            )
            db.execute(
                "INSERT INTO m3_request_receipts VALUES (?,?,?,?,?)",
                (actor, key, fingerprint, order_id, document),
            )
            audit.enqueue(db, event)
            if operation in notifications.EVENTS:
                notifications.enqueue(db, order, notifications.EVENTS[operation])
            elif operation == "M313" and command.decision == "RETURN":
                notifications.enqueue(db, order, "RETURN")
            if operation == "M315" or (
                operation == "M313" and command.decision == "PASS"
            ):
                start_cleanup(
                    db,
                    order,
                    actor,
                    key,
                    reference,
                    operation,
                    operation == "M315" or command.confirmSafetyRecovery,
                    now,
                )
            if operation == "M317":
                start_withdraw(
                    db,
                    order,
                    actor,
                    key,
                    reference,
                    restriction_id,
                    command.reason,
                    now,
                )
            db.commit()
            return order


def payload_hash(
    command: BaseModel, *, action: str | None = None, order_id: str | None = None
) -> str:
    payload = command.model_dump(exclude_unset=True)
    # Keep the M302 v1 hash for existing receipts. Other actions also bind the route.
    wire = json.dumps(
        [action, order_id, payload] if action else payload, sort_keys=True
    )
    return hashlib.sha256(wire.encode()).hexdigest()


if __name__ == "__main__":
    migrate(database_path())
