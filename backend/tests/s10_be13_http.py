"""Real loopback HTTP smoke on verified dev DB; task-owned users/process only."""
import hashlib
import json
import os
import secrets
import signal
import socket
import subprocess
import sys
import time
import traceback
from pathlib import Path
from uuid import UUID, uuid4

import httpx
from sqlalchemy import delete, func, select, text
from sqlalchemy.orm import Session

from app.models import (
    DeviceToken,
    NotificationSettings,
    ReminderEvent,
    User,
    UserRoundProgress,
    UserVocabularyProgress,
)
from tests.s10_be13_dev import DOCS, HEAD, POINTER, ROOT, gate, save, snapshot


def prove_server(pid, launcher_pid, run, port):
    if os.name != "nt":
        assert pid == launcher_pid
        return
    code = (f"$ownedProc=Get-CimInstance Win32_Process -Filter 'ProcessId={pid}'; "
            f"if (-not $ownedProc -or $ownedProc.ParentProcessId -ne {launcher_pid} "
            f"-or -not $ownedProc.CommandLine.Contains('{run}') -or -not $ownedProc.CommandLine.Contains('{port}')) "
            "{ exit 1 }; Write-Output 'owned-child-verified'")
    result = subprocess.run(["powershell", "-NoProfile", "-Command", code], capture_output=True, timeout=20, check=False)
    assert result.returncode == 0, "Owned child process identity mismatch"


