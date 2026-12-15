"""Explicit M1-only SQLite upgrade."""

import argparse
import os
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path

from backend.runtime.config import ConfigurationError, Settings, configured_path
from database.migrate import (
    MIGRATIONS,
    MigrationError,
    checksum,
    connect_existing,
    maintenance_settings,
    statements,
)

VERSIONS = (
    "m1_001_reservations.sql",
    "m1_002_actions.sql",
    "m1_003_history.sql",
    "m1_004_background.sql",
    "m1_005_stops.sql",
)


def database_path():
    settings = Settings.load()
    value = os.environ.get("M1_DB_PATH", "tmp/m1/db.sqlite3").strip()
    path = configured_path(value)
    others = [settings.d_database] + [
        configured_path(os.environ.get(f"{m}_DB_PATH", f"tmp/{m.lower()}/db.sqlite3"))
        for m in ("M2", "M3")
    ]
    if (
        not value
        or value == ":memory:"
        or path.is_dir()
        or any(
            path == p or (path.exists() and p.exists() and path.samefile(p))
            for p in others
        )
    ):
        raise ConfigurationError("M1_DB_PATH 必须指向独立的 SQLite 文件")
    return path


def versions(db):
    applied = dict(db.execute("SELECT name,checksum FROM m1_migrations ORDER BY rowid"))
    if tuple(applied) != VERSIONS[: len(applied)]:
        raise MigrationError("M1 迁移版本未知或顺序错误，请核对版本并更新代码")
    for name, digest in applied.items():
        if digest != checksum(MIGRATIONS / name):
            raise MigrationError("已应用的 M1 迁移内容变化，请新增版本")
    return len(applied)


def migrate(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        tables = {
            r[0]
            for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        if tables and "m1_migrations" not in tables:
            raise MigrationError("目标库不是 M1 数据库")
        db.execute(
            "CREATE TABLE IF NOT EXISTS m1_migrations(name TEXT PRIMARY KEY, checksum TEXT NOT NULL)"
        )
        pending = VERSIONS[versions(db) :]
        for name in pending:
            script = MIGRATIONS / name
            for statement in statements(script.read_text(encoding="utf-8-sig")):
                db.execute(statement)
            db.execute(
                "INSERT INTO m1_migrations(name,checksum) VALUES (?,?)",
                (name, checksum(script)),
            )
        return pending


@contextmanager
def transaction(path, write=False):
    with closing(connect_existing(path, readonly=not write)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        if versions(db) != len(VERSIONS):
            raise MigrationError("请先执行 M1 迁移")
        yield db


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--env-file", type=Path)
    try:
        maintenance_settings(parser.parse_args())
        print("M1", migrate(database_path()) or "无需升级")
    except (MigrationError, ConfigurationError, sqlite3.Error, OSError) as exc:
        parser.exit(
            1,
            str(exc)
            if isinstance(exc, (MigrationError, ConfigurationError))
            else "M1 迁移失败，请检查文件权限和数据库状态",
        )
