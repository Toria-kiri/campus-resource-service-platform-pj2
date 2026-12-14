"""M2 loopback checks: real D identity and explicit resource contract substitutes."""

import socket
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import timedelta
from threading import Thread

import httpx
import pytest
import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from backend.modules.d.identity import provision_staff
from backend.modules.d.main import app as directory_app
from backend.modules.m2 import rules, store
from backend.modules.m2.main import app as approval_app
from backend.runtime.delegation import reference
from database.migrate import MIGRATIONS, migrate
from database.seed_demo import seed

D = "/api/v1/d"
M2 = "/api/v1/m2"
EVENTS = "/service/v1/m2/restriction-events"
D_CALLBACK = "synthetic-directory-callback"
PASSWORD = "synthetic-network-test-password"
ROOM = "202"


@contextmanager
def network(app, bound=None):
    with bound or socket.socket() as listener:
        if bound is None:
            listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
        server = uvicorn.Server(
            uvicorn.Config(app, log_level="error", access_log=False)
        )
        worker = Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        worker.start()
        try:
            limit = time.monotonic() + 10
            while not server.started:
                assert worker.is_alive() and time.monotonic() < limit, "服务未启动"
                time.sleep(0.02)
            with httpx.Client(
                base_url=f"http://127.0.0.1:{port}", timeout=5, trust_env=False
            ) as client:
                yield client
        finally:
            server.should_exit = True
            worker.join(timeout=10)
            assert not worker.is_alive(), "回环服务未停止"


def bearer(token):
    return {"Authorization": "Bearer " + token}


def write(client, path, token, key, body, method="POST"):
    return client.request(
        method,
        path,
        headers=(bearer(token) if token else {}) | {"Idempotency-Key": key},
        json=body,
    )


def login(client, account):
    response = write(
        client,
        D + "/sessions",
        "",
        account + "-login",
        {"account": account, "password": PASSWORD},
    )
    assert response.status_code == 200, response.text
    return response.json()["accessToken"]


def application_body():
    day = rules.now().date() + timedelta(days=3)
    return {
        "roomId": ROOM,
        "startAt": f"{day}T09:00:00+08:00",
        "endAt": f"{day}T10:30:00+08:00",
        "purpose": "课程整室预约回环验证",
        "participantCount": 12,
    }


def eventually(read, wanted):
    deadline = time.monotonic() + 8
    while True:
        response = read()
        assert response.status_code == 200, response.text
        result = response.json()
        if result["status"] == wanted:
            return result
        assert time.monotonic() < deadline, result
        time.sleep(0.04)


@pytest.fixture
def isolation(monkeypatch, tmp_path):
    d_path, m_path = tmp_path / "d.sqlite3", tmp_path / "m2.sqlite3"
    monkeypatch.setenv("CAMPUS_ENV", "test")
    monkeypatch.setenv("D_DB_PATH", str(d_path))
    monkeypatch.setenv("M2_DB_PATH", str(m_path))
    monkeypatch.setenv("M2_D_SERVICE_TOKEN", "synthetic-m2-to-d")
    monkeypatch.setenv("D_M2_SERVICE_TOKEN", D_CALLBACK)
    store.migrate(m_path, MIGRATIONS)
    return d_path


