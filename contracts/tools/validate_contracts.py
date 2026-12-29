"""Validate draft documents and synthetic examples; never call business APIs."""

import argparse
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

parser = argparse.ArgumentParser()
parser.add_argument(
    "--packages", type=Path, help="Optional isolated validation package directory"
)
args = parser.parse_args()
if args.packages:
    sys.path.insert(0, str(args.packages.resolve()))

from jsonschema import Draft202012Validator, FormatChecker  # noqa: E402
from openapi_spec_validator import validate  # noqa: E402
from referencing import Registry, Resource  # noqa: E402
from referencing.jsonschema import DRAFT202012  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
CONTRACTS = ROOT / "contracts"
common_path = CONTRACTS / "openapi/common.json"
common = json.loads(common_path.read_text(encoding="utf-8"))
registry = Registry().with_resource(
    common_path.as_uri(),
    Resource.from_contents(common, default_specification=DRAFT202012),
)
operations = {}
for module in ("d", "m1", "m2", "m3"):
    path = CONTRACTS / "openapi" / (module + ".json")
    document = json.loads(path.read_text(encoding="utf-8"))
    validate(document, base_uri=path.as_uri())
    for route, methods in document["paths"].items():
        for method, operation in methods.items():
            oid = operation["operationId"]
            assert oid not in operations, "duplicate operationId: " + oid
            operations[oid] = (route, method.upper(), operation)
            assert operation["x-requirements"]
            assert operation["security"] or oid in {"D32", "D33"}
            assert operation["x-design-status"] == "DRAFT_PENDING_JOINT_REVIEW"
            assert operation["x-provider"] == module.upper()
            assert operation["x-preconditions"] and operation["x-state-effects"]
            schemes = {name for choice in operation["security"] for name in choice}
            if route.startswith("/service/"):
                assert schemes == {"ServiceBearer"}, oid
            elif oid not in {"D32", "D33"}:
                assert "UserBearer" in schemes, oid
            assert not any(
                p["name"] == "X-CSRF-Token" for p in operation["parameters"]
            ), oid
            business_decision = (
                "RBAC_05_BRANCH"
                if oid in {"D57", "D58"}
                else "RBAC_03_BRANCH"
                if oid == "D56"
                else "RBAC_01_BRANCH"
                if oid
                in {
                    "D01",
                    "D02",
                    "D28",
                    "D44",
                    "D45",
                    "D46",
                    "D47",
                    "D48",
                    "D52",
                    "D53",
                    "D54",
                    "D55",
                }
                else "M2_OWNER_REQUESTED_PENDING_JOINT_REVIEW"
                if oid == "D49"
                else "M3_T49_PENDING_JOINT_REVIEW"
                if oid in {"M319", "M320"}
                else "M3_P1_PENDING_JOINT_REVIEW"
                if oid in {"D50", "D51", "M321"}
                else "CONFIRMED_2026_12_04"
            )
            assert operation["x-business-decision"] == business_decision
            assert operation["x-implementation-owner"] in {"M1", "M2", "M3"}
            if module != "d":
                assert operation["x-implementation-owner"] == module.upper()
            else:
                identity_ids = {
                    1,
                    2,
                    28,
                    29,
                    32,
                    33,
                    34,
                    39,
                    44,
                    45,
                    46,
                    47,
                    48,
                    49,
                    52,
                    53,
                    54,
                    55,
                    57,
                    58,
                }
                number = int(oid[1:])
                owner = (
                    "M2"
                    if number in identity_ids
                    else "M3"
                    if number in {18, 19, 20, 21}
                    else "M1"
                )
                assert operation["x-implementation-owner"] == owner, oid
            variables = set(re.findall(r"\{([^}]+)\}", route))
            path_parameters = {
                p["name"]
                for p in operation["parameters"]
                if p["in"] == "path" and p["required"]
            }
            assert variables == path_parameters, oid
            if method != "get":
                assert any(
                    p["name"] == "Idempotency-Key" and p["required"]
                    for p in operation["parameters"]
                ), oid
    registry = registry.with_resource(
        path.as_uri(),
        Resource.from_contents(document, default_specification=DRAFT202012),
    )

catalog = json.loads((CONTRACTS / "operation-catalog.json").read_text(encoding="utf-8"))
assert {o["id"] for o in catalog} == set(operations), "catalog/OpenAPI mismatch"
for row in catalog:
    route, method, operation = operations[row["id"]]
    assert route == row["path"] and method.lower() == row["method"]
    assert row["requirements"] == operation["x-requirements"]
    assert row["permission"] == operation["x-permission"]
    assert row["title"] == operation["summary"]
    assert row["implementationOwner"] == operation["x-implementation-owner"]
    assert row["phase"] == operation["x-phase"]


def resolve_schema(schema):
    """Rewrite document-relative refs for independent example validation."""
    if isinstance(schema, dict):
        result = {}
        for key, value in schema.items():
            if key == "$ref" and value.startswith("./common.json"):
                result[key] = common_path.as_uri() + value[len("./common.json") :]
            else:
                result[key] = resolve_schema(value)
        return result
    if isinstance(schema, list):
        return [resolve_schema(x) for x in schema]
    return schema


