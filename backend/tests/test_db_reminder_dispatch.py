"""Real scratch transactions, injected transport and deterministic interruption points."""
import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from queue import Queue
from threading import Barrier
from time import monotonic
from unittest.mock import Mock
from uuid import uuid4

import pytest

if os.environ.get("ELA_RUN_DB_TESTS") != "1":
    pytest.skip("Set ELA_RUN_DB_TESTS=1 for guarded PostgreSQL", allow_module_level=True)

from sqlalchemy import delete, func, select, text, update
from sqlalchemy.orm import Session

from app.cli import send_reminders as cli
from app.models import (
    DeviceToken,
    Level,
    NotificationSettings,
    ReminderEvent,
    ReminderReceipt,
    User,
    UserVocabularyProgress,
)
from app.repositories import reminder_dispatch_repository as ledger
from app.repositories.device_token_repository import DeviceTokenRepository
from app.services.notification_service import NotificationService
from app.services.notification_transport import NotificationTransportError
from app.services.reminder_dispatch import DispatchCounts, ReminderDispatcher
from app.services.streak_service import today_vn
from tests import test_db_level_progress as guarded
from tests import test_db_notification_storage as storage
from tests.notification_fakes import FakeNotificationTransport
from tests.test_db_device_token_long_storage import (
    force_fingerprint_collision_in_empty_owned_schema,
)
from tests.test_db_notification_facts import snapshot

scratch_target = storage.scratch_target
isolated = storage.isolated
NOW = datetime(2026, 12, 4, 13, tzinfo=UTC)
DAY = today_vn(NOW)


@pytest.fixture
def audience(isolated):
    with isolated("head") as (engine, _):
        with Session(engine) as db, db.begin():
            users = [User(username=f"user{n}", email=f"u{n}@example.test", password_hash="scratch") for n in range(2)]
            db.add_all(users)
            db.flush()
            a, b = (u.id for u in users)
            db.add(NotificationSettings(user_id=a, reminder_time="00:00"))
            token = DeviceToken(user_id=a, fcm_token=" synthetic-é ")
            db.add(token)
            db.flush()
            tid = token.id
        yield engine, a, b, tid


def worker(engine, transport, clock=lambda: NOW):
    return ReminderDispatcher(engine, NotificationService(transport), simulated=True, clock=clock)


def run(dispatch):
    counts = DispatchCounts()
    dispatch.run(uuid4(), NOW, batch_size=1, limit=None, counts=counts)
    return counts


def expire(db):
    db.execute(update(ReminderReceipt).where(ReminderReceipt.state.in_(("claimed", "marked")))
               .values(lease_until=func.clock_timestamp() - timedelta(seconds=1)))


class Interrupted(BaseException):
    """Uncaught process interruption, not a classified transport failure."""


@pytest.mark.parametrize("point,expected,first_calls,after_calls", [
    ("before_claim", None, 0, 1), ("before_marker", "claimed", 0, 1),
    ("after_marker", "marked", 0, 0), ("during_send", "marked", 1, 1),
    ("before_settle", "marked", 1, 1), ("before_report", "accepted", 1, 1),
])
def test_crash_restart(point, expected, first_calls, after_calls, audience, monkeypatch):
    engine, *_ = audience
    fake = FakeNotificationTransport()
    dispatch = worker(engine, fake)

    def interrupt(*args, **kwargs):
        raise Interrupted()

    with monkeypatch.context() as patch:
        if point == "before_claim":
            patch.setattr(ledger, "claim", interrupt)
        elif point == "before_marker":
            patch.setattr(ledger, "mark", interrupt)
        elif point == "after_marker":
            patch.setattr(dispatch.service, "send", interrupt)
        elif point == "during_send":
            original = fake.send

            def lost(**kwargs):
                original(**kwargs)
                raise Interrupted()

            patch.setattr(fake, "send", lost)
        elif point == "before_settle":
            patch.setattr(ledger, "settle", interrupt)
        else:
            deliver = dispatch.deliver

            def before_report(*args):
                deliver(*args)
                raise Interrupted()

            patch.setattr(dispatch, "deliver", before_report)
        with pytest.raises(Interrupted):
            run(dispatch)
    with Session(engine) as db, db.begin():
        assert db.scalar(select(ReminderReceipt.state)) == expected
        expire(db)
    assert len(fake.requests) == first_calls
    restarted = run(worker(engine, fake))
    with Session(engine) as db:
        row = db.scalars(select(ReminderReceipt)).one()
        assert row.state == ("unknown" if expected == "marked" else "accepted")
        assert row.simulated and row.attempt_id and row.marked_at and row.settled_at
    assert restarted.recovered_unknown == (expected == "marked")
    assert len(fake.requests) == after_calls
    assert run(worker(engine, fake)).attempted == 0


