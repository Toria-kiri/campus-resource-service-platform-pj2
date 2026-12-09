"""SQLite persistence for M2-owned applications, requests and history."""

import hashlib
import json
import sqlite3
from contextlib import closing, contextmanager
from uuid import uuid4

from database.migrate import (
    CodeVersionTooOld,
    MigrationError,
    checksum,
    connect_existing,
    statements,
)

from . import rules

TERMINAL_OPERATIONS = {"SUCCEEDED", "FAILED", "CANCELLED"}
MIGRATION_NAME = "m2_001_applications.sql"


def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


@contextmanager
def transaction(path, *, write=False):
    with closing(connect_existing(path, readonly=not write)) as db:
        db.row_factory = sqlite3.Row
        with db:
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            versions = {row[0] for row in db.execute("SELECT name FROM m2_migrations")}
            if versions - {MIGRATION_NAME}:
                raise CodeVersionTooOld("M2数据库版本高于当前代码版本")
            if MIGRATION_NAME not in versions:
                raise MigrationError("M2业务迁移尚未执行")
            yield db


def get(db, application_id):
    row = db.execute(
        "SELECT snapshot FROM m2_applications WHERE application_id=?", (application_id,)
    ).fetchone()
    if row is None:
        raise rules.RuleError(404, "NOT_FOUND", "申请不存在或不可见")
    return json.loads(row["snapshot"])


def public(value):
    return {
        k: v
        for k, v in value.items()
        if k not in {"applicantId", "claimId", "claimRevision", "coordinationAt"}
    }


def enqueue(db, endpoint, payload):
    db.execute(
        "INSERT INTO m2_mail_audit_outbox(event_id,endpoint,payload) VALUES (?,?,?)",
        (uuid4().hex, endpoint, encode(payload)),
    )


def transition(db, value, status, actor, action, clock, *, initial=False, notice=None):
    previous = None if initial else value["status"]
    value["status"] = status
    value["version"] = 1 if initial else value["version"] + 1
    if status not in rules.PENDING.values():
        value["currentStage"] = None
        value["deadlineAt"] = None
    occurred = clock.isoformat()
    if initial:
        db.execute(
            """INSERT INTO m2_applications(application_id,applicant_id,room_id,use_date,status,snapshot)
            VALUES (?,?,?,?,?,?)""",
            (
                value["applicationId"],
                value["applicantId"],
                value["roomId"],
                value["useDate"],
                status,
                encode(value),
            ),
        )
    else:
        db.execute(
            "UPDATE m2_applications SET status=?,snapshot=? WHERE application_id=?",
            (status, encode(value), value["applicationId"]),
        )
    db.execute(
        """INSERT INTO m2_history(application_id,actor_id,action,occurred_at,previous_status,next_status)
        VALUES (?,?,?,?,?,?)""",
        (value["applicationId"], actor, action, occurred, previous, status),
    )
    enqueue(
        db,
        "audit-events",
        {
            "businessModule": "M2",
            "businessId": value["applicationId"],
            "roomId": value["roomId"],
            "action": action,
            "occurredAt": occurred,
            "correlationId": f"{value['applicationId']}-{value['version']}",
        },
    )
    if notice:
        enqueue(
            db,
            "notifications",
            {
                "eventKey": f"{value['applicationId']}-{value['version']}-{notice}",
                "recipientId": value["applicantId"],
                "businessModule": "M2",
                "businessId": value["applicationId"],
                "kind": notice,
                "title": "整室申请处理结果",
                "content": {
                    "APPROVED": "整室申请已批准，请查看申请详情。",
                    "REJECTED": "整室申请已驳回，请查看申请详情。",
                    "CONFLICT_FAILED": "整室申请未通过，时段不可用。",
                    "EXPIRED": "整室申请已超时，请查看申请详情。",
                    "SYSTEM_CANCELLED": "整室申请因教室停用已取消。",
                }[status],
            },
        )


def find_request(db, actor, action, target, key, body):
    row = db.execute(
        """SELECT * FROM m2_requests WHERE actor_id=? AND action=? AND target=? AND request_key=?""",
        (actor, action, target, key),
    ).fetchone()
    if row and row["input_digest"] != hashlib.sha256(encode(body).encode()).hexdigest():
        raise rules.RuleError(409, "IDEMPOTENCY_CONFLICT", "相同请求标识不能更改内容")
    return row


