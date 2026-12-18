"""Recover a real D start or release after the M3 process is replaced."""

import multiprocessing
import os
import secrets
import socket
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from threading import Event

import httpx
import uvicorn
from fastapi import FastAPI, Request, Response

from backend.modules.m3.main import app as m3_app
from tests.course_demo import M1, D, checked, lab
from tests.demo_clock import DemoClock
from tests.test_m2_http import bearer, eventually, network, write


def serve_m3(port_sender):
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port_sender.send(listener.getsockname()[1])
        port_sender.close()
        server = uvicorn.Server(
            uvicorn.Config(m3_app, log_level="error", access_log=False)
        )
        server.run(sockets=[listener])


@contextmanager
def m3_process():
    context = multiprocessing.get_context("spawn")
    receive, send = context.Pipe(duplex=False)
    process = context.Process(target=serve_m3, args=(send,))
    process.start()
    send.close()
    try:
        with receive:
            assert receive.poll(20), "M3 未报告监听端口"
            url = f"http://127.0.0.1:{receive.recv()}"
        with httpx.Client(base_url=url, timeout=6, trust_env=False) as client:
            deadline = time.monotonic() + 15
            while True:
                assert process.is_alive() and time.monotonic() < deadline, "M3 未启动"
                try:
                    checked(client.get("/health", timeout=1))
                except httpx.TransportError:
                    time.sleep(0.05)
                    continue
                break
            yield client, process.pid
    finally:
        if process.is_alive():
            process.terminate()
        process.join(timeout=10)
        if process.is_alive():
            process.kill()
            process.join(timeout=5)
        assert not process.is_alive(), "M3 进程未退出"
        process.close()