def test_concurrent_claim_wait_and_fencing(audience):
    engine, a, _, tid = audience
    first, second = uuid4(), uuid4()
    with Session(engine) as db, db.begin():
        event_id = ledger.event_id_for(db, a, DAY, "daily_reminder")
        assert event_id
    key = ledger.ReceiptKey(event_id, tid, 1)
    pids = Queue()

    def compete():
        with Session(engine) as db, db.begin():
            pids.put(db.scalar(text("SELECT pg_backend_pid()")))
            return ledger.claim(db, key, second)

    with ThreadPoolExecutor(1) as pool, Session(engine) as holder:
        with holder.begin():
            pid = holder.scalar(text("SELECT pg_backend_pid()"))
            assert ledger.claim(holder, key, first) == 1
            future = pool.submit(compete)
            waiter = pids.get(timeout=10)
            with engine.connect() as observer:
                deadline = monotonic() + 5
                while pid not in observer.execute(text("SELECT pg_blocking_pids(:p)"), {"p": waiter}).scalar_one():
                    assert monotonic() < deadline, "No database lock wait"
        assert future.result(timeout=10) is None
    with Session(engine) as db, db.begin():
        assert db.scalar(select(func.count()).select_from(ReminderReceipt)) == 1
        expire(db)
        assert ledger.claim(db, key, second) == 2
        attempt = uuid4()
        assert not ledger.mark(db, key, first, 1, uuid4(), simulated=True)
        assert ledger.mark(db, key, second, 2, attempt, simulated=True)
        expire(db)
        assert ledger.recover_markers(db) == 1
        assert not ledger.settle(db, key, first, 1, attempt, "accepted")
        assert not ledger.settle(db, key, second, 2, uuid4(), "accepted")
        assert ledger.settle(db, key, second, 2, attempt, "accepted")
        assert not ledger.settle(db, key, second, 2, attempt, "unknown")


@pytest.mark.parametrize("change", ["disable", "later", "learned", "transfer_back", "expired", "midnight"])
def test_last_recheck_and_reevaluation(audience, monkeypatch, change):
    engine, a, b, tid = audience
    fake = FakeNotificationTransport()
    with Session(engine) as db, db.begin():
        event_id = ledger.event_id_for(db, a, DAY, "daily_reminder")
        assert event_id
    key = ledger.ReceiptKey(event_id, tid, 1)
    # Simulate a decision after planning and before the worker takes the marker.
    with Session(engine) as db, db.begin():
        if change == "disable":
            db.execute(update(NotificationSettings).values(daily_reminder_enabled=False))
        elif change == "later":
            db.execute(update(NotificationSettings).values(reminder_time="22:00"))
        elif change == "learned":
            db.execute(update(User).where(User.id == a).values(last_learning_date=DAY))
        elif change == "transfer_back":
            for owner in (b, a):
                DeviceTokenRepository(db).upsert(owner, " synthetic-é ", "android", NOW)
    with monkeypatch.context() as patch:
        if change == "expired":
            actual_mark = ledger.mark

            def expired(db, *args, **kwargs):
                expire(db)
                return actual_mark(db, *args, **kwargs)

            patch.setattr(ledger, "mark", expired)
        clock = lambda: NOW + (timedelta(hours=4) if change == "midnight" else timedelta())
        counts = DispatchCounts()
        worker(engine, fake, clock).deliver(key, a, DAY, "daily_reminder", uuid4(), counts)
    assert counts.skipped == 1 and not fake.requests
    with Session(engine) as db, db.begin():
        assert db.scalar(select(ReminderReceipt.attempt_id)) is None
        db.execute(update(NotificationSettings).values(reminder_time="00:00", daily_reminder_enabled=True))
        db.execute(update(User).where(User.id == a).values(last_learning_date=None))
    assert run(worker(engine, fake)).accepted == 1