def smoke():
    backup = json.loads(POINTER.read_text(encoding="utf8"))
    directory = Path(backup["directory"])
    assert not (DOCS / "sprint-10-be13-http.json").exists(), "Do not replay smoke writes"
    engine, _url, identity, container_id = gate()
    assert identity == backup["identity"] and container_id == backup["container_id"]
    baseline = json.loads((directory / "before.json").read_text())
    with engine.connect() as conn, conn.begin():
        conn.execute(text("SET TRANSACTION READ ONLY"))
        assert conn.scalar(text("SELECT version_num FROM alembic_version")) == HEAD
        assert snapshot(conn, baseline["columns"]) == baseline
    with socket.socket() as reservation:
        reservation.bind(("127.0.0.1", 0))
        port = reservation.getsockname()[1]
    server_record = directory / "server.json"
    wrapper = f'''
import hashlib,json,os,sys
from pathlib import Path
from sqlalchemy import text
from app.main import app
from app.core.config import settings
from app.database.session import engine
import app.main as source
import uvicorn
assert settings.ENV == 'development'
assert not app.dependency_overrides
with engine.connect() as conn, conn.begin():
    conn.execute(text('SET TRANSACTION READ ONLY'))
    db=conn.scalar(text('SELECT current_database()'))
    system=conn.scalar(text('SELECT system_identifier::text FROM pg_control_system()'))
    revision=conn.scalar(text('SELECT version_num FROM alembic_version'))
    assert db == {identity['db']!r} and system == {identity['system_identifier']!r} and revision == {HEAD!r}
    receipt={{'pid':os.getpid(),'python':sys.executable,'source':source.__file__,
              'source_sha256':hashlib.sha256(Path(source.__file__).read_bytes()).hexdigest(),
              'db':db,'system_identifier':system,'revision':revision,'engine_backend_pid':conn.scalar(text('SELECT pg_backend_pid()')),
              'dependency_overrides':False,'host':'127.0.0.1','port':{port}}}
Path({str(server_record)!r}).write_text(json.dumps(receipt,indent=2),encoding='utf8')
uvicorn.run(app,host='127.0.0.1',port={port},access_log=False,log_level='warning')
'''
    report = {"status": "running", "requests": [], "resources": [], "fcm": "NOT_SENT_NO_DESIGNATED_REAL_DEVICE", "server_stopped": False}
    password = "Smoke" + secrets.token_hex(9) + "7"
    new_password = "Changed" + secrets.token_hex(9) + "8"
    accounts = [{"id": None, "username": backup["run"].lower() + suffix,
                 "email": backup["run"].lower() + suffix + "@example.com"} for suffix in ("_a", "_c")]
    save(directory / "resources.json", accounts)  # identity registry before any HTTP write
    clients = [httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=15, trust_env=False) for _ in range(3)]
    log = (directory / "server.log").open("wb")
    process = subprocess.Popen([sys.executable, "-B", "-c", wrapper], cwd=ROOT / "backend", stdout=log,
                               stderr=subprocess.STDOUT, creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
    save(directory / "launcher.json", {"pid": process.pid, "run": backup["run"], "port": port})

    def call(client, method, path, body=None, *, status=200, error=None):
        trace = "be13-" + uuid4().hex
        response = client.request(method, path, headers={"X-Request-Id": trace},
                                  **({"json": body} if body is not None else {}))
        report["requests"].append({"method": method, "path": path, "actual": response.status_code,
                                   "expected": status, "trace_matches": response.headers.get("X-Request-Id") == trace})
        save(directory / "http-progress.json", report)
        assert response.status_code == status, f"HTTP {method} {path} status mismatch"
        payload = response.json()
        assert set(payload) == {"status", "message", "data", "error"}
        assert payload["status"] is (status < 400) and response.headers["X-Request-Id"] == trace
        if error:
            assert payload["data"] is None and payload["error"]["type"] == error
            assert payload["error"]["traceId"] == trace
        else:
            assert payload["error"] is None
        return payload["data"]

    def get(client, path):
        return call(client, "GET", "/api/v1/" + path)

    def observer(read):
        with Session(engine) as db:
            return read(db)

    a, b, c = clients
    try:
        deadline = time.monotonic() + 30
        while True:
            assert process.poll() is None, "Owned server exited before startup"
            try:
                health = a.get("/health")
                if health.status_code == 200:
                    break
            except httpx.ConnectError:
                pass
            assert time.monotonic() < deadline, "Owned server startup timeout"
            time.sleep(0.2)
        server = json.loads(server_record.read_text(encoding="utf8"))
        prove_server(server["pid"], process.pid, backup["run"], port)
        assert server["source_sha256"] == hashlib.sha256((ROOT / "backend/app/main.py").read_bytes()).hexdigest()
        server["launcher_pid"] = process.pid
        report["server"] = server
        assert call(a, "GET", "/health")["database"] == "up"
        call(a, "GET", "/api/v1/health", status=404, error="not-found")
        call(a, "POST", "/health", status=405, error="method-not-allowed")
        spec = a.get("/openapi.json").json()
        assert "/health" in spec["paths"] and "/api/v1/health" not in spec["paths"]
        assert "HealthDto" in spec["components"]["schemas"]
        protected = (("get", "/notifications/settings"), ("put", "/notifications/settings"),
                     ("post", "/notifications/device-token"), ("post", "/auth/logout"), ("put", "/auth/change-password"))
        for method, path in protected:
            assert spec["paths"]["/api/v1" + path][method]["security"] == [{"BearerAuth": []}]
        report["openapi_resource_operations"] = sum(len(ops) for path, ops in spec["paths"].items() if path.startswith("/api/v1/"))
        call(a, "GET", "/api/v1/notifications/settings", status=401, error="unauthorized")
        for client, account in ((a, accounts[0]), (c, accounts[1])):
            data = call(client, "POST", "/api/v1/auth/register", {
                "username": account["username"], "email": account["email"], "password": password}, status=201)
            account["id"] = data["user"]["id"]
            save(directory / "resources.json", accounts)
        for client, account in ((a, accounts[0]), (b, accounts[0]), (c, accounts[1])):
            data = call(client, "POST", "/api/v1/auth/login", {"identifier": account["username"], "password": password})
            client.headers["Authorization"] = "Bearer " + data["accessToken"]
            assert get(client, "auth/me")["id"] == account["id"]
        uid, cid = (UUID(account["id"]) for account in accounts)
        assert observer(lambda db: db.get_one(User, uid).username) == accounts[0]["username"]
        defaults = {"dailyReminderEnabled": True, "reminderTime": "20:00", "reviewReminderEnabled": True}
        assert get(a, "notifications/settings") == get(b, "notifications/settings") == defaults
        assert observer(lambda db: db.get(NotificationSettings, uid)) is None
        payload = {"dailyReminderEnabled": False, "reminderTime": "07:13", "reviewReminderEnabled": True}
        call(a, "PUT", "/api/v1/notifications/settings", payload)
        assert observer(lambda db: db.get_one(NotificationSettings, uid).reminder_time) == "07:13"
        assert get(b, "notifications/settings") == payload
        call(b, "PUT", "/api/v1/notifications/settings", {"dailyReminderEnabled": True}, status=422, error="validation-error")
        call(b, "PUT", "/api/v1/notifications/settings", {**defaults, "reminderTime": "24:00"}, status=422, error="validation-error")
        assert get(a, "notifications/settings") == payload
        opaque = "smoke-api-only-not-a-provider-token-" + backup["run"]
        padded = "  " + opaque + "  "

        def register(client, token):
            assert call(client, "POST", "/api/v1/notifications/device-token", {"fcmToken": token, "platform": "android"}) is None

        def binding(token):
            return observer(lambda db: db.scalars(select(DeviceToken).where(DeviceToken.fcm_token == token)).one())

        register(a, padded)
        first = binding(padded)
        register(b, opaque)
        assert observer(lambda db: db.scalar(select(func.count()).select_from(DeviceToken).where(DeviceToken.user_id == uid))) == 2
        register(a, padded)
        refreshed = binding(padded)
        assert (refreshed.id, refreshed.generation, refreshed.created_at) == (first.id, first.generation, first.created_at)
        assert refreshed.registration_revision == first.registration_revision + 1
        register(c, padded)
        transferred = binding(padded)
        assert transferred.user_id == cid and transferred.id == first.id and transferred.generation == refreshed.generation + 1
        call(a, "POST", "/api/v1/auth/logout", {"fcmToken": padded})
        assert binding(padded).user_id == cid
        register(a, padded)
        assert binding(padded).generation == transferred.generation + 1
        call(a, "POST", "/api/v1/auth/logout", {"fcmToken": opaque})
        call(a, "POST", "/api/v1/auth/logout", {"fcmToken": opaque})
        assert binding(padded).user_id == uid
        assert observer(lambda db: db.scalar(select(func.count()).select_from(DeviceToken).where(DeviceToken.user_id == uid))) == 1
        assert get(a, "auth/me")["id"] == str(uid)
        control = {path: get(c, path) for path in ("profile", "home", "progress", "notifications/settings", "flashcards")}
        level = min(get(a, "levels")["items"], key=lambda row: row["orderIndex"])
        call(a, "PUT", "/api/v1/profile", {"selectedLevelId": level["id"]})
        assert observer(lambda db: db.get_one(User, uid).selected_level_id) == UUID(level["id"])
        assert get(b, "profile")["level"]["id"] == level["id"]
        home = get(b, "home")
        activity = home["currentTopic"]["round"]
        assert activity["type"] == "learn" and activity["roundNumber"] == 1
        cards = get(a, "rounds/" + activity["id"])["questions"]
        assert cards and all(q["type"] == "learn_card" for q in cards)
        for index, question in enumerate(cards):
            word = question["vocabulary"]["id"]
            call(a, "POST", "/api/v1/rounds/" + activity["id"] + "/vocabulary-action",
                 {"vocabularyId": word, "action": "flashcard" if index == 0 else "skip"})
        first_word = cards[0]["vocabulary"]["id"]
        assert observer(lambda db: db.get_one(UserVocabularyProgress, (uid, UUID(first_word))).is_in_flashcard)
        assert get(b, "flashcards")["total"] == 1
        reviewed = call(a, "POST", "/api/v1/flashcards/review", {"vocabularyId": first_word, "rating": "good"})
        assert observer(lambda db: db.get_one(UserVocabularyProgress, (uid, UUID(first_word))).repetition_count) == reviewed["repetitionCount"] == 1
        result = call(a, "POST", "/api/v1/rounds/" + activity["id"] + "/submit", {"answers": []})
        assert observer(lambda db: db.get_one(UserRoundProgress, (uid, UUID(activity["id"]))).stars) == result["stars"] == 3
        assert get(b, "rounds/" + result["unlocks"]["nextRoundId"])["status"] == "unlocked"
        h, p, progress, levels = (get(b, path) for path in ("home", "profile", "progress", "levels"))
        assert h["totalStars"] == p["totalStars"] == progress["totalStars"] == result["stars"]
        assert h["level"] == p["level"]
        assert h["level"]["stars"] == next(row for row in levels["items"] if row["id"] == level["id"])["stars"]
        assert h["streak"]["current"] == p["currentStreak"] == 1 and h["streak"]["learnedToday"] is True
        assert h["reviewCount"] == progress["vocabulary"]["dueToday"] == get(b, "flashcards/review")["total"]
        assert h["flashcardCount"] == progress["vocabulary"]["inFlashcard"] == 1
        assert {path: get(c, path) for path in control} == control
        old_a, old_b = a.headers["Authorization"], b.headers["Authorization"]
        call(a, "PUT", "/api/v1/auth/change-password", {"currentPassword": "WrongSynthetic7", "newPassword": new_password},
             status=400, error="wrong-password")
        assert observer(lambda db: db.get_one(User, uid).auth_version) == 0
        changed = call(a, "PUT", "/api/v1/auth/change-password", {"currentPassword": password, "newPassword": new_password})
        assert observer(lambda db: db.get_one(User, uid).auth_version) == 1
        for client, old in ((a, old_a), (b, old_b)):
            client.headers["Authorization"] = old
            call(client, "GET", "/api/v1/auth/me", status=401, error="unauthorized")
        a.headers["Authorization"] = "Bearer " + changed["accessToken"]
        assert get(a, "auth/me")["id"] == str(uid)
        call(b, "POST", "/api/v1/auth/login", {"identifier": accounts[0]["username"], "password": password},
             status=401, error="invalid-credentials")
        fresh = call(b, "POST", "/api/v1/auth/login", {"identifier": accounts[0]["username"], "password": new_password})
        b.headers["Authorization"] = "Bearer " + fresh["accessToken"]
        assert get(b, "progress")["totalStars"] == result["stars"] and get(b, "notifications/settings") == payload
        assert get(c, "auth/me")["id"] == str(cid)
        report["status"] = "passed"
        report["learning"] = {"round_id": activity["id"], "stars": result["stars"], "cards": len(cards),
                              "next_round_id": result["unlocks"]["nextRoundId"], "srs_count": reviewed["repetitionCount"]}
    except Exception as exc:
        report["status"] = "failed"
        report["failure_type"] = type(exc).__name__
        report["failure_locations"] = [{"file": entry.filename, "line": entry.lineno} for entry in traceback.extract_tb(exc.__traceback__)]
        save(directory / "http-progress.json", report)
        raise
    finally:
        for client in clients:
            client.close()
        try:
            # Resolve only this run's exact synthetic identities, even if a response was lost.
            with Session(engine) as db, db.begin():
                for account in accounts:
                    row = db.scalars(select(User).where(User.username == account["username"], User.email == account["email"])).one_or_none()
                    if row is None:
                        continue
                    assert account["id"] in (None, str(row.id))
                    assert db.scalar(select(func.count()).select_from(ReminderEvent).where(ReminderEvent.user_id == row.id)) == 0, "Keep user/audit if reminder work exists"
                    report["resources"].append({"user_id": str(row.id), "verified_username_email": True, "cleanup": "deleted"})
                    db.execute(delete(User).where(User.id == row.id, User.username == account["username"], User.email == account["email"]))
            with engine.connect() as conn, conn.begin():
                conn.execute(text("SET TRANSACTION READ ONLY"))
                conn.execute(text("SET LOCAL TIME ZONE 'UTC'"))
                assert snapshot(conn, baseline["columns"]) == baseline
                assert conn.scalar(text("SELECT version_num FROM alembic_version")) == HEAD
                report["protected_baseline_preserved"] = True
                report["postflight_counts"] = {t: v["n"] for t, v in snapshot(conn)["tables"].items()}
        finally:
            # A failed cleanup check must not leak the task's server process or hide its receipt.
            if process.poll() is None:
                actual_pid = json.loads(server_record.read_text())["pid"]
                prove_server(actual_pid, process.pid, backup["run"], port)
                os.kill(actual_pid, signal.SIGTERM)
            process.wait(timeout=15)
            log.close()
            with socket.socket() as probe:
                assert probe.connect_ex(("127.0.0.1", port)) != 0
            report["server_stopped"] = True
            report["port_closed"] = True
            save(DOCS / "sprint-10-be13-http.json", report)
            engine.dispose()
    print(json.dumps({k: v for k, v in report.items() if k not in ("requests", "server", "resources")}))


if __name__ == "__main__":
    try:
        smoke()
    except Exception as exc:  # noqa: BLE001 - safe boundary, never echo tokens or passwords
        print(json.dumps({"status": "failed", "type": type(exc).__name__}))
        raise SystemExit(1) from None
