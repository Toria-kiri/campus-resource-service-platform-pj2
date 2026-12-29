"""M305–M309 route, persistence and concurrency tests with a synthetic D."""

import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timedelta
from uuid import uuid4

import pytest

from backend.modules.m3.main import BASE
from backend.modules.m3.models import Report
from backend.modules.m3.store import MIGRATION_DIR, Store, migrate, payload_hash

REPORT = {
    "roomId": "101",
    "category": "LIGHTING",
    "title": "教室灯持续闪烁",
    "description": "教室后排灯管持续闪烁影响阅读",
    "suspectedSafetyIssue": False,
}
ASSESS = {"valid": True, "urgency": "NORMAL", "reason": "现场核实"}
ASSIGN = {"workerId": "worker", "reason": "照明故障维修"}


def post(c, path, actor, body, key=None):
    return c.post(
        BASE + path,
        json=body,
        headers={
            "Authorization": "Bearer " + actor,
            "Idempotency-Key": key or uuid4().hex,
        },
    )


def change(c, order, action, actor, body, key=None):
    return post(
        c,
        "/work-orders/" + order["workOrderId"] + "/" + action,
        actor,
        {"expectedVersion": order["version"], **body},
        key,
    )


def tasks(c, actor, **query):
    return c.get(
        BASE + "/tasks", params=query, headers={"Authorization": "Bearer " + actor}
    )


def fixture_document(path, order, **updates):
    """Model facts normally produced by a later API (e.g. M314), solely in the test DB."""
    with closing(Store(path).connect()) as db:
        result = {**order, **updates}
        db.execute(
            "UPDATE m3_work_orders SET document=?,status=? WHERE id=?",
            (json.dumps(result), result["status"], order["workOrderId"]),
        )
        db.commit()
    return result


@pytest.fixture
def dispatch(env):
    c, d, path = env
    d.scopes.update(
        {
            "dispatch": (["M3_DISPATCH"], ["101"]),
            "worker": (["M3_WORK"], ["101"]),
            "next": (["M3_WORK"], ["101"]),
            "accept": (["M3_ACCEPT"], ["101"]),
            "outside": (["M3_DISPATCH"], ["102"]),
        }
    )
    d.workers["101"] = [
        {"workerId": name, "eligible": name != "inactive", "displayName": name}
        for name in ("worker", "next", "inactive")
    ]
    first = post(c, "/work-orders", "alice", REPORT)
    assert first.status_code == 201
    return c, d, path, first.json()


def test_assessment_assignment_reassignment_and_workspace(dispatch):
    c, d, path, created = dispatch
    assert tasks(c, "dispatch", view="DISPATCH").json()["items"] == [created]
    assert tasks(c, "accept").json()["items"] == []
    assert tasks(c, "outside").json()["items"] == []
    assert tasks(c, "worker", view="DISPATCH").status_code == 403
    assert tasks(c, "alice").status_code == 403
    result = change(c, created, "assessment", "dispatch", ASSESS, "assess")
    assert result.status_code == 200
    assessed = result.json()
    assert assessed["version"] == 2 and assessed["phase"] == "AWAITING_ASSESSMENT"
    assert (
        change(c, created, "assessment", "dispatch", ASSESS, "assess").json()
        == assessed
    )
    assert change(c, assessed, "assignments", "dispatch", ASSIGN).status_code == 409

    # Authorised impact confirmation is M314's responsibility.
    ready = fixture_document(path, assessed, impact="NOTICE_ONLY", version=3)
    decision = change(c, ready, "assessment", "dispatch", ASSESS).json()
    assert decision["phase"] == "AWAITING_ASSIGNMENT"
    same = change(c, decision, "assessment", "dispatch", ASSESS).json()
    assert same["deadlineAt"] == decision["deadlineAt"]
    assigned_response = change(c, same, "assignments", "dispatch", ASSIGN, "assign-1")
    assert assigned_response.status_code == 200
    assigned = assigned_response.json()
    assert assigned["phase"] == "AWAITING_START" and assigned["workerId"] == "worker"
    assert tasks(c, "worker", status="ASSIGNED").json()["items"] == [assigned]
    d.worker_error = True
    assert (
        change(c, same, "assignments", "dispatch", ASSIGN, "assign-1").json()
        == assigned
    )
    d.worker_error = False
    reassigned = change(
        c, assigned, "assignments", "dispatch", {**ASSIGN, "workerId": "next"}
    ).json()
    assert (
        reassigned["version"] == assigned["version"] + 1
        and reassigned["deadlineAt"] == assigned["deadlineAt"]
    )
    assert tasks(c, "worker").json()["items"] == []
    assert tasks(c, "next").json()["items"] == [reassigned]
    with closing(Store(path).connect()) as db:
        assert db.execute(
            "SELECT actor,previous_worker FROM m3_dispatch_events WHERE version=?",
            (reassigned["version"],),
        ).fetchone() == ("dispatch", "worker")


