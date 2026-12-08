"""D module query behavior using actual isolated SQLite databases."""

import os
import sqlite3
from contextlib import closing

import pytest
from fastapi import Request
from fastapi.testclient import TestClient

from backend.modules.d import queries
from backend.modules.d.main import app
from backend.modules.d.query_api import QueryAccess, QueryError, query_access
from database.migrate import migrate
from database.seed_demo import seed

ROOMS = frozenset({"101", "102", "103", "201", "202", "203", "301", "302", "303"})


@pytest.fixture
def database(monkeypatch, tmp_path):
    for key in list(os.environ):
        if key == "CAMPUS_ENV" or key.endswith(("_DB_PATH", "_BASE_URL")):
            monkeypatch.delenv(key)
    path = tmp_path / "queries.sqlite3"
    monkeypatch.setenv("CAMPUS_ENV", "test")
    monkeypatch.setenv("D_DB_PATH", str(path))
    migrate(path)
    seed(path)
    return path


@pytest.fixture
def client(database):
    # Substitute only the missing external identity capability, never SQL/routes.
    def identity(request: Request):
        header = request.headers.get("authorization")
        if header == "Bearer test-all":
            return QueryAccess(ROOMS)
        if header == "Bearer test-limited":
            return QueryAccess(frozenset({"101"}))
        if header == "Bearer test-none":
            raise QueryError(403, "FORBIDDEN", "测试身份无权限")
        raise QueryError(401, "UNAUTHENTICATED", "测试身份不存在")

    app.dependency_overrides[query_access] = identity
    try:
        with TestClient(app, headers={"Authorization": "Bearer test-all"}) as c:
            yield c
    finally:
        app.dependency_overrides.clear()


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


def test_rooms_details_and_filters(client, database):
    rooms = collect(client, "/api/v1/d/rooms")
    assert {r["roomId"] for r in rooms} == ROOMS
    for r in rooms:
        detail = client.get(f"/api/v1/d/rooms/{r['roomId']}")
        assert detail.status_code == 200 and detail.json() == r
        assert detail.headers["content-type"] == "application/json; charset=utf-8"
        assert r["capacity"] == r["effectiveCapacity"] == 50
        assert r["openingWindows"] == [{"start": "07:00", "end": "22:00"}]
    assert len(collect(client, "/api/v1/d/rooms", purpose="PERSONAL")) == 9
    assert {
        r["roomId"] for r in collect(client, "/api/v1/d/rooms", purpose="WHOLE_ROOM")
    } == {"202", "203", "301", "302", "303"}
    floor = rooms[0]["building"]
    assert len(collect(client, "/api/v1/d/rooms", building=floor)) == 3
    assert collect(client, "/api/v1/d/rooms", building="unknown' OR 1=1 --") == []
    first = client.get("/api/v1/d/rooms", params={"size": 4}).json()
    second = client.get("/api/v1/d/rooms", params={"size": 4, "page": 2}).json()
    assert len(first["items"]) == len(second["items"]) == 4
    assert first["hasMore"] is second["hasMore"] is True
    with closing(sqlite3.connect(database)) as db:
        db.execute("DELETE FROM d_seats WHERE room_id='101'")
        db.execute("DELETE FROM d_room_opening_windows WHERE room_id='101'")
        db.execute("DELETE FROM d_rooms WHERE room_id='101'")
        db.commit()
    for suffix in ("", "/seats"):
        assert client.get("/api/v1/d/rooms/101" + suffix).status_code == 404


def test_all_seats_paginated_sockets_false_and_database_mutation(client, database):
    all_ids, socket_ids, no_socket_ids = set(), set(), set()
    for room_id in sorted(ROOMS):
        path = f"/api/v1/d/rooms/{room_id}/seats"
        items = collect(client, path)
        assert len(items) == 50
        assert {s["code"] for s in items} == {f"{i:02}" for i in range(1, 51)}
        assert all(
            s["roomId"] == room_id and s["seatId"] == room_id + s["code"] for s in items
        )
        sockets = collect(client, path, hasSocket="true")
        ordinary = collect(client, path, hasSocket="false")
        assert len(sockets) == 20 and all(s["hasSocket"] for s in sockets)
        assert len(ordinary) == 30 and all(not s["hasSocket"] for s in ordinary)
        assert {s["code"] for s in sockets} == {f"{i:02}" for i in range(1, 21)}
        all_ids.update(s["seatId"] for s in items)
        socket_ids.update(s["seatId"] for s in sockets)
        no_socket_ids.update(s["seatId"] for s in ordinary)
    assert len(all_ids) == 450 and len(socket_ids) == 180 and len(no_socket_ids) == 270
    assert not socket_ids & no_socket_ids
    with closing(sqlite3.connect(database)) as db:
        db.execute("UPDATE d_seats SET has_socket=0,version=2 WHERE seat_id='10101'")
        db.execute(
            "UPDATE d_rooms SET name='changed',disabled=1,version=2 WHERE room_id='101'"
        )
        db.execute(
            "UPDATE d_room_opening_windows SET start_time='08:00' WHERE room_id='101'"
        )
        db.commit()
    seed(database)  # Must not overwrite edits to either configuration or socket marks.
    assert len(collect(client, "/api/v1/d/rooms/101/seats", hasSocket="true")) == 19
    ordinary = collect(client, "/api/v1/d/rooms/101/seats", hasSocket="false")
    assert len(ordinary) == 31 and ordinary[0]["seatId"] == "10101"
    assert ordinary[0]["version"] == 2
    room = client.get("/api/v1/d/rooms/101").json()
    assert room["name"] == "changed" and room["disabled"] is True
    assert room["openingWindows"][0]["start"] == "08:00"


