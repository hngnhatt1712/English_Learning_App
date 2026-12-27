"""Run application dry-run against the repo's migrated, run-owned PostgreSQL schema."""
import json
import os
from uuid import uuid4

import pytest

if os.environ.get("ELA_RUN_DB_TESTS") != "1":
    pytest.skip("Set ELA_RUN_DB_TESTS=1 for guarded PostgreSQL", allow_module_level=True)

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.cli import send_reminders as cli
from app.models import DeviceToken, NotificationSettings, User
from app.services import reminder_preview
from tests import test_db_level_progress as guarded
from tests.test_db_notification_facts import snapshot

scratch_engine = guarded.scratch_engine


@pytest.fixture(scope="module")
def audience(scratch_engine):
    # This module's random schema is removed by the shared fixture after the run.
    with Session(scratch_engine) as db:
        users = [User(id=uuid4(), username=f"preview_{n}", email=f"p{n}@example.test",
                      password_hash="synthetic") for n in range(5)]
        db.add_all(users)
        db.flush()
        db.add_all(DeviceToken(user_id=users[0].id, fcm_token=f"synthetic-private-{n}") for n in range(2))
        db.add(NotificationSettings(user_id=users[0].id, daily_reminder_enabled=False))
        ids = sorted(user.id for user in users)
        schema = db.scalar(text("SELECT current_schema()"))
        assert schema and schema.startswith("d22_")
        db.commit()
    return ids, schema


@pytest.mark.parametrize("limit,batch", [(2, 1), (5, 2), (15, 3), (5, 5)])
def test_real_command_is_bounded_repeatable_and_read_only(
    limit, batch, audience, scratch_engine, monkeypatch, capsys,
):
    ids, schema = audience
    monkeypatch.setenv("PGOPTIONS", f"-csearch_path={schema} -cstatement_timeout=15000")
    target = scratch_engine.url.difference_update_query(["options"])
    monkeypatch.setenv(cli.TARGET_ENV, target.render_as_string(hide_password=False))
    with Session(scratch_engine) as db:
        before = snapshot(db)
    visits = []
    original = reminder_preview.collect_notification_facts

    def inspect(db, user_id, *, now):
        assert db.scalar(text("SHOW transaction_read_only")) == "on"
        assert db.scalar(text("SHOW transaction_isolation")) == "repeatable read"
        assert db.scalar(text("SELECT current_schema()")) == schema
        visits.append((user_id, now))
        return original(db, user_id, now=now)

    monkeypatch.setattr(reminder_preview, "collect_notification_facts", inspect)
    for _ in range(2):
        visits.clear()
        assert cli.main(["--dry-run", "--limit", str(limit), "--batch-size", str(batch)]) == 0
        output = capsys.readouterr()
        assert all(value not in output.out + output.err for value in ("example.test", "synthetic-private", "postgresql:"))
        report = json.loads(output.out)
        expected_ids = ids[:limit]
        assert [uid for uid, _ in visits] == expected_ids
        assert len({instant for _, instant in visits}) == 1
        assert visits[0][1].isoformat() == report["cutoff"]
        with Session(scratch_engine) as db:
            owner = db.scalars(select(DeviceToken.user_id)).first()
            assert snapshot(db) == before
        assert report["preview"] == {
            "users_observed": len(expected_ids), "users_needing_daily_content": len(expected_ids),
            "users_with_device": int(owner in expected_ids), "users_with_due_content": 0,
            "more_users": len(ids) > limit,
            "events_planned": 0, "recipients_planned": 0,
        }
        assert report["dry_run_target"] == "verified" and report["status"] == "completed"
        assert report["events_planned"] == report["recipients_planned"] == report["attempted"] == 0