def test_action_privacy_idempotency_and_terminal_states(dispatch):
    c, _, path, order = dispatch
    assert change(c, order, "cancel", "bob", {"reason": "重复"}).status_code == 404
    assert change(c, order, "assessment", "outside", ASSESS).status_code == 404
    assert change(c, order, "assessment", "alice", ASSESS).status_code == 403
    assert change(c, order, "cancel", "alice", {"reason": "   "}).status_code == 422
    assert (
        change(c, order, "cancel", "alice", {"reason": "已恢复"}, "cancel").json()[
            "status"
        ]
        == "CANCELLED"
    )
    assert (
        change(
            c, order, "cancel", "alice", {"reason": "另一原因"}, "cancel"
        ).status_code
        == 409
    )
    assert (
        post(c, "/work-orders", "alice", REPORT, "cancel").json()["code"]
        == "IDEMPOTENCY_CONFLICT"
    )
    another = post(c, "/work-orders", "alice", REPORT).json()
    invalid = change(
        c, another, "assessment", "dispatch", {**ASSESS, "valid": False}
    ).json()
    assert invalid["status"] == "SUBMITTED"
    assert (
        change(c, invalid, "reject", "dispatch", {"reason": "重复工单"}).json()[
            "status"
        ]
        == "REJECTED"
    )
    for item, reason in ((order, "已恢复"), (invalid, "重复工单")):
        url = BASE + "/work-orders/" + item["workOrderId"]
        detail = c.get(url, headers={"Authorization": "Bearer alice"})
        assert detail.json()["terminationReason"] == reason
        assert c.get(url, headers={"Authorization": "Bearer bob"}).status_code == 404
    with closing(Store(path).connect()) as db:
        assert db.execute(
            "SELECT json_extract(command,'$.reason') FROM m3_dispatch_events WHERE operation='M307'"
        ).fetchone() == ("重复工单",)


@pytest.mark.parametrize(
    "impact,sync",
    [
        ("PLANNED_STOP", []),
        ("EMERGENCY_STOP", []),
        ("NOTICE_ONLY", [{"status": "ACTIVE", "resourceKey": "x"}]),
        (
            "UNASSESSED",
            [{"status": "NONE", "resourceKey": "x", "operation": {"status": "QUEUED"}}],
        ),
    ],
)
def test_termination_respects_resource_facts(dispatch, impact, sync):
    c, _, path, order = dispatch
    fixture_document(path, order, impact=impact, resourceSync=sync)
    for actor, action in (("alice", "cancel"), ("dispatch", "reject")):
        assert (
            change(c, order, action, actor, {"reason": "申请终结"}).json()["code"]
            == "STATE_CONFLICT"
        )


