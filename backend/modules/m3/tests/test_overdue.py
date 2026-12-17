"""Deadline boundary, scheduler lifecycle and race coverage for M3-R15/R24."""

import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timedelta
from threading import Event
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from backend.modules.m3 import audit, impact, recovery
from backend.modules.m3 import store as order_store
from backend.modules.m3.models import Report
from backend.modules.m3.overdue import CAMPUS_TIME, scan_due_stages
from backend.modules.m3.store import MIGRATION_DIR, Store, migrate, payload_hash
from backend.modules.m3.tests.test_dispatch import REPORT, fixture_document
from backend.modules.m3.tests.test_impact import action, write
from backend.modules.m3.tests.test_repair import (
    accept,
    current,
    finished,
    ok,
    staff,
    wait_until,
)

DEADLINE = datetime(2026, 12, 2, 8, 0, 0, 123456, tzinfo=CAMPUS_TIME)


def new_order(store, key):
    report = Report.model_validate(REPORT)
    return store.create(
        "alice",
        key,
        report,
        payload_hash(report),
        audit.event("M302", report.roomId, uuid4().hex),
    )


def scan(store, now):
    with closing(store.connect()) as db:
        scan_due_stages(db, now)


def records(store):
    with closing(store.connect()) as db:
        return db.execute("""SELECT order_id,phase,round,deadline_at,observed_at,worker_id,reason
            FROM m3_overdue_stages ORDER BY order_id,round,phase""").fetchall()


@pytest.mark.parametrize("deadline", [DEADLINE, DEADLINE.replace(microsecond=0)])
def test_exact_cutoff_parallel_scans_and_repair_rounds(tmp_path, deadline):
    store = Store(tmp_path / "orders.sqlite3")
    migrate(store.path)
    first = fixture_document(
        store.path,
        new_order(store, "create"),
        status="IN_PROGRESS",
        phase="REPAIR",
        deadlineAt=deadline.isoformat(),
        workerId="first",
    )
    scan(store, deadline - timedelta(seconds=1))
    scan(store, deadline - timedelta(microseconds=1))
    assert not records(store)
    with ThreadPoolExecutor(max_workers=3) as pool:
        list(pool.map(lambda _: scan(store, deadline), range(6)))
    expected = (
        first["workOrderId"],
        "REPAIR",
        1,
        deadline.isoformat(),
        deadline.isoformat(),
        "first",
        "STAGE_DEADLINE_REACHED",
    )
    assert records(store) == [expected]
    assert store.detail(first["workOrderId"])[1] == first
    fixture_document(
        store.path,
        first,
        round=2,
        workerId="second",
        deadlineAt=(deadline + timedelta(hours=1)).isoformat(),
    )
    scan(store, deadline + timedelta(hours=1))
    rows = records(store)
    assert rows[0] == expected and [(r[2], r[5]) for r in rows] == [
        (1, "first"),
        (2, "second"),
    ]


def test_restart_catches_up_and_periodic_scan_runs_without_d(service_env, monkeypatch):
    asgi, d, path = service_env
    assert recovery.OVERDUE_SCAN_SECONDS == 60
    monkeypatch.setattr(recovery, "OVERDUE_SCAN_SECONDS", 0.05)
    monkeypatch.delenv("M3_D_BASE_URL")
    monkeypatch.delenv("M3_D_SERVICE_TOKEN")
    store = Store(path)
    now = datetime.now(CAMPUS_TIME)
    past = (now - timedelta(minutes=1)).isoformat()
    with TestClient(asgi):
        first = fixture_document(path, new_order(store, "first"), deadlineAt=past)
        wait_until(lambda: len(records(store)) == 1)
        assert records(store)[0][0] == first["workOrderId"]
        # This order appears after a completed scan, requiring a subsequent tick.
        another = fixture_document(
            path, new_order(store, "later-in-session"), deadlineAt=past
        )
        wait_until(lambda: len(records(store)) == 2)
        saved = records(store)
    # The next deadline passes while the application is stopped.
    late = fixture_document(path, new_order(store, "second"), deadlineAt=past)
    fixture_document(
        path,
        new_order(store, "cancel"),
        status="CANCELLED",
        phase="TERMINAL",
        deadlineAt=None,
    )
    fixture_document(
        path,
        new_order(store, "future"),
        deadlineAt=(now + timedelta(hours=1)).isoformat(),
    )
    assert records(store) == saved
    monkeypatch.setattr(recovery, "OVERDUE_SCAN_SECONDS", 60)
    with TestClient(asgi):
        wait_until(lambda: len(records(store)) == 3)
    assert set(saved).issubset(records(store))
    assert {r[0] for r in records(store)} == {
        first["workOrderId"],
        late["workOrderId"],
        another["workOrderId"],
    }
    assert d.calls == []


def test_database_unavailable_retries_next_tick(tmp_path, monkeypatch):
    path = tmp_path / "unmigrated.sqlite3"
    path.touch()
    monkeypatch.setenv("M3_DB_PATH", str(path))
    stop = Event()
    ticks = []

    def next_tick(seconds):
        ticks.append(seconds)
        if len(ticks) == 1:
            migrate(path)
            fixture_document(
                path,
                new_order(Store(path), "ready"),
                deadlineAt=DEADLINE.replace(year=2000).isoformat(),
            )
        else:
            stop.set()

    monkeypatch.setattr(stop, "wait", next_tick)
    recovery.monitor_deadlines(stop)
    assert ticks == [60, 60] and len(records(Store(path))) == 1


