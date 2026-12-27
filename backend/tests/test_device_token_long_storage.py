"""Long-token index migration graph/offline DDL without database access."""
import importlib.util
import io
import re
from pathlib import Path

from alembic.operations import Operations
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory

from tests.test_migration_vocabulary_progress import migration_config

REVISION = "9c4e7a1b6d20"
PREVIOUS = "e8b6c2d40a17"


def render_sql(direction):
    path = Path(__file__).resolve().parents[1] / "alembic" / "versions" / f"{REVISION}_device_token_long_unique_index.py"
    spec = importlib.util.spec_from_file_location("migration_long_device_token", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    buffer = io.StringIO()
    context = MigrationContext.configure(dialect_name="postgresql", opts={"as_sql": True, "output_buffer": buffer})
    with Operations.context(context):
        getattr(module, direction)()
    return buffer.getvalue()


def test_single_head_extends_verified_notification_storage():
    script = ScriptDirectory.from_config(migration_config())
    assert len(script.get_heads()) == 1
    assert "e7b31f5c9a48" in {item.revision for item in script.walk_revisions()}
    assert script.get_revision("e7b31f5c9a48").down_revision == "c2d8a7e941f0"
    assert script.get_revision("c2d8a7e941f0").down_revision == "b936d04e27ac"
    assert script.get_revision("b936d04e27ac").down_revision == "af741c9e208b"
    assert script.get_revision("af741c9e208b").down_revision == REVISION
    assert script.get_revision(REVISION).down_revision == PREVIOUS


def test_upgrade_keeps_uniqueness_while_replacing_index_without_touching_rows():
    sql = render_sql("upgrade")
    assert sql.index("LOCK TABLE") < sql.index("RAISE EXCEPTION") < sql.index("CREATE FUNCTION")
    assert sql.index("CREATE UNIQUE INDEX") < sql.index("DROP INDEX") < sql.index("RENAME TO")
    assert "IMMUTABLE STRICT PARALLEL SAFE" in sql and "pg_catalog.sha256" in sql
    assert not re.search(r"\b(INSERT INTO|UPDATE|DELETE FROM|TRUNCATE|ALTER TABLE|CREATE EXTENSION)\b", sql)


def test_downgrade_builds_real_raw_index_before_removing_fingerprint():
    sql = render_sql("downgrade")
    assert sql.index("LOCK TABLE") < sql.index("CREATE UNIQUE INDEX") < sql.index("DROP INDEX") < sql.index("DROP FUNCTION")
    assert "(fcm_token)" in sql and "RENAME TO ix_device_tokens_fcm_token" in sql
    assert not re.search(r"\b(INSERT INTO|UPDATE|DELETE FROM|TRUNCATE|DROP TABLE)\b", sql)
