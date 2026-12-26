"""D maintenance through authenticated HTTP and isolated SQLite."""

import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta

import pytest

from backend.modules.d import occupancy_api, restrictions
from backend.modules.d.identity import provision_staff
from backend.runtime.delegation import reference
from database.migrate import migrate
from database.seed_demo import seed

from .test_identity import bearer, login, mutate
from .test_occupancy import ROOT, claim, headers, network, payload, race, send, student

STOP = ROOT + "/restrictions"
NOTICE = ROOT + "/maintenance-notices"


def setup_operator(client, path):
    provision_staff(
        path,
        "admin",
        "fixture-password",
        "admin@example.test",
        "Admin",
        administrator=True,
    )
    uid = provision_staff(
        path, "repair", "fixture-password", "repair@example.test", "Repair"
    )
    admin = login(client, "admin", "admin")
    token = login(client, "repair", "repair")
    grant = dict(
        subjectId=uid,
        expectedVersion=0,
        permissions=["M3_RESOURCE_CONTROL", "M3_WORK", "ROOM_MANAGE"],
        roomIds=["101", "202"],
        reason="test",
    )
    assert (
        mutate(
            client, "PUT", "/api/v1/d/grants/repair", grant, "grant", admin
        ).status_code
        == 200
    )
    return dict(
        actorId=uid,
        authorizationRef=reference(token, "M3", uid, "M3_RESOURCE_CONTROL", "101"),
    )


@pytest.fixture
def live(monkeypatch, tmp_path):
    path = tmp_path / "maintenance.db"
    monkeypatch.setenv("D_DB_PATH", str(path))
    monkeypatch.setenv("CAMPUS_ENV", "test")
    for m in ("M1", "M2", "M3"):
        monkeypatch.setenv(m + "_D_SERVICE_TOKEN", "fixture-" + m)
        monkeypatch.delenv("D_" + m + "_SERVICE_TOKEN", raising=False)
    migrate(path)
    seed(path)
    with network() as client:
        delegation = setup_operator(client, path)
        student(client, monkeypatch)
        yield client, path, delegation


def stop(delegation, key, seat=None):
    body = dict(
        roomId="101",
        source=dict(module="M3", businessId="private-order", resourceKey=key),
        delegation=delegation,
        publicReason="public-" + key,
        kind="EMERGENCY_STOP",
        effectiveAt=(datetime.now(UTC) - timedelta(minutes=10)).isoformat(),
        endAt=None,
    )
    if seat:
        body.update(scope="SEAT", seatId=seat)
    return body


def post(client, url, data, key):
    return client.post(url, json=data, headers=headers("M3", key))


def view(client, seat=None):
    params = dict(
        roomId="101",
        startAt="2030-01-01T09:00:00+08:00",
        endAt="2030-01-01T10:00:00+08:00",
    )
    if seat:
        params["seatId"] = seat
    response = client.get(
        "/api/v1/d/availability",
        params=params,
        headers=bearer(client.student_identity[1]),
    )
    assert response.status_code == 200, response.text
    assert "private-order" not in response.text and "actorId" not in response.text
    return response.json()


def test_notice_is_nonblocking(live):
    client, _, delegation = live
    body = stop(delegation, "notice")
    for k in ("kind", "effectiveAt", "endAt"):
        del body[k]
    result = post(client, NOTICE, body, "publish")
    assert result.status_code == 201, result.text
    assert view(client)["available"]
    assert view(client)["segments"][0]["blocking"] is False
    assert claim(client, "allowed").status_code == 201
    nid = result.json()["noticeId"]
    assert (
        client.get(ROOT + "/operations/publish", headers=headers("M3")).json()[
            "resultId"
        ]
        == nid
    )
    path = NOTICE + "/" + nid + "/retract"
    assert post(client, path, {"expectedVersion": 2}, "bad").status_code == 409
    assert not post(client, path, {"expectedVersion": 1}, "withdraw").json()["active"]
    assert view(client)["segments"] == []


