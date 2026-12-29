"""Cross-resource Sprint 10 acceptance against the current contract catalogue."""
import re
from pathlib import Path
from typing import NamedTuple
from unittest.mock import Mock

import pytest
from fastapi import HTTPException
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from app.core.dependencies import get_current_user
from app.main import app, health_check

CONTRACT = Path(__file__).resolve().parents[2] / "docs/api/api-contract.md"
PUBLIC = {("post", path) for path in (
    "/auth/register", "/auth/login", "/auth/forgot-password",
    "/auth/forgot-password/verify-otp", "/auth/reset-password",
)}
SPRINT10 = {
    ("get", "/notifications/settings"), ("put", "/notifications/settings"),
    ("post", "/notifications/device-token"), ("post", "/auth/logout"),
    ("put", "/auth/change-password"), ("post", "/auth/reset-password"),
}


PLANNED = "\N{CONSTRUCTION SIGN}"  # Contract section 5: decided, but the backend does not serve it yet.
ADDED = "\N{HEAVY PLUS SIGN}"  # Contract section 5: added after task.md.
COLUMNS = ["#", "Method", "Path", "Auth", "Mô tả", "Status", "Pri"]


class Entry(NamedTuple):
    success: str
    planned: bool


def read_catalogue(contract):
    """Read the endpoint table of contract section 5.

    A row that does not fit the known format fails here. Skipping it would
    silently remove an endpoint from every comparison below.
    """
    section = contract.split("\n## 5.", 1)[1].split("\n## 6.", 1)[0]
    rows = [[cell.strip() for cell in line.strip().strip("|").split("|")]
            for line in section.splitlines() if line.startswith("|")]
    assert rows and rows[0] == COLUMNS, "Section 5 must hold one table with the known columns"
    result = {}
    for row in rows[2:]:
        if row[0] == "":
            assert re.fullmatch(r"\*\*.+\*\*", row[1]) and not any(row[2:]), f"Unknown heading row: {row}"
            continue
        assert len(row) == len(COLUMNS), f"Unknown row: {row}"
        number, method, path_cell, _, _, success, _ = row
        match = re.fullmatch(r"`(/[^`?\s]*)(?:\?[^`]*)?`(.*)", path_cell)
        assert re.fullmatch(r"\d+[a-z]?", number) and method in {"GET", "POST", "PUT", "DELETE", "PATCH"}, row
        assert match and re.fullmatch(r"\d{3}", success), f"Unknown path or status: {row}"
        marks = match[2].split()
        assert set(marks) <= {ADDED, PLANNED}, f"Unknown mark: {row}"
        assert "".join(row).count(PLANNED) == marks.count(PLANNED), f"The mark belongs in the path cell: {row}"
        key = method.lower(), match[1]
        assert key not in result, f"Listed twice: {row}"
        result[key] = Entry(success, PLANNED in marks)
    return result


def catalogue():
    result = read_catalogue(CONTRACT.read_text(encoding="utf-8-sig"))
    assert ("get", "/health") in result
    return result


def catalogue_errors(entries, served):
    """Compare in both directions: the mark must be there until the endpoint is, and not longer."""
    built = {key for key, entry in entries.items() if not entry.planned}
    planned = set(entries) - built
    return {
        "missing from backend": built - set(served),
        "served but still marked as planned": planned & set(served),
        "served but not in contract": set(served) - set(entries),
    }


NO_ERRORS = {"missing from backend": set(), "served but still marked as planned": set(),
             "served but not in contract": set()}


def test_resource_catalogue_methods_status_and_security_match_contract():
    entries = catalogue()
    # BE-13 user decision: business resources use /api/v1; canonical health is root.
    entries.pop(("get", "/health"))
    spec = app.openapi()
    actual = {(method, path.removeprefix("/api/v1")): operation
              for path, operations in spec["paths"].items() if path.startswith("/api/v1/")
              for method, operation in operations.items() if method in {"get", "post", "put", "patch", "delete"}}
    assert catalogue_errors(entries, actual) == NO_ERRORS
    expected = {key: entry.success for key, entry in entries.items() if not entry.planned}
    assert set(actual) == set(expected)
    for key, success in expected.items():
        operation = actual[key]
        assert success in operation["responses"]
        assert operation.get("security", []) == ([] if key in PUBLIC else [{"BearerAuth": []}])
        assert operation["summary"] and operation["tags"]
        if key not in PUBLIC:
            assert "401" in operation["responses"]


