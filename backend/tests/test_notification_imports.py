"""Fresh-process import guard: no credentials, Firebase init/send, DB or sockets."""
import os
import subprocess
import sys
import textwrap
from uuid import uuid4


def test_fresh_import_and_api_auth_do_not_require_firebase_credentials():
    code = textwrap.dedent('''
        import asyncio
        import builtins
        import importlib
        import socket
        from pathlib import Path

        # Windows asyncio creates a local socketpair for its self-pipe. Create
        # that loop before blocking connect; all app/SDK work stays guarded.
        loop = asyncio.new_event_loop()

        def forbidden(*args, **kwargs):
            raise AssertionError("Forbidden network/credentials/DB side effect")

        original_open = builtins.open
        original_path_open = Path.open
        def guarded_open(path, *args, **kwargs):
            if str(path).endswith(".env"):
                raise AssertionError("Real env file must not be opened")
            return original_open(path, *args, **kwargs)
        def guarded_path_open(path, *args, **kwargs):
            if str(path).endswith(".env"):
                raise AssertionError("Real env file must not be opened")
            return original_path_open(path, *args, **kwargs)

        socket.socket.connect = forbidden
        socket.create_connection = forbidden
        socket.getaddrinfo = forbidden
        builtins.open = guarded_open
        Path.open = guarded_path_open
        import firebase_admin
        import google.auth
        from firebase_admin import credentials, messaging
        from pydantic_settings.sources.providers.dotenv import DotEnvSettingsSource
        from sqlalchemy.engine import Engine
        DotEnvSettingsSource._read_env_files = lambda self: {}
        Engine.connect = forbidden
        firebase_admin.initialize_app = forbidden
        firebase_admin.get_app = forbidden
        credentials.Certificate = forbidden
        credentials.ApplicationDefault = forbidden
        google.auth.default = forbidden
        messaging.send = forbidden
        before = dict(firebase_admin._apps)
        for module in (
            "app.services.notification_payload", "app.services.notification_transport",
            "app.services.notification_service", "app.services.firebase_notification_transport",
        ):
            importlib.import_module(module)
        from app.main import app
        from fastapi.testclient import TestClient
        with TestClient(app, backend_options={"loop_factory": lambda: loop}) as client:
            for method, path, body in (
                ("post", "/api/v1/auth/logout", {"fcmToken": None}),
                ("get", "/api/v1/notifications/settings", None),
                ("put", "/api/v1/notifications/settings", {"dailyReminderEnabled": True, "reminderTime": "20:00", "reviewReminderEnabled": True}),
                ("post", "/api/v1/notifications/device-token", {"fcmToken": "synthetic", "platform": "android"}),
            ):
                response = client.request(method, path, json=body)
                assert response.status_code == 401
                assert response.json()["error"]["type"] == "unauthorized"
            assert client.get("/").status_code == 200
            spec = client.get("/openapi.json").json()
            assert "/api/v1/notifications/settings" in spec["paths"]
            assert not any("send" in path for path in spec["paths"])
        assert dict(firebase_admin._apps) == before
        print("offline imports and unauthenticated API regression passed")
    ''')
    # Keep platform essentials, never inherit app/credential/ADC environment.
    env = {key: value for key, value in os.environ.items() if key.upper() in {
        "PATH", "SYSTEMROOT", "TEMP", "TMP", "USERPROFILE", "LOCALAPPDATA", "APPDATA",
    }}
    env.update(DATABASE_URL="postgresql+psycopg2://offline_test@127.0.0.1:9/no_connection_allowed",
               JWT_SECRET_KEY=uuid4().hex, ENV="development", MEDIA_BASE_URL="http://10.0.2.2:8000/static/",
               PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8")
    result = subprocess.run([sys.executable, "-"], input=code, env=env, capture_output=True, text=True, encoding="utf-8", timeout=45, check=False)
    assert result.returncode == 0, result.stderr
    assert "offline imports and unauthenticated API regression passed" in result.stdout
