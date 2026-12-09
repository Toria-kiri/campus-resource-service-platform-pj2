"""D real-HTTP and response-contract checks with a test-only identity substitute."""

import json
import os
import secrets
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
from contextlib import closing, contextmanager
from pathlib import Path

import httpx
import pytest

from database.migrate import migrate
from database.seed_demo import seed

ROOT = Path(__file__).resolve().parents[1]


def collect(client, path, **params):
    items, page = [], 1
    while True:
        response = client.get(path, params={**params, "page": page, "size": 13})
        assert response.status_code == 200, response.text
        data = response.json()
        assert set(data) == {"items", "page", "size", "hasMore"}
        assert data["page"] == page and data["size"] == 13
        assert isinstance(data["hasMore"], bool)
        items.extend(data["items"])
        if not data["hasMore"]:
            return items
        page += 1
        assert page < 100


def test_sandbox_refuses_non_test_environment_and_other_database(tmp_path, monkeypatch):
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "d_query_sandbox", ROOT / "tests/d_query_sandbox.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    for key in list(os.environ):
        if key == "CAMPUS_ENV" or key.endswith(("_DB_PATH", "_BASE_URL")):
            monkeypatch.delenv(key)
    monkeypatch.setenv("D_DB_PATH", str(tmp_path / "queries.sqlite3"))
    monkeypatch.setenv("CAMPUS_ENV", "development")
    monkeypatch.setenv("D_QUERY_SANDBOX_TOKEN", secrets.token_hex(32))
    with pytest.raises(ValueError, match="仅允许"):
        module.create_app()
    monkeypatch.setenv("CAMPUS_ENV", "test")
    with pytest.raises(ValueError, match="隔离数据库"):
        module.create_app()


@contextmanager
def server(directory, database, *, sandbox):
    with closing(socket.socket()) as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    token = secrets.token_hex(32)
    env = {
        k: v for k, v in os.environ.items() if not k.endswith(("_DB_PATH", "_BASE_URL"))
    }
    env.update(CAMPUS_ENV="test", D_DB_PATH=str(database), D_QUERY_SANDBOX_TOKEN=token)
    command = [sys.executable, "-m", "uvicorn"]
    if sandbox:
        command += ["--app-dir", "tests", "d_query_sandbox:create_app", "--factory"]
    else:
        command += ["backend.modules.d.main:app"]
    command += ["--host", "127.0.0.1", "--port", str(port), "--no-access-log"]
    with (directory / "server.log").open("w", encoding="utf-8") as log:
        p = subprocess.Popen(command, cwd=ROOT, env=env, stdout=log, stderr=log)
        try:
            with httpx.Client(
                base_url=f"http://127.0.0.1:{port}",
                trust_env=False,
                timeout=3,
                headers={"Authorization": f"Bearer {token}"},
            ) as client:
                deadline = time.monotonic() + 15
                while time.monotonic() < deadline:
                    assert p.poll() is None, (
                        "D process exited; inspect isolated server.log"
                    )
                    try:
                        if client.get("/health").status_code == 200:
                            break
                    except httpx.TransportError:
                        pass
                    time.sleep(0.05)
                else:
                    pytest.fail("D HTTP startup timed out")
                yield client
        finally:
            if os.name == "nt":
                # The Windows venv launcher owns a child Python process.
                subprocess.run(
                    ["taskkill", "/PID", str(p.pid), "/T", "/F"],
                    check=True,
                    capture_output=True,
                )
            else:
                p.terminate()
            p.wait(timeout=10)


def test_real_http_with_isolated_identity_substitute_and_formal_denial():
    parent = ROOT / "tmp/d-query-sandbox"
    parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=parent) as temp:
        directory = Path(temp)
        database = directory / "db.sqlite3"
        migrate(database)
        seed(database)
        with server(directory, database, sandbox=True) as client:
            assert client.get("/ready").status_code == 200
            rooms = collect(client, "/api/v1/d/rooms")
            assert len(rooms) == 9
            common = json.loads(
                (ROOT / "contracts/openapi/common.json").read_text("utf-8")
            )
            fields = set(common["components"]["schemas"]["Room"]["required"])
            assert all(set(room) == fields for room in rooms)
            ids, sockets, ordinary = set(), set(), set()
            for room in rooms:
                rid = room["roomId"]
                assert client.get(f"/api/v1/d/rooms/{rid}").json() == room
                path = f"/api/v1/d/rooms/{rid}/seats"
                seats = collect(client, path)
                assert len(seats) == 50 and all(s["roomId"] == rid for s in seats)
                ids.update(s["seatId"] for s in seats)
                sockets.update(
                    s["seatId"] for s in collect(client, path, hasSocket="true")
                )
                ordinary.update(
                    s["seatId"] for s in collect(client, path, hasSocket="false")
                )
            assert (len(ids), len(sockets), len(ordinary)) == (450, 180, 270)
            assert (
                client.get("/api/v1/d/rooms", headers={"Authorization": ""}).status_code
                == 401
            )
            assert client.get("/api/v1/d/rooms/101/seats?size=0").status_code == 422
            with closing(sqlite3.connect(database)) as db:
                db.execute("UPDATE d_seats SET has_socket=0 WHERE seat_id='10101'")
                db.commit()
            assert (
                len(collect(client, "/api/v1/d/rooms/101/seats", hasSocket="true"))
                == 19
            )
        with server(directory, database, sandbox=False) as client:
            r = client.get("/api/v1/d/rooms")
            assert (
                r.status_code == 503
                and r.json()["code"] == "IDENTITY_DEPENDENCY_UNAVAILABLE"
            )
            assert (
                client.get("/api/v1/d/rooms", headers={"Authorization": ""}).status_code
                == 401
            )


def test_identity_lifecycle_through_formal_d_http():
    parent = ROOT / "tmp/d-query-sandbox"
    parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=parent) as temp:
        directory = Path(temp)
        database = directory / "db.sqlite3"
        migrate(database)
        seed(database)
        password = secrets.token_urlsafe(24)
        with server(directory, database, sandbox=False) as client:
            prefix = "/api/v1/d"
            account = client.post(
                prefix + "/accounts/students",
                headers={"Authorization": "", "Idempotency-Key": "register-network"},
                json={
                    "studentNumber": "network-demo",
                    "email": "network@example.test",
                    "password": password,
                },
            )
            assert account.status_code == 201
            login = client.post(
                prefix + "/sessions",
                headers={"Authorization": "", "Idempotency-Key": "login-network"},
                json={"account": "network-demo", "password": password},
            )
            assert login.status_code == 200
            access = {"Authorization": "Bearer " + login.json()["accessToken"]}
            context = client.get(prefix + "/context", headers=access)
            assert context.status_code == 200
            assert context.json()["userId"] == account.json()["userId"]
            assert len(context.json()["roomScopes"]) == 9
            assert (
                client.post(
                    prefix + "/sessions/logout",
                    headers=access | {"Idempotency-Key": "logout-network"},
                ).status_code
                == 200
            )
            assert client.get(prefix + "/context", headers=access).status_code == 401
