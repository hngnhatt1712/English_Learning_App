"""Migration preservation, full-size opaque tokens and collision safety on PostgreSQL."""
import hashlib
import os
import random
import string
from datetime import datetime, timezone
from uuid import uuid4

import pytest

if os.environ.get("ELA_RUN_DB_TESTS") != "1":
    pytest.skip("Set ELA_RUN_DB_TESTS=1 for guarded PostgreSQL", allow_module_level=True)

from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from sqlalchemy import func, insert, inspect, select, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session

from alembic import command
from app.models import DeviceToken, User
from app.repositories.device_token_repository import DeviceTokenRepository
from tests import db_guard
from tests import test_db_notification_storage as storage
from tests.test_db_device_token_registration import (
    api_client,
    check_error,
    headers,
    register,
    row,
)
from tests.test_device_token_long_storage import PREVIOUS, REVISION, render_sql

scratch_target = storage.scratch_target
isolated = storage.isolated
OLD = datetime(2020, 1, 2, tzinfo=timezone.utc)


def snapshot(engine):
    with engine.connect() as conn:
        return conn.execute(text("SELECT id,user_id,fcm_token,created_at,platform,updated_at FROM device_tokens ORDER BY id")).all()


@pytest.mark.parametrize("offline", [False, True])
def test_migration_preserves_legacy_rows_and_roundtrips_short_tokens(isolated, offline):
    with isolated(PREVIOUS) as (engine, cfg):
        uid, tid = uuid4(), uuid4()
        with engine.begin() as conn:
            conn.execute(insert(User).values(id=uid, username="legacy", email="legacy@example.test", password_hash="test-only"))
            conn.execute(insert(DeviceToken).values(id=tid, user_id=uid, fcm_token="synthetic-legacy", created_at=OLD, updated_at=OLD))
        before = snapshot(engine)
        with engine.connect() as conn:
            columns = str(inspect(conn).get_columns("device_tokens"))
            fk, pk = inspect(conn).get_foreign_keys("device_tokens"), inspect(conn).get_pk_constraint("device_tokens")

        def upgrade():
            if offline:
                with engine.begin() as conn:
                    conn.exec_driver_sql(render_sql("upgrade"))
                    conn.execute(text("UPDATE alembic_version SET version_num=:revision"), {"revision": REVISION})
            else:
                command.upgrade(cfg, REVISION)

        upgrade()
        assert snapshot(engine) == before
        with engine.connect() as conn:
            assert str(inspect(conn).get_columns("device_tokens")) == columns
            assert inspect(conn).get_foreign_keys("device_tokens") == fk
            assert inspect(conn).get_pk_constraint("device_tokens") == pk
            assert not compare_metadata(MigrationContext.configure(conn, opts={"compare_type": True, "compare_server_default": True}),
                                        storage.storage_revision_metadata(fingerprint=True))
            assert conn.scalar(text("SELECT encode(device_token_fingerprint(:token),'hex')"), {"token": "synthetic-legacy"}) == hashlib.sha256(b"synthetic-legacy").hexdigest()
        with Session(engine) as db, pytest.raises(IntegrityError), db.begin_nested():
            db.execute(insert(DeviceToken).values(user_id=uid, fcm_token="synthetic-legacy"))
        if offline:
            with engine.begin() as conn:
                conn.exec_driver_sql(render_sql("downgrade"))
                conn.execute(text("UPDATE alembic_version SET version_num=:revision"), {"revision": PREVIOUS})
        else:
            command.downgrade(cfg, PREVIOUS)
        assert snapshot(engine) == before
        with engine.connect() as conn:
            assert conn.scalar(text("SELECT to_regprocedure('device_token_fingerprint(character varying)')")) is None
            assert not compare_metadata(MigrationContext.configure(conn), storage.storage_revision_metadata())
        upgrade()
        assert snapshot(engine) == before