def test_worker_qualification_paging_and_race(dispatch):
    c, d, path, order = dispatch
    fixture_document(path, order, impact="NOTICE_ONLY")
    assessed = change(c, order, "assessment", "dispatch", ASSESS).json()
    for worker_id in ("unknown", "inactive"):
        assert (
            change(
                c,
                assessed,
                "assignments",
                "dispatch",
                {**ASSIGN, "workerId": worker_id},
            ).status_code
            == 400
        )
    d.worker_error = True
    assert change(c, assessed, "assignments", "dispatch", ASSIGN).status_code == 503
    d.worker_error = False
    d.workers["101"][:0] = [
        {"workerId": f"other{i}", "displayName": "测试人员", "eligible": True}
        for i in range(100)
    ]
    with ThreadPoolExecutor(max_workers=2) as pool:
        assigning = pool.submit(change, c, assessed, "assignments", "dispatch", ASSIGN)
        cancelling = pool.submit(
            change, c, assessed, "cancel", "alice", {"reason": "自行恢复"}
        )
        results = [assigning.result(), cancelling.result()]
    assert sorted(r.status_code for r in results) == [200, 409]
    assert (
        next(r for r in results if r.status_code == 409).json()["code"]
        == "VERSION_CONFLICT"
    )
    assert (
        Store(path).detail(order["workOrderId"])[1]["version"]
        == assessed["version"] + 1
    )


def test_repair_handover_overdue_and_filters(dispatch):
    c, _, path, order = dispatch
    past = (datetime.fromisoformat(order["createdAt"]) - timedelta(hours=1)).isoformat()
    in_repair = fixture_document(
        path,
        order,
        workerId="worker",
        impact="NOTICE_ONLY",
        phase="REPAIR",
        status="IN_PROGRESS",
        deadlineAt=past,
    )
    assert tasks(c, "dispatch", overdue=True, impact="NOTICE_ONLY").json()["items"] == [
        in_repair
    ]
    assert tasks(c, "dispatch", overdue=False).json()["items"] == []
    assert tasks(c, "dispatch", roomId="102").json()["items"] == []
    assert tasks(c, "dispatch", view="BAD").status_code == 422
    command = {**ASSIGN, "workerId": "next"}
    assert change(c, in_repair, "assignments", "dispatch", command).status_code == 400
    handed = change(
        c,
        in_repair,
        "assignments",
        "dispatch",
        {**command, "handoverNote": "已断电检修"},
    ).json()
    assert handed["deadlineAt"] == past and handed["status"] == "IN_PROGRESS"
    with closing(Store(path).connect()) as db:
        assert db.execute(
            "SELECT phase,worker_id FROM m3_overdue_stages"
        ).fetchall() == [("REPAIR", "worker")]


def test_migrate_existing_intake_and_receipt(tmp_path):
    path = tmp_path / "upgrade.sqlite3"
    with closing(sqlite3.connect(path)) as db:
        db.executescript(
            (MIGRATION_DIR / "m3_001_intake.sql").read_text(encoding="utf-8")
        )
        db.execute("CREATE TABLE m3_migrations(name TEXT PRIMARY KEY)")
        db.execute("INSERT INTO m3_migrations VALUES ('m3_001_intake.sql')")
        db.execute(
            "INSERT INTO m3_work_orders VALUES ('old','actor','101','SUBMITTED','2026-12-01','{}')"
        )
        fp = payload_hash(Report.model_validate(REPORT))
        db.execute(
            "INSERT INTO m3_create_requests VALUES ('actor','key',?,'old',?)",
            (fp, '{"workOrderId":"old"}'),
        )
        db.commit()
    migrate(path)
    migrate(path)
    assert Store(path).previous("actor", "key", fp) == {"workOrderId": "old"}
    assert Store(path).detail("old")[0] == "actor"


