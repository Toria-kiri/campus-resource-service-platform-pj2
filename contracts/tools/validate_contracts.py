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
                assert "UserSession" in schemes, oid
            if method != "get" and "UserSession" in schemes:
                assert any(
                    p["name"] == "X-CSRF-Token" and p["required"]
                    for p in operation["parameters"]
                ), oid
            assert {"U01", "U09"}.issubset(operation["x-review-blockers"])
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
        if "UserSession" in schemes:
            assert "cookie" in headers, (file.name, oid, "missing session placeholder")
        elif "ServiceBearer" in schemes:
            assert "authorization" in headers, (
                file.name,
                oid,
                "missing service placeholder",
            )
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
assert not set(operations).intersection({f"D{i}" for i in range(22, 28)})
for mod, n in (("M1", 24), ("M2", 23), ("M3", 24)):
    expected = {mod + "-R" + str(i).zfill(2) for i in range(1, n + 1)}
    expected.update(mod + "-F" + str(i).zfill(2) for i in range(1, 7))
    for req in expected:
        assert "| " + req + " |" in trace, req
        assert any(req in o[2]["x-requirements"] for o in operations.values()), req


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
for path in CONTRACTS.rglob("*.md"):
    text = path.read_text(encoding="utf-8")
    for target in re.findall(r"\]\(([^\s)]+)\)", text):
        if target.startswith(("https:", "http:")):
            continue
        file_target = unquote(target.split("#", 1)[0])
        assert (path.parent / file_target).exists(), (str(path), target)
        links += 1
print(
    f"Validated 4 OpenAPI documents, local refs, {len(operations)} operations, "
    f"{steps} example exchanges ({negative_requests} intentional invalid request), "
    f"requirement coverage, and {links} local Markdown links."
)
print(
    f"Checked documentary dates in {calendar_examples} calendar examples and "
    f"{application_snapshots} application snapshots; this does not test backend behavior."
)
