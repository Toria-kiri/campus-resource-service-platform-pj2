"""M3-T42: a late release receipt cannot close a new repair round."""

import secrets
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from threading import Event

import httpx

from backend.modules.m1 import reservations
from tests.course_demo import M1, D, checked, lab
from tests.test_m2_http import bearer, eventually, write


def test_new_hazard_supersedes_late_d_release(tmp_path, monkeypatch):
    with lab(tmp_path, secrets.token_urlsafe(16)) as (clients, tokens):
        d, m1, m3 = (clients[name] for name in ("d", "m1", "m3"))
        root = "/api/v1/m3/work-orders"
        order = checked(
            write(
                m3,
                root,
                tokens["learner"],
                "report",
                dict(
                    roomId="101",
                    seatId="10115",
                    category="ELECTRICAL",
                    title="座位插座破损",
                    description="座位插座外壳损坏，需要断电检修。",
                    suspectedSafetyIssue=True,
                ),
            ),
            201,
        )
        detail = root + "/" + order["workOrderId"]
        reader = bearer(tokens["reviewer"])

        def read():
            return m3.get(detail, headers=reader)

        def action(order, actor, route, key=None, **body):
            return write(
                m3,
                detail + "/" + route,
                tokens[actor],
                key or route,
                dict(expectedVersion=order["version"], **body),
            )

        def stop(order, key, reason):
            return action(
                order,
                "repair",
                "resource-impact",
                key,
                impact="EMERGENCY_STOP",
                scope="SEAT",
                seatId="10115",
                publicReason=reason,
            )

        worker = checked(d.get(D + "/context", headers=bearer(tokens["technician"])))[
            "userId"
        ]
        order = checked(
            action(
                order,
                "dispatcher",
                "assessment",
                valid=True,
                urgency="URGENT",
                reason="现场核实",
            )
        )
        order = checked(stop(order, "first-stop", "插座外壳破损"))
        resource_root = "/service/v1/d/restrictions"
        old_restriction = order["resourceSync"][0]["restrictionId"]
        order = checked(
            action(
                order, "dispatcher", "assignments", workerId=worker, reason="现场检修"
            )
        )
        order = checked(action(order, "technician", "start"))
        order = checked(
            action(order, "technician", "finish", result="更换插座外壳并检查固定件")
        )
        order = checked(
            action(order, "reviewer", "acceptance", round=1, decision="PASS")
        )
        first_acceptance = order["acceptances"][0]

        real_send = httpx.Client.send
        release_committed = Event()
        old_lookup_blocked = Event()
        return_old_receipt = Event()
        allow_new_lookup = Event()
        old_release_key = None
        new_create = {}

        def send(client, request, **kwargs):
            nonlocal old_release_key
            if (
                request.url.host != d.base_url.host
                or request.url.port != d.base_url.port
            ):
                return real_send(client, request, **kwargs)
            if (
                request.method == "POST"
                and request.url.path
                == resource_root + "/" + old_restriction + "/release"
            ):
                old_release_key = request.headers["Idempotency-Key"]
                response = real_send(client, request, **kwargs)
                release_committed.set()
                if not return_old_receipt.wait(20):
                    raise httpx.ReadTimeout("delayed release receipt", request=request)
                return response
            if (
                request.method == "GET"
                and request.url.path
                == "/service/v1/d/operations/" + str(old_release_key)
                and not return_old_receipt.is_set()
            ):
                # Background reconciliation must also lose the old receipt until
                # the new restriction has been confirmed.
                old_lookup_blocked.set()
                raise httpx.ReadTimeout(
                    "old release not yet reconciled", request=request
                )
            if request.method == "POST" and request.url.path == resource_root:
                response = real_send(client, request, **kwargs)
                new_create[request.headers["Idempotency-Key"]] = response
                raise httpx.ReadTimeout("lost new restriction receipt", request=request)
            if not allow_new_lookup.is_set() and any(
                request.url.path == "/service/v1/d/operations/" + key
                for key in new_create
            ):
                raise httpx.ReadTimeout(
                    "new restriction not yet reconciled", request=request
                )
            return real_send(client, request, **kwargs)

        def recover():
            with httpx.Client(
                base_url=m3.base_url, timeout=23, trust_env=False
            ) as client:
                return write(
                    client,
                    detail + "/recovery",
                    tokens["repair"],
                    "old-release",
                    dict(expectedVersion=order["version"], reason="首次现场安全确认"),
                )

        start = (datetime.now(reservations.CAMPUS) + timedelta(days=1)).replace(
            hour=10,
            minute=0,
            second=0,
            microsecond=0,
        )

        def available():
            return checked(
                m1.get(
                    M1 + "/availability",
                    headers=bearer(tokens["learner"]),
                    params=dict(
                        roomId="101",
                        seatId="10115",
                        startAt=start.isoformat(),
                        endAt=(start + timedelta(hours=1)).isoformat(),
                    ),
                )
            )["available"]

        assert not available()
        monkeypatch.setattr(httpx.Client, "send", send)
        with ThreadPoolExecutor(max_workers=1) as executor:
            recovery = executor.submit(recover)
            try:
                assert release_committed.wait(8), "D 未收到解除请求"
                assert old_lookup_blocked.wait(8), "M3 未查询原解除结果"
                old_operation = "/api/v1/m3/operations/old-release"

                def release_progress():
                    return m3.get(old_operation, headers=bearer(tokens["repair"]))

                # The blocked read signals transport progress. Wait for its outcome
                # to be saved before taking the version used by the next write.
                eventually(release_progress, "RESULT_UNKNOWN")
                releasing = checked(read())
                assert releasing["status"] == "PENDING_ACCEPTANCE"
                assert releasing["resourceSync"][0]["status"] == "RELEASE_PENDING"

                new_stop = stop(releasing, "new-stop", "复查发现插座线路绝缘破损")
                assert checked(new_stop, 202)["status"] == "RESULT_UNKNOWN"
                assert len(new_create) == 1
                new_restriction = checked(next(iter(new_create.values())), 201)
                waiting = checked(read())
                assert (
                    waiting["status"] == "PENDING_ACCEPTANCE" and waiting["round"] == 1
                )
                assert waiting["resourceSync"][1]["status"] == "CREATE_PENDING"
                assert waiting["acceptances"] == [first_acceptance]
                assert (
                    action(waiting, "learner", "evaluation", score=5).status_code == 409
                )
                assert not available()

                assert checked(release_progress())["status"] == "FAILED"
                allow_new_lookup.set()
                reopened = eventually(read, "IN_PROGRESS")
                assert reopened["round"] == 2 and reopened["phase"] == "REPAIR"
                assert reopened["acceptances"] == [first_acceptance]
                assert (
                    reopened["resourceSync"][1]["restrictionId"]
                    == new_restriction["restrictionId"]
                )
            finally:
                return_old_receipt.set()
            assert recovery.result(timeout=10).status_code == 409

        current = checked(read())
        assert current["status"] == "IN_PROGRESS" and current["round"] == 2
        assert [source["status"] for source in current["resourceSync"]] == [
            "RELEASED",
            "ACTIVE",
        ]
        assert current["acceptances"] == [first_acceptance]
        assert not available()
        result = checked(
            action(
                current, "technician", "progress", content="已断电检查新发现的破损线路"
            )
        )
        assert result["status"] == "IN_PROGRESS" and result["round"] == 2
