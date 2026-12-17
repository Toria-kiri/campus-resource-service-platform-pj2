"""Real loopback services with separate disposable SQLite databases."""

import json
import secrets
import sqlite3
import time
from contextlib import closing
from datetime import datetime

from backend.modules.m1.migrate import transaction
from tests.course_demo import M1, D, approve, bearer, checked, lab, write
from tests.demo_clock import PATH, ZONE, DemoClock


def test_clock_lab(tmp_path):
    clock = DemoClock()
    with lab(tmp_path, secrets.token_urlsafe(16), clock=clock) as (clients, tokens):
        d, m1 = clients["d"], clients["m1"]
        first = checked(d.get(PATH))
        assert (
            first["now"]
            == datetime.now(ZONE)
            .replace(hour=8, minute=0, second=0, microsecond=0)
            .isoformat()
        )
        assert not first["running"] and "events" not in first
        with closing(sqlite3.connect(tmp_path / "d.sqlite3")) as db:
            audit = db.execute("SELECT record FROM d_audit_events").fetchall()
        assert audit
        for (record,) in audit:
            event = json.loads(record)
            for field in ("occurredAt", "recordedAt"):
                assert datetime.fromisoformat(event[field]) == datetime.fromisoformat(
                    first["now"]
                )
        headers = {"X-Demo-Key": clock.secret}
        assert (
            d.post(
                PATH, headers=headers, json={"action": "reset", "revision": 0}
            ).status_code
            == 422
        )
        assert (
            d.post(
                PATH,
                headers=headers,
                json={"action": "run", "round": "old", "revision": 0},
            ).status_code
            == 409
        )
        assert (
            d.post(
                PATH, json={"action": "run"}, headers=bearer(tokens["manager"])
            ).status_code
            == 403
        )
        assert d.get(PATH, headers={"X-Demo-Key": "wrong"}).status_code == 403
        day = first["now"][:10]

        def change(action="jump", status=200, **kwargs):
            rev = checked(d.get(PATH))["revision"]
            return checked(
                d.post(
                    PATH,
                    json=dict(action=action, revision=rev) | kwargs,
                    headers=headers,
                ),
                status,
            )

        def at(t):
            return change(target=f"{day}T{t}")

        change(target=f"{day}T07:00", status=422)
        change("run")
        time.sleep(1.1)
        assert change("pause")["now"] > first["now"]
        change("run", revision=0, status=409)
        student = tokens["learner"]
        root = M1 + "/reservations"

        def reserve(hour):
            return checked(
                write(
                    m1,
                    root,
                    student,
                    f"seat-{hour}",
                    dict(
                        roomId="101",
                        seatId="10115",
                        startAt=f"{day}T{hour:02}:00:00+08:00",
                        endAt=f"{day}T{hour + 1:02}:00:00+08:00",
                    ),
                ),
                201,
            )

        def code():
            return checked(
                d.get(D + "/rooms/101/check-in-code", headers=bearer(tokens["manager"]))
            )

        def eligibility():
            return checked(m1.get(M1 + "/eligibility", headers=bearer(student)))

        booking = reserve(9)
        assert not at("08:44:59")["events"]
        assert change("advance", seconds=1)["events"][0]["kind"] == "BEFORE_START"
        assert at("09:10")["events"][0]["kind"] == "UNCHECKED_REMINDER"
        at("09:14:59")
        with transaction(tmp_path / "m1.sqlite3") as db:
            before = db.execute(
                "SELECT updated FROM m1_background_events WHERE kind='BEFORE_START'"
            ).fetchone()
            assert before["updated"].startswith(day + "T08:45:00")

        today = code()
        detail = root + "/" + booking["reservationId"]
        checked(
            write(
                m1,
                detail + "/check-in",
                student,
                "check",
                dict(expectedVersion=booking["version"], code=today["code"]),
            )
        )
        assert at("10:00")["bookings"][0]["status"] == "COMPLETED"
        for hour in range(11, 15):
            reserve(hour)
        for hour in range(11, 14):
            state = at(f"{hour}:15")
            assert eligibility()["violationCount"] == hour - 10
        assert [b["status"] for b in state["bookings"]] == [
            "COMPLETED",
            "NO_SHOW",
            "NO_SHOW",
            "NO_SHOW",
            "SYSTEM_CANCELLED",
        ]
        assert not eligibility()["canCreate"]
        assert len(change("refresh")["events"]) == 6
        change("month")
        assert eligibility()["canCreate"] and eligibility()["violationCount"] == 0
        assert code()["expiresAt"] != today["expiresAt"]
        url, body = approve(clients["m2"], tokens)
        change(target=body["endAt"][:19])
        assert (
            checked(clients["m2"].get(url, headers=bearer(student)))["status"]
            == "COMPLETED"
        )
    (tmp_path / "unused").mkdir()
    with lab(tmp_path / "unused", secrets.token_urlsafe(16)) as (clients, _):
        assert clients["d"].get(PATH).status_code == 404