def test_registration_identity_and_partial_fanout(audience):
    engine, a, b, tid = audience
    fake = FakeNotificationTransport()
    dispatch = worker(engine, fake)
    assert run(dispatch).accepted == 1
    with Session(engine) as db, db.begin():
        repo = DeviceTokenRepository(db)
        repo.upsert(a, " synthetic-é ", "android", NOW)
        for suffix in ("reject", "timeout", "ok"):
            repo.upsert(a, suffix, "android", NOW)
    original = fake.send

    def partial(*, token, data):
        # An independent transaction can lock the registration during transport.
        with Session(engine) as db, db.begin():
            assert db.scalar(select(DeviceToken.id).where(DeviceToken.fcm_token == token).with_for_update(nowait=True))
        result = original(token=token, data=data)
        if token == "reject":
            raise NotificationTransportError(provider_code="INVALID_ARGUMENT")
        if token == "timeout":
            raise TimeoutError()
        return result

    mixed = worker(engine, Mock(send=partial))
    counts = run(mixed)
    assert (counts.accepted, counts.failed, counts.unknown, counts.attempted) == (1, 1, 1, 3)
    assert run(mixed).attempted == 0
    with Session(engine) as db, db.begin():
        repo = DeviceTokenRepository(db)
        for owner in (b, a):
            repo.upsert(owner, " synthetic-é ", "android", NOW)
        current = db.get(DeviceToken, tid)
        assert current is not None and current.generation == 3
    assert run(dispatch).accepted == 1
    with Session(engine) as db, db.begin():
        repo = DeviceTokenRepository(db)
        repo.delete_by_user_and_token(a, " synthetic-é ")
        repo.upsert(a, " synthetic-é ", "android", NOW)
        assert db.scalar(select(DeviceToken.id).where(DeviceToken.fcm_token == " synthetic-é ")) != tid
    assert run(dispatch).accepted == 1
    with Session(engine) as db, db.begin():
        db.execute(delete(User).where(User.id == a))
        assert db.scalar(select(func.count()).select_from(ReminderReceipt)) == 6
        assert db.scalars(select(ReminderEvent.user_id)).one() is None


def test_midnight_after_marker_records_skip_without_network(audience):
    engine, a, _, tid = audience
    with Session(engine) as db, db.begin():
        eid = ledger.event_id_for(db, a, DAY, "daily_reminder")
        assert eid
    fake = FakeNotificationTransport()
    counts = DispatchCounts()
    clock = Mock(side_effect=[NOW, NOW, NOW.replace(hour=17), NOW.replace(hour=17)])
    worker(engine, fake, clock).deliver(ledger.ReceiptKey(eid, tid, 1), a, DAY, "daily_reminder", uuid4(), counts)
    assert counts.marked == counts.skipped == 1
    assert counts.attempted == counts.failed == counts.unknown == 0 and not fake.requests
    with Session(engine) as db:
        assert db.scalar(select(ReminderReceipt.state)) == "skipped"