@pytest.mark.parametrize(
    "path",
    [
        "/api/v1/d/rooms?page=0",
        "/api/v1/d/rooms?size=101",
        "/api/v1/d/rooms?page=no",
        "/api/v1/d/rooms?purpose=OTHER",
        "/api/v1/d/rooms/999",
        "/api/v1/d/rooms/101/seats?hasSocket=other",
        "/api/v1/d/rooms/101/seats?size=0",
        "/api/v1/d/rooms/101/seats?page=-1",
    ],
)
def test_invalid_parameters(client, path):
    response = client.get(path)
    assert response.status_code == 422
    body = response.json()
    assert body["code"] == "VALIDATION_ERROR" and body["fieldErrors"]
    assert body["requestId"] == response.headers["X-Request-Id"]


def test_scope_before_pagination_empty_and_forbidden(client):
    # Override with a restricted identity independently of the request parameters.
    app.dependency_overrides[query_access] = lambda: QueryAccess(
        frozenset({"101", "303"})
    )
    r = client.get("/api/v1/d/rooms?size=1&page=1").json()
    assert r["items"][0]["roomId"] == "101" and r["hasMore"] is True
    r = client.get("/api/v1/d/rooms?size=1&page=2").json()
    assert r["items"][0]["roomId"] == "303" and r["hasMore"] is False
    assert client.get("/api/v1/d/rooms/102").status_code == 403
    assert client.get("/api/v1/d/rooms/102/seats").status_code == 403
    assert client.get("/api/v1/d/rooms?page=20").json()["items"] == []
    assert client.get("/api/v1/d/rooms/101/seats?page=20").json()["hasMore"] is False
    for path in ("/api/v1/d/rooms", "/api/v1/d/rooms/101/seats"):
        response = client.get(path, params={"page": str(10**30)})
        assert response.status_code == 200 and response.json()["items"] == []
    app.dependency_overrides[query_access] = lambda: QueryAccess(frozenset())
    assert client.get("/api/v1/d/rooms").json()["items"] == []


def test_identity_substitute_denials_and_formal_entry_stays_closed(client):
    for header, status in [
        ("", 401),
        ("Bearer unknown", 401),
        ("Bearer test-none", 403),
    ]:
        assert (
            client.get("/api/v1/d/rooms", headers={"Authorization": header}).status_code
            == status
        )
    app.dependency_overrides.clear()
    assert (
        client.get("/api/v1/d/rooms", headers={"Authorization": ""}).status_code == 401
    )
    r = client.get("/api/v1/d/rooms")
    assert (
        r.status_code == 503 and r.json()["code"] == "IDENTITY_DEPENDENCY_UNAVAILABLE"
    )


def test_database_failure_no_implicit_writes_and_pending_repair(client, database):
    original = database.read_bytes()
    collect(client, "/api/v1/d/rooms/101/seats")
    assert database.read_bytes() == original
    r = client.get("/api/v1/d/rooms?purpose=REPAIR")
    assert r.status_code == 503 and r.json()["code"] == "QUERY_POLICY_UNAVAILABLE"
    with closing(sqlite3.connect(database)) as db:
        db.execute(
            "INSERT INTO d_foundation_migrations(name,checksum) VALUES ('future.sql','x')"
        )
        db.commit()
    original = database.read_bytes()
    r = client.get("/api/v1/d/rooms")
    assert r.status_code == 503 and r.json()["code"] == "CODE_VERSION_TOO_OLD"
    assert database.read_bytes() == original
    database.unlink()
    for path in ("/api/v1/d/rooms", "/api/v1/d/rooms/101", "/api/v1/d/rooms/101/seats"):
        response = client.get(path)
        assert (
            response.status_code == 503
            and response.json()["code"] == "DATABASE_UNAVAILABLE"
        )
    assert not database.exists()
    database.write_bytes(b"not a sqlite database")
    assert client.get("/api/v1/d/rooms").status_code == 503


def test_missing_configuration_is_failure(client, database):
    with closing(sqlite3.connect(database)) as db:
        db.execute("DELETE FROM d_room_opening_windows WHERE room_id='101'")
        db.commit()
    assert client.get("/api/v1/d/rooms/101").status_code == 503
    assert client.get("/api/v1/d/rooms").status_code == 503


def test_room_without_seats_is_empty_not_missing(client, database):
    with closing(sqlite3.connect(database)) as db:
        db.execute("DELETE FROM d_seats WHERE room_id='101'")
        db.commit()
    response = client.get("/api/v1/d/rooms/101/seats")
    assert response.status_code == 200
    assert response.json() == {"items": [], "page": 1, "size": 20, "hasMore": False}


def test_repository_missing_database_does_not_create(tmp_path):
    missing = tmp_path / "missing.sqlite3"
    with pytest.raises(sqlite3.Error):
        queries.list_rooms(missing, room_ids=ROOMS)
    assert not missing.exists()
