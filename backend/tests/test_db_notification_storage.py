"""S10-BE-02 on guarded scratch PostgreSQL, in run-owned random schemas only."""
import json
import os
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

if os.environ.get("ELA_RUN_DB_TESTS") != "1":
    pytest.skip("Set ELA_RUN_DB_TESTS=1 for guarded PostgreSQL", allow_module_level=True)

from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from psycopg2 import IntegrityError as PgIntegrityError
from psycopg2 import errors
from sqlalchemy import (
    MetaData,
    Table,
    create_engine,
    delete,
    insert,
    inspect,
    select,
    text,
    update,
)
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool
from sqlalchemy.schema import CreateSchema, DropSchema

from alembic import command
from app.models import (
    DeviceToken,
    Level,
    NotificationSettings,
    Question,
    QuizAnswer,
    QuizAttempt,
    Topic,
    User,
    UserTopicProgress,
)
from app.services.logout_service import logout
from tests import db_guard
from tests.schema_history import TOKEN_FINGERPRINT, metadata_at
from tests.test_migration_vocabulary_progress import migration_config
from tests.test_notification_storage import PREVIOUS, REVISION, render_sql

OLD_TIME = datetime(2020, 1, 2, 3, 4, tzinfo=timezone.utc)


def storage_revision_metadata(*, fingerprint=False):
    """Schema after e8 (raw token index) or 9c (fingerprint index)."""
    return metadata_at(TOKEN_FINGERPRINT if fingerprint else REVISION)


@pytest.fixture(scope="module")
def scratch_target():
    # real_url only parses the configured URL. No application connection is made.
    real = db_guard.real_url()
    target = db_guard.scratch_url(real)
    db_guard.assert_scratch(target, real.database)
    db_guard.apply_safe_timeouts()
    admin = create_engine(target, poolclass=NullPool, hide_parameters=True)
    with admin.connect() as conn:
        assert conn.scalar(text("SELECT current_database()")) == target.database
        db_guard.assert_primary(conn)
        assert conn.scalar(text("SELECT count(*) FROM information_schema.tables WHERE table_schema='public'")) == 0
        print("S10-BE-02 PostgreSQL " + str(conn.scalar(text("SHOW server_version"))) + "; guarded scratch only")
    try:
        yield target, admin
    finally:
        with admin.connect() as conn:
            assert conn.scalar(text("SELECT count(*) FROM information_schema.tables WHERE table_schema='public'")) == 0
        admin.dispose()


@pytest.fixture
def isolated(scratch_target, monkeypatch):
    target, admin = scratch_target

    @contextmanager
    def create(revision=REVISION):
        schema = "s10_be02_" + uuid4().hex
        with admin.begin() as conn:
            assert conn.scalar(text("SELECT current_database()")) == target.database
            db_guard.assert_primary(conn)
            conn.execute(CreateSchema(schema))
        url = target.update_query_dict({"options": f"-csearch_path={schema} -ctimezone=UTC"})
        engine = create_engine(url, poolclass=NullPool, hide_parameters=True)
        try:
            with engine.connect() as conn:
                assert conn.scalar(text("SELECT current_schema()")) == schema
                assert conn.scalar(text("SELECT current_database()")) == target.database
            with monkeypatch.context() as patch:
                patch.setattr(db_guard.settings, "DATABASE_URL", url.render_as_string(hide_password=False))
                cfg = migration_config()
                command.upgrade(cfg, revision)
                yield engine, cfg
        finally:
            engine.dispose()
            with admin.begin() as conn:
                # Drop only this fixture's exact random schema in its guarded DB.
                db_guard.assert_scratch(target)
                assert conn.scalar(text("SELECT current_database()")) == target.database
                assert schema.startswith("s10_be02_") and len(schema) == 41
                conn.execute(DropSchema(schema, cascade=True))
                assert conn.scalar(text("SELECT count(*) FROM pg_namespace WHERE nspname=:schema"), {"schema": schema}) == 0

    return create


@pytest.fixture
def db(isolated):
    with isolated("head") as (engine, _), Session(engine) as session, session.begin():
        yield session