def test_lost_release_recovers_after_m3_process_restart(tmp_path, monkeypatch):
    with lab(tmp_path, secrets.token_urlsafe(16), start_m3=False) as (clients, tokens):
        d, m1 = clients["d"], clients["m1"]
        resource = "/service/v1/d/restrictions"
        operations = "/service/v1/d/operations/"
        learner = tokens["learner"]
        service = bearer(os.environ["M3_D_SERVICE_TOKEN"])
        allow_receipt = Event()
        blocked_lookup = Event()
        release_key = None
        release_responses = []
        recovered_keys = []
        proxy = FastAPI()

        @proxy.api_route("/{path:path}", methods=["GET", "POST", "PUT"])
        async def forward(request: Request):
            nonlocal release_key
            path = request.url.path
            releasing = (
                request.method == "POST"
                and path.startswith(resource)
                and path.endswith("/release")
            )
            if releasing:
                release_key = request.headers["Idempotency-Key"]
            checking_release = (
                request.method == "GET"
                and release_key is not None
                and path == operations + release_key
            )
            if checking_release and not allow_receipt.is_set():
                blocked_lookup.set()
                return Response(status_code=503)
            headers = {
                name: value
                for name, value in request.headers.items()
                if name not in {"host", "connection", "content-length"}
            }
            async with httpx.AsyncClient(
                base_url=d.base_url, timeout=4, trust_env=False
            ) as client:
                reply = await client.request(
                    request.method,
                    path,
                    params=request.query_params,
                    headers=headers,
                    content=await request.body(),
                )
            if releasing:
                release_responses.append((request.headers["Idempotency-Key"], reply))
                if not allow_receipt.is_set():
                    return Response(status_code=503)
            if checking_release and reply.status_code == 200:
                recovered_keys.append(release_key)
            return Response(
                content=reply.content,
                status_code=reply.status_code,
                media_type=reply.headers.get("Content-Type"),
            )

        campus_time = timezone(timedelta(hours=8))
        start = datetime.now(campus_time).date() + timedelta(days=1)
        slot = dict(
            roomId="101",
            seatId="10115",
            startAt=f"{start}T10:00:00+08:00",
            endAt=f"{start}T11:00:00+08:00",
        )

        def available():
            return checked(
                m1.get(M1 + "/availability", params=slot, headers=bearer(learner))
            )["available"]

        worker = checked(d.get(D + "/context", headers=bearer(tokens["technician"])))[
            "userId"
        ]
        with network(proxy) as link:
            monkeypatch.setenv("M3_D_BASE_URL", str(link.base_url).rstrip("/"))
            with m3_process() as (m3, first_pid):
                report = dict(
                    roomId=slot["roomId"],
                    seatId=slot["seatId"],
                    category="ELECTRICAL",
                    title="教室座位电源异常",
                    description="座位电源面板损坏，需要断电维修。",
                    suspectedSafetyIssue=True,
                )
                root = "/api/v1/m3/work-orders"
                order = checked(write(m3, root, learner, "report", report), 201)
                detail = root + "/" + order["workOrderId"]

                def action(actor, route, **body):
                    return checked(
                        write(
                            m3,
                            detail + "/" + route,
                            tokens[actor],
                            route,
                            dict(expectedVersion=order["version"], **body),
                        )
                    )

                assert available()
                order = action(
                    "dispatcher",
                    "assessment",
                    valid=True,
                    urgency="URGENT",
                    reason="现场核实",
                )
                order = action(
                    "repair",
                    "resource-impact",
                    impact="EMERGENCY_STOP",
                    scope="SEAT",
                    seatId=slot["seatId"],
                    publicReason="座位电源维修",
                )
                restriction = order["resourceSync"][0]
                assert not available()
                order = action(
                    "dispatcher", "assignments", workerId=worker, reason="现场检修"
                )
                order = action("technician", "start")
                order = action(
                    "technician", "finish", result="已更换面板并检查线路绝缘"
                )
                order = action("reviewer", "acceptance", round=1, decision="PASS")
                acceptance = order["acceptances"][0]
                recovery = dict(
                    expectedVersion=order["version"], reason="复核通过，可以供电"
                )
                route = detail + "/recovery"
                reply = write(m3, route, tokens["repair"], "recover", recovery)
                assert checked(reply, 202)["status"] == "RESULT_UNKNOWN"
                progress_url = reply.headers["Location"]
                pending = checked(m3.get(detail, headers=bearer(learner)))
                assert pending["status"] == "PENDING_ACCEPTANCE"
                assert pending["resourceSync"][0]["status"] == "RELEASE_PENDING"
                assert pending["acceptances"] == [acceptance]

                assert len(release_responses) == 1
                d_key, released = release_responses[0]
                fact = checked(released)
                assert fact["restrictionId"] == restriction["restrictionId"]
                assert fact["status"] == "RELEASED" and available()
                d_receipt = checked(d.get(operations + d_key, headers=service))
                assert d_receipt["status"] == "SUCCEEDED"
                assert d_receipt["resultId"] == restriction["restrictionId"]
                assert blocked_lookup.wait(8), "M3 未尝试核实丢失的解除回执"

            with m3_process() as (m3, second_pid):
                assert first_pid != second_pid
                persisted = checked(m3.get(detail, headers=bearer(learner)))
                assert persisted["status"] == "PENDING_ACCEPTANCE"
                assert checked(m3.get(progress_url, headers=bearer(tokens["repair"])))[
                    "status"
                ] in {
                    "IN_FLIGHT",
                    "RESULT_UNKNOWN",
                }

                allow_receipt.set()
                completed = eventually(
                    lambda: m3.get(detail, headers=bearer(learner)), "COMPLETED"
                )
                assert completed["resourceSync"][0]["status"] == "RELEASED"
                assert completed["acceptances"] == [acceptance]
                assert completed["round"] == 1
                receipt = checked(
                    m3.get(progress_url, headers=bearer(tokens["repair"]))
                )
                assert receipt["status"] == "SUCCEEDED"
                assert recovered_keys and set(recovered_keys) == {d_key}
                assert len(release_responses) == 1
                assert (
                    checked(write(m3, route, tokens["repair"], "recover", recovery))
                    == completed
                )
                assert available()


