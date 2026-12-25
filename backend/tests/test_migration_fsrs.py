"""FSRS-BE-03 migration: graph and naming offline, behaviour on guarded scratch PostgreSQL.

The database is compared with ``metadata_at(HEAD)``, the schema as this revision left it,
never with the current models: those move on with the next migration.
"""
import io
import os
import re
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import pytest
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import CheckConstraint, insert, text
from sqlalchemy.exc import DBAPIError

from alembic import command
from app.models import ReviewLog, UserVocabularyProgress
from app.services import fsrs_core
from tests.schema_history import metadata_at
from tests.test_migration_vocabulary_progress import migration_config

PARENT = "c2d8a7e941f0"
HEAD = "e7b31f5c9a48"
TABLES = ("user_vocabulary_progress", "review_logs")
OLD, NEW = metadata_at(PARENT), metadata_at(HEAD)
NOW = datetime(2026, 12, 20, 3, 4, 5, 678901, tzinfo=timezone.utc)

DB_ENABLED = os.environ.get("ELA_RUN_DB_TESTS") == "1"
needs_db = pytest.mark.skipif(not DB_ENABLED, reason="Set ELA_RUN_DB_TESTS=1 for guarded PostgreSQL")
if DB_ENABLED:
    from tests import test_db_notification_storage as storage

    scratch_target = storage.scratch_target
    isolated = storage.isolated


def test_single_head_extends_auth_version_revision():
    script = ScriptDirectory.from_config(migration_config())
    assert len(script.get_heads()) == 1
    assert HEAD in {item.revision for item in script.walk_revisions()}
    assert script.get_revision(HEAD).down_revision == PARENT


def test_names_fit_postgresql_identifier_limit():
    for name in TABLES:
        table = NEW.tables[name]
        for item in (*table.constraints, *table.indexes):
            assert item.name and len(str(item.name).encode()) <= 63, item.name


def test_model_bounds_equal_fsrs_core_constants():
    """On purpose about the current models: they and fsrs_core must always agree."""
    expected = (
        f"BETWEEN {fsrs_core.MIN_STABILITY:g} AND {fsrs_core.MAX_STABILITY:g}",
        f"BETWEEN {fsrs_core.MIN_DIFFICULTY:g} AND {fsrs_core.MAX_DIFFICULTY:g}",
    )
    checks = [
        str(constraint.sqltext) for model in (UserVocabularyProgress, ReviewLog)
        for constraint in model.metadata.tables[model.__tablename__].constraints
        if isinstance(constraint, CheckConstraint) and "difficulty" in str(constraint.sqltext)
    ]
    assert len(checks) == 3
    for check in checks:
        assert tuple(re.findall(r"BETWEEN \S+ AND [\d.]+", check)) == expected


def migrate(engine, cfg, direction, *, offline=False):
    start, end = (PARENT, HEAD) if direction == "upgrade" else (HEAD, PARENT)
    if not offline:
        getattr(command, direction)(cfg, end)
        return
    cfg.output_buffer = io.StringIO()
    getattr(command, direction)(cfg, f"{start}:{end}", sql=True)
    with engine.connect() as conn:
        conn.exec_driver_sql(cfg.output_buffer.getvalue())


def revision_of(conn):
    return conn.scalar(text("SELECT version_num FROM alembic_version"))


def snapshot(conn):
    """Every row of every parent-revision table, with only the two new columns left out."""
    names = conn.scalars(text(
        "SELECT table_name FROM information_schema.tables WHERE table_schema = current_schema() "
        "AND table_name NOT IN ('alembic_version', 'review_logs') ORDER BY 1"
    )).all()
    return {name: conn.scalars(text(
        f"SELECT (to_jsonb(t) - 'stability' - 'difficulty')::text FROM {name} t ORDER BY 1"
    )).all() for name in names}


def stored_rows(conn):
    """Every column of the two FSRS tables, new ones included."""
    return {name: conn.scalars(text(f"SELECT to_jsonb(t)::text FROM {name} t ORDER BY 1")).all() for name in TABLES}