SAMPLE = """
## 5. Endpoints

🚧 = planned · see `/not-a-row`

| # | Method | Path | Auth | Mô tả | Status | Pri |
|---|---|---|---|---|---|---|
| | **System** | | | | | |
| 1 | GET | `/health` | 🔓 | Alive | 200 | P0 |
| 2 | POST | `/words` ➕ | 🔐 | Create | 201 | P0 |
| 2a | GET | `/words?levelId=&page=` | 🔐 | List | 200 | P0 |
| 2b | POST | `/words/{wordId}/simulate` ➕ 🚧 | 🔐 | Later | 200 | P1 |

## 6. Next
| 9 | GET | `/other-section` 🚧 | 🔐 | Ignored | 200 | P0 |
"""


def test_catalogue_reads_queries_marks_and_only_section_five():
    assert read_catalogue(SAMPLE) == {
        ("get", "/health"): Entry("200", False),
        ("post", "/words"): Entry("201", False),
        ("get", "/words"): Entry("200", False),
        ("post", "/words/{wordId}/simulate"): Entry("200", True),
    }


@pytest.mark.parametrize("old,new", [
    pytest.param("Path | Auth", "Auth | Path", id="columns-moved"),
    pytest.param("`/words` ➕", "/words ➕", id="path-without-backticks"),
    pytest.param("➕ 🚧 |", "➕ (planned) |", id="mark-replaced-by-text"),
    pytest.param("➕ 🚧 | 🔐 | Later", "➕ | 🔐 | 🚧 Later", id="mark-in-another-cell"),
    pytest.param("| POST | `/words` ➕", "| Post | `/words` ➕", id="method-spelling"),
    pytest.param("Create | 201", "Create | Created", id="status-not-a-number"),
    pytest.param("| Create | 201", "| Create a | b | 201", id="extra-column"),
    pytest.param("| 2a | GET", "| | GET", id="number-missing"),
    pytest.param("| 2a | GET | `/words?", "| 2a | POST | `/words?", id="listed-twice"),
])
def test_catalogue_format_change_fails_instead_of_hiding_an_endpoint(old, new):
    assert SAMPLE.count(old) == 1
    with pytest.raises(AssertionError):
        read_catalogue(SAMPLE.replace(old, new))


def test_planned_mark_is_checked_in_both_directions():
    entries = read_catalogue(SAMPLE)
    planned = ("post", "/words/{wordId}/simulate")
    built = set(entries) - {planned}
    assert catalogue_errors(entries, built) == NO_ERRORS
    assert catalogue_errors(entries, built - {("get", "/words")})["missing from backend"] == {("get", "/words")}
    assert catalogue_errors(entries, built | {planned})["served but still marked as planned"] == {planned}
    assert catalogue_errors(entries, built | {("get", "/x")})["served but not in contract"] == {("get", "/x")}


def test_catalogue_without_any_planned_mark_expects_every_endpoint():
    entries = read_catalogue(SAMPLE.replace(" 🚧 |", " |"))
    assert not any(entry.planned for entry in entries.values())
    assert catalogue_errors(entries, entries) == NO_ERRORS
    real = read_catalogue(CONTRACT.read_text(encoding="utf-8-sig").replace(PLANNED, ""))
    assert set(real) == set(catalogue()) and not any(entry.planned for entry in real.values())


def test_health_root_documents_existing_envelope_without_business_alias():
    spec = app.openapi()
    assert "/health" in spec["paths"] and "/api/v1/health" not in spec["paths"]
    assert set(spec["paths"]["/health"]) == {"get"}
    operation = spec["paths"]["/health"]["get"]
    assert operation.get("security", []) == []
    success = operation["responses"]["200"]["content"]["application/json"]["schema"]
    assert "$ref" in success, "Health response must document its existing envelope"
    definitions = spec["components"]["schemas"]
    envelope = definitions[success["$ref"].rsplit("/", 1)[1]]
    assert set(envelope["properties"]) == {"status", "message", "data", "error"}
    health = definitions["HealthDto"]
    assert set(health["properties"]) == set(health["required"]) == {"service", "version", "database"}
    assert "503" in operation["responses"]