def save_request(db, actor, action, target, key, body, app_id, clock, resource=None):
    request_id = uuid4().hex
    db.execute(
        """INSERT INTO m2_requests(request_id,actor_id,action,target,request_key,input_digest,
        application_id,operation_status,resource_command,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)""",
        (
            request_id,
            actor,
            action,
            target,
            key,
            hashlib.sha256(encode(body).encode()).hexdigest(),
            app_id,
            "QUEUED" if resource else "SUCCEEDED",
            encode(resource) if resource else None,
            clock.isoformat(),
        ),
    )
    return get_request(db, request_id)


def get_request(db, identifier):
    row = db.execute(
        "SELECT * FROM m2_requests WHERE request_id=?", (identifier,)
    ).fetchone()
    if row is None:
        raise rules.RuleError(404, "NOT_FOUND", "操作不存在或不可见")
    return row


def operation(row):
    rid = row["request_id"]
    value = {
        "requestId": rid,
        "module": "M2",
        "status": row["operation_status"],
        "operationType": row["action"],
        "targetId": row["application_id"],
        "updatedAt": row["updated_at"],
        "statusUrl": f"/api/v1/m2/operations/{rid}",
    }
    if row["error"]:
        value["error"] = json.loads(row["error"])
    if row["operation_status"] == "SUCCEEDED":
        value.update(resultType="APPLICATION", resultId=row["application_id"])
    return value


def finish(db, row, status, clock, *, error=None):
    db.execute(
        """UPDATE m2_requests SET operation_status=?,updated_at=?,error=?,resource_command=NULL
        WHERE request_id=?""",
        (
            status,
            clock.isoformat(),
            encode(error) if error else None,
            row["request_id"],
        ),
    )


def uncertain(db, row, clock):
    db.execute(
        "UPDATE m2_requests SET operation_status='RESULT_UNKNOWN',updated_at=? WHERE request_id=?",
        (clock.isoformat(), row["request_id"]),
    )


def sweep(path, clock):
    with transaction(path, write=True) as db:
        for row in db.execute(
            "SELECT snapshot FROM m2_applications WHERE status IN ('PENDING_L1','PENDING_L2','APPROVED')"
        ).fetchall():
            value = json.loads(row["snapshot"])
            if value["status"] == "APPROVED":
                if clock >= rules.local(value["endAt"]):
                    pending = db.execute(
                        """SELECT 1 FROM m2_requests WHERE application_id=? AND action='WITHDRAW'
                        AND operation_status IN ('QUEUED','IN_FLIGHT','RESULT_UNKNOWN')""",
                        (value["applicationId"],),
                    ).fetchone()
                    if not pending:
                        value["actualEndAt"] = value["endAt"]
                        transition(
                            db, value, "COMPLETED", "SYSTEM", "AUTO_COMPLETE", clock
                        )
            elif clock >= rules.local(value["deadlineAt"]):
                value["cancelReason"] = f"第{value['currentStage']}级审批超时"
                transition(
                    db,
                    value,
                    "EXPIRED",
                    "SYSTEM",
                    "APPROVAL_EXPIRED",
                    clock,
                    notice="APPROVAL_EXPIRED",
                )


def migrate(path, directory):
    path.parent.mkdir(parents=True, exist_ok=True)
    script = directory / MIGRATION_NAME
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("BEGIN IMMEDIATE")
        # Refuse other modules' databases, including unconfigured paths.
        tables = {
            r[0]
            for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        if any(
            not name.startswith("m2_") for name in tables if name != "sqlite_sequence"
        ):
            raise MigrationError("M2迁移仅允许操作M2独立数据库")
        db.execute(
            "CREATE TABLE IF NOT EXISTS m2_migrations(name TEXT PRIMARY KEY,checksum TEXT NOT NULL)"
        )
        applied = dict(db.execute("SELECT name,checksum FROM m2_migrations"))
        if set(applied) - {script.name}:
            raise CodeVersionTooOld("M2数据库版本高于当前代码版本")
        expected = checksum(script)
        if script.name in applied:
            if applied[script.name] != expected:
                raise MigrationError("已应用M2迁移内容变化，请新增版本")
            return False
        for sql in statements(script.read_text(encoding="utf-8-sig")):
            db.execute(sql)
        db.execute(
            "INSERT INTO m2_migrations(name,checksum) VALUES (?,?)",
            (script.name, expected),
        )
        return True
