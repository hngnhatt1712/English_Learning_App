"""Persistent retry, cleanup and retention with guarded real PostgreSQL."""
import io
import json
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from queue import Queue
from time import monotonic
from unittest.mock import Mock
from uuid import uuid4

import pytest

if os.environ.get("ELA_RUN_DB_TESTS") != "1":
    pytest.skip("Set ELA_RUN_DB_TESTS=1 for guarded PostgreSQL", allow_module_level=True)

from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from sqlalchemy import delete, func, select, text, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from alembic import command
from app.cli import send_reminders as cli
from app.models import (
    DeviceToken,
    ReminderAttempt,
    ReminderEvent,
    ReminderReceipt,
    User,
)
from app.repositories import reminder_dispatch_repository as ledger
from app.repositories.device_token_repository import DeviceTokenRepository
from app.repositories.reminder_retention_repository import retain_batch
from app.services.notification_failure import SendFailure
from app.services.notification_service import NotificationService
from app.services.notification_transport import NotificationTransportError
from app.services.reminder_dispatch import DispatchCounts, ReminderDispatcher
from tests import test_db_notification_storage as storage
from tests import test_db_reminder_dispatch as dispatch_tests
from tests.notification_fakes import FakeNotificationTransport
from tests.schema_history import metadata_at
from tests.test_db_device_token_long_storage import (
    force_fingerprint_collision_in_empty_owned_schema,
)
from tests.test_db_notification_facts import snapshot
from tests.test_db_reminder_dispatch import DAY, NOW, expire, worker

scratch_target = storage.scratch_target
isolated = storage.isolated
audience = dispatch_tests.audience
HEAD = "b936d04e27ac"
PARENT = "af741c9e208b"


class Rejected:
    def __init__(self, action=None):
        self.calls = 0
        self.action = action

    def send(self, *, token, data):
        self.calls += 1
        if self.action:
            self.action()
        raise NotificationTransportError(failure=SendFailure("quota", retryable=True, reason="QUOTA_REJECTED"))


def dispatch_at(engine, fake, instant):
    dispatcher = ReminderDispatcher(engine, NotificationService(fake), simulated=True, clock=lambda: instant, jitter=lambda: 0)
    result = DispatchCounts()
    dispatcher.run(uuid4(), instant, batch_size=1, limit=None, counts=result)
    return result


def test_retry_budget_schedule_history_restart_and_window(audience):
    engine, *_ = audience
    fake = Rejected()
    first = dispatch_at(engine, fake, NOW)
    assert first.failed == first.retry_scheduled == 1
    with Session(engine) as db:
        receipt = db.scalars(select(ReminderReceipt)).one()
        assert receipt.attempt_count == 1 and receipt.next_attempt_at == NOW + timedelta(seconds=60)
    assert dispatch_at(engine, fake, NOW + timedelta(seconds=59)).attempted == 0
    assert dispatch_at(engine, fake, NOW + timedelta(seconds=60)).retry_scheduled == 1
    assert dispatch_at(engine, fake, NOW + timedelta(seconds=179)).attempted == 0
    assert dispatch_at(engine, fake, NOW + timedelta(seconds=180)).attempted == 1
    assert dispatch_at(engine, fake, NOW + timedelta(hours=2)).attempted == 0
    assert fake.calls == 3
    with Session(engine) as db:
        receipt = db.scalars(select(ReminderReceipt)).one()
        attempts = db.scalars(select(ReminderAttempt).order_by(ReminderAttempt.number)).all()
        assert receipt.attempt_count == 3 and receipt.next_attempt_at is None
        assert [a.number for a in attempts] == [1, 2, 3]
        assert len({a.id for a in attempts}) == 3 and all(a.outcome == "failed" for a in attempts)
    # One new event in a later business day does not reuse an old retry.
    assert dispatch_at(engine, fake, NOW.replace(hour=16, minute=59, second=50)).attempted == 0


def test_persistent_retry_after_and_preview_cutoff(audience):
    from app.services.reminder_preview import observe_users
    engine, *_ = audience
    failure = SendFailure("quota", retryable=True, retry_after=NOW + timedelta(minutes=10))
    fake = Mock(send=Mock(side_effect=NotificationTransportError(failure=failure)))
    assert dispatch_at(engine, fake, NOW).retry_scheduled == 1
    with Session(engine) as db:
        assert db.scalars(select(ReminderReceipt.next_attempt_at)).one() == failure.retry_after
        assert db.scalars(select(ReminderAttempt.retry_after)).one() == failure.retry_after
        assert observe_users(db, NOW + timedelta(minutes=9), limit=50, batch_size=1).recipients_planned == 0
        assert observe_users(db, NOW + timedelta(minutes=10), limit=50, batch_size=1).recipients_planned == 1
    assert dispatch_at(engine, fake, NOW + timedelta(minutes=9)).attempted == 0
    assert fake.send.call_count == 1


