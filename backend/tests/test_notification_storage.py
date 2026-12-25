"""Metadata, graph and PostgreSQL offline DDL for S10-BE-02 (no DB)."""
import importlib.util
import io
import re
from pathlib import Path

from alembic.operations import Operations
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from app.database.base import Base
from app.models import DeviceToken, NotificationSettings, User
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    ColumnDefault,
    DateTime,
    DefaultClause,
    String,
)
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import configure_mappers
from sqlalchemy.schema import CreateTable
from tests.test_migration_vocabulary_progress import migration_config

REVISION = "e8b6c2d40a17"
PREVIOUS = "d3a9f6b21c80"


def load_migration():
    path = Path(__file__).resolve().parents[1] / "alembic" / "versions" / f"{REVISION}_notification_settings_device_columns.py"
    spec = importlib.util.spec_from_file_location("migration_notification_storage", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def render_sql(direction):
    buffer = io.StringIO()
    context = MigrationContext.configure(dialect_name="postgresql", opts={
        "as_sql": True, "output_buffer": buffer, "target_metadata": Base.metadata,
    })
    with Operations.context(context):
        getattr(load_migration(), direction)()
    return buffer.getvalue()


def default_arg(value: object):
    assert isinstance(value, (ColumnDefault, DefaultClause))
    return value.arg


def test_new_single_head_extends_verified_parent():
    script = ScriptDirectory.from_config(migration_config())
    heads = script.get_heads()
    assert len(heads) == 1
    assert REVISION in {item.revision for item in script.walk_revisions(base=REVISION, head=heads[0])}
    assert script.get_revision(REVISION).down_revision == PREVIOUS
    assert script.get_revision(PREVIOUS).down_revision == "b82c4d7a9e31"
    assert load_migration().down_revision == PREVIOUS


def test_settings_metadata_and_orm_defaults():
    configure_mappers()
    table = Base.metadata.tables["notification_settings"]
    assert NotificationSettings.__table__ is table
    assert Base.metadata.tables["notification_settings"] is table
    assert set(table.c.keys()) == {
        "user_id", "daily_reminder_enabled", "reminder_time", "review_reminder_enabled",
    }
    assert [column.name for column in table.primary_key] == ["user_id"]
    assert not table.indexes
    fk = next(iter(table.c.user_id.foreign_keys))
    assert fk.column is User.__table__.c.id and fk.ondelete == "CASCADE"
    assert all(not column.nullable for column in table.c)
    assert isinstance(table.c.reminder_time.type, String) and table.c.reminder_time.type.length == 5
    for field, value in (("daily_reminder_enabled", True), ("review_reminder_enabled", True), ("reminder_time", "20:00")):
        assert default_arg(table.c[field].default) == value
        assert table.c[field].server_default is not None
    assert isinstance(table.c.daily_reminder_enabled.type, Boolean)
    assert isinstance(table.c.review_reminder_enabled.type, Boolean)
    ddl = str(CreateTable(table).compile(dialect=postgresql.dialect()))
    assert "DEFAULT '20:00' NOT NULL" in ddl and ddl.count("DEFAULT true NOT NULL") == 2
    assert "ck_notification_settings_reminder_time_valid" in ddl


def test_device_keeps_identity_and_unique_indexes():
    table = Base.metadata.tables["device_tokens"]
    assert DeviceToken.__table__ is table
    assert [column.name for column in table.primary_key] == ["id"]
    assert {(index.name, index.unique, tuple(column.name for column in index.columns)) for index in table.indexes} == {
        ("ix_device_tokens_user_id", False, ("user_id",)),
        ("ix_device_tokens_fcm_token", True, ("fcm_token",)),
    }
    assert default_arg(table.c.platform.default) == "android"
    assert str(default_arg(table.c.platform.server_default)) == "'android'"
    assert not table.c.platform.nullable and not table.c.updated_at.nullable
    assert isinstance(table.c.updated_at.type, DateTime) and table.c.updated_at.type.timezone
    assert str(default_arg(table.c.updated_at.default)) == str(default_arg(table.c.updated_at.server_default)) == "now()"
    assert str(default_arg(table.c.updated_at.onupdate)) == "now()"
    assert "ck_device_tokens_platform_valid" in {
        constraint.name for constraint in table.constraints if isinstance(constraint, CheckConstraint)
    }


def test_scoped_upgrade_ddl_matches_settings_model():
    sql = render_sql("upgrade")
    ddl = str(CreateTable(Base.metadata.tables["notification_settings"]).compile(dialect=postgresql.dialect()))
    # Constraint declaration order is immaterial; compare every DDL line,
    # including defaults/CHECK/FK, without requiring the same ordering.
    normalize = lambda value: {
        re.sub(r"\s+", " ", line).strip().rstrip(";,") for line in value.splitlines() if line.strip()
    }
    block = re.search(r"CREATE TABLE notification_settings \(.*?\n\);", sql, re.DOTALL)
    assert block is not None and normalize(block.group()) == normalize(ddl)
    assert set(re.findall(r"CREATE TABLE (\w+)", sql)) == {"notification_settings"}
    assert set(re.findall(r"ALTER TABLE (\w+)", sql)) == {"device_tokens"}
    assert not re.search(r"CREATE (?:UNIQUE )?INDEX|CREATE TRIGGER|DROP|DELETE FROM|TRUNCATE|RENAME", sql)
    assert sql.index("ADD COLUMN updated_at") < sql.index("UPDATE device_tokens")
    assert sql.index("UPDATE device_tokens") < sql.index("platform SET NOT NULL")
    assert "updated_at = CURRENT_TIMESTAMP" in sql
    assert "TIMESTAMP WITH TIME ZONE" in sql
    assert "INSERT INTO" not in sql  # No settings rows created for existing users.


def test_downgrade_guards_preferences_and_never_drops_existing_table():
    sql = render_sql("downgrade")
    assert sql.index("LOCK TABLE") < sql.index("RAISE EXCEPTION") < sql.index("DROP TABLE")
    assert set(re.findall(r"DROP TABLE (\w+)", sql)) == {"notification_settings"}
    assert "ALTER TABLE device_tokens DROP COLUMN updated_at" in sql
    assert "ALTER TABLE device_tokens DROP COLUMN platform" in sql
    assert "DELETE" not in sql and "TRUNCATE" not in sql