@pytest.fixture
def users(db):
    rows = [User(id=uuid4(), username="storage_" + str(n), email=f"storage_{n}@example.test", password_hash="test-only")
            for n in range(2)]
    db.add_all(rows)
    db.flush()
    return rows


def violation(db, statement, error, constraint=None):
    with pytest.raises(IntegrityError) as caught, db.begin_nested():
        db.execute(statement)
    original = caught.value.orig
    assert isinstance(original, PgIntegrityError)
    assert isinstance(original, error)
    if constraint:
        assert original.diag.constraint_name == constraint


def test_defaults_sql_and_orm_and_optional_absence(db, users):
    assert db.get(NotificationSettings, users[0].id) is None
    row = NotificationSettings(user_id=users[0].id)
    db.add(row)
    db.flush()
    db.execute(text("INSERT INTO notification_settings(user_id) VALUES (:user)"), {"user": users[1].id})
    db.expire_all()
    for user in users:
        settings = db.get(NotificationSettings, user.id)
        assert (settings.daily_reminder_enabled, settings.reminder_time, settings.review_reminder_enabled) == (True, "20:00", True)


@pytest.mark.parametrize("clock", ["00:00", "20:00", "23:59", "01:09"])
def test_false_and_valid_clock_survive_defaults(db, users, clock):
    row = NotificationSettings(user_id=users[0].id, daily_reminder_enabled=False, reminder_time=clock,
                               review_reminder_enabled=False)
    db.add(row)
    db.flush()
    db.expire_all()
    assert (row.daily_reminder_enabled, row.reminder_time, row.review_reminder_enabled) == (False, clock, False)
    assert db.get(NotificationSettings, users[1].id) is None


@pytest.mark.parametrize("clock", ["24:00", "20:60", "2:00", " 2:00", "20:0", "ab:cd", "", "20:00:00"])
def test_invalid_daily_clock_rejected_by_postgresql(db, users, clock):
    # VARCHAR rejects overlong input before CHECK; both are PostgreSQL evidence.
    with pytest.raises(DBAPIError) as caught, db.begin_nested():
        db.execute(insert(NotificationSettings).values(user_id=users[0].id, reminder_time=clock))
    assert isinstance(caught.value.orig, (errors.CheckViolation, errors.StringDataRightTruncation))


@pytest.mark.parametrize("field", ["user_id", "daily_reminder_enabled", "reminder_time", "review_reminder_enabled"])
def test_settings_not_null(db, users, field):
    violation(db, insert(NotificationSettings).values(**({"user_id": users[0].id} | {field: None})), errors.NotNullViolation)


def test_unique_fk_and_two_independent_users(db, users):
    db.execute(insert(NotificationSettings).values(user_id=users[0].id, reminder_time="08:05"))
    db.execute(insert(NotificationSettings).values(user_id=users[1].id, reminder_time="21:45", daily_reminder_enabled=False))
    violation(db, insert(NotificationSettings).values(user_id=users[0].id), errors.UniqueViolation, "pk_notification_settings")
    violation(db, insert(NotificationSettings).values(user_id=uuid4()), errors.ForeignKeyViolation,
              "fk_notification_settings_user_id_users")
    db.execute(update(NotificationSettings).where(NotificationSettings.user_id == users[0].id).values(reminder_time="10:30"))
    assert db.get(NotificationSettings, users[1].id).reminder_time == "21:45"


@pytest.mark.parametrize("orm_delete", [False, True])
def test_user_delete_cascades_only_its_settings_and_tokens(db, users, orm_delete):
    for n, user in enumerate(users):
        db.add(NotificationSettings(user_id=user.id))
        db.add(DeviceToken(user_id=user.id, fcm_token="synthetic-" + str(n)))
    db.flush()
    deleted, kept = users[0].id, users[1].id
    # Load the child as well: there is no ORM delete/null cascade relationship.
    assert db.get(NotificationSettings, deleted) is not None
    if orm_delete:
        db.delete(users[0])
        db.flush()
    else:
        db.execute(delete(User).where(User.id == deleted))
    assert db.scalar(select(NotificationSettings.user_id).where(NotificationSettings.user_id == deleted)) is None
    assert db.scalar(select(DeviceToken.id).where(DeviceToken.user_id == deleted)) is None
    assert db.scalar(select(NotificationSettings.user_id).where(NotificationSettings.user_id == kept)) == kept
    assert db.scalar(select(DeviceToken.id).where(DeviceToken.user_id == kept)) is not None


