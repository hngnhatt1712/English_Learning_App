"""The hand-written declarations in schema_history must match what the migrations really build."""
import os

import pytest

if os.environ.get("ELA_RUN_DB_TESTS") != "1":
    pytest.skip("PostgreSQL tests disabled (set ELA_RUN_DB_TESTS=1)", allow_module_level=True)

from alembic.script import ScriptDirectory
from sqlalchemy import Connection, text
from sqlalchemy.schema import CreateSchema, DropSchema

from tests.schema_history import CONTENT, FSRS, REVISIONS, metadata_at
from tests.scratch_schema import ScratchSchema, scratch_schema

CATALOG = {
    "columns": """
        SELECT c.relname || '.' || a.attname,
               format_type(a.atttypid, a.atttypmod) || CASE WHEN a.attnotnull THEN ' NOT NULL' ELSE '' END
               || coalesce(' DEFAULT ' || pg_get_expr(d.adbin, d.adrelid), '')
        FROM pg_class c
        JOIN pg_attribute a ON a.attrelid = c.oid AND a.attnum > 0 AND NOT a.attisdropped
        LEFT JOIN pg_attrdef d ON d.adrelid = c.oid AND d.adnum = a.attnum
        WHERE c.relnamespace = current_schema()::regnamespace AND c.relkind = 'r'
    """,
    # PostgreSQL 18 also lists NOT NULL here; the columns above already cover it.
    "constraints": """
        SELECT conrelid::regclass || '.' || conname, pg_get_constraintdef(oid)
        FROM pg_constraint WHERE connamespace = current_schema()::regnamespace AND contype <> 'n'
    """,
    "indexes": """
        SELECT indexname, replace(indexdef, schemaname || '.', '')
        FROM pg_indexes WHERE schemaname = current_schema()
    """,
}


def _catalog(conn: Connection) -> dict[str, str]:
    return {f"{kind} {name}": definition for kind, sql in CATALOG.items()
            for name, definition in conn.execute(text(sql)) if "alembic_version" not in name}


def _declared(schema: ScratchSchema, revision: str) -> dict[str, str]:
    """Build the declaration in a second schema and read it back the same way.

    The migrated schema stays second in the path only for device_token_fingerprint(),
    a function that belongs to the migration and that an index calls.
    """
    name = f"{schema.name[:40]}_declared"
    with schema.engine.begin() as conn:
        conn.execute(CreateSchema(name))
        conn.execute(text(f'SET LOCAL search_path TO "{name}", "{schema.name}"'))
        metadata_at(revision).create_all(conn, checkfirst=False)
        result = _catalog(conn)
        conn.execute(DropSchema(name, cascade=True))
    return result


def test_every_declared_revision_matches_its_migration() -> None:
    differences = {}
    with scratch_schema("schema_history", CONTENT) as schema:
        for revision in REVISIONS:
            schema.upgrade(revision)
            assert schema.revision() == revision
            with schema.engine.connect() as conn:
                migrated = _catalog(conn)
            declared = _declared(schema, revision)
            assert len(migrated) > 30
            changed = {key: (migrated.get(key), declared.get(key)) for key in migrated.keys() | declared.keys()
                       if migrated.get(key) != declared.get(key)}
            if changed:
                differences[revision] = changed
    assert differences == {}, "revision: {object: (migration, schema_history)}"


def test_declared_revisions_follow_the_released_chain() -> None:
    with scratch_schema("schema_chain", CONTENT) as schema:
        script = ScriptDirectory.from_config(schema.config)
    chain = [item.revision for item in script.iterate_revisions(FSRS, CONTENT, inclusive=True)]
    assert tuple(reversed(chain)) == REVISIONS


def test_undeclared_revision_is_reported() -> None:
    with pytest.raises(LookupError, match="not declared in tests/schema_history.py"):
        metadata_at("000000000000")
