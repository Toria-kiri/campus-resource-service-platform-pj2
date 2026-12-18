"""M3-T33: a real D success arriving late cannot restore a stopped reservation."""

import json
import os
import secrets
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from threading import Event

import httpx
import pytest

from backend.modules.m1 import reservations
from tests.course_demo import M1, M2, application_body, checked, lab
from tests.test_m2_http import bearer, eventually, write


@pytest.mark.parametrize("module", ["M1", "M2"])
def test_emergency_stop_supersedes_late_confirmation(tmp_path, monkeypatch, module):
    with lab(tmp_path, secrets.token_urlsafe(16)) as (clients, tokens):
        d, m1, m2, m3 = (clients[name] for name in ("d", "m1", "m2", "m3"))
        learner = tokens["learner"]
        student = bearer(learner)
        service_root = "/service/v1/d"
        d_service = bearer(os.environ["M3_D_SERVICE_TOKEN"])
        claim_service = bearer(os.environ[module + "_D_SERVICE_TOKEN"])
        application = application_body()
        start = datetime.fromisoformat(application["startAt"])
        seat = dict(
            roomId=application["roomId"],
            seatId="20215",
            startAt=start.isoformat(),
            endAt=(start + timedelta(hours=1)).isoformat(),
        )
        monkeypatch.setattr(reservations, "now", lambda: start - timedelta(hours=1))

        created = Event()
        return_receipt = Event()
        claims = []
        send = httpx.Client.send

        def delay(client, request, **kwargs):
            if (
                request.method == "POST"
                and request.url.port == d.base_url.port
                and request.url.path == service_root + "/claims"
                and json.loads(request.content)["source"]["module"] == module
            ):
                response = send(client, request, **kwargs)
                claims.append(response)
                created.set()
                if not return_receipt.wait(45):
                    raise httpx.ReadTimeout("held D confirmation", request=request)
                return response
            return send(client, request, **kwargs)

        monkeypatch.setattr(httpx.Client, "send", delay)

        def book(client):
            return write(client, M1 + "/reservations", learner, "inflight", seat)

        root = "/api/v1/m3/work-orders"
        report = dict(
            roomId=seat["roomId"],
            category="ELECTRICAL",
            title="教室电源出现异常",
            description="现场发现供电设备异常发热，需要立即断电核实。",
            suspectedSafetyIssue=True,
        )
        order = checked(write(m3, root, learner, "report", report), 201)

        with (
            ThreadPoolExecutor(max_workers=1) as executor,
            httpx.Client(
                base_url=m1.base_url, timeout=55, trust_env=False
            ) as booking_client,
        ):
            try:
                if module == "M1":
                    pending_book = executor.submit(book, booking_client)
                    operation_url = M1 + "/operations/inflight"
                    operation_headers = student
                else:
                    application_root = M2 + "/applications"
                    value = checked(
                        write(m2, application_root, learner, "apply", application), 201
                    )
                    application_url = application_root + "/" + value["applicationId"]
                    decision_url = application_url + "/decisions"
                    for stage, actor in enumerate(("first", "final"), 1):
                        decision = write(
                            m2,
                            decision_url,
                            tokens[actor],
                            actor,
                            dict(
                                stage=stage,
                                decision="APPROVE",
                                expectedVersion=value["version"],
                            ),
                        )
                        value = checked(decision, 200 if stage == 1 else 202)
                    operation_url = decision.headers["Location"]
                    operation_headers = bearer(tokens["final"])

                def read_operation():
                    return clients[module.lower()].get(
                        operation_url, headers=operation_headers
                    )

                assert created.wait(12), f"D 未建立 {module} 占用"
                claim = checked(claims[0], 201)
                claim_url = service_root + "/claims/" + claim["claimId"]
                assert (
                    checked(d.get(claim_url, headers=claim_service))["status"]
                    == "ESTABLISHED"
                )
                assert checked(read_operation())["status"] == "IN_FLIGHT"
                if module == "M2":
                    assert (
                        checked(m2.get(application_url, headers=student))["status"]
                        == "CONFIRMING"
                    )

                order_url = root + "/" + order["workOrderId"]
                with httpx.Client(
                    base_url=m3.base_url, timeout=16, trust_env=False
                ) as repair:
                    stop = write(
                        repair,
                        order_url + "/resource-impact",
                        tokens["repair"],
                        "stop",
                        dict(
                            expectedVersion=order["version"],
                            impact="EMERGENCY_STOP",
                            scope="ROOM",
                            publicReason="电气安全核查",
                        ),
                    )
                if stop.status_code == 202:
                    eventually(
                        lambda: m3.get(
                            stop.headers["Location"], headers=bearer(tokens["repair"])
                        ),
                        "SUCCEEDED",
                    )
                    stopped = checked(m3.get(order_url, headers=student))
                else:
                    stopped = checked(stop)
                assert stopped["status"] == "SUBMITTED"
                restriction = stopped["resourceSync"][0]
                assert restriction["status"] == "ACTIVE"
                progress_url = (
                    service_root + "/coordination/" + restriction["coordinationId"]
                )

                def coordination():
                    state = checked(d.get(progress_url, headers=d_service))
                    assert state["restrictionId"] == restriction["restrictionId"]
                    return {receipt["module"]: receipt for receipt in state["receipts"]}

                deadline = time.monotonic() + 12
                while module not in coordination():
                    assert time.monotonic() < deadline, f"{module} 停用通知未受理"
                    time.sleep(0.05)
                assert (
                    checked(m1.get(M1 + "/availability", headers=student, params=seat))[
                        "available"
                    ]
                    is False
                )
            finally:
                return_receipt.set()

            if module == "M1":
                assert pending_book.result(timeout=10).status_code in (202, 409)
            failed = eventually(read_operation, "FAILED")
            assert "resultId" not in failed
            if module == "M1":
                assert book(booking_client).status_code == 409
                assert not checked(m1.get(M1 + "/reservations/my", headers=student))[
                    "items"
                ]
                assert (
                    checked(m1.get(M1 + "/eligibility", headers=student))[
                        "violationCount"
                    ]
                    == 0
                )
            else:
                cancelled = eventually(
                    lambda: m2.get(application_url, headers=student), "SYSTEM_CANCELLED"
                )
                assert not cancelled.get("approvedAt")

            deadline = time.monotonic() + 12
            while coordination()[module]["status"] != "COMPLETED":
                assert time.monotonic() < deadline, f"{module} 停用清理未完成"
                time.sleep(0.05)
            released = checked(d.get(claim_url, headers=claim_service))
            assert released["status"] == "RELEASED"
            assert released["effectiveEndAt"] == claim["plannedStartAt"]
            assert checked(read_operation()) == failed
            assert (
                checked(m1.get(M1 + "/availability", headers=student, params=seat))[
                    "available"
                ]
                is False
            )
            assert len(claims) == 1