@pytest.mark.parametrize("token", [
    "".join(random.Random(715).choices(string.ascii_letters + string.digits, k=4096)),
    "".join(chr(0x4E00 + n) for n in range(4096)),
    " synthetic-\\literal-é ", "synthetic-é", "synthetic-e\u0301",
])
def test_full_length_and_unicode_hash_exact_bytes_and_downgrade_safety(isolated, token):
    with isolated(REVISION) as (engine, cfg):
        with engine.begin() as conn:
            uid = uuid4()
            conn.execute(text("INSERT INTO users(id,username,email,password_hash) VALUES (:id,'long','long@example.test','test-only')"),
                         {"id": uid})
        # This historical schema intentionally predates User.auth_version.
        # Exercise storage through its real upsert, with API acceptance at head
        # covered by test_db_device_token_registration.
        with Session(engine) as db, db.begin():
            repo = DeviceTokenRepository(db)
            repo.upsert(uid, token, "android", OLD)
            repo.upsert(uid, token, "android", OLD)
        before = snapshot(engine)
        with engine.connect() as conn:
            actual = conn.scalar(text("SELECT encode(device_token_fingerprint(:token),'hex')"), {"token": token})
            assert actual == hashlib.sha256(token.encode("utf-8")).hexdigest()
        assert len(before) == 1 and before[0].fcm_token == token
        if len(token) == 4096:
            # Keep the long row. PostgreSQL must refuse an unrepresentable raw
            # index before dropping the new index/function or changing revision.
            with pytest.raises(DBAPIError) as caught:
                command.downgrade(cfg, PREVIOUS)
            assert getattr(caught.value.orig, "pgcode", None) == "54000"
            assert snapshot(engine) == before
            with engine.connect() as conn:
                assert conn.scalar(text("SELECT version_num FROM alembic_version")) == REVISION
                assert conn.scalar(text("SELECT to_regprocedure('device_token_fingerprint(character varying)')")) is not None


def force_fingerprint_collision_in_empty_owned_schema(engine):
    """Shared fault injection for registration and logout, never a live schema."""
    db_guard.assert_scratch(engine.url)
    with engine.begin() as conn:
        assert conn.scalar(text("SELECT current_database()")) == engine.url.database
        db_guard.assert_primary(conn)
        schema = conn.scalar(text("SELECT current_schema()"))
        assert schema.startswith("s10_be02_") and len(schema) == 41
        assert conn.scalar(select(func.count()).select_from(DeviceToken)) == 0
        # Keep the UNIQUE index active. The owning fixture removes this schema.
        conn.execute(text("""CREATE OR REPLACE FUNCTION device_token_fingerprint(character varying) RETURNS bytea
            LANGUAGE sql IMMUTABLE STRICT PARALLEL SAFE AS $$ SELECT pg_catalog.sha256('synthetic-collision'::bytea) $$"""))


def test_fingerprint_collision_fails_closed_without_merging_opaque_tokens(isolated):
    with isolated("head") as (engine, _):
        with Session(engine) as db, db.begin():
            users = [User(username=f"collision_{n}", email=f"collision_{n}@example.test", password_hash="test-only") for n in range(2)]
            db.add_all(users); db.flush();ids = [user.id for user in users]
        force_fingerprint_collision_in_empty_owned_schema(engine)
        first, second = "synthetic-first", "synthetic-different"
        with api_client(engine) as client:
            register(client, ids[0], first)
            before = snapshot(engine)
            failed = client.post("/api/v1/notifications/device-token", headers=headers(ids[1]), json={"fcmToken": second, "platform": "android"})
            check_error(failed, 500, "internal-error")
            assert snapshot(engine) == before and first not in failed.text and second not in failed.text
            register(client, ids[1], first)  # Same exact token may still transfer.
        assert row(engine, first)["user_id"] == ids[1]
        with Session(engine) as observer:
            assert observer.scalar(select(func.count()).select_from(DeviceToken)) == 1
