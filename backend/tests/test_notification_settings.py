"""Settings schema/OpenAPI contract; no application database connection."""
import pytest
from app.schemas.notification import (
    NotificationSettingsDto,
    NotificationSettingsUpdateRequest,
)
from pydantic import ValidationError

VALID = {"dailyReminderEnabled": False, "reminderTime": "07:30", "reviewReminderEnabled": True}


@pytest.mark.parametrize("field", list(VALID))
def test_each_request_field_is_required(field):
    with pytest.raises(ValidationError) as caught:
        NotificationSettingsUpdateRequest.model_validate({key: value for key, value in VALID.items() if key != field})
    assert caught.value.errors()[0]["loc"] == (field,)
    assert caught.value.errors()[0]["type"] == "missing"


@pytest.mark.parametrize("clock", ["00:00", "07:30", "20:00", "23:59"])
def test_valid_clocks_and_false_are_unchanged(clock):
    values = VALID | {"reminderTime": clock, "reviewReminderEnabled": False}
    assert NotificationSettingsUpdateRequest.model_validate(values).model_dump(by_alias=True) == values
    assert NotificationSettingsDto.model_validate(values).model_dump(by_alias=True) == values


@pytest.mark.parametrize("field", ["dailyReminderEnabled", "reviewReminderEnabled"])
@pytest.mark.parametrize("value", ["true", "false", 0, 1, 0.0, [], {}, None])
def test_boolean_coercion_is_not_allowed(field, value):
    with pytest.raises(ValidationError):
        NotificationSettingsUpdateRequest.model_validate(VALID | {field: value})


def test_camelmodel_alias_and_unknown_field_policy_is_preserved():
    fields = {"daily_reminder_enabled": False, "reminder_time": "07:30", "review_reminder_enabled": True}
    parsed = NotificationSettingsUpdateRequest.model_validate(fields | {"userId": "ignored", "user_id": "ignored"})
    assert parsed.model_dump(by_alias=True) == VALID
    # Pydantic/CamelModel prefers the declared alias when both forms are sent.
    assert NotificationSettingsUpdateRequest.model_validate(fields | {"reminderTime": "23:59"}).reminder_time == "23:59"


def test_main_app_registers_only_get_put_settings_and_documents_wire_shape():
    from app.main import app

    spec = app.openapi()
    assert {path for path in spec["paths"] if path.startswith("/api/v1/notifications")} == {
        "/api/v1/notifications/settings", "/api/v1/notifications/device-token",
    }
    operations = spec["paths"]["/api/v1/notifications/settings"]
    assert set(operations) == {"get", "put"}
    assert "requestBody" not in operations["get"]
    assert operations["put"]["requestBody"]["required"] is True
    schemas = spec["components"]["schemas"]
    for method in ("get", "put"):
        operation = operations[method]
        assert operation["security"] == [{"BearerAuth": []}]
        assert spec["components"]["securitySchemes"]["BearerAuth"]["scheme"] == "bearer"
        assert "401" in operation["responses"]
        envelope_ref = operation["responses"]["200"]["content"]["application/json"]["schema"]["$ref"]
        envelope = schemas[envelope_ref.rsplit("/", 1)[1]]
        assert set(envelope["properties"]) == {"status", "message", "data", "error"}
    request_ref = operations["put"]["requestBody"]["content"]["application/json"]["schema"]["$ref"]
    request = schemas[request_ref.rsplit("/", 1)[1]]
    for shape in (request, schemas["NotificationSettingsDto"]):
        assert set(shape["properties"]) == set(shape["required"]) == set(VALID)
        assert shape["properties"]["dailyReminderEnabled"]["type"] == "boolean"
        assert shape["properties"]["reviewReminderEnabled"]["type"] == "boolean"
        clock = shape["properties"]["reminderTime"]
        assert clock["type"] == "string" and clock["minLength"] == clock["maxLength"] == 5
        assert "pattern" in clock and all("default" not in prop for prop in shape["properties"].values())
    assert "422" in operations["put"]["responses"]
