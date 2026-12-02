"""Shared HTTP D fixture and isolated M3 database for API tests."""

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi import Request
from fastapi.testclient import TestClient

from backend.modules.m3.d_client import WriteSession
from backend.modules.m3.main import app
from backend.modules.m3.store import migrate

TEST_ROOM = {
    "roomId": "101",
    "code": "101",
    "name": "教室101",
    "building": "A",
    "capacity": 50,
    "effectiveCapacity": 50,
    "purposes": ["REPAIR"],
    "openingWindows": [{"start": "07:00", "end": "22:00"}],
    "disabled": False,
    "archived": False,
    "version": 1,
}


@pytest.fixture(scope="module")
def simulated_d():
    state = SimpleNamespace()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def reply(self, status, body, headers=None):
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            for k, v in (headers or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(json.dumps(body).encode())

        def do_GET(self):
            path, query = urlsplit(self.path).path, parse_qs(urlsplit(self.path).query)
            if state.offline:
                return self.reply(503, {})
            if path.startswith("/service/v1/d/operations/"):
                if self.headers.get("Authorization") != "Bearer test-service":
                    return self.reply(401, {})
                operation_id = path.rsplit("/", 1)[-1]
                if state.hide_operations or operation_id not in state.resources:
                    return self.reply(404, {})
                data = state.resources[operation_id]
                return self.reply(
                    200,
                    {
                        "requestId": operation_id,
                        "module": "D",
                        "status": "SUCCEEDED",
                        "operationType": "CREATE",
                        "source": data["source"],
                        "resultId": data.get("noticeId") or data["restrictionId"],
                        "updatedAt": state.clock,
                        "statusUrl": path,
                    },
                )
            if path.startswith("/service/v1/d/restrictions/"):
                if self.headers.get("Authorization") != "Bearer test-service":
                    return self.reply(401, {})
                result = next(
                    (
                        r
                        for r in state.resources.values()
                        if r.get("restrictionId") == path.rsplit("/", 1)[-1]
                    ),
                    None,
                )
                return self.reply(200, result) if result else self.reply(404, {})
            if path == "/service/v1/d/maintenance-workers":
                if self.headers.get("Authorization") != "Bearer test-service":
                    return self.reply(401, {})
                if state.worker_error:
                    return self.reply(503, {})
                workers = state.workers.get(query["roomId"][0], [])
                page, size = int(query["page"][0]), int(query["size"][0])
                return self.reply(
                    200,
                    {
                        "page": page,
                        "size": size,
                        "hasMore": page * size < len(workers),
                        "items": workers[(page - 1) * size : page * size],
                    },
                )
            cookie = self.headers.get("Cookie")
            if cookie not in {"campus_session=" + actor for actor in state.scopes}:
                return self.reply(401, {})
            actor = cookie.split("=", 1)[1]
            permissions, scopes = state.scopes[actor]
            if path == "/api/v1/d/context":
                return self.reply(
                    200,
                    {"userId": actor, "permissions": permissions, "roomScopes": scopes},
                )
            if path == "/api/v1/d/rooms":
                if query.get("purpose") != ["REPAIR"]:
                    return self.reply(403, {})
                items = (
                    [TEST_ROOM]
                    if query.get("building", ["A"]) == ["A"] and query["page"] == ["1"]
                    else []
                )
                return self.reply(
                    200,
                    {
                        "items": items,
                        "page": int(query["page"][0]),
                        "size": int(query["size"][0]),
                        "hasMore": False,
                    },
                )
            if path == "/api/v1/d/rooms/101":
                return self.reply(200, TEST_ROOM)
            if path == "/api/v1/d/rooms/101/seats":
                return self.reply(
                    200,
                    {
                        "items": [
                            {
                                "roomId": "101",
                                "seatId": "10115",
                                "code": "15",
                                "disabled": False,
                                "archived": False,
                                "hasSocket": True,
                                "version": 1,
                            }
                        ],
                        "page": 1,
                        "size": 100,
                        "hasMore": False,
                    },
                )
            self.reply(404, {})

        def do_POST(self):
            if self.path in (
                "/service/v1/d/maintenance-notices",
                "/service/v1/d/restrictions",
            ):
                if self.headers.get("Authorization") != "Bearer test-service":
                    return self.reply(401, {})
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                key = self.headers["Idempotency-Key"]
                state.calls.append((self.path, key, body))
                if state.resource_mode == "conflict":
                    return self.reply(
                        409,
                        {"requestId": key, "code": "PLAN_CONFLICT", "message": "冲突"},
                    )
                if state.resource_mode == "pending":
                    return self.reply(
                        202,
                        {
                            "module": "D",
                            "operationType": "CREATE",
                            "requestId": key,
                            "status": "IN_FLIGHT",
                            "updatedAt": state.clock,
                            "statusUrl": "/service/v1/d/operations/" + key,
                        },
                    )
                result = {k: v for k, v in body.items() if k != "delegation"}
                if "kind" in body:
                    result.update(
                        restrictionId="stop-" + key,
                        createdAt=state.clock,
                        releasedAt=None,
                        status="ESTABLISHED",
                        revision=1,
                    )
                    if body["kind"] == "EMERGENCY_STOP":
                        result["coordinationId"] = "coord-" + key
                else:
                    result.update(noticeId="notice-" + key, active=True, version=1)
                state.resources.setdefault(key, result)
                if state.resource_mode == "lost":
                    return self.reply(502, {})
                if state.resource_mode == "wrong":
                    return self.reply(201, {**result, "roomId": "102"})
                return self.reply(201, state.resources[key])
            if (
                self.path != "/service/v1/d/authorization-checks"
                or self.headers.get("Authorization") != "Bearer test-service"
            ):
                return self.reply(401, {})
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            actor = body["delegation"]["actorId"]
            allowed = (
                state.allowed
                and self.headers.get("Idempotency-Key")
                and body["action"] in state.scopes[actor][0]
                and body["roomId"] in state.scopes[actor][1]
                and body["delegation"]["authorizationRef"]
                == "grant-" + actor + "-" + body["roomId"]
            )
            self.reply(
                200,
                {
                    "allowed": bool(allowed),
                    "authorizationVersion": "v1",
                    "reasonCode": "test",
                },
            )

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield state, f"http://127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


@pytest.fixture
def service_env(simulated_d, tmp_path, monkeypatch):
    d, url = simulated_d
    d.scopes = {user: (["M3_REPORT"], ["101"]) for user in ("alice", "bob")}
    d.offline, d.allowed, d.supports_grants = False, True, True
    d.calls = []
    d.resources = {}
    d.clock = "2026-12-02T08:00:00+08:00"
    d.hide_operations = False
    d.resource_mode = "ok"
    d.room = TEST_ROOM
    d.workers = {}
    d.worker_error = False
    path = tmp_path / "intake.sqlite3"
    migrate(path)
    monkeypatch.setenv("M3_DB_PATH", str(path))
    monkeypatch.setenv("M3_D_BASE_URL", url)
    monkeypatch.setenv("M3_D_SERVICE_TOKEN", "test-service")

    async def with_test_session(scope, receive, send):
        if scope["type"] == "http" and d.supports_grants:
            actor = Request(scope).cookies.get("campus_session")
            if actor in d.scopes:
                scope.setdefault("state", {})["m3_write_session"] = WriteSession(
                    actor,
                    "test-csrf",
                    frozenset({"https://campus.test"}),
                    "grant-" + actor + "-101",
                )
        await app(scope, receive, send)

    return with_test_session, d, path


@pytest.fixture
def env(service_env):
    asgi, d, path = service_env
    with TestClient(asgi) as client:
        client.cookies.set("campus_session", "alice")
        yield client, d, path
