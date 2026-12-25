"""Device registration schema and OpenAPI; tokens here are synthetic only."""
import pytest
from app.models import DeviceToken
from app.schemas.notification import DeviceTokenRequest
from pydantic import ValidationError
from sqlalchemy import String


@pytest.mark.parametrize("value", ["synthetic-MiXeD_123", " synthetic-MiXeD_123 ", "synthetic-\u00e9", "x" * 4096])
def test_token_is_opaque_and_not_normalized(value):
    payload = DeviceTokenRequest.model_validate({"fcmToken": value, "platform": "android"})
    assert payload.fcm_token == value
    assert value not in repr(payload)


@pytest.mark.parametrize("field", ["fcmToken", "platform"])
def test_both_fields_required(field):
    values = {"fcmToken": "synthetic-valid", "platform": "android"}
    with pytest.raises(ValidationError) as caught:
        DeviceTokenRequest.model_validate({key: value for key, value in values.items() if key != field})
    assert caught.value.errors()[0]["loc"] == (field,)


def test_alias_extra_and_storage_capacity_match_existing_rules():
    parsed = DeviceTokenRequest.model_validate({"fcm_token": "synthetic-preserve", "platform": "android", "userId": "ignored"})
    assert parsed.model_dump(by_alias=True) == {"fcmToken": "synthetic-preserve", "platform": "android"}
    schema = DeviceTokenRequest.model_json_schema()
    token = schema["properties"]["fcmToken"]
    assert token["minLength"] == 1
    token_type = DeviceToken.__table__.c.fcm_token.type
    assert isinstance(token_type, String)
    assert token["maxLength"] == token_type.length == 4096
    assert "pattern" not in token


def test_main_app_exposes_only_the_contract_notification_routes():
    from app.main import app

    spec = app.openapi()
    paths = spec["paths"]
    assert {path for path in paths if path.startswith("/api/v1/notifications")} == {
        "/api/v1/notifications/settings", "/api/v1/notifications/device-token",
    }
    assert set(paths["/api/v1/notifications/settings"]) == {"get", "put"}
    route = paths["/api/v1/notifications/device-token"]
    assert set(route) == {"post"}
    operation = route["post"]
    assert operation["security"] == [{"BearerAuth": []}]
    assert "401" in operation["responses"] and "422" in operation["responses"]
    assert "409" not in operation["responses"] and operation["requestBody"]["required"]
    schemas = spec["components"]["schemas"]
    ref = operation["requestBody"]["content"]["application/json"]["schema"]["$ref"]
    request = schemas[ref.rsplit("/", 1)[1]]
    assert set(request["properties"]) == set(request["required"]) == {"fcmToken", "platform"}
    assert request["properties"]["platform"]["const"] == "android"
    ref = operation["responses"]["200"]["content"]["application/json"]["schema"]["$ref"]
    response = schemas[ref.rsplit("/", 1)[1]]
    assert set(response["properties"]) == {"status", "message", "data", "error"}
    assert response["properties"]["data"]["type"] == "null"
