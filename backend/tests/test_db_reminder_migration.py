"""Execute both native Alembic and offline-rendered migration SQL on scratch."""
import io
import os
from uuid import uuid4

import pytest

if os.environ.get("ELA_RUN_DB_TESTS") != "1":
    pytest.skip("Set ELA_RUN_DB_TESTS=1 for guarded PostgreSQL", allow_module_level=True)

from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from sqlalchemy import inspect, text
from sqlalchemy.exc import DBAPIError, IntegrityError

from alembic import command
from tests import test_db_notification_storage as storage
from tests.schema_history import metadata_at

scratch_target = storage.scratch_target
isolated = storage.isolated
PARENT = "9c4e7a1b6d20"
HEAD = "af741c9e208b"


@pytest.mark.parametrize("offline", [False, True])
def test_upgrade_backfill_constraints_and_guarded_downgrade(isolated, offline):
    with isolated(PARENT) as (engine, cfg):
        def migrate(direction):
            start, end = (PARENT, HEAD) if direction == "upgrade" else (HEAD, PARENT)
            operation = getattr(command, direction)
            if offline:
                cfg.output_buffer = io.StringIO()
                operation(cfg, f"{start}:{end}", sql=True)
                with engine.connect() as conn:
                    conn.exec_driver_sql(cfg.output_buffer.getvalue())
            else:
                operation(cfg, end)

        uid, tid = uuid4(), uuid4()
        with engine.begin() as conn:
            conn.execute(text("INSERT INTO users(id,username,email,password_hash,current_streak) "
                              "VALUES (:id,'legacy','legacy@example.test','test-only',5)"), {"id": uid})
            conn.execute(text("INSERT INTO device_tokens(id,user_id,fcm_token) VALUES (:tid,:uid,'synthetic-legacy')"),
                         {"tid": tid, "uid": uid})
            names = set(inspect(conn).get_table_names()) - {"alembic_version"}
            original = storage.snapshot(conn, names)
        migrate("upgrade")
        with engine.begin() as conn:
            assert conn.scalar(text("SELECT generation FROM device_tokens")) == 1
            assert not compare_metadata(MigrationContext.configure(conn, opts={"compare_server_default": True}),
                                        metadata_at(HEAD))
            assert storage.snapshot(conn, names - {"device_tokens"}) == {k: v for k, v in original.items() if k != "device_tokens"}
            assert conn.scalar(text("SELECT version_num FROM alembic_version")) == HEAD
        migrate("downgrade")
        with engine.connect() as conn:
            assert storage.snapshot(conn, names) == original
            assert set(inspect(conn).get_table_names()) == names | {"alembic_version"}
        migrate("upgrade")
        with engine.begin() as conn:
            stmt = text("INSERT INTO reminder_events(user_id,kind,business_date) "
                        "VALUES (:uid,'daily_reminder',CURRENT_DATE) RETURNING id")
            eid = conn.scalar(stmt, {"uid": uid})
            with pytest.raises(IntegrityError), conn.begin_nested():
                conn.execute(stmt, {"uid": uid})
            args = {"eid": eid, "tid": tid}
            receipt = text("INSERT INTO reminder_receipts(event_id,device_id,generation) VALUES (:eid,:tid,1)")
            conn.execute(receipt, args)
            with pytest.raises(IntegrityError), conn.begin_nested():
                conn.execute(receipt, args)
            with pytest.raises(IntegrityError), conn.begin_nested():
                conn.execute(text("UPDATE reminder_receipts SET state='accepted'"))
        with pytest.raises(DBAPIError, match="Refusing downgrade"):
            migrate("downgrade")
        with engine.connect() as conn:
            assert conn.scalar(text("SELECT version_num FROM alembic_version")) == HEAD
            assert conn.scalar(text("SELECT count(*) FROM reminder_receipts")) == 1
            assert conn.scalar(text("SELECT generation FROM device_tokens")) == 1