@pytest.mark.parametrize("change", ["settings", "learned", "transfer", "midnight", "local"])
def test_retry_rechecks_before_marker_and_respects_window(audience, change):
    from app.models import NotificationSettings
    engine, a, b, _ = audience
    fake = Rejected()
    if change == "local":
        dispatcher = worker(engine, FakeNotificationTransport())
        dispatcher.service.validate = Mock(side_effect=ValueError("private"))
        counts = DispatchCounts()
        dispatcher.run(uuid4(), NOW, batch_size=1, limit=None, counts=counts)
        assert counts.failed == 1 and counts.attempted == counts.retry_scheduled == 0
        with Session(engine) as db:
            assert db.scalars(select(ReminderAttempt.category)).one() == "payload"
        return
    instant = NOW.replace(hour=16, minute=59, second=45) if change == "midnight" else NOW
    first = dispatch_at(engine, fake, instant)
    if change == "midnight":
        assert first.retry_scheduled == 0 and fake.calls == 1
        with Session(engine) as db:
            assert db.scalars(select(ReminderReceipt.next_attempt_at)).one() is None
        return
    with Session(engine) as db, db.begin():
        if change == "settings":
            db.execute(update(NotificationSettings).values(daily_reminder_enabled=False))
        elif change == "learned":
            db.execute(update(User).where(User.id == a).values(last_learning_date=DAY))
        else:
            DeviceTokenRepository(db).upsert(b, " synthetic-é ", "android", NOW)
    # Transfer creates a new registration which is eligible for the new owner's
    # event, so probe the old receipt directly for its retry.
    with Session(engine) as db:
        row = db.scalars(select(ReminderReceipt)).one()
        key = ledger.ReceiptKey(row.event_id, row.device_id, row.generation)
    counts = DispatchCounts()
    dispatcher = ReminderDispatcher(engine, NotificationService(fake), simulated=True,
                                     clock=lambda: NOW + timedelta(seconds=60))
    dispatcher.deliver(key, a, DAY, "daily_reminder", uuid4(), counts)
    assert counts.skipped == 1 and counts.marked == 0 and fake.calls == 1
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(ReminderAttempt)) == 1


@pytest.mark.parametrize("change", ["refresh", "transfer", "logout_register", "logout", "unchanged"])
@pytest.mark.parametrize("raw", [" padded-é ", "plain", "x" * 4096], ids=["unicode_padded", "plain", "long"])
def test_cleanup_requires_original_revision_and_binding(audience, change, raw):
    engine, a, b, _tid = audience
    with Session(engine) as db, db.begin():
        db.execute(delete(DeviceToken))
        DeviceTokenRepository(db).upsert(a, raw, "android", NOW)
        kept = DeviceToken(user_id=b, fcm_token="other")
        db.add(kept)

    def change_during_send():
        with Session(engine) as db, db.begin():
            repo = DeviceTokenRepository(db)
            if change in {"logout", "logout_register"}:
                repo.delete_by_user_and_token(a, raw)
            if change in {"refresh", "logout_register"}:
                repo.upsert(a, raw, "android", NOW)  # Same instant, same generation on refresh.
            elif change == "transfer":
                repo.upsert(b, raw, "android", NOW)

    class Invalid:
        def send(self, *, token, data):
            assert token == raw
            change_during_send()
            raise NotificationTransportError(failure=SendFailure("permanent", cleanup_evidence=True,
                                                                  reason="TOKEN_UNREGISTERED"))

    # Only deliver A's candidate, so B's unrelated device stays out of this send.
    with Session(engine) as db, db.begin():
        row = db.scalars(select(DeviceToken).where(DeviceToken.user_id == a)).one()
        eid = ledger.event_id_for(db, a, DAY, "daily_reminder")
        assert eid
        key = ledger.ReceiptKey(eid, row.id, row.generation)
    result = DispatchCounts()
    worker(engine, Invalid()).deliver(key, a, DAY, "daily_reminder", uuid4(), result)
    with Session(engine) as db:
        remaining = db.scalar(select(DeviceToken.id).where(DeviceToken.fcm_token == raw))
        assert (remaining is None) == (change in {"logout", "unchanged"})
        assert db.scalar(select(DeviceToken.id).where(DeviceToken.fcm_token == "other"))
        audit = db.scalars(select(ReminderAttempt)).one()
        assert audit.cleanup_result == ("deleted" if change == "unchanged" else "stale_or_absent")
        assert audit.cleanup_evidence and audit.outcome == "failed"


