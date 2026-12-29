"""Real SQLite and loopback HTTP verification for INIT-003."""

import json
import os
import socket
import sqlite3
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.modules.d.main import app
from backend.runtime.config import (
    ConfigurationError,
    Settings,
    listen_address,
    load_env_file,
)
from database.migrate import (
    D_MIGRATIONS,
    CodeVersionTooOld,
    MigrationError,
    check_ready,
    migrate,
)
from database.seed_demo import DEMO, seed

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def configured(monkeypatch, tmp_path):
    for key in list(os.environ):
        if key == "CAMPUS_ENV" or key.endswith(("_DB_PATH", "_BASE_URL")):
            monkeypatch.delenv(key)
    path = tmp_path / "d.sqlite3"
    monkeypatch.setenv("CAMPUS_ENV", "test")
    monkeypatch.setenv("D_DB_PATH", str(path))
    return path


def test_migrations_seed_and_preserve_changes(configured):
    path = configured
    assert migrate(path) == [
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
    ]
    assert migrate(path) == []
    check_ready(path)
    seed(path)
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("SELECT count(*) FROM d_rooms").fetchone()[0] == 9
        assert db.execute("SELECT count(*) FROM d_seats").fetchone()[0] == 450
        assert db.execute("SELECT sum(has_socket) FROM d_seats").fetchone()[0] == 180
        rows = db.execute("SELECT code,has_socket FROM d_seats").fetchall()
        assert all(bool(mark) == (int(code) <= 20) for code, mark in rows)
        db.execute(
            "UPDATE d_rooms SET disabled=1,name='custom',version=2 WHERE room_id='101'"
        )
        db.execute(
            "UPDATE d_room_opening_windows SET start_time='08:00' WHERE room_id='101'"
        )
        db.execute("UPDATE d_reservation_policy SET max_hours=3,version=2")
        db.execute("UPDATE d_seats SET has_socket=0,version=2 WHERE seat_id='10101'")
        db.commit()
    seed(path)
    assert migrate(path) == []
    with closing(sqlite3.connect(path)) as db:
        assert db.execute(
            "SELECT disabled,name,version FROM d_rooms WHERE room_id='101'"
        ).fetchone() == (1, "custom", 2)
        assert db.execute(
            "SELECT start_time FROM d_room_opening_windows WHERE room_id='101'"
        ).fetchone() == ("08:00",)
        assert db.execute(
            "SELECT max_hours,version FROM d_reservation_policy"
        ).fetchone() == (3, 2)
        assert db.execute(
            "SELECT has_socket,version FROM d_seats WHERE seat_id='10101'"
        ).fetchone() == (0, 2)
        assert db.execute("SELECT count(*) FROM d_seats").fetchone()[0] == 450
        tables = {
            r[0]
            for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        assert tables == {
            "d_foundation_migrations",
            "d_rooms",
            "d_seats",
            "d_room_opening_windows",
            "d_reservation_policy",
            "d_identity_accounts",
            "d_identity_sessions",
            "d_identity_roles",
            "d_identity_assignments",
            "d_identity_grants",
            "d_identity_changes",
            "d_configuration_changes",
            "d_claims",
            "d_claim_operations",
            "d_resource_requests",
            "d_notices",
            "d_stop_events",
            "d_code_days",
            "d_code_checks",
            "d_restrictions",
            "d_notifications",
            "d_notification_requests",
            "d_audit_authorizations",
            "d_audit_events",
        }


def test_existing_version_upgrade_and_failed_ddl_rollback(configured, tmp_path):
    migrate(configured, names=("d_001_foundation.sql",))
    folder = tmp_path / "scripts"
    folder.mkdir()
    original = ROOT / "database/migrations/d_001_foundation.sql"
    (folder / original.name).write_bytes(original.read_bytes())
    next_script = folder / "d_002_test.sql"
    next_script.write_text(
        "CREATE TABLE d_probe(id TEXT); INSERT INTO missing VALUES (1);",
        encoding="utf-8",
    )
    with pytest.raises(sqlite3.Error):
        migrate(configured, directory=folder, names=(original.name, next_script.name))
    with closing(sqlite3.connect(configured)) as db:
        assert (
            db.execute("SELECT name FROM sqlite_master WHERE name='d_probe'").fetchone()
            is None
        )
        assert (
            db.execute("SELECT count(*) FROM d_foundation_migrations").fetchone()[0]
            == 1
        )
    # This fixture was never shared or applied; repair and prove forward upgrade.
    next_script.write_text(
        "CREATE TABLE d_probe(id TEXT); INSERT INTO d_probe VALUES ('semi;colon');",
        encoding="utf-8",
    )
    assert migrate(
        configured, directory=folder, names=(original.name, next_script.name)
    ) == [next_script.name]
    assert (
        migrate(configured, directory=folder, names=(original.name, next_script.name))
        == []
    )
    with closing(sqlite3.connect(configured)) as db:
        assert db.execute("SELECT id FROM d_probe").fetchone() == ("semi;colon",)
    next_script.write_text("CREATE TABLE d_changed(id TEXT);", encoding="utf-8")
    with pytest.raises(MigrationError, match="已应用"):
        migrate(configured, directory=folder, names=(original.name, next_script.name))


def test_initial_migration_failure_leaves_no_partial_tables(configured, tmp_path):
    bad = tmp_path / "bad.sql"
    bad.write_text("CREATE TABLE partial(id TEXT); BROKEN SQL;", encoding="utf-8")
    with pytest.raises(sqlite3.Error):
        migrate(configured, directory=tmp_path, names=(bad.name,))
    with closing(sqlite3.connect(configured)) as db:
        assert (
            db.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
            == []
        )


def test_invalid_demo_and_mid_insert_failure_are_atomic(configured, tmp_path):
    migrate(configured)
    data = json.loads(DEMO.read_text("utf-8"))
    data["seats"][-1]["roomId"] = "unknown"
    broken = tmp_path / "bad.json"
    broken.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError):
        seed(configured, broken)
    with closing(sqlite3.connect(configured)) as db:
        assert db.execute("SELECT count(*) FROM d_rooms").fetchone()[0] == 0
        db.execute(
            "CREATE TRIGGER fail_demo BEFORE INSERT ON d_seats WHEN NEW.seat_id='10120' BEGIN SELECT RAISE(ABORT,'injected'); END;"
        )
        db.commit()
    with pytest.raises(sqlite3.Error):
        seed(configured)
    with closing(sqlite3.connect(configured)) as db:
        assert db.execute("SELECT count(*) FROM d_rooms").fetchone()[0] == 0
        assert db.execute("SELECT count(*) FROM d_seats").fetchone()[0] == 0
        db.execute("DROP TRIGGER fail_demo")
        db.commit()
    seed(configured)


