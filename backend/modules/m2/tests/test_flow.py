"""Exercise M2 rules and persistence with controlled time and a D test double."""

import unittest
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from backend.modules.m2 import flow, jobs, rules, store
from database.migrate import MIGRATIONS, MigrationError


class AvailableDirectory:
    def allows(self, person, permission, room, *, event=None):
        return room == "101" and permission in person["permissions"]

    def room(self, room):
        return {
            "disabled": False,
            "archived": False,
            "purposes": ["WHOLE_ROOM"],
            "effectiveCapacity": 50,
            "openingWindows": [{"start": "07:00", "end": "22:00"}],
        }

    def availability(self, room, start, end):
        return {"available": True}

    def delegation(self, actor, permission, room):
        return {"actorId": actor, "authorizationRef": "fixture-scope"}


class M2FlowTest(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.db = Path(temporary.name) / "m2.sqlite3"
        self.assertTrue(store.migrate(self.db, MIGRATIONS))
        self.assertFalse(store.migrate(self.db, MIGRATIONS))
        self.clock = datetime(2026, 9, 1, 17, tzinfo=rules.CAMPUS)
        now = patch.object(rules, "now", side_effect=lambda: self.clock)
        now.start()
        self.addCleanup(now.stop)
        self.directory = AvailableDirectory()
        self.person = {"userId": "student", "permissions": ["M2_APPLY"]}
        self.l1 = {
            "userId": "reviewer-1",
            "permissions": ["M2_APPROVE_L1", "M2_APPROVE_L2"],
        }
        self.l2 = {"userId": "reviewer-2", "permissions": ["M2_APPROVE_L2"]}
        self.body = {
            "roomId": "101",
            "startAt": "2026-09-04T08:00:00+08:00",
            "endAt": "2026-09-04T10:00:00+08:00",
            "purpose": "学术讨论使用教室",
            "participantCount": 20,
        }

    def create(self, key="create"):
        return flow.create(self.db, self.directory, self.person, key, self.body)

    def decide(self, app, actor, *, stage=1, decision="APPROVE", key="decision"):
        return flow.decide(
            self.db,
            self.directory,
            actor,
            app["applicationId"],
            key,
            {
                "stage": stage,
                "expectedVersion": app["version"],
                "decision": decision,
                "comment": "" if decision == "APPROVE" else "理由明确",
            },
        )

    def confirming(self):
        pending = self.create()
        l2, _ = self.decide(pending, self.l1)
        confirming, request = self.decide(l2, self.l2, stage=2, key="final")
        self.assertEqual(confirming["status"], "CONFIRMING")
        self.assertEqual(request["operation_status"], "QUEUED")
        return confirming, request

    def claim(self, value):
        return {
            "claimId": "fixture-claim",
            "source": flow.source(value),
            "kind": "WHOLE_ROOM",
            "roomId": "101",
            "plannedStartAt": value["startAt"],
            "plannedEndAt": value["endAt"],
            "status": "ESTABLISHED",
            "revision": 1,
            "confirmedAt": self.clock.isoformat(),
        }

    def test_calendar_window_and_original_request_after_date_changes(self):
        app = self.create()
        self.assertEqual(app["status"], "PENDING_L1")
        self.assertEqual(app["finalizeBefore"], "2026-09-03T22:00:00+08:00")
        self.clock += timedelta(days=1)
        self.assertEqual(self.create()["applicationId"], app["applicationId"])
        with self.assertRaisesRegex(rules.RuleError, "第3至第7天"):
            self.create("new-request")
        with self.assertRaisesRegex(rules.RuleError, "不能更改"):
            flow.create(
                self.db,
                self.directory,
                self.person,
                "create",
                dict(self.body, participantCount=21),
            )

    def test_approval_isolation_expiry_and_withdraw(self):
        first = self.create()
        with self.assertRaises(rules.RuleError) as self_review:
            self.decide(first, {**self.l1, "userId": "student"})
        self.assertEqual(self_review.exception.status, 403)
        next_stage, _ = self.decide(first, self.l1)
        with self.assertRaises(rules.RuleError) as both:
            self.decide(next_stage, self.l1, stage=2, key="both")
        self.assertEqual(both.exception.status, 403)
        withdraw, _ = flow.withdraw(
            self.db,
            self.directory,
            self.person,
            next_stage["applicationId"],
            "withdraw",
            {"expectedVersion": next_stage["version"]},
        )
        self.assertEqual(withdraw["status"], "WITHDRAWN")
        self.assertEqual(self.queued_actions(), ["CREATE", "FIRST_REVIEW", "WITHDRAW"])
        pending = self.create("expires")
        self.clock = rules.local(pending["deadlineAt"])
        with self.assertRaisesRegex(rules.RuleError, "已经截止"):
            self.decide(pending, self.l1, key="expired")
        store.sweep(self.db, self.clock)
        with store.transaction(self.db) as db:
            self.assertEqual(
                store.get(db, pending["applicationId"])["status"], "EXPIRED"
            )

    def queued_actions(self):
        with store.transaction(self.db) as db:
            return [
                row[0]
                for row in db.execute(
                    """SELECT json_extract(payload, '$.action') FROM m2_mail_audit_outbox
                   WHERE endpoint='bound-audit' ORDER BY rowid"""
                )
            ]

    def test_audit_replay_and_revoked_withdrawal(self):
        value = self.create()
        self.create()
        self.assertEqual(self.queued_actions(), ["CREATE"])
        withdrawn, _ = flow.withdraw(
            self.db,
            self.directory,
            {**self.person, "permissions": []},
            value["applicationId"],
            "withdraw",
            {"expectedVersion": value["version"]},
        )
        self.assertEqual(withdrawn["status"], "WITHDRAWN")
        self.assertEqual(self.queued_actions(), ["CREATE"])

    def test_confirmed_both_sides_before_cutoff(self):
        value, operation = self.confirming()
        jobs.save_candidate(self.db, operation, value, self.claim(value))
        with store.transaction(self.db) as db:
            approved = store.get(db, value["applicationId"])
            self.assertEqual(approved["status"], "APPROVED")
            self.assertLess(
                rules.local(approved["approvedAt"]),
                rules.local(approved["finalizeBefore"]),
            )
            self.assertEqual(
                store.get_request(db, operation["request_id"])["operation_status"],
                "SUCCEEDED",
            )

    def test_late_confirmation_needs_resource_fence_before_expiry(self):
        value, operation = self.confirming()
        claim = self.claim(value)
        self.clock = rules.local(value["finalizeBefore"])
        jobs.save_candidate(self.db, operation, value, claim)
        with patch.object(jobs, "close", return_value=False) as close:
            jobs.advance_create(self.db, self.directory, operation, value, {})
            close.assert_called_once()
        with store.transaction(self.db) as db:
            self.assertEqual(
                store.get(db, value["applicationId"])["status"], "CONFIRMING"
            )
        with patch.object(jobs, "close", return_value=True):
            jobs.advance_create(self.db, self.directory, operation, value, {})
        with store.transaction(self.db) as db:
            finished = store.get(db, value["applicationId"])
            self.assertEqual(finished["status"], "EXPIRED")
            self.assertIsNone(finished["approvedAt"])
        self.assertEqual(
            self.queued_actions(), ["CREATE", "FIRST_REVIEW", "FINAL_REVIEW"]
        )

    def test_durable_candidate_cannot_publish_after_waiting_for_final_write(self):
        value, operation = self.confirming()
        cutoff = rules.local(value["finalizeBefore"])
        before = cutoff - timedelta(seconds=1)
        with patch.object(rules, "now", side_effect=[before, before, cutoff]):
            jobs.save_candidate(self.db, operation, value, self.claim(value))
        with store.transaction(self.db) as db:
            current = store.get(db, value["applicationId"])
            self.assertEqual(current["status"], "CONFIRMING")
            self.assertIsNone(current["approvedAt"])

    def test_d_unavailable_does_not_create_application(self):
        failure = rules.RuleError(503, "D_UNAVAILABLE", "暂时无法查询")
        with patch.object(self.directory, "availability", side_effect=failure):
            with self.assertRaises(rules.RuleError) as error:
                self.create()
        self.assertEqual(error.exception.status, 503)
        with store.transaction(self.db) as db:
            self.assertEqual(
                db.execute("SELECT count(*) FROM m2_applications").fetchone()[0], 0
            )

    def test_m2_migration_refuses_d_database(self):
        from database.migrate import migrate

        other = self.db.with_name("d.sqlite3")
        migrate(other)
        before = other.read_bytes()
        with self.assertRaises(MigrationError):
            store.migrate(other, MIGRATIONS)
        self.assertEqual(other.read_bytes(), before)