def test_real_directory_identity_rooms_and_resource_unavailability(
    isolation, monkeypatch
):
    migrate(isolation)
    seed(isolation)
    provision_staff(
        isolation,
        "network-admin",
        PASSWORD,
        "admin@example.test",
        "测试身份管理员",
        administrator=True,
    )

    async def directory_with_resource_outage(scope, receive, send):
        # Delegate login, authorization, and room data to the real D app.
        # Keep this regression intentional even after D06 is implemented.
        if scope["type"] == "http" and scope["path"] == D + "/availability":
            await JSONResponse({"code": "RESOURCE_UNAVAILABLE"}, status_code=503)(
                scope, receive, send
            )
            return
        await directory_app(scope, receive, send)

    with network(directory_with_resource_outage) as d:
        admin = login(d, "network-admin")
        account = write(
            d,
            D + "/accounts/students",
            "",
            "register",
            {
                "studentNumber": "network-student",
                "email": "student@example.test",
                "password": PASSWORD,
            },
        )
        assert account.status_code == 201, account.text
        uid = account.json()["userId"]
        student = login(d, "network-student")
        monkeypatch.setenv("D_BASE_URL", str(d.base_url))
        with network(approval_app) as m2:
            assert m2.get(M2 + "/rooms", headers=bearer(student)).status_code == 403
            grant = write(
                d,
                D + "/grants/m2-network",
                admin,
                "grant",
                {
                    "subjectId": uid,
                    "expectedVersion": 0,
                    "permissions": ["M2_APPLY"],
                    "roomIds": [ROOM],
                    "reason": "回环授权校验",
                },
                "PUT",
            )
            assert grant.status_code == 200, grant.text
            rooms = m2.get(M2 + "/rooms", headers=bearer(student))
            assert rooms.status_code == 200, rooms.text
            assert [room["roomId"] for room in rooms.json()["items"]] == [ROOM]
            building = rooms.json()["items"][0]["building"]
            filtered = m2.get(
                M2 + "/rooms", params={"building": building}, headers=bearer(student)
            )
            assert filtered.json()["items"] == rooms.json()["items"]
            body = application_body()
            availability = m2.get(
                M2 + "/availability",
                headers=bearer(student),
                params={key: body[key] for key in ("roomId", "startAt", "endAt")},
            )
            assert availability.status_code == 503, availability.text
            assert availability.json()["code"] == "D_UNAVAILABLE"
            create = write(m2, M2 + "/applications", student, "missing-resource", body)
            assert create.status_code == 503, create.text
            assert create.json()["code"] == "D_UNAVAILABLE"
            assert (
                m2.get(M2 + "/applications/my", headers=bearer(student)).json()["items"]
                == []
            )