def seed_cards(conn):
    """New, in-review, just-lapsed and skipped cards, written with parent-revision columns only."""
    user, other, level, topic = (uuid4() for _ in range(4))
    tables = OLD.tables
    conn.execute(insert(tables["users"]), [
        {"id": key, "username": key.hex, "email": f"{key.hex}@example.test", "password_hash": "test-only"}
        for key in (user, other)
    ])
    conn.execute(insert(tables["levels"]).values(id=level, name="Level", order_index=1))
    conn.execute(insert(tables["topics"]).values(id=topic, level_id=level, name="Chủ đề", order_index=1))
    words = [uuid4() for _ in range(4)]
    conn.execute(insert(tables["vocabularies"]), [
        {"id": word, "topic_id": topic, "level_id": level, "word": f"word {n}", "meaning": "nghĩa",
         "part_of_speech": "noun", "phonetic": "/w/", "audio_url": "media/audio/w.v1.mp3"}
        for n, word in enumerate(words)
    ])
    added = NOW - timedelta(days=30)
    cards = [
        {"status": "in_flashcard", "is_in_flashcard": True, "next_review": added, "added_to_flashcard_at": added},
        {"status": "review", "is_in_flashcard": True, "repetition_count": 3, "interval": 15, "ease_factor": "2.36",
         "last_reviewed": NOW, "next_review": NOW + timedelta(days=15), "added_to_flashcard_at": added},
        {"status": "learning", "is_in_flashcard": True, "repetition_count": 0, "interval": 1, "ease_factor": "1.3",
         "last_reviewed": NOW, "next_review": NOW + timedelta(days=1), "added_to_flashcard_at": added},
        {"status": "skipped"},
    ]
    for word, card in zip(words, cards, strict=True):
        conn.execute(insert(tables["user_vocabulary_progress"]).values(user_id=user, vocabulary_id=word, **card))
    conn.execute(insert(tables["user_vocabulary_progress"]).values(
        user_id=other, vocabulary_id=words[0], **cards[1],
    ))
    return user, words


def add_sm2_log(conn, user: UUID, word: UUID):
    conn.execute(insert(NEW.tables["review_logs"]).values(
        id=uuid4(), user_id=user, vocabulary_id=word, rating=3, reviewed_at=NOW, interval_after=1, algorithm="sm2",
    ))


def catalog(conn, schema):
    """Columns, constraint definitions and index definitions exactly as PostgreSQL stores them."""
    conn.execute(text(f'SET LOCAL search_path TO "{schema}"'))
    params = {"schema": schema, "tables": list(TABLES)}
    columns = conn.execute(text("""
        SELECT c.relname, a.attname, format_type(a.atttypid, a.atttypmod), a.attnotnull,
               pg_get_expr(d.adbin, d.adrelid)
        FROM pg_attribute a JOIN pg_class c ON c.oid = a.attrelid JOIN pg_namespace n ON n.oid = c.relnamespace
        LEFT JOIN pg_attrdef d ON d.adrelid = a.attrelid AND d.adnum = a.attnum
        WHERE n.nspname = :schema AND c.relname = ANY(:tables) AND a.attnum > 0 AND NOT a.attisdropped
    """), params)
    constraints = conn.execute(text("""
        SELECT c.relname, k.conname, k.contype::text, k.convalidated, pg_get_constraintdef(k.oid)
        FROM pg_constraint k JOIN pg_class c ON c.oid = k.conrelid JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = :schema AND c.relname = ANY(:tables)
    """), params)
    indexes = conn.execute(text(
        "SELECT tablename, indexname, replace(indexdef, :schema || '.', '') FROM pg_indexes "
        "WHERE schemaname = :schema AND tablename = ANY(:tables)"
    ), params)
    return {kind: {tuple(row) for row in rows}
            for kind, rows in (("columns", columns), ("constraints", constraints), ("indexes", indexes))}


