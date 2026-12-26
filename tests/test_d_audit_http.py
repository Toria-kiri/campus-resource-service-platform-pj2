"""D-03/A13: real identity, service calls, durable evidence and scoped queries."""

import json
import os
import secrets
import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing

import pytest

from backend.runtime.delegation import audit_key, reference
from database.migrate import D_MIGRATIONS, migrate
from tests.course_demo import ROOMS, D, approve, checked, lab
from tests.test_m2_http import bearer, write

POST = "/service/v1/d/audit-events"
GET = D + "/audit-events"
CHECK = "/service/v1/d/authorization-checks"


def login(d, name, password):
    return checked(
        write(
            d,
            D + "/sessions",
            "",
            "session-" + name,
            dict(account=name, password=password),
        )
    )["accessToken"]


def actor(d, token):
    return checked(d.get(D + "/context", headers=bearer(token)))["userId"]


def grant(d, admin, account, rooms, version=0, permissions=None):
    body = dict(
        subjectId=actor(d, account),
        roomIds=rooms,
        expectedVersion=version,
        permissions=["D_AUDIT_READ"] if permissions is None else permissions,
        reason="核对审计范围",
    )
    return checked(
        write(d, D + "/grants/public-auditor", admin, f"scope-{version}", body, "PUT")
    )


@pytest.fixture
def campus(tmp_path):
    password = secrets.token_urlsafe(16)
    with lab(tmp_path, password) as (clients, tokens):
        yield clients, tokens, login(clients["d"], "operator", password)


def test_service_binding_conflicts_concurrency_and_logout(campus, tmp_path):
    clients, tokens, _ = campus
    d = clients["d"]
    user = tokens["learner"]
    uid = actor(d, user)
    service = os.environ["M3_D_SERVICE_TOKEN"]
    event = dict(
        businessModule="M3",
        businessId="order-1",
        action="M302",
        roomId="101",
        occurredAt="2026-12-17T13:30:00+08:00",
        correlationId="event-1",
    )
    key = audit_key(event)

    def authorize(binding, room="101", action="M3_REPORT", request_key=key):
        proof = reference(user, "M3", uid, action, room, audit_binding=binding)
        return write(
            d,
            CHECK,
            service,
            request_key,
            dict(
                action=action,
                roomId=room,
                delegation=dict(actorId=uid, authorizationRef=proof),
            ),
        )

    def post(payload=event, token=service, request_key="write-1"):
        return write(d, POST, token, request_key, payload)

    assert post(token=user).status_code == 401
    assert post(token=os.environ["M2_D_SERVICE_TOKEN"]).status_code == 403
    assert post().status_code == 403
    assert authorize(None).status_code == 403
    assert authorize(audit_key(dict(event, businessId="other"))).status_code == 403
    assert checked(authorize(key))["allowed"]
    assert authorize(key, room="102").status_code == 409
    for changed in [dict(roomId="102"), dict(businessId="other"), dict(action="M309")]:
        assert post(dict(event, **changed)).status_code == 403
    # Even a valid D02 grant cannot attribute a different permission or room.
    for changed in [dict(roomId="102"), dict(action="M309")]:
        other = dict(event, **changed)
        binding = audit_key(other)
        assert checked(authorize(binding, request_key=binding))["allowed"]
        assert post(other).status_code == 403
    for bad in [
        dict(actorId=uid),
        dict(reason="密码 123456"),
        dict(businessId="123456"),
        dict(occurredAt="2026-12-17"),
        dict(changes=[dict(field="token", before=None, after="raw")]),
    ]:
        result = post(dict(event, **bad))
        assert result.status_code == 422 and "123456" not in result.text
    # Committed events can arrive after logout. An expired session cannot bind a new one.
    checked(write(d, D + "/sessions/logout", user, "logout", None))
    assert authorize(key).status_code == 403
    with ThreadPoolExecutor(4) as pool:
        receipts = list(pool.map(lambda _: checked(post(), 201), range(4)))
    assert all(r == receipts[0] for r in receipts)
    assert post(dict(event, action="M309")).status_code == 409
    assert post(request_key="second-key").status_code == 409
    assert set(receipts[0]) == {
        "auditId",
        "businessId",
        "businessModule",
        "action",
        "occurredAt",
        "recordedAt",
    }
    with closing(sqlite3.connect(tmp_path / "d.sqlite3")) as db:
        assert db.execute(
            "SELECT actor_id,room_id FROM d_audit_events WHERE module='M3'"
        ).fetchall() == [(uid, "101")]
        assert user not in str(
            db.execute("SELECT * FROM d_audit_authorizations").fetchall()
        )