def test_health_unavailable_keeps_503_without_driver_details():
    # Unit-only argument double; the real TCP smoke never overrides get_db/auth.
    db = Mock()
    db.execute.side_effect = RuntimeError("synthetic-private-driver-detail")
    with pytest.raises(HTTPException) as caught:
        health_check(db)
    assert caught.value.status_code == 503
    assert caught.value.detail == "Service Unavailable"


@pytest.mark.parametrize("method,path", [("POST", "/health"), ("GET", "/api/v1/auth/login"),
                                        ("PATCH", "/api/v1/notifications/settings")])
def test_wrong_method_preserves_405_contract_and_trace(method, path):
    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.request(method, path, headers={"X-Request-Id": "be13-wrong-method"})
    assert response.status_code == 405
    payload = response.json()
    assert set(payload) == {"status", "message", "data", "error"}
    assert payload["status"] is False and payload["data"] is None
    assert payload["error"]["type"] == "method-not-allowed"
    assert payload["error"]["traceId"] == response.headers["X-Request-Id"] == "be13-wrong-method"
    assert response.headers["Allow"]


def dependency_calls(dependency):
    return {dependency.call} | {call for child in dependency.dependencies for call in dependency_calls(child)}


def test_every_protected_resource_has_real_current_user_dependency():
    routes = [route for route in app.routes if isinstance(route, APIRoute) and route.path.startswith("/api/v1/")]
    # FastAPI may retain included routers as nested route containers. The flattened
    # dependency inventory comes from the same route graph used by OpenAPI.
    def flatten(items):
        for item in items:
            if isinstance(item, APIRoute):
                yield item
            elif hasattr(item, "original_router"):
                yield from flatten(item.original_router.routes)

    if not routes:
        routes = list(flatten(app.routes))
    assert routes
    entries = catalogue()
    built = {key for key, entry in entries.items() if not entry.planned}
    checked = set()
    for route in routes:
        relative = route.path.removeprefix("/api/v1")
        assert route.methods is not None
        for method in route.methods:
            if relative.startswith("/") and (method.lower(), relative) in entries and relative != "/health":
                calls = dependency_calls(route.dependant)
                assert (get_current_user in calls) is ((method.lower(), relative) not in PUBLIC)
                checked.add((method.lower(), relative))
    assert checked == built - {("get", "/health")}


def referenced_properties(schema, definitions, seen=None):
    seen = set() if seen is None else seen
    result = set(schema.get("properties", {}))
    if "$ref" in schema:
        name = schema["$ref"].rsplit("/", 1)[1]
        if name not in seen:
            result |= referenced_properties(definitions[name], definitions, seen | {name})
    for key in ("anyOf", "oneOf", "allOf"):
        for item in schema.get(key, []):
            result |= referenced_properties(item, definitions, seen)
    for item in schema.get("properties", {}).values():
        result |= referenced_properties(item, definitions, seen)
    return result


def test_sprint10_success_and_error_envelopes_hide_storage_metadata():
    spec = app.openapi()
    definitions = spec["components"]["schemas"]
    for method, path in SPRINT10:
        operation = spec["paths"]["/api/v1" + path][method]
        for code, response in operation["responses"].items():
            if code == "200" or code in {"400", "401", "422", "500"}:
                schema = response["content"]["application/json"]["schema"]
                envelope = definitions[schema["$ref"].rsplit("/", 1)[1]]
                assert set(envelope["properties"]) == {"status", "message", "data", "error"}
                fields = referenced_properties(envelope["properties"]["data"], definitions)
                assert not fields & {"passwordHash", "password_hash", "authVersion", "auth_version", "av",
                                     "generation", "registrationRevision", "updatedAt", "fcmToken", "userId"}
        if method != "get":
            assert "422" in operation["responses"]
    for method, path in (("post", "/notifications/device-token"), ("post", "/auth/logout"),
                         ("post", "/auth/reset-password")):
        ref = spec["paths"]["/api/v1" + path][method]["responses"]["200"]["content"]["application/json"]["schema"]["$ref"]
        assert definitions[ref.rsplit("/", 1)[1]]["properties"]["data"]["type"] == "null"
    ref = spec["paths"]["/api/v1/auth/change-password"]["put"]["responses"]["200"]["content"]["application/json"]["schema"]["$ref"]
    fields = referenced_properties(definitions[ref.rsplit("/", 1)[1]]["properties"]["data"], definitions)
    assert {"accessToken", "tokenType", "expiresIn", "user"} <= fields