def assert_database_matches_declaration(engine):
    """Compare with tables built from the declaration; Alembic autogenerate ignores CHECK differences."""
    with engine.connect() as conn:
        assert not compare_metadata(
            MigrationContext.configure(conn, opts={"compare_type": True, "compare_server_default": True}),
            NEW,
        )
        migrated_schema = conn.scalar(text("SELECT current_schema()"))
        migrated = catalog(conn, migrated_schema)
        reference = "fsrs_reference_" + uuid4().hex
        conn.execute(text(f"CREATE SCHEMA {reference}"))
        conn.execute(text(f"SET LOCAL search_path TO {reference}"))
        NEW.create_all(conn, checkfirst=False, tables=[
            NEW.tables[name] for name in ("levels", "topics", "users", "vocabularies", *TABLES)
        ])
        expected = catalog(conn, reference)
        conn.rollback()  # also removes the reference schema
    assert migrated == expected
    checks = {row[1] for row in migrated["constraints"] if row[2] == "c"}
    assert checks == {
        "ck_user_vocabulary_progress_status_valid",
        "ck_user_vocabulary_progress_repetition_count_nonnegative",
        "ck_user_vocabulary_progress_interval_nonnegative",
        "ck_user_vocabulary_progress_ease_factor_min_finite",
        "ck_user_vocabulary_progress_status_flashcard_consistent",
        "ck_user_vocabulary_progress_memory_state_valid",
        "ck_review_logs_rating_range",
        "ck_review_logs_elapsed_days_nonnegative",
        "ck_review_logs_interval_after_nonnegative",
        "ck_review_logs_predicted_r_range",
        "ck_review_logs_predicted_r_has_prior_state",
        "ck_review_logs_state_before_valid",
        "ck_review_logs_state_after_valid",
        "ck_review_logs_algorithm_fields_consistent",
    }
    definitions = {row[1]: row[4] for row in migrated["constraints"]}
    assert definitions["fk_review_logs_user_id_users"].endswith("ON DELETE CASCADE")
    assert definitions["fk_review_logs_vocabulary_id_vocabularies"].endswith("ON DELETE RESTRICT")
    assert {row[1] for row in migrated["indexes"] if row[0] == "review_logs"} == {
        "pk_review_logs", "ix_review_logs_user_id_vocabulary_id_reviewed_at",
    }
    columns = {(row[0], row[1]): row[2:] for row in migrated["columns"]}
    for name in ("stability", "difficulty"):
        assert columns["user_vocabulary_progress", name] == ("double precision", False, None)
    assert columns["review_logs", "reviewed_at"] == ("timestamp with time zone", True, None)
    assert columns["review_logs", "rating"] == ("smallint", True, None)


@needs_db
@pytest.mark.parametrize("offline", [False, True])
def test_roundtrip_with_existing_cards_preserves_every_old_value(isolated, offline):
    with isolated(PARENT) as (engine, cfg):
        with engine.begin() as conn:
            seed_cards(conn)
            before = snapshot(conn)
        assert len(before["user_vocabulary_progress"]) == 5

        for direction, revision in (("upgrade", HEAD), ("downgrade", PARENT), ("upgrade", HEAD)):
            migrate(engine, cfg, direction, offline=offline)
            with engine.connect() as conn:
                assert revision_of(conn) == revision
                assert snapshot(conn) == before
                if direction == "upgrade":
                    assert conn.scalar(text("SELECT count(*) FROM review_logs")) == 0
                    assert conn.scalar(text(
                        "SELECT count(*) FROM user_vocabulary_progress "
                        "WHERE stability IS NOT NULL OR difficulty IS NOT NULL"
                    )) == 0
                else:
                    assert conn.scalar(text("SELECT to_regclass('review_logs')")) is None
        assert_database_matches_declaration(engine)


@needs_db
@pytest.mark.parametrize("offline", [False, True])
@pytest.mark.parametrize("evidence", ["log", "state"])
def test_downgrade_refuses_to_drop_review_evidence(isolated, evidence, offline):
    with isolated(PARENT) as (engine, cfg):
        with engine.begin() as conn:
            user, words = seed_cards(conn)
        migrate(engine, cfg, "upgrade")
        with engine.begin() as conn:
            if evidence == "log":
                add_sm2_log(conn, user, words[1])
            else:
                conn.execute(text(
                    "UPDATE user_vocabulary_progress SET stability = 2.3065, difficulty = 2.118 "
                    "WHERE user_id = :u AND vocabulary_id = :v"
                ), {"u": user, "v": words[1]})
            schema = conn.scalar(text("SELECT current_schema()"))
            rows, old, stored = stored_rows(conn), snapshot(conn), catalog(conn, schema)

        message = {"log": "review_logs contains review history", "state": "contains stability/difficulty values"}
        with pytest.raises(DBAPIError, match=message[evidence]):
            migrate(engine, cfg, "downgrade", offline=offline)

        with engine.connect() as conn:
            assert revision_of(conn) == HEAD
            assert stored_rows(conn) == rows
            assert snapshot(conn) == old
            assert catalog(conn, schema) == stored


@needs_db
def test_empty_database_reaches_the_new_head(isolated):
    with isolated(HEAD) as (engine, _):
        with engine.connect() as conn:
            assert conn.scalars(text("SELECT version_num FROM alembic_version")).all() == [HEAD]
        assert_database_matches_declaration(engine)