def test_d21_scope_before_pagination_revocation_and_atomic_admin_changes(
    campus, tmp_path
):
    clients, tokens, admin = campus
    d = clients["d"]
    reader = tokens["reviewer"]
    headers = bearer(reader)
    assert d.get(GET).status_code == 401
    for token in [admin, reader, tokens["manager"]]:
        assert d.get(GET, headers=bearer(token)).status_code == 403
    grant(d, admin, reader, ["101"], permissions=["M2_AUDIT_READ"])
    assert d.get(GET, headers=headers).status_code == 403
    grant(d, admin, reader, ["101"], 1)
    assert checked(d.get(GET, headers=headers))["items"] == []
    assert d.get(GET, headers=headers, params={"roomId": "102"}).status_code == 403
    assert d.get(GET, headers=headers, params={"size": 101}).status_code == 422

    def change(room, version, reason):
        body = dict(expectedVersion=version, disabled=version == 1, reason=reason)
        return write(
            d,
            D + "/rooms/" + room + "/status",
            tokens["manager"],
            room + str(version),
            body,
            "PUT",
        )

    checked(change("101", 1, "电气检修"))
    checked(change("101", 1, "电气检修"))
    checked(change("102", 1, "其他教室"))
    checked(change("101", 2, "动态码 123456"))

    def query(page):
        result = d.get(GET, headers=headers, params={"size": 1, "page": page})
        assert result.headers["Cache-Control"] == "no-store"
        return checked(result)

    first, last = query(1), query(2)
    assert first["hasMore"] and not last["hasMore"]
    assert first["items"][0]["businessId"] == "101"
    assert "123456" not in json.dumps(first)
    assert last["items"][0]["reason"] == "电气检修"
    assert last["items"][0]["changes"][0] == dict(
        field="disabled", before=False, after=True
    )
    assert query(3)["items"] == []
    grant(d, admin, reader, ROOMS, 2)
    actions = checked(d.get(GET, headers=headers, params={"size": 100}))["items"]
    assert {"grant", "room-status"} <= {r["action"] for r in actions}
    role = dict(
        name="审计角色",
        permissions=["D_AUDIT_READ"],
        expectedVersion=0,
        reason="增加只读权限",
    )
    checked(write(d, D + "/roles/log-reader", admin, "role", role, "PUT"))
    role.update(permissions=["M2_AUDIT_READ"], expectedVersion=1)
    checked(write(d, D + "/roles/log-reader", admin, "role-edit", role, "PUT"))
    changed = checked(d.get(GET, headers=headers, params={"size": 1}))["items"][0]
    assert changed["action"] == "role"
    assert changed["changes"][0] == dict(
        field="permissions", before="D_AUDIT_READ", after="M2_AUDIT_READ"
    )
    user_id = actor(d, tokens["technician"])
    mailbox = "private-inbox@example.test"
    checked(
        write(
            d,
            D + "/users/" + user_id + "/email",
            admin,
            "mail",
            dict(email=mailbox, expectedVersion=1),
            "PATCH",
        )
    )
    edited = checked(d.get(GET, headers=headers, params={"size": 1}))["items"][0]
    assert edited["action"] == "email" and "@" not in str(edited)
    assert edited["changes"] == [dict(field="version", before=1, after=2)]
    assert all(
        r["businessId"] == "101"
        for r in checked(d.get(GET + "?roomId=101", headers=headers))["items"]
    )
    grant(d, admin, reader, [], 3, permissions=[])
    assert d.get(GET, headers=headers).status_code == 403
    with closing(sqlite3.connect(tmp_path / "d.sqlite3")) as db:
        db.execute(
            "CREATE TRIGGER fail_audit BEFORE INSERT ON d_audit_events BEGIN SELECT RAISE(ABORT,'injected'); END"
        )
        db.commit()
    assert change("103", 1, "检查").status_code == 503
    assert not checked(d.get(D + "/rooms/103", headers=bearer(tokens["manager"])))[
        "disabled"
    ]


