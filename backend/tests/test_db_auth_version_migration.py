"""Auth version metadata and online/offline schema round trips on owned PostgreSQL."""
import io
import os
from uuid import uuid4

import pytest

if os.environ.get("ELA_RUN_DB_TESTS") != "1":
    pytest.skip("Set ELA_RUN_DB_TESTS=1 for guarded PostgreSQL", allow_module_level=True)

from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from sqlalchemy import inspect, select, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session

from alembic import command
from app.models import User
from tests import test_db_notification_storage as storage
from tests.schema_history import metadata_at

scratch_target = storage.scratch_target
isolated = storage.isolated
PARENT = "b936d04e27ac"
HEAD = "c2d8a7e941f0"


@pytest.mark.parametrize("offline", [False, True])
def test_schema_backfill_preservation_and_guard(isolated, offline):
    with isolated(PARENT) as (engine, cfg):
        def migrate(direction):
            start, end = (PARENT, HEAD) if direction == "upgrade" else (HEAD, PARENT)
            if offline:
                cfg.output_buffer = io.StringIO()
                getattr(command, direction)(cfg, start + ":" + end, sql=True)
                with engine.connect() as conn:
                    conn.exec_driver_sql(cfg.output_buffer.getvalue())
            else:
                getattr(command, direction)(cfg, end)

        migrate("upgrade")
        with engine.connect() as conn:
            assert not compare_metadata(MigrationContext.configure(conn, opts={"compare_server_default": True}), metadata_at(HEAD))
        migrate("downgrade")
        with engine.begin() as conn:
            uid, tid, event = uuid4(), uuid4(), uuid4()
            conn.execute(text("""INSERT INTO users(id,username,email,password_hash,password_changed_at,current_streak)
                VALUES (:id,'legacy','legacy@example.com','synthetic-old-hash','2026-10-02 12:00:00.654321+00',5)"""), {"id": uid})
            conn.execute(text("INSERT INTO device_tokens(id,user_id,fcm_token) VALUES (:t,:u,'synthetic-device')"), {"t": tid, "u": uid})
            conn.execute(text("INSERT INTO notification_settings(user_id,reminder_time) VALUES (:u,'09:30')"), {"u": uid})
            conn.execute(text("""INSERT INTO reminder_events(id,user_id,kind,business_date)
                VALUES (:e,:u,'daily_reminder','2026-10-02')"""), {"e": event, "u": uid})
            conn.execute(text("INSERT INTO reminder_receipts(event_id,device_id,generation) VALUES (:e,:d,1)"), {"e": event, "d": tid})
            names = set(inspect(conn).get_table_names()) - {"alembic_version"}
            before = storage.snapshot(conn, names)
        migrate("upgrade")
        with engine.connect() as conn:
            assert conn.scalar(text("SELECT auth_version FROM users")) == 0
            assert conn.scalar(text("SELECT password_changed_at FROM users")).microsecond == 654321
            after = storage.snapshot(conn, names - {"users"})
            assert after == {name: value for name, value in before.items() if name != "users"}
            fields = "id,username,email,password_hash,password_changed_at,current_streak"
            # Existing values are unchanged, including the old audit timestamp.
            user = conn.execute(text("SELECT " + fields + " FROM users")).one()
            assert user.id == uid and user.password_hash == "synthetic-old-hash" and user.current_streak == 5
            assert not compare_metadata(MigrationContext.configure(conn, opts={"compare_server_default": True}), metadata_at(HEAD))
        with Session(engine) as db:
            user = db.scalars(select(User)).one()
            assert user.auth_version == 0
            for invalid in (None, -1):
                with pytest.raises(IntegrityError), db.begin_nested():
                    db.execute(text("UPDATE users SET auth_version=:v"), {"v": invalid})
        # Even version zero has migration-era token semantics. Downgrade cannot
        # erase that boundary while an account exists.
        with pytest.raises(DBAPIError, match="Refusing auth version downgrade"):
            migrate("downgrade")
        with engine.connect() as conn:
            assert conn.scalar(text("SELECT version_num FROM alembic_version")) == HEAD
            assert conn.scalar(text("SELECT auth_version FROM users")) == 0
