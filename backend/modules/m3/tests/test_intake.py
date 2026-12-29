"""Exercise M301–M304 via ASGI, a temporary SQLite DB and a synthetic HTTP D."""

import json
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from backend.modules.m3.main import BASE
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
}


def submit(client, body=BODY, headers=HEADERS):
    return client.post(BASE + "/work-orders", json=body, headers=headers)


def test_contract_example_round_trip(env):
    c, d, path = env
    room_page = c.get(BASE + "/rooms", params={"building": "A", "size": 1})
    assert room_page.json() == {
        "items": [d.room],
        "page": 1,
        "size": 1,
        "hasMore": False,
    }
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
    c.headers["Authorization"] = "Bearer bob"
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
    assert c.get(detail).status_code == 404
    d.scopes["bob"] = (["M3_WORK"], ["101"])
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
    del c.headers["Authorization"]
    c.cookies.set("campus_session", "alice")
    assert submit(c).status_code == 401
    for auth in ("Basic alice", "Bearer forged", "Bearer alice bob"):
        assert submit(c, headers={**HEADERS, "Authorization": auth}).status_code == 401
    c.headers["Authorization"] = "Bearer alice"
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