def test_m3_real_handoff_no_raw_report_or_replayed_events(campus, tmp_path):
    clients, tokens, admin = campus
    d, m3 = clients["d"], clients["m3"]
    reader = tokens["reviewer"]
    grant(d, admin, reader, ["101"])
    root = "/api/v1/m3/work-orders"
    report = dict(
        roomId="101",
        category="LIGHTING",
        title="灯具出现故障",
        description="教室前排灯具持续闪烁，请检查。",
        suspectedSafetyIssue=False,
    )

    def submit():
        return checked(write(m3, root, tokens["learner"], "submit", report), 201)

    order = submit()
    assert submit() == order
    oid = order["workOrderId"]
    body = dict(valid=True, urgency="NORMAL", reason="现场核对", expectedVersion=1)
    checked(
        write(
            m3, root + "/" + oid + "/assessment", tokens["dispatcher"], "review", body
        )
    )
    assert (
        write(
            m3, root + "/" + oid + "/assessment", tokens["dispatcher"], "stale", body
        ).status_code
        == 409
    )
    end = time.monotonic() + 10
    while True:
        items = checked(d.get(GET, headers=bearer(reader)))["items"]
        if len(items) >= 2:
            break
        assert time.monotonic() < end, "M3 audit handoff timed out"
        time.sleep(0.05)
    assert {r["action"] for r in items} == {"M302", "M306"}
    assert all(r["businessId"] == oid for r in items)
    assert report["description"] not in str(items) and body["reason"] not in str(items)
    with closing(sqlite3.connect(tmp_path / "d.sqlite3")) as db:
        rows = db.execute(
            "SELECT actor_id,record FROM d_audit_events WHERE module='M3'"
        ).fetchall()
    assert {json.loads(r)["action"]: uid for uid, r in rows} == {
        "M302": actor(d, tokens["learner"]),
        "M306": actor(d, tokens["dispatcher"]),
    }


def test_m2_audit_through_approval_and_legacy_backlog(campus, tmp_path):
    clients, tokens, _ = campus
    d = clients["d"]
    with closing(sqlite3.connect(tmp_path / "m2.sqlite3")) as db, db:
        db.executemany(
            "INSERT INTO m2_mail_audit_outbox VALUES (?, 'audit-events', '{}')",
            [(str(i),) for i in range(50)],
        )
    url, body = approve(clients["m2"], tokens)
    app_id = url.split("/")[-1]
    expected = {
        "CREATE": "learner",
        "FIRST_REVIEW": "first",
        "FINAL_REVIEW": "final",
        "APPROVED": "final",
    }
    deadline = time.monotonic() + 20
    while True:
        page = checked(
            d.get(
                GET,
                headers=bearer(tokens["auditor"]),
                params={"roomId": body["roomId"]},
            )
        )
        events = [r for r in page["items"] if r["businessId"] == app_id]
        if len(events) >= 4:
            break
        assert time.monotonic() < deadline, events
        time.sleep(0.25)
    assert len(events) == 4
    assert {r["action"] for r in events} == set(expected)
    assert body["purpose"] not in str(events)
    with closing(sqlite3.connect(tmp_path / "d.sqlite3")) as db:
        rows = db.execute(
            "SELECT actor_id,record FROM d_audit_events WHERE module='M2'"
        ).fetchall()
    assert {json.loads(r)["action"]: uid for uid, r in rows} == {
        action: actor(d, tokens[name]) for action, name in expected.items()
    }
    with closing(sqlite3.connect(tmp_path / "m2.sqlite3")) as db:
        assert (
            db.execute(
                "SELECT count(*) FROM m2_mail_audit_outbox WHERE endpoint='audit-events'"
            ).fetchone()[0]
            == 50
        )


def test_m2_cannot_use_applicant_proof_for_approval(campus):
    clients, tokens, _ = campus
    d = clients["d"]
    user = tokens["learner"]
    uid = actor(d, user)
    service = os.environ["M2_D_SERVICE_TOKEN"]
    event = dict(
        businessModule="M2",
        businessId="example",
        roomId="202",
        action="APPROVED",
        occurredAt="2026-12-17T13:30:00+08:00",
        correlationId="event-1",
    )
    binding = audit_key(event)
    proof = reference(user, "M2", uid, "M2_APPLY", "202", audit_binding=binding)
    request = dict(
        action="M2_APPLY",
        roomId="202",
        delegation=dict(actorId=uid, authorizationRef=proof),
    )
    assert checked(write(d, CHECK, service, binding, request))["allowed"]
    assert write(d, POST, service, "wrong-action", event).status_code == 403


def test_audit_upgrade_preserves_previous_records(tmp_path):
    path = tmp_path / "old.sqlite3"
    migrate(path, names=D_MIGRATIONS[:8])
    with closing(sqlite3.connect(path)) as db, db:
        db.execute(
            """INSERT INTO d_notifications VALUES
            ('prior','M3','old','digest','ACCEPTED',1,'2026-12-17T12:00:00Z')"""
        )
    assert migrate(path) == ["d_009_audit.sql", "d_010_planned_work.sql"]
    assert not migrate(path)
    with closing(sqlite3.connect(path)) as db:
        assert db.execute(
            "SELECT status FROM d_notifications WHERE notification_id='prior'"
        ).fetchone() == ("ACCEPTED",)
        assert not db.execute("SELECT * FROM d_audit_events").fetchall()