def test_seat_stop_history_and_independent_sources(live):
    client, path, delegation = live
    a = stop(delegation, "a", "10101")
    assert client.post(STOP, json=a, headers=headers("M2", "bad")).status_code == 403
    assert post(client, STOP, a | {"seatId": "10201"}, "bad-seat").status_code == 422
    assert (
        post(
            client,
            STOP,
            a | {"delegation": delegation | {"authorizationRef": "bad"}},
            "fake",
        ).status_code
        == 403
    )
    result = post(client, STOP, a, "first")
    assert result.status_code == 201, result.text
    fact = result.json()
    assert post(client, STOP, a, "first").json() == fact
    b = stop(delegation, "b", "10101")
    assert post(client, STOP, b, "other").status_code == 201
    assert view(client)["available"] and view(client, "10102")["available"]
    assert len(view(client, "10101")["segments"]) == 2
    assert claim(client, "blocked").status_code == 409
    assert claim(client, "free", "10102").status_code == 201
    url = STOP + "/" + fact["restrictionId"]
    assert client.get(url, headers=headers("M2")).status_code == 404
    assert client.get(url, headers=headers("M3")).json() == fact
    release = dict(
        source=a["source"],
        expectedRevision=1,
        releasedAt=datetime.now(UTC).isoformat(),
        recoveryRef="accepted",
        delegation=delegation,
    )
    assert (
        post(
            client, url + "/release", release | {"source": b["source"]}, "wrong"
        ).status_code
        == 403
    )
    cleared = post(client, url + "/release", release, "ok")
    assert cleared.json()["revision"] == 2
    assert post(client, url + "/release", release, "ok").json() == cleared.json()
    assert post(client, url + "/release", release, "stale").status_code == 409
    assert [s["publicReason"] for s in view(client, "10101")["segments"]] == [
        "public-b"
    ]
    with closing(sqlite3.connect(path)) as db:
        ids = db.execute(
            "SELECT event_id FROM d_stop_events WHERE restriction_id=? ORDER BY rowid",
            (fact["restrictionId"],),
        ).fetchall()
    assert len(ids) == 2
    events = []
    for (eid,) in ids:
        url = ROOT + "/restriction-events/" + eid
        assert client.get(url, headers=headers("M2")).status_code == 404
        events.append(client.get(url, headers=headers("M1")).json())
    assert events[0]["endAt"] is None
    assert events[1]["effectiveAt"] == events[0]["effectiveAt"]
    assert datetime.fromisoformat(events[1]["endAt"]) == datetime.fromisoformat(
        release["releasedAt"]
    )


def test_plan_and_claim_race(live):
    client, _, delegation = live
    body = stop(delegation, "plan") | dict(
        kind="PLANNED_STOP",
        effectiveAt="2030-01-01T09:00:00+08:00",
        endAt="2030-01-01T10:00:00+08:00",
    )
    results = race(
        lambda: post(client, STOP, body, "plan"), lambda: claim(client, "booking")
    )
    assert sorted(r.status_code for r in results) == [201, 409]
    assert post(client, STOP, body, "plan").status_code == results[0].status_code
    assert claim(client, "adjacent", start=10, end=11).status_code == 201
    other = body | {
        "source": stop(delegation, "later")["source"],
        "effectiveAt": body["endAt"],
        "endAt": "2030-01-01T11:00:00+08:00",
    }
    assert post(client, STOP, other, "later").json()["code"] == "PLAN_CONFLICT"


def test_fence_and_atomic_stop(live):
    client, path, delegation = live
    body = stop(delegation, "a")
    with closing(sqlite3.connect(path)) as db:
        db.execute(
            "CREATE TRIGGER fail BEFORE INSERT ON d_stop_events BEGIN SELECT RAISE(ABORT,'fail'); END"
        )
        assert post(client, STOP, body, "pending").status_code == 503
        assert db.execute("SELECT count(*) FROM d_restrictions").fetchone() == (0,)
        db.execute("DROP TRIGGER fail")
    assert post(
        client,
        ROOT + "/operations/pending/close",
        dict(source=body["source"], reason="cancel"),
        "close",
    ).json()["creationFenced"]
    assert post(client, STOP, body, "pending").status_code == 409
    assert post(client, STOP, body, "changed").status_code == 409


