"""Real installed SDK objects; every send is intercepted, never dry_run/network."""
import socket
from importlib.metadata import version
from typing import Any
from unittest.mock import Mock

import firebase_admin
import google.auth
import pytest
from app.services.firebase_notification_transport import FirebaseNotificationTransport
from app.services.notification_payload import (
    NotificationPayloadError,
    build_notification_payload,
)
from app.services.notification_service import NotificationService
from app.services.notification_transport import (
    NotificationTransportError,
    NotificationWiringError,
)
from firebase_admin import App, credentials, exceptions, messaging
from google.auth.credentials import AnonymousCredentials
from requests.exceptions import Timeout
from tests.notification_fakes import FakeNotificationTransport

SDK_SEND = messaging.send


def forbidden(*args, **kwargs):
    raise AssertionError("Network/credentials/default app access is forbidden in offline tests")


@pytest.fixture(autouse=True)
def offline_boundary(monkeypatch):
    monkeypatch.setattr(socket.socket, "connect", forbidden)
    monkeypatch.setattr(socket, "create_connection", forbidden)
    monkeypatch.setattr(socket, "getaddrinfo", forbidden)
    monkeypatch.setattr(google.auth, "default", forbidden)
    monkeypatch.setattr(firebase_admin, "initialize_app", forbidden)
    monkeypatch.setattr(firebase_admin, "get_app", forbidden)
    monkeypatch.setattr(credentials, "Certificate", forbidden)
    monkeypatch.setattr(credentials, "ApplicationDefault", forbidden)
    monkeypatch.setattr(messaging, "send", forbidden)


@pytest.fixture
def explicit_app():
    # SDK App class with inert synthetic credentials; no initialize_app, ADC or
    # global registration. Only the send boundary is mocked in adapter tests.
    return App("offline-synthetic", AnonymousCredentials(), {"projectId": "offline-synthetic"})


def payload():
    return build_notification_payload("review_due", title="Đến giờ ôn từ!", body="Bạn có 12 từ cần ôn hôm nay.")


def test_installed_sdk_signature_and_version_match_existing_pin():
    import inspect

    assert firebase_admin.__version__ == version("firebase-admin") == "7.7.0"
    assert {"token", "fid", "data"} <= set(inspect.signature(messaging.Message).parameters)
    assert set(inspect.signature(SDK_SEND).parameters) == {"message", "dry_run", "app"}


def test_fake_is_explicit_and_returns_synthetic_ids_with_exact_requests():
    fake = FakeNotificationTransport()
    service = NotificationService(fake)
    token = " \tsynthetic-MiXeD-é \t"
    first = payload()
    assert service.send(token=token, payload=first) == "synthetic-notification-1"
    assert service.send(token=token, payload=first) == "synthetic-notification-2"
    assert fake.requests == [(token, first.to_data()), (token, first.to_data())]
    fake.requests[0][1]["title"] = "Changed recorded dictionary"
    assert fake.requests[1][1] == first.to_data()
    assert FakeNotificationTransport().requests == []


def test_fake_error_propagates_without_false_success_or_retry():
    error = RuntimeError("Synthetic offline failure")
    fake = FakeNotificationTransport(error=error)
    with pytest.raises(RuntimeError) as caught:
        NotificationService(fake).send(token="synthetic", payload=payload())
    assert caught.value is error and len(fake.requests) == 1


@pytest.mark.parametrize("missing", [None, object()])
def test_service_requires_explicit_transport(missing):
    with pytest.raises(NotificationWiringError):
        NotificationService(missing)


@pytest.mark.parametrize("missing", [None, object()])
def test_adapter_requires_explicit_app_without_default_fallback(missing):
    with pytest.raises(NotificationWiringError):
        FirebaseNotificationTransport(missing)


@pytest.mark.parametrize("token", ["", " \t ", None, 12])
def test_invalid_target_never_calls_transport(token):
    fake = FakeNotificationTransport()
    with pytest.raises(ValueError):
        NotificationService(fake).send(token=token, payload=payload())
    assert fake.requests == []


def test_invalid_payload_never_calls_transport():
    fake = FakeNotificationTransport()
    invalid: Any = {"type": "unknown"}
    with pytest.raises(NotificationPayloadError):
        NotificationService(fake).send(token="synthetic", payload=invalid)
    assert fake.requests == []