def test_refresh_writer_lock_and_old_cleanup_cannot_win(audience):
    engine, a, _, tid = audience
    with Session(engine) as db, db.begin():
        eid = ledger.event_id_for(db, a, DAY, "daily_reminder")
        assert eid
    key = ledger.ReceiptKey(eid, tid, 1)
    channel = Queue()
    with Session(engine) as holder, ThreadPoolExecutor(1) as pool:
        with holder.begin():
            original = holder.get(DeviceToken, tid)
            assert original is not None
            original_revision = original.registration_revision
            pid = holder.scalar(text("SELECT pg_backend_pid()"))
            DeviceTokenRepository(holder).upsert(a, " synthetic-é ", "android", NOW)

            def old_cleanup():
                with Session(engine) as db, db.begin():
                    channel.put(db.scalar(text("SELECT pg_backend_pid()")))
                    # No audit exists in this direct cleanup race. Updating zero audit rows is safe.
                    return ledger.cleanup_token(db, key, a, original_revision, " synthetic-é ", uuid4())

            future = pool.submit(old_cleanup)
            waiter = channel.get(timeout=10)
            with engine.connect() as observer:
                deadline = monotonic() + 5
                while pid not in observer.execute(text("SELECT pg_blocking_pids(:p)"), {"p": waiter}).scalar_one():
                    assert monotonic() < deadline
        assert future.result(timeout=10) == "stale_or_absent"
    with Session(engine) as db:
        assert db.get(DeviceToken, tid) is not None


def test_cleanup_uses_exact_bytes_even_when_fingerprint_collides(audience):
    engine, a, _, _ = audience
    with Session(engine) as db, db.begin():
        db.execute(delete(DeviceToken))
    force_fingerprint_collision_in_empty_owned_schema(engine)
    raw = " padded-漢字 "
    with Session(engine) as db, db.begin():
        DeviceTokenRepository(db).upsert(a, raw, "android", NOW)
        row = db.scalars(select(DeviceToken)).one()
        eid = ledger.event_id_for(db, a, DAY, "daily_reminder")
        assert eid
        key, revision = ledger.ReceiptKey(eid, row.id, row.generation), row.registration_revision
        for wrong in ("padded-漢字", "different"):
            assert ledger.cleanup_token(db, key, a, revision, wrong, uuid4()) == "stale_or_absent"
        assert db.scalar(select(func.count()).select_from(DeviceToken)) == 1
        assert ledger.cleanup_token(db, key, a, revision, raw, uuid4()) == "deleted"


def test_retry_claim_is_atomic_and_stale_outcome_cannot_settle_next_attempt(audience):
    engine, _a, _, tid = audience
    rejected = Rejected()
    dispatch_at(engine, rejected, NOW)
    channel = Queue()
    old_attempt = None
    with Session(engine) as db:
        old = db.scalars(select(ReminderReceipt)).one()
        old_attempt, eid = old.attempt_id, old.event_id
        assert eid
    key = ledger.ReceiptKey(eid, tid, 1)
    first, second = uuid4(), uuid4()
    with Session(engine) as holder, ThreadPoolExecutor(1) as pool:
        with holder.begin():
            pid = holder.scalar(text("SELECT pg_backend_pid()"))
            version = ledger.claim(holder, key, first, now=NOW + timedelta(seconds=60))
            assert version == 2

            def competing_retry():
                with Session(engine) as db, db.begin():
                    channel.put(db.scalar(text("SELECT pg_backend_pid()")))
                    return ledger.claim(db, key, second, now=NOW + timedelta(seconds=60))

            future = pool.submit(competing_retry)
            waiter = channel.get(timeout=10)
            with engine.connect() as observer:
                deadline = monotonic() + 5
                while pid not in observer.execute(text("SELECT pg_blocking_pids(:p)"), {"p": waiter}).scalar_one():
                    assert monotonic() < deadline
        assert future.result(timeout=10) is None
    with Session(engine) as db, db.begin():
        assert old_attempt and not ledger.settle(db, key, first, 1, old_attempt, "accepted")
        assert ledger.mark(db, key, first, 2, uuid4(), simulated=True)
        expire(db)
        assert ledger.recover_markers(db) == 1
    assert dispatch_at(engine, rejected, NOW + timedelta(minutes=10)).attempted == 0
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(ReminderAttempt)) == 2
        assert db.scalars(select(ReminderReceipt.state)).one() == "unknown"
        unknown = db.scalars(select(ReminderReceipt)).one()
        assert unknown.worker and unknown.attempt_id
        # A late rejection can resolve only this exact attempt. It does not
        # turn an already UNKNOWN marker into an automatic retry schedule.
        assert ledger.settle(db, key, unknown.worker, unknown.version, unknown.attempt_id, "failed",
                             failure=SendFailure("transient", retryable=True),
                             next_at=NOW + timedelta(minutes=11))
        assert ledger.scheduled_at(db, key) is None