def test_token_defaults_and_timestamp_update_boundary(db, users):
    token = DeviceToken(user_id=users[0].id, fcm_token="synthetic-orm", updated_at=OLD_TIME)
    db.add(token)
    db.flush()
    created_at = token.created_at
    assert token.platform == "android"
    token.user_id = users[1].id
    db.flush()
    db.refresh(token)
    assert token.updated_at > OLD_TIME and token.updated_at.utcoffset() == timedelta(0)
    assert token.created_at == created_at
    # onupdate is a SQLAlchemy DML default, not a PostgreSQL trigger.
    db.execute(text("UPDATE device_tokens SET updated_at=:old WHERE id=:id"), {"old": OLD_TIME, "id": token.id})
    db.execute(text("UPDATE device_tokens SET user_id=:user WHERE id=:id"), {"user": users[0].id, "id": token.id})
    db.refresh(token)
    assert token.updated_at == OLD_TIME
    db.execute(text("INSERT INTO device_tokens(id,user_id,fcm_token) VALUES (:id,:user,:token)"),
               {"id": uuid4(), "user": users[0].id, "token": "synthetic-sql"})
    inserted = db.scalar(select(DeviceToken).where(DeviceToken.fcm_token == "synthetic-sql"))
    assert inserted.platform == "android" and inserted.updated_at.tzinfo is not None
    violation(db, insert(DeviceToken).values(user_id=users[0].id, fcm_token="synthetic-orm"), errors.UniqueViolation,
              "ix_device_tokens_fcm_token")


@pytest.mark.parametrize("values,error", [
    ({"platform": None}, errors.NotNullViolation),
    ({"platform": "ios"}, errors.CheckViolation),
    ({"platform": "web"}, errors.CheckViolation),
    ({"updated_at": None}, errors.NotNullViolation),
])
def test_new_token_constraints(db, users, values, error):
    violation(db, insert(DeviceToken).values(user_id=users[0].id, fcm_token="synthetic-invalid", **values), error)


def snapshot(conn, names, *, legacy_tokens=False):
    result = {}
    metadata = MetaData()
    for name in names:
        table = Table(name, metadata, autoload_with=conn)
        columns = [table.c[key] for key in ("id", "user_id", "fcm_token", "created_at")] if name == "device_tokens" and legacy_tokens else list(table.c)
        result[name] = sorted(json.dumps(dict(row), default=str, sort_keys=True)
                              for row in conn.execute(select(*columns)).mappings())
    return result