def checker(schema):
    return Draft202012Validator(
        resolve_schema(schema), registry=registry, format_checker=FormatChecker()
    )


steps = 0
negative_requests = 0
calendar_examples = 0
application_snapshots = 0
campus_tz = timezone(timedelta(hours=8))


def campus_time(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(campus_tz)


for file in sorted((CONTRACTS / "examples").glob("*.json")):
    scenario = json.loads(file.read_text(encoding="utf-8"))
    for step in scenario["steps"]:
        oid = step["operationId"]
        route, method, operation = operations[oid]
        request = step["request"]
        assert request["method"] == method, (file.name, oid)
        request_url = urlsplit(request["path"])
        path_pattern = re.sub(r"\{[^}]+\}", "[^/]+", route)
        assert re.fullmatch(path_pattern, request_url.path), (
            file.name,
            oid,
            request["path"],
        )
        assert not re.search(r"\{[^}]+\}", request_url.path), (
            file.name,
            "unsubstituted path",
        )
        headers = {k.lower(): v for k, v in request["headers"].items()}
        query = parse_qs(request_url.query)
        schemes = {name for choice in operation["security"] for name in choice}
        if "UserBearer" in schemes or "ServiceBearer" in schemes:
            assert "authorization" in headers, (
                file.name,
                oid,
                "missing service placeholder",
            )
        assert "cookie" not in headers and "x-csrf-token" not in headers
        if "authorization" in headers:
            assert headers["authorization"].startswith("Bearer "), (file.name, oid)
        if operation["x-phase"] == "P1":
            assert step.get("phase") == "P1", (file.name, oid)
        for parameter in operation["parameters"]:
            if parameter["in"] == "path":
                continue
            values = headers if parameter["in"] == "header" else query
            if parameter.get("required"):
                key = (
                    parameter["name"].lower()
                    if parameter["in"] == "header"
                    else parameter["name"]
                )
                assert key in values, (file.name, oid, "missing parameter", key)
            key = (
                parameter["name"].lower()
                if parameter["in"] == "header"
                else parameter["name"]
            )
            if key in values:
                raw = values[key]
                value = raw[0] if isinstance(raw, list) else raw
                scalar_type = parameter["schema"].get("type")
                if scalar_type == "integer":
                    value = int(value)
                elif scalar_type == "boolean" and value in ("true", "false"):
                    value = value == "true"
                checker(parameter["schema"]).validate(value)
        if "requestBody" in operation:
            schema = operation["requestBody"]["content"]["application/json"]["schema"]
            errors = list(checker(schema).iter_errors(request.get("body")))
            expected_valid = step.get("requestSchemaExpectedValid", True)
            assert (not errors) == expected_valid, (
                file.name,
                oid,
                [e.message for e in errors],
            )
            negative_requests += int(not expected_valid)
        response = step["response"]
        response_schema = operation["responses"][str(response["status"])]["content"][
            "application/json"
        ]["schema"]
        checker(response_schema).validate(response["body"])
        # Check documentary example consistency, never execute M2 business logic.
        if file.name == "11-m2-calendar-window.json":
            submitted = campus_time(step["serverClock"]).date()
            use_date = campus_time(request["body"]["startAt"]).date()
            date_is_allowed = 3 <= (use_date - submitted).days <= 7
            assert (response["status"] == 201) == date_is_allowed, (
                file.name,
                request["headers"].get("Idempotency-Key"),
            )
            calendar_examples += 1
        payload = response["body"]
        if "applicationId" in payload:
            submitted = campus_time(payload["submittedAt"])
            use_time = campus_time(payload["startAt"])
            deadline = (use_time - timedelta(days=1)).replace(
                hour=22, minute=0, second=0, microsecond=0
            )
            assert payload["submittedDate"] == submitted.date().isoformat()
            assert payload["useDate"] == use_time.date().isoformat()
            assert 3 <= (use_time.date() - submitted.date()).days <= 7
            assert campus_time(payload["finalizeBefore"]) == deadline
            if payload["status"] == "APPROVED":
                assert campus_time(payload["approvedAt"]) < deadline
            application_snapshots += 1
        if oid == "D07" and request.get("body", {}).get("kind") == "WHOLE_ROOM":
            use_time = campus_time(request["body"]["startAt"])
            deadline = (use_time - timedelta(days=1)).replace(
                hour=22, minute=0, second=0, microsecond=0
            )
            assert campus_time(request["body"]["confirmBefore"]) == deadline
            if response["status"] == 201:
                assert campus_time(payload["confirmedAt"]) < deadline
        if response["status"] == 202:
            assert "Location" in response.get("headers", {}), (file.name, oid)
        for name, definition in (
            operation["responses"][str(response["status"])].get("headers", {}).items()
        ):
            if name in response.get("headers", {}):
                checker(definition["schema"]).validate(response["headers"][name])
        steps += 1

# JSON schema examples do not exercise temporal/permission/atomic business behavior.
trace = (CONTRACTS / "traceability.md").read_text(encoding="utf-8")
inventory = (CONTRACTS / "interface-inventory.md").read_text(encoding="utf-8")
details = (CONTRACTS / "operation-details.md").read_text(encoding="utf-8")
for oid in operations:
    assert "| " + oid + " |" in inventory, oid
    assert "| " + oid + " |" in details, oid
assert not set(operations).intersection({"D36", "D37", "D38"})
assert {f"D{i}" for i in range(40, 49)}.issubset(operations)
for mod, n in (("M1", 30), ("M2", 23), ("M3", 24)):
    expected = {mod + "-R" + str(i).zfill(2) for i in range(1, n + 1)}
    expected.update(mod + "-F" + str(i).zfill(2) for i in range(1, 7))
    for req in expected:
        assert "| " + req + " |" in trace, req
        assert any(req in o[2]["x-requirements"] for o in operations.values()), req

# Check the complete declarative fixture, not an executable import or real DB state.
demo = json.loads((ROOT / "database/seeds/demo-resources.json").read_text("utf-8"))
assert demo["dataset"] == "SYNTHETIC_DEMO_ONLY"
rooms, seats = demo["rooms"], demo["seats"]
assert len(rooms) == 9 and len(seats) == 450
assert len({s["seatId"] for s in seats}) == 450
assert sum(s["hasSocket"] for s in seats) == 180
room_ids = {room["roomId"] for room in rooms}
for room in rooms:
    checker({"$ref": common_path.as_uri() + "#/components/schemas/Room"}).validate(room)
    room_seats = [s for s in seats if s["roomId"] == room["roomId"]]
    assert len(room_seats) == 50 and sum(s["hasSocket"] for s in room_seats) == 20
for seat in seats:
    checker({"$ref": common_path.as_uri() + "#/components/schemas/Seat"}).validate(seat)
    assert seat["roomId"] in room_ids
    assert seat["seatId"] == seat["roomId"] + seat["code"]
    assert seat["hasSocket"] == (1 <= int(seat["code"]) <= 20)

# These guard documentary regressions, not runtime temporal behavior.
boundary = json.loads(
    (CONTRACTS / "examples/04-check-in-boundary.json").read_text("utf-8")
)
assert [
    (s["serverClock"][11:19], s["response"]["status"]) for s in boundary["steps"]
] == [("09:14:59", 200), ("09:15:00", 409), ("09:15:01", 409)]
schemas = common["components"]["schemas"]
assert "const" not in schemas["Room"]["properties"]["disabled"]
assert "personalReservationCount" not in schemas["Availability"]["properties"]
assert schemas["Notification"]["properties"]["channels"]["maxItems"] == 1
assert schemas["ChannelDelivery"]["properties"]["channel"]["const"] == "EMAIL"
assert "scheduledAt" not in schemas["NotificationCreate"]["properties"]
for oid in ("M116", "M117"):
    assert operations[oid][2]["x-phase"] == "P1"
assert operations["M113"][2]["x-phase"] == "P0"
assert "+15min" in operations["M108"][2]["x-permission"]
assert "+16min" not in json.dumps(operations["M108"][2])


def verify_refs(node, owner):
    if isinstance(node, dict):
        if "$ref" in node:
            target, _, pointer = node["$ref"].partition("#")
            destination = (owner.parent / target).resolve() if target else owner
            current = json.loads(destination.read_text(encoding="utf-8"))
            for part in pointer.lstrip("/").split("/") if pointer else []:
                current = current[part.replace("~1", "/").replace("~0", "~")]
        for value in node.values():
            verify_refs(value, owner)
    elif isinstance(node, list):
        for value in node:
            verify_refs(value, owner)


for path in (CONTRACTS / "openapi").glob("*.json"):
    verify_refs(json.loads(path.read_text(encoding="utf-8")), path)
links = 0
markdown_files = [ROOT / "README.md", ROOT / "AGENTS.md"]
for folder in ("contracts", "docs", "backend", "frontend", "database", "tests"):
    markdown_files.extend(
        p for p in (ROOT / folder).rglob("*.md") if "node_modules" not in p.parts
    )
for path in markdown_files:
    # Historical change reports contain quoted patches with links relative to
    # their original files. They are code examples, not live document links.
    text = re.sub(
        r"^```[^\n]*\n.*?^```[^\n]*$",
        "",
        path.read_text(encoding="utf-8"),
        flags=re.M | re.S,
    )
    for target in re.findall(r"\]\(([^\s)]+)\)", text):
        if target.startswith(("https:", "http:")):
            continue
        file_target = unquote(target.split("#", 1)[0])
        assert (path.parent / file_target).exists(), (str(path), target)
        links += 1
print(
    f"Validated 4 OpenAPI documents, local refs, {len(operations)} operations, "
    f"{steps} example exchanges ({negative_requests} intentional invalid request), "
    f"requirement coverage, and {links} local Markdown links in {len(markdown_files)} files."
)
print(
    f"Checked documentary dates in {calendar_examples} calendar examples and "
    f"{application_snapshots} application snapshots; this does not test backend behavior."
)
print("Checked 9 demo rooms, 450 unique seats, and 180 socket markings; no DB import.")