@pytest.mark.parametrize("kind,link", [("daily_reminder", "englishlearning://home"), ("review_due", "englishlearning://review")])
@pytest.mark.parametrize("token", [" synthetic-MiXeD ", "synthetic-é", "synthetic-e\u0301", "x" * 4096, "詞" * 4096])
def test_sdk_message_is_real_exact_data_only_and_explicit_app(monkeypatch, explicit_app, kind, link, token):
    sent = Mock(return_value="projects/offline/messages/synthetic-accepted")
    monkeypatch.setattr(messaging, "send", sent)
    data = build_notification_payload(kind, title="Đến giờ ôn từ!", body="Bạn có 12 từ cần ôn hôm nay.").to_data()
    before = data.copy()
    with pytest.warns(DeprecationWarning, match="Message.token is deprecated"):
        result = FirebaseNotificationTransport(explicit_app).send(token=token, data=data)
    assert result == "projects/offline/messages/synthetic-accepted"
    sent.assert_called_once()
    message = sent.call_args.args[0]
    assert isinstance(message, messaging.Message)
    assert message.data is not None
    assert message.token == token and message.fid is None
    assert sent.call_args.kwargs == {"app": explicit_app}
    assert message.data == before == data and message.data["deepLink"] == link
    assert all(getattr(message, field) is None for field in ("notification", "android", "webpush", "apns", "fcm_options", "topic", "condition"))
    # Real SDK encoder too: no HTTP client/app service is created by encoding.
    assert messaging._MessagingService.encode_message(message) == {"token": token, "data": before}
    message.data["title"] = "SDK-side mutation"
    assert data == before


def test_two_sends_have_independent_sdk_dicts_and_no_app_singleton(monkeypatch, explicit_app):
    sent = Mock(return_value="synthetic-id")
    monkeypatch.setattr(messaging, "send", sent)
    other_app = App("offline-other", AnonymousCredentials(), {"projectId": "offline-other"})
    first, second = FirebaseNotificationTransport(explicit_app), FirebaseNotificationTransport(other_app)
    with pytest.warns(DeprecationWarning, match="Message.token is deprecated"):
        first.send(token="synthetic", data=payload().to_data())
    with pytest.warns(DeprecationWarning, match="Message.token is deprecated"):
        second.send(token="synthetic", data=payload().to_data())
    calls = sent.call_args_list
    calls[0].args[0].data["title"] = "Changed"
    assert calls[1].args[0].data == payload().to_data()
    assert calls[0].kwargs["app"] is explicit_app and calls[1].kwargs["app"] is other_app


@pytest.mark.parametrize("bad_data", [
    {"type": "unknown"},
    {"type": "review_due", "deepLink": "englishlearning://home", "title": "Title", "body": "Body"},
    {"type": "review_due", "deepLink": "englishlearning://review", "title": "Title", "body": 12},
])
def test_bad_mapping_is_rejected_before_sdk_send(monkeypatch, explicit_app, bad_data):
    sent = Mock(side_effect=forbidden)
    monkeypatch.setattr(messaging, "send", sent)
    with pytest.raises(NotificationPayloadError):
        FirebaseNotificationTransport(explicit_app).send(token="synthetic", data=bad_data)
    sent.assert_not_called()


@pytest.mark.parametrize("factory,code", [
    (ValueError, None),
    (exceptions.InvalidArgumentError, "INVALID_ARGUMENT"),
    (messaging.UnregisteredError, "NOT_FOUND"),
    (messaging.QuotaExceededError, "RESOURCE_EXHAUSTED"),
    (Timeout, None),
    (TimeoutError, None),
])
def test_sdk_errors_keep_code_type_cause_and_safe_message_without_retry(monkeypatch, explicit_app, caplog, factory, code):
    unsafe = "synthetic-secret-token-and-credential"
    original = factory(unsafe)
    sent = Mock(side_effect=original)
    monkeypatch.setattr(messaging, "send", sent)
    with pytest.warns(DeprecationWarning, match="Message.token is deprecated"), pytest.raises(NotificationTransportError) as caught:
        NotificationService(FirebaseNotificationTransport(explicit_app)).send(token=unsafe, payload=payload())
    sent.assert_called_once()
    assert caught.value.__cause__ is original and caught.value.provider_code == code
    assert str(caught.value) == "Notification transport failed"
    assert unsafe not in str(caught.value) + repr(caught.value) + caplog.text


@pytest.mark.parametrize("result", [None, "", 12])
def test_sdk_missing_result_is_wiring_error_not_success(monkeypatch, explicit_app, result):
    sent = Mock(return_value=result)
    monkeypatch.setattr(messaging, "send", sent)
    with pytest.warns(DeprecationWarning, match="Message.token is deprecated"), pytest.raises(NotificationWiringError):
        FirebaseNotificationTransport(explicit_app).send(token="synthetic", data=payload().to_data())
    sent.assert_called_once()