@pytest.fixture
def resource_substitute():
    """Give M2 an HTTP protocol peer without adding any production D routes."""
    app = FastAPI()
    claims, operations, stops = {}, {}, {}
    flags = {"lose": False, "lookup": True}
    calls = {"create": [], "release": []}
    tokens = {
        "student": "M2_APPLY",
        "first": "M2_APPROVE_L1",
        "alternate": "M2_APPROVE_L1",
        "final": "M2_APPROVE_L2",
    }

    @app.get(D + "/context")
    def context(request: Request):
        actor = request.headers.get("Authorization", "").removeprefix("Bearer ")
        if actor not in tokens:
            return JSONResponse({}, status_code=401)
        return {"userId": actor, "permissions": [tokens[actor]], "roomScopes": [ROOM]}

    @app.get(D + "/rooms/{room}")
    def room(room: str):
        return {
            "roomId": room,
            "effectiveCapacity": 25,
            "disabled": False,
            "archived": False,
            "purposes": ["WHOLE_ROOM"],
            "openingWindows": [{"start": "07:00", "end": "22:00"}],
        }

    @app.get(D + "/availability")
    def availability(roomId: str, startAt: str, endAt: str):
        # Deliberately stale preflight exercises conflict arbitration at D07.
        return {
            "roomId": roomId,
            "seatId": None,
            "startAt": startAt,
            "endAt": endAt,
            "available": True,
            "segments": [],
        }

    @app.post("/service/v1/d/authorization-checks")
    def authorization(body: dict):
        actor = body["delegation"]["actorId"]
        return {
            "allowed": tokens.get(actor) == body["action"] and body["roomId"] == ROOM
        }

    @app.post("/service/v1/d/claims")
    def claim(body: dict, request: Request):
        key = request.headers["Idempotency-Key"]
        calls["create"].append(key)
        if key in operations:
            return JSONResponse(claims[operations[key]["resultId"]], status_code=201)
        assert body["delegation"]["actorId"] == "final"
        if any(
            rules.local(body["startAt"]) < rules.local(active["effectiveEndAt"])
            and rules.local(active["plannedStartAt"]) < rules.local(body["endAt"])
            for active in claims.values()
            if active["status"] == "ESTABLISHED"
        ):
            return JSONResponse({"code": "RESOURCE_CONFLICT"}, status_code=409)
        claim_id = "claim-" + key
        claims[claim_id] = {
            "claimId": claim_id,
            "source": body["source"],
            "kind": "WHOLE_ROOM",
            "roomId": body["roomId"],
            "plannedStartAt": body["startAt"],
            "plannedEndAt": body["endAt"],
            "effectiveEndAt": body["endAt"],
            "status": "ESTABLISHED",
            "revision": 1,
            "confirmedAt": rules.now().isoformat(),
        }
        operations[key] = {
            "requestId": key,
            "source": body["source"],
            "status": "SUCCEEDED",
            "resultId": claim_id,
        }
        if flags["lose"]:
            return JSONResponse({}, status_code=503)
        return JSONResponse(claims[claim_id], status_code=201)

    @app.get("/service/v1/d/operations/{key}")
    def operation(key: str):
        return (
            operations[key]
            if flags["lookup"] and key in operations
            else JSONResponse({}, status_code=404)
        )

    @app.get("/service/v1/d/claims/{claim_id}")
    def read_claim(claim_id: str):
        return claims[claim_id]

    @app.post("/service/v1/d/claims/{claim_id}/release")
    def release(claim_id: str, body: dict, request: Request):
        claim = claims[claim_id]
        assert body["source"] == claim["source"]
        assert body["expectedRevision"] == claim["revision"]
        calls["release"].append(request.headers["Idempotency-Key"])
        claim.update(
            revision=claim["revision"] + 1,
            effectiveEndAt=body["releaseFrom"],
            status="RELEASED",
        )
        return claim

    @app.get("/service/v1/d/restriction-events/{event_id}")
    def restriction(event_id: str):
        return stops[event_id]

    @app.post("/service/v1/d/{endpoint}")
    def outbox(endpoint: str):
        assert endpoint in {"notifications", "audit-events"}
        return JSONResponse({}, status_code=201)

    return app, flags, calls, stops