def test_lost_settlement_rolls_back_and_never_resends(audience, monkeypatch):
    engine, *_ = audience
    fake = FakeNotificationTransport()
    counts = DispatchCounts()
    settle = ledger.settle

    def lost(*args, **kwargs):
        assert settle(*args, **kwargs)
        raise RuntimeError("synthetic write failure")

    with monkeypatch.context() as patch:
        patch.setattr(ledger, "settle", lost)
        with pytest.raises(RuntimeError, match="synthetic write failure"):
            worker(engine, fake).run(uuid4(), NOW, batch_size=1, limit=None, counts=counts)
    assert counts.attempted == counts.settlement_unconfirmed == 1 and counts.accepted == 0
    with Session(engine) as db, db.begin():
        assert db.scalars(select(ReminderReceipt.state)).one() == "marked"
        expire(db)
    assert run(worker(engine, fake)).recovered_unknown == 1 and len(fake.requests) == 1


def test_stale_review_and_long_opaque_token_rechecked(audience):
    engine, a, b, tid = audience
    raw = " " + "".join(chr(0x4E00 + n) for n in range(4094)) + " "
    with Session(engine) as db, db.begin():
        db.execute(delete(DeviceToken).where(DeviceToken.id == tid))
    force_fingerprint_collision_in_empty_owned_schema(engine)
    with Session(engine) as db, db.begin():
        repo = DeviceTokenRepository(db)
        repo.upsert(a, raw, "android", NOW)
        with pytest.raises(RuntimeError, match="collision"), db.begin_nested():
            repo.upsert(b, "synthetic-other-token", "android", NOW)
        token = db.scalars(select(DeviceToken)).one()
        eid = ledger.event_id_for(db, a, DAY, "review_due")
        assert eid
        key = ledger.ReceiptKey(eid, token.id, token.generation)
        level = Level(name="Content", order_index=1)
        db.add(level)
        db.flush()
        _, _, words = guarded.add_topic(db, level, 1)
        word_id = words[0].id
        db.add(UserVocabularyProgress(user_id=a, vocabulary_id=word_id, is_in_flashcard=True,
                                      status="review", next_review=NOW))
        db.execute(update(User).where(User.id == a).values(last_learning_date=DAY))
    # Another session moves the card out of the due queue after the plan.
    with Session(engine) as db, db.begin():
        db.execute(update(UserVocabularyProgress).where(UserVocabularyProgress.user_id == a)
                   .values(next_review=NOW + timedelta(days=2)))
    fake = FakeNotificationTransport()
    counts = DispatchCounts()
    worker(engine, fake).deliver(key, a, DAY, "review_due", uuid4(), counts)
    assert counts.skipped == 1 and counts.marked == 0 and not fake.requests
    with Session(engine) as db, db.begin():
        db.execute(update(UserVocabularyProgress).where(UserVocabularyProgress.user_id == a).values(next_review=NOW))
    assert run(worker(engine, fake)).accepted == 1 and len(fake.requests) == 1
    sent, data = fake.requests[0]
    assert sent == raw and data["type"] == "review_due" and "1" in data["body"]


def test_two_dispatchers_plan_same_event_and_binding(audience, monkeypatch):
    engine, *_ = audience
    gate = Barrier(2)
    create = ledger.event_id_for

    def simultaneous(*args):
        gate.wait(timeout=10)
        return create(*args)

    monkeypatch.setattr(ledger, "event_id_for", simultaneous)
    fakes = [FakeNotificationTransport(), FakeNotificationTransport()]
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(run, [worker(engine, fake) for fake in fakes]))
    assert sum(result.attempted for result in results) == sum(len(fake.requests) for fake in fakes) == 1
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(ReminderEvent)) == 1
        assert db.scalars(select(ReminderReceipt.state)).one() == "accepted"