def test_health_ready_and_no_auto_create(configured):
    with TestClient(app) as client:
        assert client.get("/health").json() == {"status": "ok"}
        assert client.post("/health").status_code == 405
        assert client.get("/not-found").status_code == 404
        assert client.get("/ready").status_code == 503
        assert not configured.exists()
        migrate(configured)
        assert client.get("/ready").json() == {
            "status": "ready",
            "scope": "d_foundation",
        }
        # Migrated but unseeded is foundation-ready, not business-ready.
        with closing(sqlite3.connect(configured)) as db:
            assert db.execute("SELECT count(*) FROM d_rooms").fetchone()[0] == 0
            db.execute("DROP TABLE d_seats")
            db.commit()
        response = client.get("/ready")
        assert response.status_code == 503
        assert str(configured) not in response.text


def test_configuration_failures_and_explicit_file(configured, monkeypatch, tmp_path):
    monkeypatch.delenv("D_DB_PATH")
    with pytest.raises(ConfigurationError, match="D_DB_PATH"):
        Settings.load()
    with pytest.raises(ConfigurationError):
        with TestClient(app):
            pass
    config = tmp_path / "test.env"
    config.write_text(
        f'CAMPUS_ENV=development\nD_DB_PATH="{configured}"\n', encoding="utf-8"
    )
    load_env_file(config)
    assert Settings.load().environment == "test"  # existing environment wins
    monkeypatch.setenv("M3_DB_PATH", str(configured))
    with pytest.raises(ConfigurationError, match="不得"):
        Settings.load()
    monkeypatch.delenv("M3_DB_PATH")
    monkeypatch.setenv("D_BASE_URL", "http://user:secret@localhost:8000")
    with pytest.raises(ConfigurationError) as error:
        Settings.load()
    assert "secret" not in str(error.value)
    monkeypatch.setenv("D_PORT", "invalid")
    with pytest.raises(ConfigurationError):
        listen_address("d")
    config.write_text("CAMPUS_ENV=test\nCAMPUS_ENV=development", encoding="utf-8")
    with pytest.raises(ConfigurationError, match="重复"):
        load_env_file(config)