@pytest.mark.parametrize("offline", [False, True])
def test_legacy_upgrade_downgrade_reupgrade_preserves_all_existing_data(isolated, offline):
    with isolated(PREVIOUS) as (engine, cfg):
        with engine.begin() as conn:
            # Old schema only: do not use new DeviceToken model to insert legacy rows.
            user_ids, token_ids = [uuid4(), uuid4()], [uuid4(), uuid4(), uuid4()]
            for n, user_id in enumerate(user_ids):
                conn.execute(text("INSERT INTO users(id,username,email,password_hash) VALUES (:id,:name,:email,'test-only')"),
                             {"id": user_id, "name": "legacy_" + str(n), "email": f"legacy_{n}@example.test"})
            for n, token_id in enumerate(token_ids):
                conn.execute(text("INSERT INTO device_tokens(id,user_id,fcm_token,created_at) VALUES (:id,:user,:token,:created)"),
                             {"id": token_id, "user": user_ids[n % 2], "token": "synthetic-legacy-" + str(n), "created": OLD_TIME})
            # Nonzero content, progress and answer history must also stay intact.
            level_id, topic_id, question_id, attempt_id = [uuid4() for _ in range(4)]
            conn.execute(insert(Level).values(id=level_id, name="Existing", order_index=1))
            conn.execute(insert(Topic).values(id=topic_id, level_id=level_id, name="Existing", order_index=1))
            conn.execute(insert(UserTopicProgress).values(user_id=user_ids[0], topic_id=topic_id, status="unlocked", stars=2))
            conn.execute(insert(Question).values(
                id=question_id, source="vocabulary_quiz", topic_id=topic_id, type="multiple_choice", prompt="Existing",
                payload={"options": [{"id": "a", "text": "one"}], "correctOptionId": "a"},
            ))
            conn.execute(insert(QuizAttempt).values(
                id=attempt_id, user_id=user_ids[0], kind="vocabulary_quiz", topic_id=topic_id,
                total_questions=1, correct_count=1, score_percent=100, completed_at=OLD_TIME,
            ))
            conn.execute(insert(QuizAnswer).values(
                attempt_id=attempt_id, question_id=question_id, is_correct=True,
                answer={"type": "multiple_choice", "optionId": "a"},
            ))
            names = sorted(set(inspect(conn).get_table_names()) - {"alembic_version"})
            before = snapshot(conn, names)
            old_indexes = inspect(conn).get_indexes("device_tokens")
            old_fks = inspect(conn).get_foreign_keys("device_tokens")
            old_pk = inspect(conn).get_pk_constraint("device_tokens")
            unrelated_columns = {name: str(inspect(conn).get_columns(name)) for name in names if name != "device_tokens"}
        def upgrade():
            if offline:
                with engine.begin() as conn:
                    conn.exec_driver_sql(render_sql("upgrade"))
                    conn.execute(text("UPDATE alembic_version SET version_num=:revision"), {"revision": REVISION})
            else:
                command.upgrade(cfg, REVISION)
        before_upgrade = db_guard.database_clock(engine)
        upgrade()
        after_upgrade = db_guard.database_clock(engine)
        with engine.connect() as conn:
            assert snapshot(conn, names, legacy_tokens=True) == before
            assert inspect(conn).get_indexes("device_tokens") == old_indexes
            assert inspect(conn).get_foreign_keys("device_tokens") == old_fks
            assert inspect(conn).get_pk_constraint("device_tokens") == old_pk
            assert {name: str(inspect(conn).get_columns(name)) for name in names if name != "device_tokens"} == unrelated_columns
            rows = conn.execute(text("SELECT id,platform,updated_at FROM device_tokens")).all()
            assert len(rows) == 3 and {row.id for row in rows} == set(token_ids)
            assert all(row.platform == "android" and before_upgrade <= row.updated_at <= after_upgrade for row in rows)
            assert len({row.updated_at for row in rows}) == 1  # One technical transaction instant.
            assert conn.scalar(text("SELECT count(*) FROM notification_settings")) == 0
            assert not compare_metadata(MigrationContext.configure(conn, opts={
                "compare_type": True, "compare_server_default": True,
            }), storage_revision_metadata())
        with Session(engine) as session, session.begin():
            # Existing omitted-column insertion path remains usable after upgrade.
            session.execute(insert(DeviceToken).values(id=uuid4(), user_id=user_ids[0], fcm_token="synthetic-after-upgrade"))
            violation(session, insert(DeviceToken).values(user_id=user_ids[1], fcm_token="synthetic-legacy-0"),
                      errors.UniqueViolation, "ix_device_tokens_fcm_token")
            session.add(NotificationSettings(user_id=user_ids[0], reminder_time="07:30"))
        with engine.connect() as conn:
            populated = snapshot(conn, names + ["notification_settings"])
        # Online and offline downgrade must refuse before touching any data/DDL.
        with pytest.raises(DBAPIError, match="Refusing NotificationSettings downgrade"):
            if offline:
                with engine.begin() as conn:
                    conn.exec_driver_sql(render_sql("downgrade"))
            else:
                command.downgrade(cfg, PREVIOUS)
        with engine.connect() as conn:
            assert snapshot(conn, names + ["notification_settings"]) == populated
            assert conn.scalar(text("SELECT version_num FROM alembic_version")) == REVISION
        with engine.begin() as conn:
            conn.execute(delete(NotificationSettings).where(NotificationSettings.user_id == user_ids[0]))
            roundtrip = snapshot(conn, names, legacy_tokens=True)
        command.downgrade(cfg, PREVIOUS)
        with engine.connect() as conn:
            assert snapshot(conn, names) == roundtrip
            assert "notification_settings" not in inspect(conn).get_table_names()
            assert {column["name"] for column in inspect(conn).get_columns("device_tokens")} == {"id", "user_id", "fcm_token", "created_at"}
        upgrade()
        with engine.connect() as conn:
            assert snapshot(conn, names, legacy_tokens=True) == roundtrip