def test_concurrent_dispatchers_and_keyed_replay(dispatch):
    c, d, path, order = dispatch
    d.scopes["dispatch2"] = d.scopes["dispatch"]
    fixture_document(path, order, impact="NOTICE_ONLY")
    ready = change(c, order, "assessment", "dispatch", ASSESS).json()
    with ThreadPoolExecutor(max_workers=2) as pool:
        replies = list(
            pool.map(
                lambda actor: change(
                    c,
                    ready,
                    "assignments",
                    actor,
                    {**ASSIGN, "workerId": "worker" if actor == "dispatch" else "next"},
                ),
                ["dispatch", "dispatch2"],
            )
        )
    assert sorted(r.status_code for r in replies) == [200, 409]
    winner = next(r.json() for r in replies if r.status_code == 200)
    with ThreadPoolExecutor(max_workers=2) as pool:
        replay = list(
            pool.map(
                lambda _: change(
                    c,
                    winner,
                    "assignments",
                    "dispatch",
                    {
                        **ASSIGN,
                        "workerId": "next"
                        if winner["workerId"] == "worker"
                        else "worker",
                    },
                    "reassign",
                ),
                range(2),
            )
        )
    assert [r.status_code for r in replay] == [200, 200]
    assert replay[0].json() == replay[1].json()
    with closing(Store(path).connect()) as db:
        assert db.execute(
            "SELECT count(*) FROM m3_dispatch_events WHERE operation='M309'"
        ).fetchone() == (2,)


def test_workbench_filters_before_paging_and_projection(dispatch):
    c, d, path, order = dispatch
    suspect = post(
        c, "/work-orders", "alice", {**REPORT, "suspectedSafetyIssue": True}
    ).json()
    page = tasks(c, "dispatch", size=1).json()
    assert page["items"] == [suspect] and page["hasMore"]
    result = tasks(
        c, "dispatch", suspectedSafetyIssue=True, urgency="URGENT", size=1
    ).json()
    assert result["items"] == [suspect] and not result["hasMore"]
    pending = fixture_document(
        path,
        order,
        status="PENDING_ACCEPTANCE",
        phase="ACCEPTANCE",
        workerId="worker",
        evaluation={"score": 5, "createdAt": order["createdAt"]},
    )
    assert tasks(c, "accept").json()["items"] == [pending]
    assert "evaluation" not in tasks(c, "worker").json()["items"][0]
    d.scopes["accept"] = (["M3_ACCEPT"], ["102"])
    assert tasks(c, "accept").json()["items"] == []


def test_new_writes_fail_closed_and_keep_original_receipt(dispatch):
    c, d, path, order = dispatch
    result = change(c, order, "assessment", "dispatch", ASSESS, "k").json()
    d.allowed = False
    assert change(c, order, "assessment", "dispatch", ASSESS, "k").json() == result
    assert change(c, result, "assessment", "dispatch", ASSESS).status_code == 403
    d.allowed = True
    d.supports_grants = False
    assert change(c, result, "assessment", "dispatch", ASSESS).status_code == 503
    d.supports_grants = True
    assert (
        change(c, result, "cancel", "dispatch", {"reason": "越权取消"}).status_code
        == 403
    )
    assert (
        change(c, result, "reject", "dispatch", {"reason": "有效工单"}).status_code
        == 409
    )
    before = Store(path).detail(order["workOrderId"])
    with closing(Store(path).connect()) as db:
        # Inject a write failure after the order and audit writes but before commit.
        db.executescript(
            "CREATE TRIGGER fail_receipt BEFORE INSERT ON m3_request_receipts BEGIN SELECT RAISE(ABORT, 'test fault'); END;"
        )
    with pytest.raises(sqlite3.IntegrityError):
        change(c, result, "assessment", "dispatch", ASSESS, "recover")
    assert Store(path).detail(order["workOrderId"]) == before
    with closing(Store(path).connect()) as db:
        assert db.execute("SELECT count(*) FROM m3_dispatch_events").fetchone() == (1,)
        db.execute("DROP TRIGGER fail_receipt")
    assert (
        change(c, result, "assessment", "dispatch", ASSESS, "recover").json()["version"]
        == result["version"] + 1
    )