def run_command(*args, env):
    return subprocess.run(
        [sys.executable, "-m", *args],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=20,
    )


def test_actual_maintenance_commands_and_production_guard(configured):
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    assert run_command("database.migrate", env=env).returncode == 0
    assert run_command("database.seed_demo", env=env).returncode == 0
    assert run_command("database.migrate", env=env).returncode == 0
    env["CAMPUS_ENV"] = "production"
    before = configured.read_bytes()
    assert run_command("database.seed_demo", env=env).returncode == 1
    assert run_command("database.migrate", env=env).returncode == 1
    assert configured.read_bytes() == before
    env.pop("D_DB_PATH")
    assert run_command("backend.runtime", "d", env=env).returncode == 2


def test_real_http_entry_and_process_failure(configured, tmp_path):
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    env.update(D_HOST="127.0.0.1", D_PORT=str(port))
    with (tmp_path / "server.log").open("w", encoding="utf-8") as log:
        process = subprocess.Popen(
            [sys.executable, "-m", "backend.runtime", "d"],
            cwd=ROOT,
            env=env,
            stdout=log,
            stderr=log,
        )
        try:
            with httpx.Client(
                base_url=f"http://127.0.0.1:{port}", trust_env=False, timeout=1
            ) as client:
                deadline = time.monotonic() + 12
                while time.monotonic() < deadline:
                    if process.poll() is not None:
                        pytest.fail("D启动失败，检查隔离测试日志")
                    try:
                        if client.get("/health").status_code == 200:
                            break
                    except httpx.TransportError:
                        pass
                    time.sleep(0.05)
                else:
                    pytest.fail("D网络启动超时")
                assert client.get("/ready").status_code == 503
                assert not configured.exists()
                migrate(configured)
                seed(configured)
                assert client.get("/ready").status_code == 200
                # Query routes exist now; missing identity must still be rejected.
                assert client.get("/api/v1/d/rooms").status_code == 401
        finally:
            process.terminate()
            process.wait(timeout=10)


def test_corrupt_or_unopenable_database(configured, tmp_path):
    configured.write_bytes(b"not a database")
    with pytest.raises(sqlite3.Error):
        check_ready(configured)
    blocked = tmp_path / "file-not-directory"
    blocked.write_text("blocked", encoding="utf-8")
    with pytest.raises(OSError):
        migrate(blocked / "db.sqlite3")


def test_concurrent_migration_and_real_constraints(configured):
    with ThreadPoolExecutor(max_workers=2) as executor:
        outcomes = list(executor.map(migrate, [configured, configured]))
    assert sorted(outcomes, key=len) == [[], list(D_MIGRATIONS)]
    seed(configured)
    with closing(sqlite3.connect(configured)) as db:
        db.execute("PRAGMA foreign_keys=ON")
        with pytest.raises(sqlite3.IntegrityError):
            db.execute("UPDATE d_reservation_policy SET max_hours=0")
        with pytest.raises(sqlite3.IntegrityError):
            db.execute("UPDATE d_room_opening_windows SET start_time='25:00'")
        with pytest.raises(sqlite3.IntegrityError):
            db.execute("INSERT INTO d_seats VALUES ('bad','missing','01',1,0,0,1)")
        db.rollback()