def test_cli_preview_execute_restart_preserve_learning(audience, monkeypatch, capsys):
    engine, a, _, _ = audience
    with Session(engine) as db, db.begin():
        level = Level(name="Preview", order_index=1)
        db.add(level)
        db.flush()
        _, _, words = guarded.add_topic(db, level, 1)
        word = words[0]
        db.add(UserVocabularyProgress(user_id=a, vocabulary_id=word.id, is_in_flashcard=True,
                                      status="review", next_review=NOW - timedelta(days=3650)))
    target = engine.url.difference_update_query(["options"]).render_as_string(hide_password=False)
    monkeypatch.setenv("PGOPTIONS", engine.url.query["options"])
    monkeypatch.setenv(cli.EXECUTE_ENV, target)
    monkeypatch.setenv(cli.TARGET_ENV, target)
    monkeypatch.setenv("FCM_ENABLED", "true")
    monkeypatch.setenv("FCM_CREDENTIAL_MODE", "adc")
    monkeypatch.delenv("FCM_CREDENTIALS_PATH", raising=False)
    fake = FakeNotificationTransport()
    with Session(engine) as db:
        before = snapshot(db)
    assert cli.main(["--dry-run", "--batch-size", "1"]) == 0
    preview = json.loads(capsys.readouterr().out)
    assert preview["events_planned"] == preview["recipients_planned"] == 2
    with Session(engine) as db:
        assert snapshot(db) == before
    assert cli.main(["--execute", "--batch-size", "1"], transport=fake) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["simulated"] and report["accepted"] == report["attempted"] == report["claimed"] == 2
    assert {data["type"] for _, data in fake.requests} == {"daily_reminder", "review_due"}
    assert all(token == " synthetic-é " for token, _ in fake.requests)
    with Session(engine) as db, db.begin():
        db.execute(update(NotificationSettings).where(NotificationSettings.user_id == a).values(
            daily_reminder_enabled=False, review_reminder_enabled=False, reminder_time="23:59"))
    assert cli.main(["--dry-run"]) == 0
    assert json.loads(capsys.readouterr().out)["events_planned"] == 0
    with Session(engine) as db, db.begin():
        db.execute(update(NotificationSettings).where(NotificationSettings.user_id == a).values(
            daily_reminder_enabled=True, review_reminder_enabled=True, reminder_time="00:00"))
    assert cli.main(["--execute"], transport=fake) == 0
    assert json.loads(capsys.readouterr().out)["attempted"] == 0
    # A clean interpreter inherits only the owned scratch target and synthetic
    # CLI configuration. No injected clock and no process-local dedup state.
    child_env = {k: v for k, v in os.environ.items() if k.upper() in {
        "SYSTEMROOT", "PATH", "TEMP", "TMP", "APPDATA", "LOCALAPPDATA", "USERPROFILE",
        "PGOPTIONS", cli.EXECUTE_ENV, "FCM_ENABLED", "FCM_CREDENTIAL_MODE",
    }}
    code = """
import sys
def guard(event, args):
    if event == 'open' and str(args[0]).endswith('.env'):
        raise AssertionError('dotenv')
    if event == 'import' and args[0].split('.')[0] in ('firebase_admin', 'google'):
        raise AssertionError('SDK')
sys.addaudithook(guard)
from app.cli.send_reminders import main
from tests.notification_fakes import FakeNotificationTransport
fake = FakeNotificationTransport()
assert main(['--execute'], transport=fake) == 0 and not fake.requests
"""
    child = subprocess.run([sys.executable, "-B", "-"], input=code, env=child_env, capture_output=True,
                           text=True, timeout=30, check=False)
    assert child.returncode == 0
    assert json.loads(child.stdout)["attempted"] == 0
    with Session(engine) as db:
        after = snapshot(db)
    assert all(before[k] == after[k] for k in before if k not in {"reminder_events", "reminder_receipts", "reminder_attempts"})
    assert len(after["reminder_events"]) == len(after["reminder_receipts"]) == 2