def test_plan_withdraw_and_admin_overlap(live):
    client, path, delegation = live
    body = stop(delegation, "future") | dict(
        kind="PLANNED_STOP",
        effectiveAt="2030-01-01T09:00:00+08:00",
        endAt="2030-01-01T10:00:00+08:00",
    )
    assert post(client, STOP, body, "plan").status_code == 201
    assert not view(client)["available"]
    assert post(
        client,
        ROOT + "/operations/plan/close",
        dict(source=body["source"], reason="withdraw"),
        "withdraw",
    ).json()["resourceCleared"]
    assert view(client)["available"]
    token = login(client, "repair", "another-login")
    cmd = dict(expectedVersion=1, disabled=True, reason="admin")
    url = "/api/v1/d/rooms/101/status"
    cid = mutate(client, "PUT", url, cmd, "disable", token).json()["coordinationId"]
    assert (
        client.get(ROOT + "/coordination/" + cid, headers=headers("M3")).status_code
        == 404
    )
    assert (
        client.get(ROOT + "/coordination/" + cid, headers=headers("M2")).json()[
            "receipts"
        ]
        == []
    )
    emergency = stop(delegation, "emergency")
    assert post(client, STOP, emergency, "urgent").status_code == 201
    assert (
        post(
            client,
            ROOT + "/operations/urgent/close",
            dict(source=emergency["source"], reason="unsafe"),
            "bad",
        ).status_code
        == 409
    )
    assert (
        mutate(
            client,
            "PUT",
            url,
            cmd | dict(expectedVersion=2, disabled=False),
            "enable",
            token,
        ).status_code
        == 200
    )
    assert not view(client)["available"]
    assert claim(client, "blocked").status_code == 409
    with closing(sqlite3.connect(path)) as db:
        assert db.execute(
            "SELECT count(*) FROM d_stop_events WHERE coordination_id=?", (cid,)
        ).fetchone() == (2,)


def test_planned_work_reschedule_start_and_release(live, monkeypatch):
    client, _, safety = live
    day = datetime.fromisoformat("2030-01-01T00:00:00+08:00")
    clock = day - timedelta(hours=1)
    for module in (occupancy_api, restrictions):
        monkeypatch.setattr(module, "now", lambda: clock)
    worker_token = login(client, "repair", "worker-plan")
    worker = dict(
        actorId=safety["actorId"],
        authorizationRef=reference(
            worker_token, "M3", safety["actorId"], "M3_WORK", "101"
        ),
    )

    def at(hour):
        return day.replace(hour=hour).isoformat()

    body = stop(safety, "scheduled") | dict(
        kind="PLANNED_STOP", effectiveAt=at(9), endAt=at(10)
    )
    original = post(client, STOP, body, "scheduled")
    assert original.status_code == 201
    url = STOP + "/" + original.json()["restrictionId"]
    commands = dict(source=body["source"], expectedRevision=1, delegation=safety)
    assert claim(client, "future", start=11, end=12).status_code == 201

    rename = commands | dict(
        effectiveAt=at(11), endAt=at(12), publicReason="设备保养改期"
    )
    conflict = post(client, url + "/reschedule", rename, "conflict")
    assert conflict.status_code == 409 and conflict.json()["code"] == "PLAN_CONFLICT"
    assert client.get(url, headers=headers("M3")).json() == original.json()
    revised = post(
        client,
        url + "/reschedule",
        rename | dict(effectiveAt=at(12), endAt=at(13)),
        "revised",
    )
    assert revised.status_code == 200 and revised.json()["revision"] == 2
    assert revised.json()["effectiveAt"] == at(12)
    start = commands | dict(delegation=worker, expectedRevision=2)
    assert post(client, url + "/start", start, "too-early").status_code == 409
    clock = day.replace(hour=12)
    current = post(client, url + "/start", start, "opened")
    assert current.status_code == 200
    assert current.json()["plannedEndAt"] == at(13)
    assert current.json()["startedAt"] == at(12) and current.json()["endAt"] is None
    assert post(client, url + "/start", start, "opened").json() == current.json()
    assert claim(client, "during", start=14, end=15).status_code == 409
    clock = day.replace(hour=13)

    def available_after_cutoff():
        return client.get(
            "/api/v1/d/availability",
            params=dict(roomId="101", seatId="10101", startAt=at(14), endAt=at(15)),
            headers=bearer(client.student_identity[1]),
        ).json()["available"]

    assert not available_after_cutoff()
    assert claim(client, "overrun", start=14, end=15).status_code == 409
    assert post(client, url + "/reschedule", rename, "stale").status_code == 409
    cleared = post(
        client,
        url + "/release",
        commands | dict(expectedRevision=3, releasedAt=at(13), recoveryRef="safe"),
        "safe",
    )
    assert cleared.status_code == 200 and cleared.json()["status"] == "RELEASED"
    assert cleared.json()["plannedEndAt"] == at(13)
    assert available_after_cutoff()
    assert claim(client, "after", start=14, end=15).status_code == 201


