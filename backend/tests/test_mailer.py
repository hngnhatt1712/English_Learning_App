"""The SMTP connection must check the certificate of the mail server before it sends anything."""
import logging
import ssl

import pytest

from app.core import mailer


class FakeSmtp:
    """Records the calls of one connection. `tls_error` is raised by starttls()."""

    def __init__(self, tls_error=None):
        self.tls_error = tls_error
        self.calls = []
        self.context = None

    def __call__(self, host, port, timeout):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def starttls(self, *, context=None):
        self.calls.append("starttls")
        self.context = context
        if self.tls_error is not None:
            raise self.tls_error

    def login(self, user, password):
        self.calls.append("login")

    def send_message(self, message):
        self.calls.append("send_message")


def send(monkeypatch, smtp):
    monkeypatch.setattr(mailer.smtplib, "SMTP", smtp)
    mailer.SmtpEmailSender(
        host="smtp.example.test", port=587, username="user", password="Synthetic1x",
        from_email="noreply@example.test", use_tls=True,
    ).send_otp_email("user@example.test", "123456")


def test_starttls_checks_the_certificate_and_the_host_name(monkeypatch):
    smtp = FakeSmtp()
    send(monkeypatch, smtp)
    assert smtp.context.verify_mode == ssl.CERT_REQUIRED
    assert smtp.context.check_hostname is True
    assert smtp.calls == ["starttls", "login", "send_message"]


@pytest.mark.parametrize("error", [
    ssl.SSLCertVerificationError(1, "self-signed certificate"), ssl.SSLError(1, "handshake failure"),
])
def test_certificate_error_stops_before_login_and_does_not_reach_the_caller(monkeypatch, caplog, error):
    smtp = FakeSmtp(tls_error=error)
    with caplog.at_level(logging.DEBUG):
        send(monkeypatch, smtp)
    assert smtp.calls == ["starttls"]
    assert [record.getMessage() for record in caplog.records if record.name == "app.mailer"] == ["email_send_failed"]
