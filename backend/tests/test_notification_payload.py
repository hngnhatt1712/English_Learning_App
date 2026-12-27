"""Offline contract data payload validation and ownership of dictionaries."""
from dataclasses import FrozenInstanceError
from typing import Any

import pytest
from app.services.notification_payload import (
    NotificationPayload,
    NotificationPayloadError,
    build_notification_payload,
)


@pytest.mark.parametrize("kind,link", [
    ("daily_reminder", "englishlearning://home"),
    ("review_due", "englishlearning://review"),
])
def test_payload_exact_four_string_keys_unicode_and_mapping(kind, link):
    data = build_notification_payload(kind, title="Đến giờ ôn từ!", body="Bạn có 12 từ cần ôn hôm nay.").to_data()
    assert data == {"type": kind, "deepLink": link, "title": "Đến giờ ôn từ!", "body": "Bạn có 12 từ cần ôn hôm nay."}
    assert all(isinstance(key, str) and isinstance(value, str) for key, value in data.items())


@pytest.mark.parametrize("kind", ["unknown", "", "REVIEW_DUE", None, True, 12, [], {}])
def test_builder_rejects_unknown_or_wrong_type_without_coercion(kind):
    with pytest.raises(NotificationPayloadError):
        build_notification_payload(kind, title="Title", body="Body")


@pytest.mark.parametrize("field", ["type", "deepLink", "title", "body"])
@pytest.mark.parametrize("value", [None, True, 12, [], {}])
def test_each_data_value_must_be_string(field, value):
    data: dict[Any, Any] = build_notification_payload("review_due", title="Title", body="Body").to_data()
    data[field] = value
    with pytest.raises(NotificationPayloadError):
        NotificationPayload.from_data(data)


@pytest.mark.parametrize("mutation", ["missing", "extra", "nonstring_key", "mismatched_link", "unknown_type"])
def test_raw_mapping_rejects_wrong_shape_or_mapping(mutation):
    data: dict[Any, Any] = build_notification_payload("review_due", title="Title", body="Body").to_data()
    if mutation == "missing":
        del data["title"]
    elif mutation == "extra":
        data["notification"] = "forbidden"
    elif mutation == "nonstring_key":
        data[1] = "forbidden"
    elif mutation == "mismatched_link":
        data["deepLink"] = "englishlearning://home"
    else:
        data["type"] = "unknown"
    with pytest.raises(NotificationPayloadError):
        NotificationPayload.from_data(data)


def test_direct_constructor_also_rejects_wrong_mapping():
    with pytest.raises(NotificationPayloadError):
        NotificationPayload(type="review_due", deep_link="englishlearning://home", title="Title", body="Body")


def test_payload_is_immutable_input_unmodified_and_outputs_independent():
    original = {"type": "review_due", "deepLink": "englishlearning://review", "title": "Title", "body": "Body"}
    snapshot = original.copy()
    payload = NotificationPayload.from_data(original)
    other = build_notification_payload("daily_reminder", title="Other title", body="Other body")
    first, second = payload.to_data(), payload.to_data()
    first["title"] = "Mutated output"
    original["body"] = "Mutated input"
    assert second == snapshot == payload.to_data()
    assert other.to_data()["title"] == "Other title"
    field_name = "title"
    with pytest.raises(FrozenInstanceError):
        setattr(payload, field_name, "Changed")


@pytest.mark.parametrize("field", ["title", "body"])
def test_builder_does_not_stringify_content(field):
    content: dict[str, Any] = {"title": "Title", "body": "Body"}
    content[field] = 12
    with pytest.raises(NotificationPayloadError):
        build_notification_payload("review_due", **content)