@pytest.mark.parametrize("whole_room", [False, True])
def test_planned_work_start_preserves_later_booking(live, monkeypatch, whole_room):
    client, path, safety = live
    start = datetime.fromisoformat("2030-01-01T09:00:00+08:00")
    clock = start - timedelta(hours=12)
    for module in (occupancy_api, restrictions):
        monkeypatch.setattr(module, "now", lambda: clock)
    room, seat = ("202", "20201") if whole_room else ("101", "10101")
    actor = safety["actorId"]
    token = login(client, "repair", "blocked-worker")
    control = dict(
        actorId=actor,
        authorizationRef=reference(token, "M3", actor, "M3_RESOURCE_CONTROL", room),
    )
    body = stop(control, "later-occupied", seat) | dict(
        roomId=room,
        kind="PLANNED_STOP",
        effectiveAt=start.isoformat(),
        endAt=(start + timedelta(hours=1)).isoformat(),
    )
    original = post(client, STOP, body, "later-occupied")
    assert original.status_code == 201
    if whole_room:
        reviewer = provision_staff(
            path, "reviewer", "fixture-password", "reviewer@example.test", "Reviewer"
        )
        admin = login(client, "admin", "whole-room-admin")
        grant = mutate(
            client,
            "PUT",
            "/api/v1/d/grants/reviewer",
            dict(
                subjectId=reviewer,
                roomIds=[room],
                permissions=["M2_APPROVE_L2"],
                expectedVersion=0,
                reason="whole room review",
            ),
            "grant-reviewer",
            admin,
        )
        assert grant.status_code == 200
        approver = login(client, "reviewer", "review-rooms")
        later = send(
            client,
            payload((reviewer, approver), "later-booking", seat, 10, 11, whole=True),
            "later-booking",
        )
    else:
        later = claim(client, "later-booking", seat, start=10, end=11)
    assert later.status_code == 201, later.json()
    url = STOP + "/" + original.json()["restrictionId"]
    clock = start
    result = post(
        client,
        url + "/start",
        dict(
            source=body["source"],
            expectedRevision=1,
            delegation=dict(
                actorId=safety["actorId"],
                authorizationRef=reference(token, "M3", actor, "M3_WORK", room),
            ),
        ),
        "start-conflict",
    )
    assert result.status_code == 409 and result.json()["code"] == "PLAN_CONFLICT"
    assert client.get(url, headers=headers("M3")).json() == original.json()
    assert (
        client.get(
            ROOT + "/claims/" + later.json()["claimId"],
            headers=headers("M2" if whole_room else "M1"),
        ).json()["status"]
        == "ESTABLISHED"
    )
    receipt = client.get(
        ROOT + "/operations/start-conflict", headers=headers("M3")
    ).json()
    assert receipt["status"] == "FAILED" and receipt["error"]["code"] == "PLAN_CONFLICT"