def test_late_async_completion_preserves_acceptance_timeout(env):
    c, d, path = env
    staff(d)
    done = finished(c)
    d.release_mode = "pending"
    reply = accept(c, done, key="await-d")
    assert reply.status_code == 202
    store = Store(path)
    # Keep the internal resource references as saved by M313.
    _, pending = store.detail(done["workOrderId"])
    past = (datetime.now(CAMPUS_TIME) - timedelta(minutes=1)).isoformat()
    fixture_document(path, pending, deadlineAt=past)
    d.release_mode = "ok"
    wait_until(lambda: current(c, done)["status"] == "COMPLETED")
    rows = records(store)
    assert len(rows) == 1 and rows[0][1:4] == ("ACCEPTANCE", 1, past)


def test_upgrade_preserves_old_escalation_without_guessing_assignee(tmp_path):
    path = tmp_path / "before-upgrade.sqlite3"
    with closing(sqlite3.connect(path)) as db:
        db.execute("CREATE TABLE m3_migrations(name TEXT PRIMARY KEY)")
        for script in sorted(MIGRATION_DIR.glob("m3_00[1-5]_*.sql")):
            db.executescript(script.read_text(encoding="utf-8"))
            db.execute("INSERT INTO m3_migrations VALUES (?)", (script.name,))
        document = {
            "workOrderId": "old",
            "status": "IN_PROGRESS",
            "phase": "REPAIR",
            "round": 1,
            "deadlineAt": DEADLINE.isoformat(),
            "workerId": "later-assignee",
        }
        db.execute(
            "INSERT INTO m3_work_orders VALUES (?,?,?,?,?,?)",
            (
                "old",
                "alice",
                "101",
                "IN_PROGRESS",
                DEADLINE.isoformat(),
                json.dumps(document),
            ),
        )
        db.execute(
            "INSERT INTO m3_overdue_stages VALUES (?,?,?,?,?)",
            ("old", "REPAIR", 1, DEADLINE.isoformat(), DEADLINE.isoformat()),
        )
        db.commit()
    migrate(path)
    migrate(path)
    store = Store(path)
    with closing(store.connect()) as db:
        assert db.execute("SELECT COUNT(*) FROM m3_repair_mail").fetchone() == (0,)
    scan(store, DEADLINE + timedelta(days=3))
    assert records(store) == [
        (
            "old",
            "REPAIR",
            1,
            DEADLINE.isoformat(),
            DEADLINE.isoformat(),
            None,
            "STAGE_DEADLINE_REACHED",
        )
    ]


@pytest.mark.parametrize("minutes", [120, 15], ids=["normal", "urgent"])
@pytest.mark.parametrize("impact_first", [False, True])
def test_assessment_and_assignment_clock_origins(
    service_env, monkeypatch, minutes, impact_first
):
    asgi, d, path = service_env
    staff(d)
    now = DEADLINE

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return now.astimezone(tz)

    monkeypatch.setattr(order_store, "datetime", Clock)
    monkeypatch.setattr(impact, "datetime", Clock)
    store = Store(path)
    duration = timedelta(minutes=minutes)
    urgent = minutes == 15
    assessment = (
        "assessment",
        "dispatch",
        {
            "valid": True,
            "reason": "已核实",
            "urgency": "URGENT" if urgent else "NORMAL",
        },
    )
    resource = (
        "resource-impact",
        "safety",
        {"impact": "NOTICE_ONLY", "publicReason": "照明检修"},
    )
    initial, final = (resource, assessment) if impact_first else (assessment, resource)

    # Leave the periodic worker stopped so the transition must record the missed stage.
    with closing(TestClient(asgi, headers={"Authorization": "Bearer alice"})) as c:
        reply = write(
            c, "/work-orders", "alice", {**REPORT, "suspectedSafetyIssue": urgent}
        )
        assert reply.status_code == 201
        order = reply.json()
        order_id = order["workOrderId"]
        assessment_deadline = now + duration
        assert order["phase"] == "AWAITING_ASSESSMENT"
        assert order["deadlineAt"] == assessment_deadline.isoformat()

        now += timedelta(minutes=1)
        order = ok(action(c, order, *initial[:2], **initial[2]))
        assert order["phase"] == "AWAITING_ASSESSMENT"
        assert order["deadlineAt"] == assessment_deadline.isoformat()
        assert "assessmentCompletedAt" not in store.detail(order_id)[1]

        now = completed_at = assessment_deadline + timedelta(seconds=1)
        assigned_phase = ok(action(c, order, *final[:2], **final[2]))
        assignment_deadline = now + duration
        assert assigned_phase["phase"] == "AWAITING_ASSIGNMENT"
        assert assigned_phase["deadlineAt"] == assignment_deadline.isoformat()
        assert (
            store.detail(order_id)[1]["assessmentCompletedAt"]
            == completed_at.isoformat()
        )
        (old_stage,) = records(store)
        assert old_stage[:5] == (
            order_id,
            "AWAITING_ASSESSMENT",
            1,
            assessment_deadline.isoformat(),
            completed_at.isoformat(),
        )

        now += timedelta(minutes=2)
        route, actor, command = assessment
        repeated = ok(
            action(c, assigned_phase, route, actor, key="reassess", **command)
        )
        assert repeated["deadlineAt"] == assignment_deadline.isoformat()
        assert (
            store.detail(order_id)[1]["assessmentCompletedAt"]
            == completed_at.isoformat()
        )
        assert (
            ok(action(c, assigned_phase, route, actor, key="reassess", **command))
            == repeated
        )

        scan(store, assignment_deadline - timedelta(seconds=1))
        assert records(store) == [old_stage]
        late_scan = assignment_deadline + timedelta(minutes=1)
        scan(store, late_scan)
        scan(store, late_scan + timedelta(minutes=1))
        old, waiting = records(store)
        assert old == old_stage
        assert waiting[:5] == (
            order_id,
            "AWAITING_ASSIGNMENT",
            1,
            assignment_deadline.isoformat(),
            late_scan.isoformat(),
        )