def seed_retention(db, age, *, state="accepted", current=False, scheduled=False):
    eid, uid, did, aid, worker_id = (uuid4() for _ in range(5))
    user = User(id=uid, username=str(uid), email=str(uid)+"@example.test", password_hash="test")
    db.add(user)
    db.flush()
    db.add(ReminderEvent(id=eid, user_id=uid, kind="daily_reminder",
                        business_date=DAY if current else DAY - timedelta(days=40)))
    db.flush()
    stamp = NOW - timedelta(days=age)
    db.add(ReminderReceipt(event_id=eid, device_id=did, generation=1, state=state, version=1, worker=worker_id,
        attempt_id=aid, marked_at=stamp, attempt_count=1, settled_at=None if state == "marked" else stamp,
        lease_until=NOW + timedelta(minutes=1) if state == "marked" else None,
        next_attempt_at=NOW + timedelta(minutes=1) if scheduled else None))
    db.flush()
    db.add(ReminderAttempt(id=aid, event_id=eid, device_id=did, generation=1, number=1, worker=worker_id,
        version=1, marked_at=stamp, settled_at=None if state == "marked" else stamp, outcome=state))
    db.flush()
    return eid


def test_retention_boundaries_read_only_batches_and_parent_guard(audience):
    engine, *_ = audience
    with Session(engine) as db, db.begin():
        removed = seed_retention(db, 30.00001)
        kept = [seed_retention(db, age) for age in (29, 30)]
        kept += [seed_retention(db, 40, state=state) for state in ("unknown", "marked")]
        kept += [seed_retention(db, 40, current=True), seed_retention(db, 40, state="failed", scheduled=True)]
        # Eligible sibling is purged while the same parent retains UNKNOWN.
        sibling_parent = seed_retention(db, 40)
        db.add(ReminderReceipt(event_id=sibling_parent, device_id=uuid4(), generation=1, state="pending"))
        db.flush()
    with Session(engine) as db:
        before = snapshot(db)
    with Session(engine) as db, db.begin():
        db.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))
        preview = retain_batch(db, NOW, 1, execute=False)
    assert preview["receipts"] == preview["attempts"] == 1
    with Session(engine) as db:
        assert snapshot(db) == before
    total = 0
    for _ in range(3):
        with Session(engine) as db, db.begin():
            result = retain_batch(db, NOW, 1, execute=True)
            total += result["receipts"]
    assert total == 2
    with Session(engine) as db, db.begin():
        assert db.get(ReminderEvent, removed) is None
        assert all(db.get(ReminderEvent, eid) for eid in kept + [sibling_parent])
        assert retain_batch(db, NOW, 100, execute=True) == {"events": 0, "receipts": 0, "attempts": 0}


def test_retention_skips_locked_record_and_preserves_new_work(audience):
    engine, *_ = audience
    with Session(engine) as db, db.begin():
        eid = seed_retention(db, 31)
    with Session(engine) as holder, ThreadPoolExecutor(1) as pool, holder.begin():
        holder.scalars(select(ReminderEvent).where(ReminderEvent.id == eid).with_for_update()).one()

        def purge():
            with Session(engine) as db, db.begin():
                return retain_batch(db, NOW, 10, execute=True)

        assert pool.submit(purge).result(timeout=10) == {"events": 0, "receipts": 0, "attempts": 0}
        # Work attached while holding this parent prevents parent removal.
        holder.add(ReminderReceipt(event_id=eid, device_id=uuid4(), generation=1, state="pending"))
    with Session(engine) as db, db.begin():
        result = retain_batch(db, NOW, 10, execute=True)
        assert result == {"events": 0, "receipts": 1, "attempts": 1}
        assert db.get(ReminderEvent, eid) is not None
        assert db.scalars(select(ReminderReceipt.state).where(ReminderReceipt.event_id == eid)).one() == "pending"


