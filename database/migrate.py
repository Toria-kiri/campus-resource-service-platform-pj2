"""D-only ordered SQLite migrations with atomic records and checksum guards."""

import argparse
import hashlib
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

from backend.runtime.config import ConfigurationError, Settings, load_env_file

MIGRATIONS = Path(__file__).resolve().parent / "migrations"

D_MIGRATIONS = (
    "d_001_foundation.sql",
    "d_002_identity.sql",
    "d_003_configuration_audit.sql",
    "d_004_occupancy.sql",
    "d_005_claim_recovery.sql",
    "d_006_restrictions.sql",
    "d_007_room_codes.sql",
    "d_008_notifications.sql",
    "d_009_audit.sql",
    "d_010_planned_work.sql",
    "d_011_role_scopes.sql",
    "d_012_role_templates.sql",
)


class MigrationError(ValueError):
    """Safe migration failure, without printing database paths or SQL values."""


class CodeVersionTooOld(MigrationError):
    """A newer migration exists; never downgrade or attempt to repair it."""


def check_known_versions(db, names):
    applied = {row[0] for row in db.execute("SELECT name FROM d_foundation_migrations")}
    if applied.difference(names):
        raise CodeVersionTooOld(
            "当前代码版本过旧，数据库包含无法识别的迁移，请更新代码"
        )


def connect_existing(path: Path, *, readonly: bool = False):
    mode = "ro" if readonly else "rw"
    db = sqlite3.connect(path.resolve().as_uri() + f"?mode={mode}", uri=True, timeout=5)
    db.execute("PRAGMA foreign_keys=ON")
    return db


def checksum(path: Path) -> str:
    # Git's CRLF conversion must not change the logical migration identity.
    return hashlib.sha256(path.read_text(encoding="utf-8-sig").encode()).hexdigest()


def statements(sql: str):
    """Use SQLite's parser boundary, not split(';') (quoted semicolons/triggers)."""
    pending = ""
    for char in sql:
        pending += char
        if char == ";" and sqlite3.complete_statement(pending):
            yield pending
            pending = ""
    if pending.strip() and not all(
        not line.strip() or line.lstrip().startswith("--")
        for line in pending.splitlines()
    ):
        raise MigrationError("迁移包含不完整SQL语句")


def migrate(path: Path, *, directory: Path = MIGRATIONS, names=D_MIGRATIONS):
    path.parent.mkdir(parents=True, exist_ok=True)
    applied = []
    with closing(sqlite3.connect(path, timeout=5)) as db:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("BEGIN IMMEDIATE")
        try:
            db.execute(
                "CREATE TABLE IF NOT EXISTS d_foundation_migrations "
                "(name TEXT PRIMARY KEY, checksum TEXT NOT NULL, "
                "applied_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)"
            )
            check_known_versions(db, names)
            for name in names:
                script = directory / name
                digest = checksum(script)
                previous = db.execute(
                    "SELECT checksum FROM d_foundation_migrations WHERE name=?", (name,)
                ).fetchone()
                if previous:
                    if previous[0] != digest:
                        raise MigrationError("已应用迁移内容变化，请新增迁移修复")
                    continue
                for statement in statements(script.read_text(encoding="utf-8-sig")):
                    db.execute(statement)
                db.execute(
                    "INSERT INTO d_foundation_migrations(name,checksum) VALUES (?,?)",
                    (name, digest),
                )
                applied.append(name)
            db.commit()
        except Exception:
            db.rollback()
            raise
    return applied


def check_ready(path: Path):
    with closing(connect_existing(path, readonly=True)) as db:
        check_known_versions(db, D_MIGRATIONS)
        for name in D_MIGRATIONS:
            previous = db.execute(
                "SELECT checksum FROM d_foundation_migrations WHERE name=?", (name,)
            ).fetchone()
            if not previous or previous[0] != checksum(MIGRATIONS / name):
                raise MigrationError("D基础迁移尚未完成或内容不匹配")
        for query in (
            "SELECT room_id,disabled FROM d_rooms LIMIT 0",
            "SELECT seat_id,has_socket FROM d_seats LIMIT 0",
            "SELECT start_time,end_time FROM d_room_opening_windows LIMIT 0",
            "SELECT max_hours,version FROM d_reservation_policy LIMIT 0",
            "SELECT user_id,password_hash FROM d_identity_accounts LIMIT 0",
            "SELECT token_hash,expires_at FROM d_identity_sessions LIMIT 0",
            "SELECT claim_id,status,subject_id,revision,planned_end FROM d_claims LIMIT 0",
            "SELECT request_id FROM d_resource_requests LIMIT 0",
            "SELECT public_reason FROM d_restrictions LIMIT 0",
            "SELECT notice_id FROM d_notices LIMIT 0",
            "SELECT snapshot FROM d_stop_events LIMIT 0",
            "SELECT day,seed FROM d_code_days LIMIT 0",
            "SELECT key_hash,day,fingerprint,valid,verified_at,ref FROM d_code_checks LIMIT 0",
        ):
            db.execute(query)


def maintenance_settings(args):
    if args.env_file:
        load_env_file(args.env_file)
    settings = Settings.load()
    if settings.environment == "production":
        raise ConfigurationError("本阶段维护命令不允许操作production环境")
    return settings


def main():
    parser = argparse.ArgumentParser(description="显式迁移D独立开发/测试数据库")
    parser.add_argument("--env-file", type=Path)
    args = parser.parse_args()
    try:
        settings = maintenance_settings(args)
        applied = migrate(settings.d_database)
    except (ConfigurationError, MigrationError) as error:
        print(f"D迁移失败：{error}", file=sys.stderr)
        return 1
    except (sqlite3.Error, OSError):
        print("D迁移失败：检查配置、访问权限及迁移版本；未报告成功", file=sys.stderr)
        return 1
    print(f"D迁移成功：新应用{len(applied)}个版本，其余安全跳过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
