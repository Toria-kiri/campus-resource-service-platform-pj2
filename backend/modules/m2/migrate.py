"""Explicit M2 development/test migration."""

import argparse
import os
import sqlite3
from pathlib import Path

from backend.runtime.config import ConfigurationError, Settings, configured_path
from database.migrate import MIGRATIONS, MigrationError, maintenance_settings

from .store import migrate


def database_path(settings=None):
    settings = settings or Settings.load()
    path = configured_path(os.environ.get("M2_DB_PATH", "tmp/m2/db.sqlite3"))
    other = [
        configured_path(
            os.environ.get(f"{name}_DB_PATH", f"tmp/{name.lower()}/db.sqlite3")
        )
        for name in ("M1", "M3")
    ]
    if path in [settings.d_database, *other] or path.is_dir():
        raise ConfigurationError("M2必须使用独立SQLite文件")
    return path


def main():
    parser = argparse.ArgumentParser(description="显式迁移M2独立开发/测试数据库")
    parser.add_argument("--env-file", type=Path)
    args = parser.parse_args()
    try:
        updated = migrate(database_path(maintenance_settings(args)), MIGRATIONS)
    except (MigrationError, ConfigurationError, sqlite3.Error, OSError):
        parser.exit(1, "M2迁移失败，请检查目标环境、数据库和迁移版本。\n")
    print("M2迁移已执行" if updated else "M2迁移已应用")


if __name__ == "__main__":
    main()