def advance_to_final(client, key):
    create = write(client, M2 + "/applications", "student", key, application_body())
    assert create.status_code == 201, create.text
    first = create.json()
    url = M2 + "/applications/" + first["applicationId"]
    approved = write(
        client,
        url + "/decisions",
        "first",
        key + "-first",
        {
            "stage": 1,
            "decision": "APPROVE",
            "expectedVersion": first["version"],
        },
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "PENDING_L2"
    final = write(
        client,
        url + "/decisions",
        "final",
        key + "-final",
        {
            "stage": 2,
            "decision": "APPROVE",
            "expectedVersion": approved.json()["version"],
        },
    )
    assert final.status_code == 202, final.text
    return url, final.headers["Location"]


def test_resource_conflict_response_loss_restart_and_withdraw(
    isolation, monkeypatch, resource_substitute
):
    app, flags, calls, _ = resource_substitute
    flags.update(lose=True, lookup=False)
    with network(app) as d:
        monkeypatch.setenv("D_BASE_URL", str(d.base_url))
        with network(approval_app) as m2:
            url, operation = advance_to_final(m2, "first")
            eventually(
                lambda: m2.get(operation, headers=bearer("final")), "RESULT_UNKNOWN"
            )
            assert (
                m2.get(url, headers=bearer("student")).json()["status"] == "CONFIRMING"
            )
        flags.update(lose=False, lookup=True)
        with network(approval_app) as m2:
            approved = eventually(
                lambda: m2.get(url, headers=bearer("student")), "APPROVED"
            )
            assert len(calls["create"]) == 1
            second, _ = advance_to_final(m2, "second")
            eventually(
                lambda: m2.get(second, headers=bearer("student")), "CONFLICT_FAILED"
            )
            withdrawn = write(
                m2,
                url + "/withdraw",
                "student",
                "withdraw-original",
                {
                    "expectedVersion": approved["version"],
                },
            )
            assert withdrawn.status_code == 202, withdrawn.text
            eventually(lambda: m2.get(url, headers=bearer("student")), "WITHDRAWN")
            assert len(calls["release"]) == 1


def test_room_stop_callback_and_replay_with_optional_contract_fields(
    isolation, monkeypatch, resource_substitute
):
    app, _, calls, stops = resource_substitute
    with network(app) as d:
        monkeypatch.setenv("D_BASE_URL", str(d.base_url))
        with network(approval_app) as m2:
            url, _ = advance_to_final(m2, "room-stop")
            approved = eventually(
                lambda: m2.get(url, headers=bearer("student")), "APPROVED"
            )
            event = {
                "eventId": "stop-1",
                "eventType": "ESTABLISHED",
                "restrictionId": "stop-record",
                "source": {
                    "module": "M3",
                    "businessId": "order",
                    "resourceKey": "impact",
                },
                "roomId": ROOM,
                "revision": 1,
                "effectiveAt": approved["startAt"],
                "endAt": None,
                "recordedAt": rules.now().isoformat(),
                "publicReason": "回环教室停用",
                "recipientModule": "M2",
                "coordinationId": "coordinate-stop",
            }
            normalized = event | {"scope": "ROOM", "seatId": None}
            stops[event["eventId"]] = normalized
            assert (
                write(m2, EVENTS, "student", "unauthorized", event).status_code == 401
            )
            accepted = write(m2, EVENTS, D_CALLBACK, "original-stop", event)
            assert accepted.status_code == 202, accepted.text
            receipt = accepted.headers["Location"]
            eventually(lambda: m2.get(receipt, headers=bearer(D_CALLBACK)), "COMPLETED")
            result = eventually(
                lambda: m2.get(url, headers=bearer("student")), "SYSTEM_CANCELLED"
            )
            assert result["cancelReason"] == event["publicReason"]
            assert (
                write(m2, EVENTS, D_CALLBACK, "original-stop", normalized).json()[
                    "status"
                ]
                == "COMPLETED"
            )
            assert (
                write(
                    m2,
                    EVENTS,
                    D_CALLBACK,
                    "original-stop",
                    normalized
                    | {
                        "publicReason": "篡改相同事件",
                    },
                ).status_code
                == 409
            )
            assert len(calls["release"]) == 1


def test_concurrent_first_review_accepts_one_version(
    isolation, monkeypatch, resource_substitute
):
    app, _, _, _ = resource_substitute
    with network(app) as d:
        monkeypatch.setenv("D_BASE_URL", str(d.base_url))
        with network(approval_app) as m2:
            created = write(
                m2, M2 + "/applications", "student", "one-review", application_body()
            )
            assert created.status_code == 201, created.text
            value = created.json()
            path = M2 + "/applications/" + value["applicationId"]

            def approve(actor):
                return write(
                    m2,
                    path + "/decisions",
                    actor,
                    actor + "-key",
                    {
                        "stage": 1,
                        "decision": "APPROVE",
                        "expectedVersion": value["version"],
                    },
                ).status_code

            with ThreadPoolExecutor(max_workers=2) as workers:
                results = sorted(workers.map(approve, ("first", "alternate")))
            assert results == [200, 409]
            current = m2.get(path, headers=bearer("student")).json()
            assert current["status"] == "PENDING_L2"
            assert len(current["approvalRecords"]) == 1


def test_real_d_serves_student_number_only_to_authorized_m2_reviewers(
    isolation, monkeypatch
):
    migrate(isolation)
    seed(isolation)
    monkeypatch.setenv("M3_D_SERVICE_TOKEN", "synthetic-m3-to-d")
    for account in ("number-admin", "number-reviewer", "number-auditor", "number-l2"):
        provision_staff(
            isolation,
            account,
            PASSWORD,
            account + "@example.test",
            account,
            administrator=account == "number-admin",
        )

    async def with_availability_fixture(scope, receive, send):
        # D identity, school number query and room data remain real.
        if scope["type"] == "http" and scope["path"] == D + "/availability":
            params = Request(scope).query_params
            await JSONResponse(
                {
                    "roomId": params["roomId"],
                    "seatId": None,
                    "available": True,
                    "startAt": params["startAt"],
                    "endAt": params["endAt"],
                    "segments": [],
                }
            )(scope, receive, send)
            return
        await directory_app(scope, receive, send)

    with network(with_availability_fixture) as d:
        admin = login(d, "number-admin")
        number = "2026-demo-applicant"
        applicant = write(
            d,
            D + "/accounts/students",
            "",
            "number-register",
            {
                "studentNumber": number,
                "email": "number-applicant@example.test",
                "password": PASSWORD,
            },
        )
        assert applicant.status_code == 201, applicant.text
        applicant_id = applicant.json()["userId"]
        student = login(d, number)
        reviewer = login(d, "number-reviewer")
        auditor = login(d, "number-auditor")
        second = login(d, "number-l2")

        def context(token):
            return d.get(D + "/context", headers=bearer(token)).json()

        reviewer_id = context(reviewer)["userId"]

        def grant(name, subject, permission, *, version=0, rooms=None):
            path = D + "/grants/number-" + name
            body = {
                "subjectId": subject,
                "expectedVersion": version,
                "permissions": [permission] if permission else [],
                "roomIds": rooms if rooms is not None else [ROOM],
                "reason": "隔离学号授权验收",
            }
            response = write(d, path, admin, f"{name}-{version}", body, "PUT")
            assert response.status_code == 200, response.text

        grant("student", applicant_id, "M2_APPLY")
        grant("reviewer", reviewer_id, "M2_APPROVE_L1")
        grant("audit", context(auditor)["userId"], "M2_AUDIT_READ")
        grant("stage2", context(second)["userId"], "M2_APPROVE_L2")

        action = "M2_APPROVE_L1"
        d49 = "/service/v1/d/applicant-student-numbers"
        service_token = "synthetic-m2-to-d"

        def lookup_for(target=applicant_id, room=ROOM, *, bind=True):
            proof = reference(
                reviewer,
                "M2",
                reviewer_id,
                action,
                room,
                applicant_id=target if bind else None,
            )
            return {
                "applicantId": target,
                "roomId": room,
                "action": action,
                "delegation": {"actorId": reviewer_id, "authorizationRef": proof},
            }

        def lookup(*items, token=service_token):
            return write(d, d49, token, "lookup-key", {"items": items})

        entry = lookup_for()
        found = lookup(entry, lookup_for("no-such-user"))
        assert found.status_code == 200, found.text
        assert found.headers["Cache-Control"] == "no-store"
        assert found.json() == {
            "items": [
                {"applicantId": applicant_id, "studentNumber": number},
                {"applicantId": "no-such-user", "studentNumber": None},
            ]
        }
        assert lookup(entry, token=student).status_code == 401
        assert lookup(entry, token="synthetic-m3-to-d").status_code == 403
        assert lookup(lookup_for(bind=False)).status_code == 403
        assert lookup(entry, entry | {"applicantId": "forged-user"}).status_code == 403
        assert lookup(lookup_for(room="203")).status_code == 403
        assert lookup(entry | {"action": "M2_APPLY"}).status_code == 422

        monkeypatch.setenv("D_BASE_URL", str(d.base_url))
        with network(approval_app) as m2:
            created = write(
                m2,
                M2 + "/applications",
                student,
                "number-application",
                application_body(),
            )
            assert created.status_code == 201, created.text
            value = created.json()
            assert "applicantStudentNumber" not in value
            detail = M2 + "/applications/" + value["applicationId"]
            tasks = M2 + "/approvals/tasks"

            def get(path, token):
                response = m2.get(path, headers=bearer(token))
                assert response.status_code == 200, response.text
                return response.json()

            review = get(tasks + "?stage=1", reviewer)["items"][0]
            assert review["applicantStudentNumber"] == number
            assert "applicantId" not in review
            for token in (student, auditor, second):
                assert "applicantStudentNumber" not in get(detail, token)
            assert (
                "applicantStudentNumber"
                not in get(M2 + "/applications/my", student)["items"][0]
            )
            assert get(detail, reviewer)["applicantStudentNumber"] == number
            assert get(tasks + "?stage=2", second)["items"] == []

            decision = write(
                m2,
                detail + "/decisions",
                reviewer,
                "number-approve",
                {
                    "stage": 1,
                    "expectedVersion": value["version"],
                    "decision": "APPROVE",
                },
            )
            assert decision.status_code == 200, decision.text
            assert (
                get(tasks + "?stage=1&view=PROCESSED", reviewer)["items"][0][
                    "applicantStudentNumber"
                ]
                == number
            )
            assert (
                get(tasks + "?stage=2", second)["items"][0]["applicantStudentNumber"]
                == number
            )

            # Revocation applies to previously signed references and previously reviewed records.
            grant("reviewer", reviewer_id, None, version=1)
            assert lookup(entry).status_code == 403
            assert m2.get(detail, headers=bearer(reviewer)).status_code == 404


def test_d_stop_restarts_and_reconciles_real_m2(isolation, monkeypatch):
    from backend.modules.d.tests.test_restrictions import (
        ROOT,
        STOP,
        post,
        setup_operator,
        stop,
    )

    monkeypatch.setenv("M3_D_SERVICE_TOKEN", "fixture-M3")
    monkeypatch.setenv("M1_D_SERVICE_TOKEN", "fixture-M1")
    monkeypatch.delenv("D_M1_SERVICE_TOKEN", raising=False)
    monkeypatch.delenv("M2_BASE_URL", raising=False)
    migrate(isolation)
    seed(isolation)
    with network(directory_app) as d:
        delegation = setup_operator(d, isolation)
        result = post(d, STOP, stop(delegation, "restart"), "restart")
        assert result.status_code == 201, result.text
        url = ROOT + "/coordination/" + result.json()["coordinationId"]
        assert d.get(url, headers=bearer("fixture-M3")).json()["receipts"] == []
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        monkeypatch.setenv("D_BASE_URL", f"http://127.0.0.1:{sock.getsockname()[1]}")
        with network(approval_app) as m2:
            monkeypatch.setenv("M2_BASE_URL", str(m2.base_url))
            with network(directory_app, sock) as d:
                verify_receipts(d, url, ROOT)


def verify_receipts(d, url, ROOT):
    deadline = time.monotonic() + 10
    while True:
        receipts = d.get(url, headers=bearer("fixture-M3")).json()["receipts"]
        if receipts and receipts[0]["status"] == "COMPLETED":
            break
        assert time.monotonic() < deadline, receipts
        time.sleep(0.1)
    assert len(receipts) == 1 and receipts[0]["module"] == "M2"
    assert d.get(url, headers=bearer("fixture-M1")).json()["receipts"] == []
    event = ROOT + "/restriction-events/" + receipts[0]["eventId"]
    assert d.get(event, headers=bearer("fixture-M1")).status_code == 404
    assert d.get(event, headers=bearer("fixture-M3")).json()["recipientModule"] == "M2"