@pytest.mark.parametrize("provided", [False, True])
def test_logout_keeps_other_tokens_and_transferred_owner(isolated, provided):
    with isolated("head") as (engine, _):
        with Session(engine) as session, session.begin():
            a = User(username="caller", email="caller@example.test", password_hash="test-only")
            b = User(username="other", email="other@example.test", password_hash="test-only")
            session.add_all([a, b]); session.flush()
            caller_id, owner_id = a.id, b.id
            session.add_all([
                DeviceToken(user_id=caller_id, fcm_token="synthetic-owned"),
                DeviceToken(user_id=caller_id, fcm_token="synthetic-kept"),
                DeviceToken(user_id=owner_id, fcm_token="synthetic-transferred"),
            ])
        with Session(engine) as session:
            logout(session, caller_id, "synthetic-owned" if provided else None)
            logout(session, caller_id, "synthetic-transferred")
            logout(session, caller_id, "synthetic-missing")
            if provided:
                logout(session, caller_id, "synthetic-owned")  # Repeated logout is a no-op.
        with Session(engine) as observer:
            rows = list(observer.scalars(select(DeviceToken)))
            assert len(rows) == (2 if provided else 3)
            assert observer.scalar(select(DeviceToken.user_id).where(DeviceToken.fcm_token == "synthetic-transferred")) == owner_id
            assert observer.scalar(select(DeviceToken.user_id).where(DeviceToken.fcm_token == "synthetic-kept")) == caller_id


def test_existing_logout_route_uses_authenticated_owner(isolated):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.api import auth
    from app.core.errors import register_handlers
    from app.core.jwt import create_access_token
    from app.database.session import get_db

    with isolated("head") as (engine, _):
        with Session(engine) as session, session.begin():
            caller = User(username="route_caller", email="route_caller@example.test", password_hash="test-only")
            other = User(username="route_other", email="route_other@example.test", password_hash="test-only")
            session.add_all([caller, other]); session.flush()
            caller_id, other_id = caller.id, other.id
            session.add_all([
                DeviceToken(user_id=caller_id, fcm_token="synthetic-route-owned"),
                DeviceToken(user_id=other_id, fcm_token="synthetic-route-other"),
            ])
        app = FastAPI()
        register_handlers(app)
        app.include_router(auth.router, prefix="/api/v1")

        def sessions():
            with Session(engine) as session:
                yield session

        app.dependency_overrides[get_db] = sessions
        headers = {"Authorization": "Bearer " + create_access_token(caller_id)}
        with TestClient(app, raise_server_exceptions=False) as client:
            for token in ("synthetic-route-other", "synthetic-route-owned"):
                response = client.post("/api/v1/auth/logout", headers=headers, json={"fcmToken": token})
                assert response.status_code == 200
                assert response.json() == {"status": True, "message": "Logged out", "data": None, "error": None}
            assert client.post("/api/v1/auth/logout", headers=headers).status_code == 200
        with Session(engine) as observer:
            assert observer.scalar(select(DeviceToken.id).where(DeviceToken.user_id == caller_id)) is None
            assert observer.scalar(select(DeviceToken.user_id)) == other_id