def test_retention_cli_read_only_and_explicit_execute(audience, monkeypatch, capsys):
    engine, *_ = audience
    # Use an actual old date so this exercises the CLI's production clock.
    with Session(engine) as db, db.begin():
        eid = seed_retention(db, 400)
        db.execute(update(ReminderEvent).where(ReminderEvent.id == eid).values(business_date=DAY - timedelta(days=400)))
    monkeypatch.setenv("PGOPTIONS", engine.url.query["options"])
    target = engine.url.difference_update_query(["options"]).render_as_string(hide_password=False)
    monkeypatch.setenv(cli.TARGET_ENV, target)
    monkeypatch.setenv(cli.EXECUTE_ENV, target)
    monkeypatch.setenv("FCM_ENABLED", "false")
    with Session(engine) as db:
        before = snapshot(db)
    assert cli.main(["--retention", "--dry-run", "--batch-size", "1"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["retention"] == {"events": 1, "receipts": 1, "attempts": 1}
    assert "postgresql" not in json.dumps(report)
    with Session(engine) as db:
        assert snapshot(db) == before
    assert cli.main(["--retention", "--execute", "--batch-size", "1"]) == 0
    assert json.loads(capsys.readouterr().out)["retention"] == report["retention"]
    assert cli.main(["--retention", "--execute"]) == 0
    assert json.loads(capsys.readouterr().out)["retention"] == {"events": 0, "receipts": 0, "attempts": 0}


@pytest.mark.parametrize("offline", [False, True])
def test_retry_migration_preserves_legacy_marker_and_guards_downgrade(isolated, offline):
    with isolated(PARENT) as (engine, cfg):
        def migrate(direction):
            before, after = (PARENT, HEAD) if direction == "upgrade" else (HEAD, PARENT)
            if offline:
                cfg.output_buffer = io.StringIO()
                getattr(command, direction)(cfg, before + ":" + after, sql=True)
                with engine.connect() as conn:
                    conn.exec_driver_sql(cfg.output_buffer.getvalue())
            else:
                getattr(command, direction)(cfg, after)
        with engine.begin() as conn:
            uid, tid = uuid4(), uuid4()
            conn.execute(text("INSERT INTO users(id,username,email,password_hash) VALUES (:id,'legacy','l@example.test','test')"),
                         {"id": uid})
            conn.execute(text("INSERT INTO device_tokens(id,user_id,fcm_token) VALUES (:id,:u,'synthetic')"), {"id": tid, "u": uid})
            before = conn.execute(text("SELECT id,user_id,fcm_token,created_at,generation FROM device_tokens")).one()
        migrate("upgrade")
        with engine.connect() as conn:
            assert conn.execute(text("SELECT id,user_id,fcm_token,created_at,generation FROM device_tokens")).one() == before
            assert not compare_metadata(MigrationContext.configure(conn, opts={"compare_server_default": True}), metadata_at(HEAD))
        migrate("downgrade")
        # Add an existing UNKNOWN marker using only the old schema.
        with engine.begin() as conn:
            eid, aid, wid = uuid4(), uuid4(), uuid4()
            conn.execute(text("INSERT INTO reminder_events(id,user_id,kind,business_date) VALUES (:e,:u,'daily_reminder',CURRENT_DATE)"),
                         {"e": eid, "u": uid})
            conn.execute(text("""INSERT INTO reminder_receipts
                (event_id,device_id,generation,state,version,worker,attempt_id,marked_at,settled_at)
                VALUES (:e,:d,1,'unknown',1,:w,:a,now(),now())"""), {"e": eid, "d": tid, "w": wid, "a": aid})
        migrate("upgrade")
        with engine.connect() as conn:
            assert conn.scalar(text("SELECT attempt_count FROM reminder_receipts")) == 1
            assert conn.scalar(text("SELECT next_attempt_at FROM reminder_receipts")) is None
            assert conn.scalar(text("SELECT outcome FROM reminder_attempts")) == "unknown"
            assert conn.scalar(text("SELECT registration_revision FROM reminder_attempts")) is None
        with pytest.raises(DBAPIError, match="Refusing retry downgrade"):
            migrate("downgrade")
