"""Exercise M301–M304 via ASGI, a temporary SQLite DB and a synthetic HTTP D."""

import json
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi import Request
from fastapi.testclient import TestClient

from backend.modules.m3.d_client import WriteSession
from backend.modules.m3.main import BASE, app
from backend.modules.m3.store import Store, migrate

CONTRACTS = Path(__file__).resolve().parents[4] / "contracts"
EXAMPLE = json.loads(
    (CONTRACTS / "examples/09-repair-input-and-permission.json").read_text(
        encoding="utf-8"
    )
)["steps"][0]
BODY = EXAMPLE["request"]["body"]
HEADERS = {
    "Idempotency-Key": "report-key",
    "X-CSRF-Token": "test-csrf",
    "Origin": "https://campus.test",
}
ROOM = {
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
                    [ROOM]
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
                return self.reply(200, ROOM)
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
                and body["action"] == "M3_REPORT"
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
def env(simulated_d, tmp_path, monkeypatch):
    d, url = simulated_d
    d.scopes = {user: (["M3_REPORT"], ["101"]) for user in ("alice", "bob")}
    d.offline, d.allowed, d.supports_grants = False, True, True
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

    with TestClient(with_test_session) as client:
        client.cookies.set("campus_session", "alice")
        yield client, d, path


def submit(client, body=BODY, headers=HEADERS):
    return client.post(BASE + "/work-orders", json=body, headers=headers)


def test_contract_example_round_trip(env):
    c, d, path = env
    room_page = c.get(BASE + "/rooms", params={"building": "A", "size": 1})
    assert room_page.json() == {"items": [ROOM], "page": 1, "size": 1, "hasMore": False}
    assert c.get(BASE + "/rooms?building=B").json()["items"] == []
    first = submit(c)
    assert first.status_code == 201
    order = first.json()
    sample = EXAMPLE["response"]["body"]
    dynamic = {"workOrderId", "deadlineAt", "createdAt"}
    assert order.keys() == sample.keys()
    assert {k: v for k, v in order.items() if k not in dynamic} == {
        k: v for k, v in sample.items() if k not in dynamic
    }
    assert datetime.fromisoformat(order["deadlineAt"]) - datetime.fromisoformat(
        order["createdAt"]
    ) == timedelta(hours=2)
    assert first.headers["X-Request-Id"] == HEADERS["Idempotency-Key"]
    migrate(path)  # existing data survives a repeated migration
    d.scopes["alice"] = ([], [])
    assert submit(c).json() == order
    assert submit(c, headers={**HEADERS, "Idempotency-Key": "fresh"}).status_code == 403
    assert c.get(BASE + "/work-orders/my").json()["items"] == [order]
    assert c.get(BASE + "/work-orders/" + order["workOrderId"]).json() == order


def test_concurrent_replay_and_conflict(env):
    c, _, _ = env
    with ThreadPoolExecutor(max_workers=4) as pool:
        responses = list(pool.map(lambda _: submit(c), range(8)))
    assert {r.status_code for r in responses} == {201}
    assert len({r.json()["workOrderId"] for r in responses}) == 1
    changed = submit(c, {**BODY, "title": " " + BODY["title"]})
    assert changed.status_code == 409
    assert changed.json()["code"] == "IDEMPOTENCY_CONFLICT"
    assert len(c.get(BASE + "/work-orders/my").json()["items"]) == 1


def test_scope_visibility_and_worker_projection(env):
    c, d, path = env
    order = submit(c).json()
    detail = BASE + "/work-orders/" + order["workOrderId"]
    c.cookies.set("campus_session", "bob")
    hidden = c.get(detail)
    assert hidden.status_code == c.get(BASE + "/work-orders/unknown").status_code == 404
    assert hidden.json()["code"] == "NOT_FOUND"
    assert c.get(BASE + "/work-orders/my").json()["items"] == []
    other = submit(c).json()  # same content and key, different actor
    assert other["workOrderId"] != order["workOrderId"]
    d.scopes["bob"] = (["M3_DISPATCH"], ["102"])
    assert c.get(detail).status_code == 404
    d.scopes["bob"] = (["M3_DISPATCH"], ["101"])
    assert c.get(detail).json() == order
    # Fixture for a subsequent assignment/evaluation; no out-of-scope HTTP write route.
    order.update(
        workerId="bob", evaluation={"score": 5, "createdAt": order["createdAt"]}
    )
    with closing(Store(path).connect()) as db:
        db.execute(
            "UPDATE m3_work_orders SET document=? WHERE id=?",
            (json.dumps(order), order["workOrderId"]),
        )
        db.commit()
    d.scopes["bob"] = (["M3_WORK"], [])
    worker = c.get(detail)
    assert worker.status_code == 200 and "evaluation" not in worker.json()
    assert worker.json()["description"] == BODY["description"]


@pytest.mark.parametrize(
    "field,value",
    [
        ("category", "INVALID"),
        ("roomId", "404"),
        ("seatId", None),
        ("seatId", "10151"),
        ("title", "     "),
        ("title", "a" * 81),
        ("description", "x" * 9),
        ("description", "x" * 1001),
        ("suspectedSafetyIssue", "true"),
        ("reporterId", "eve"),
    ],
)
def test_invalid_report(env, field, value):
    c, _, _ = env
    response = submit(c, {**BODY, field: value})
    assert response.status_code == 422
    assert response.json() == {
        "code": "VALIDATION_ERROR",
        "message": "请求字段、类型或格式不符合要求",
        "requestId": "report-key",
    }
    assert c.get(BASE + "/work-orders/my").json()["items"] == []


def test_filters_deadlines_and_text_boundaries(env):
    c, _, _ = env
    for i, (title, description) in enumerate(
        [("a" * 5, "b" * 10), ("a" * 80, "b" * 1000)]
    ):
        body = {
            **BODY,
            "title": " " + title,
            "description": description + " ",
            "suspectedSafetyIssue": True,
        }
        del body["seatId"]
        response = submit(c, body, {**HEADERS, "Idempotency-Key": str(i)})
        assert response.status_code == 201
        order = response.json()
        assert (
            "seatId" not in order
            and order["title"] == title
            and order["description"] == description
        )
        assert (
            order["urgency"] == "URGENT"
            and order["impact"] == "UNASSESSED"
            and not order["resourceSync"]
        )
        assert datetime.fromisoformat(order["deadlineAt"]) - datetime.fromisoformat(
            order["createdAt"]
        ) == timedelta(minutes=15)
    url = BASE + "/work-orders/my"
    day = order["createdAt"][:10]
    page = c.get(
        url,
        params={
            "dateFrom": day,
            "dateTo": day,
            "size": 1,
            "roomId": "101",
            "status": "SUBMITTED",
        },
    ).json()
    assert page["hasMore"] and page["items"] == [order]
    second = c.get(url + "?size=1&page=2").json()
    assert (
        not second["hasMore"]
        and second["items"][0]["workOrderId"] != order["workOrderId"]
    )
    for query in ("roomId=102", "status=COMPLETED", "dateTo=2000-01-01"):
        assert c.get(url + "?" + query).json()["items"] == []
    assert c.get(url + "?dateFrom=2030-01-01&dateTo=2000-01-01").status_code == 400
    for query in ("status=BAD", "dateFrom=0", "size=101", "page=0"):
        assert c.get(url + "?" + query).status_code == 422


def test_dependency_and_authorization_fail_closed(env):
    c, d, _ = env
    c.cookies.clear()
    assert submit(c).status_code == 401
    c.cookies.set("campus_session", "alice")
    for headers in (
        {"Idempotency-Key": "one"},
        {**HEADERS, "Origin": "https://wrong.test"},
        {**HEADERS, "X-CSRF-Token": "bad"},
    ):
        assert submit(c, headers=headers).status_code == 403
    assert (
        submit(
            c, headers={k: v for k, v in HEADERS.items() if k != "Idempotency-Key"}
        ).status_code
        == 422
    )
    d.supports_grants = False
    assert (
        submit(c, headers={**HEADERS, "X-Authorization-Ref": "forged"}).status_code
        == 503
    )
    d.supports_grants = True
    assert submit(c, {**BODY, "seatId": "10215"}).status_code == 400
    assert submit(c, {**BODY, "roomId": "102"}).status_code == 403
    d.allowed = False
    assert submit(c).status_code == 403
    d.offline = True
    assert submit(c).status_code == 503
    assert c.get(BASE + "/work-orders/my").status_code == 503
    d.offline = False
    assert c.get(BASE + "/work-orders/my").json()["items"] == []