def test_lost_planned_start_recovers_after_restart_and_midnight(tmp_path, monkeypatch):
    monkeypatch.setenv("M3_P1_PLANNED_WORK", "1")
    clock = DemoClock()
    window_day = clock.now().date() + timedelta(days=1)
    next_day = window_day + timedelta(days=1)
    with lab(tmp_path, secrets.token_urlsafe(16), clock=clock, start_m3=False) as (
        clients,
        tokens,
    ):
        d, m1 = clients["d"], clients["m1"]
        student = bearer(tokens["learner"])
        technician = bearer(tokens["technician"])
        worker = checked(d.get(D + "/context", headers=technician))["userId"]
        root = "/api/v1/m3/work-orders"
        restriction_root = "/service/v1/d/restrictions"
        service = bearer(os.environ["M3_D_SERVICE_TOKEN"])
        start_receipts = []
        allow_receipt = Event()
        proxy = FastAPI()

        @proxy.api_route("/{path:path}", methods=["GET", "POST", "PUT"])
        async def forward(request: Request):
            async with httpx.AsyncClient(
                base_url=d.base_url, timeout=4, trust_env=False
            ) as client:
                reply = await client.request(
                    request.method,
                    request.url.path,
                    params=request.query_params,
                    headers={
                        key: value
                        for key, value in request.headers.items()
                        if key not in {"host", "connection", "content-length"}
                    },
                    content=await request.body(),
                )
            if request.method == "POST" and request.url.path.endswith("/start"):
                start_receipts.append((request.headers["Idempotency-Key"], reply))
                if not allow_receipt.is_set():
                    return Response(status_code=503)
            return Response(
                content=reply.content,
                status_code=reply.status_code,
                media_type=reply.headers.get("Content-Type"),
            )

        def jump(target):
            with clock.lock:
                clock.change(
                    dict(action="jump", target=target, revision=clock.revision)
                )

        position = dict(roomId="101", seatId="10115")
        slot = dict(
            **position,
            startAt=f"{next_day}T10:00:00+08:00",
            endAt=f"{next_day}T11:00:00+08:00",
        )

        def available():
            return checked(m1.get(M1 + "/availability", params=slot, headers=student))[
                "available"
            ]

        initial_start = f"{window_day}T22:00:00+08:00"
        initial_end = f"{window_day}T23:00:00+08:00"
        with network(proxy) as link:
            monkeypatch.setenv("M3_D_BASE_URL", str(link.base_url).rstrip("/"))
            with m3_process() as (m3, first_pid):
                order = checked(
                    write(
                        m3,
                        root,
                        tokens["learner"],
                        "report",
                        dict(
                            **position,
                            category="ELECTRICAL",
                            title="晚间计划更换电源面板",
                            description="可正常使用，预定窗口内更换电源面板。",
                            suspectedSafetyIssue=False,
                        ),
                    ),
                    201,
                )
                detail = root + "/" + order["workOrderId"]

                def action(actor, route, **body):
                    return write(
                        m3,
                        detail + "/" + route,
                        tokens[actor],
                        route,
                        dict(expectedVersion=order["version"], **body),
                    )

                order = checked(
                    action(
                        "repair",
                        "resource-impact",
                        impact="PLANNED_STOP",
                        scope="SEAT",
                        seatId=position["seatId"],
                        plannedStartAt=initial_start,
                        plannedEndAt=initial_end,
                        publicReason="晚间计划更换电源面板",
                    )
                )
                order = checked(
                    action(
                        "dispatcher",
                        "assessment",
                        valid=True,
                        urgency="NORMAL",
                        reason="确认施工",
                    )
                )
                order = checked(
                    action(
                        "dispatcher",
                        "assignments",
                        workerId=worker,
                        reason="安排值班维修",
                    )
                )
                assert available()
                jump(f"{window_day}T22:00:00")
                launch = action("technician", "start")
                assert checked(launch, 202)["status"] == "RESULT_UNKNOWN"
                status_url = launch.headers["Location"]
                pending = checked(m3.get(detail, headers=student))
                assert pending["status"] == "ASSIGNED"
                original_key, original_reply = start_receipts[0]
                original = checked(original_reply)
                assert original["startedAt"] == initial_start
                assert original["plannedEndAt"] == initial_end
                assert original["endAt"] is None
                assert not available()

            jump(f"{next_day}T00:01:00")
            assert not available()
            assert (
                write(
                    m1, M1 + "/reservations", tokens["learner"], "new-slot", slot
                ).status_code
                == 409
            )
            with m3_process() as (m3, second_pid):
                assert second_pid != first_pid
                assert checked(m3.get(detail, headers=student))["status"] == "ASSIGNED"
                assert checked(m3.get(status_url, headers=technician))["status"] in {
                    "IN_FLIGHT",
                    "RESULT_UNKNOWN",
                }
                allow_receipt.set()
                eventually(lambda: m3.get(status_url, headers=technician), "SUCCEEDED")
                recovered = checked(m3.get(detail, headers=student))
                assert recovered["status"] == "IN_PROGRESS"
                assert recovered["resourceSync"][0]["plan"] == dict(
                    startAt=initial_start, endAt=initial_end, startedAt=initial_start
                )
                assert len(start_receipts) >= 2
                assert {key for key, _ in start_receipts} == {original_key}
                d_url = restriction_root + "/" + original["restrictionId"]
                assert checked(d.get(d_url, headers=service)) == original
                assert not available()