@pytest.mark.parametrize("module", ["m1", "m2", "m3"])
def test_original_modules_start_through_uniform_launcher(configured, tmp_path, module):
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    env.update(
        {
            f"{module.upper()}_HOST": "127.0.0.1",
            f"{module.upper()}_PORT": str(port),
            "M3_DB_PATH": str(tmp_path / "m3.sqlite3"),
        }
    )
    with (tmp_path / f"{module}.log").open("w", encoding="utf-8") as log:
        process = subprocess.Popen(
            [sys.executable, "-m", "backend.runtime", module],
            cwd=ROOT,
            env=env,
            stdout=log,
            stderr=log,
        )
        try:
            with httpx.Client(
                base_url=f"http://127.0.0.1:{port}", trust_env=False, timeout=1
            ) as client:
                deadline = time.monotonic() + 12
                while time.monotonic() < deadline:
                    if process.poll() is not None:
                        pytest.fail(f"{module}原入口启动失败")
                    try:
                        response = client.get("/health")
                        if response.status_code == 200:
                            assert response.json() == {"status": "ok"}
                            break
                    except httpx.TransportError:
                        pass
                    time.sleep(0.05)
                else:
                    pytest.fail(f"{module}网络启动超时")
            assert not configured.exists()
            assert not (tmp_path / "m3.sqlite3").exists()
        finally:
            process.terminate()
            process.wait(timeout=10)


def test_new_code_upgrades_old_database_and_seed_handles_new_columns(
    configured, tmp_path, monkeypatch
):
    import database.migrate as migrations

    migrate(configured)
    seed(configured)
    with closing(sqlite3.connect(configured)) as db:
        db.execute("UPDATE d_rooms SET name='keep-me',disabled=1 WHERE room_id='101'")
        db.execute("UPDATE d_reservation_policy SET max_hours=3")
        db.commit()
    directory = tmp_path / "new-code"
    directory.mkdir()
    previous = migrations.D_MIGRATIONS
    for filename in previous:
        (directory / filename).write_bytes(
            (migrations.MIGRATIONS / filename).read_bytes()
        )
    second = "d_003_test_compatible.sql"
    (directory / second).write_text(
        "ALTER TABLE d_rooms ADD COLUMN extra TEXT DEFAULT 'new';"
        "ALTER TABLE d_seats ADD COLUMN extra TEXT DEFAULT 'new';"
        "ALTER TABLE d_room_opening_windows ADD COLUMN extra TEXT DEFAULT 'new';"
        "ALTER TABLE d_reservation_policy ADD COLUMN extra TEXT DEFAULT 'new';",
        encoding="utf-8",
    )
    names = (*previous, second)
    monkeypatch.setattr(migrations, "D_MIGRATIONS", names)
    monkeypatch.setattr(migrations, "MIGRATIONS", directory)
    # This represents code which knows v2, not a downgrade or fixed-v1 database.
    with pytest.raises(MigrationError, match="尚未完成"):
        check_ready(configured)
    assert migrate(configured, directory=directory, names=names) == [second]
    assert migrate(configured, directory=directory, names=names) == []
    check_ready(configured)
    seed(configured)
    with closing(sqlite3.connect(configured)) as db:
        assert db.execute(
            "SELECT name,disabled,extra FROM d_rooms WHERE room_id='101'"
        ).fetchone() == ("keep-me", 1, "new")
        assert db.execute(
            "SELECT count(*),sum(has_socket) FROM d_seats"
        ).fetchone() == (450, 180)
        assert db.execute(
            "SELECT max_hours,extra FROM d_reservation_policy"
        ).fetchone() == (3, "new")
        assert db.execute(
            "SELECT count(*) FROM d_foundation_migrations"
        ).fetchone() == (len(names),)


