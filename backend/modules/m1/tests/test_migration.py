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


def test_lifecycle_upgrade_preserves_existing_reservation(tmp_path, monkeypatch):
    from backend.modules.m1 import migrate as migrations

    path = tmp_path / "existing.db"
    with monkeypatch.context() as patch:
        patch.setattr(migrations, "VERSIONS", migrations.VERSIONS[:1])
        migrate(path)
        with transaction(path, True) as db:
            db.execute("""INSERT INTO m1_requests(actor,request_id,reservation_id,create_id,close_id,room,seat,starts,ends,created,updated,phase)
            VALUES ('user','key','rid','create','close','101','10101','2035-01-02T09:00:00+08:00','2035-01-02T10:00:00+08:00','created','updated','SUCCEEDED')""")
            db.execute("""INSERT INTO m1_reservations(reservation_id,claim_id,revision,status)
             VALUES ('rid','claim',1,'RESERVED')""")
    assert migrate(path) == (
        "m1_002_actions.sql",
        "m1_003_history.sql",
        "m1_004_background.sql",
        "m1_005_stops.sql",
    )
    assert not migrate(path)
    with transaction(path) as db:
        assert (
            db.execute(
                "SELECT claim_id FROM m1_reservations WHERE reservation_id='rid'"
            ).fetchone()[0]
            == "claim"
        )
        assert db.execute("SELECT count(*) FROM m1_actions").fetchone()[0] == 0
