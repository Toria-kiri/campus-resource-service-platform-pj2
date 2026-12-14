"""M1 schema safeguards."""

import sqlite3

import pytest

from backend.modules.m1.migrate import database_path, migrate, transaction
from backend.runtime.config import ConfigurationError
from database.migrate import MigrationError


def test_migration_protects_other_files_and_newer_versions(tmp_path, monkeypatch):
    target = tmp_path / "test.db"
    monkeypatch.setenv("CAMPUS_ENV", "test")
    monkeypatch.setenv("D_DB_PATH", str(tmp_path / "d.db"))
    monkeypatch.setenv("M2_DB_PATH", str(target))
    monkeypatch.setenv("M1_DB_PATH", str(target))
    with pytest.raises(ConfigurationError):
        database_path()
    with sqlite3.connect(target) as db:
        db.execute("CREATE TABLE unrelated (id INTEGER)")
    with pytest.raises(MigrationError):
        migrate(target)
    path = tmp_path / "own.db"
    migrate(path)
    with sqlite3.connect(path) as db:
        db.execute("INSERT INTO m1_migrations(name,checksum) VALUES ('future','test')")
    with pytest.raises(MigrationError):
        migrate(path)
    with pytest.raises(MigrationError), transaction(path):
        pytest.fail("must reject unknown versions")
