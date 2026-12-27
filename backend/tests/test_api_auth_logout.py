"""Opaque logout token schema and the existing optional-body/OpenAPI contract."""
import random
import string

import pytest
from app.schemas.auth import LogoutRequest
from pydantic import ValidationError


@pytest.mark.parametrize("token", [
    " synthetic-MiXeD ", "synthetic-é", "synthetic-e\u0301",
    "".join(random.Random(517).choices(string.ascii_letters + string.digits, k=4096)),
    "".join(chr(0x4E00 + n) for n in range(4096)),
])
def test_logout_preserves_exact_opaque_token(token):
    parsed = LogoutRequest.model_validate({"fcmToken": token})
    assert parsed.fcm_token == token
    assert token not in repr(parsed)


@pytest.mark.parametrize("values", [{}, {"fcmToken": None}, {"unknown": "ignored"}])
def test_absent_and_null_remain_optional(values):
    assert LogoutRequest.model_validate(values).fcm_token is None


@pytest.mark.parametrize("token", ["", " ", "\t\r\n", "x" * 4097, 1, True, [], {}])
def test_invalid_token_is_rejected_without_mutation(token):
    with pytest.raises(ValidationError):
        LogoutRequest.model_validate({"fcmToken": token})


def test_alias_unknown_fields_and_no_owner_input():
    parsed = LogoutRequest.model_validate({"fcm_token": " synthetic ", "userId": "ignored", "user_id": "ignored"})
    assert parsed.model_dump(by_alias=True) == {"fcmToken": " synthetic "}


def test_openapi_keeps_optional_body_nullable_token_and_security():
    from app.main import app

    spec = app.openapi()
    route = spec["paths"]["/api/v1/auth/logout"]
    assert set(route) == {"post"}
    op = route["post"]
    assert op["security"] == [{"BearerAuth": []}]
    assert not op["requestBody"].get("required", False)
    shape = spec["components"]["schemas"]["LogoutRequest"]
    assert set(shape["properties"]) == {"fcmToken"} and not shape.get("required")
    options = shape["properties"]["fcmToken"]["anyOf"]
    assert {item["type"] for item in options} == {"string", "null"}
    token = next(item for item in options if item["type"] == "string")
    assert token["minLength"] == 1 and token["maxLength"] == 4096
    assert "401" in op["responses"] and "422" in op["responses"]
    assert "data" in spec["components"]["schemas"][op["responses"]["200"]["content"]["application/json"]["schema"]["$ref"].rsplit("/", 1)[1]]["properties"]