def test_unknown_newer_version_rejected_without_changing_database(configured):
    migrate(configured)
    seed(configured)
    with closing(sqlite3.connect(configured)) as db:
        db.execute("ALTER TABLE d_rooms ADD COLUMN future_field TEXT")
        db.execute("UPDATE d_rooms SET future_field='must-survive' WHERE room_id='101'")
        db.execute(
            "INSERT INTO d_foundation_migrations(name,checksum) VALUES (?,?)",
            ("d_002_unknown.sql", "new-code-checksum"),
        )
        db.commit()
    before = configured.read_bytes()
    for operation in (migrate, check_ready, seed):
        with pytest.raises(CodeVersionTooOld, match="代码版本过旧.*更新代码"):
            operation(configured)
        assert configured.read_bytes() == before
    with TestClient(app) as client:
        result = client.get("/ready")
        assert result.status_code == 503
        assert result.json()["reason"] == "CODE_VERSION_TOO_OLD"
        assert "更新代码" in result.json()["message"]
        assert str(configured) not in result.text
        assert client.get("/health").status_code == 200
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    for module in ("database.migrate", "database.seed_demo"):
        result = run_command(module, env=env)
        assert result.returncode == 1
        assert "当前代码版本过旧" in result.stderr
        assert configured.read_bytes() == before


@pytest.mark.parametrize(
    "address",
    [
        "not-a-url",
        "ftp://localhost",
        "http://localhost:bad",
        "http://user:secret@localhost",
        "http://localhost?token=secret",
        "http://localhost#secret",
    ],
)
def test_m3_actual_d_address_is_validated(configured, monkeypatch, address):
    monkeypatch.setenv("D_BASE_URL", "http://127.0.0.1:8000")
    monkeypatch.setenv("M3_D_BASE_URL", address)
    with pytest.raises(ConfigurationError) as error:
        Settings.load()
    assert "M3_D_BASE_URL" in str(error.value)
    assert "secret" not in str(error.value)
    result = run_command(
        "backend.runtime", "m3", env=dict(os.environ, PYTHONIOENCODING="utf-8")
    )
    assert result.returncode == 2
    assert "M3_D_BASE_URL" in result.stderr
    assert "secret" not in result.stderr


@pytest.mark.parametrize(
    "address", ["http://127.0.0.1:8000", "https://d.example.invalid"]
)
def test_valid_m3_d_address_is_preserved(configured, monkeypatch, address):
    monkeypatch.setenv("M3_D_BASE_URL", address)
    assert Settings.load().d_database == configured
    assert os.environ["M3_D_BASE_URL"] == address


def test_claim_upgrade_preserves_legacy_data(configured):
    migrate(configured, names=D_MIGRATIONS[:4])
    with closing(sqlite3.connect(configured)) as db, db:
        db.execute("""INSERT INTO d_claims(claim_id,source_module,source_id,kind,room_id,seat_id,starts_at,ends_at)
        VALUES ('old','M1','original','PERSONAL','101','10101','2030-01-01T09:00:00+08:00','2030-01-01T10:00:00+08:00')""")
    assert migrate(configured) == list(D_MIGRATIONS[4:])
    assert migrate(configured) == []
    with closing(sqlite3.connect(configured)) as db:
        assert db.execute(
            "SELECT source_id,seat_id,subject_id,status FROM d_claims WHERE claim_id='old'"
        ).fetchone() == ("original", "10101", None, "ACTIVE")


def test_upgrade_d42_pending_events(configured):
    migrate(configured, names=D_MIGRATIONS[:5])
    with closing(sqlite3.connect(configured)) as db, db:
        for version, room, cid in [
            (2, "101", "old"),
            (3, "101", None),
            (2, "102", "live"),
        ]:
            after = dict(
                room=dict(version=version),
                effectiveAt=f"2026-12-14T09:0{version}:00+08:00",
                coordinationId=cid,
            )
            db.execute(
                """INSERT INTO d_configuration_changes(actor_id,action,target_id,request_key,input_digest,after_value,reason)
                VALUES('admin','room-status',?,?, 'hash',?,'test')""",
                (room, str(version), json.dumps(after)),
            )
    assert migrate(configured) == list(D_MIGRATIONS[5:])
    assert migrate(configured) == []
    with closing(sqlite3.connect(configured)) as db:
        assert db.execute("SELECT count(*) FROM d_stop_events").fetchone() == (6,)
        assert db.execute(
            "SELECT room_id FROM d_restrictions WHERE status='ACTIVE'"
        ).fetchall() == [("102",)]
        assert db.execute(
            "SELECT count(*) FROM d_stop_events WHERE coordination_id='old'"
        ).fetchone() == (2,)
