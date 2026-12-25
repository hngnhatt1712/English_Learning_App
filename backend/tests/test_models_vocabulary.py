"""Vocabulary metadata/mapper checks; PostgreSQL behaviour has a separate test suite."""
import subprocess
import sys
import uuid
from pathlib import Path

from app.models import Level, Topic, Vocabulary
from app.models.vocabulary import PART_OF_SPEECH_VALUES
from sqlalchemy import (
    CheckConstraint,
    ColumnDefault,
    String,
    Table,
    Text,
    UniqueConstraint,
    Uuid,
    inspect,
)
from sqlalchemy.orm import configure_mappers

from app import models


def _table() -> Table:
    table = Vocabulary.__table__
    assert isinstance(table, Table)
    return table


def test_vocabulary_registry_and_uuid_default() -> None:
    assert models.Vocabulary is Vocabulary
    assert "Vocabulary" in models.__all__
    column = _table().c.id
    assert isinstance(column.type, Uuid) and column.type.as_uuid
    assert column.primary_key and not column.nullable
    assert isinstance(column.default, ColumnDefault) and callable(column.default.arg)
    assert isinstance(column.default.arg(None), uuid.UUID)


def test_columns_nullability_and_unbounded_content() -> None:
    table = _table()
    assert set(table.c.keys()) == {
        "id", "word", "meaning", "part_of_speech", "phonetic", "example",
        "image_url", "audio_url", "difficulty", "topic_id", "level_id",
    }
    assert {c.name for c in table.c if not c.nullable} == {
        "id", "word", "meaning", "part_of_speech", "phonetic", "audio_url", "topic_id", "level_id",
    }
    for name in ("word", "meaning", "phonetic", "example", "image_url", "audio_url", "difficulty"):
        assert type(table.c[name].type) is Text
        assert table.c[name].server_default is None
    assert table.c.phonetic.default is None and table.c.audio_url.default is None
    assert type(table.c.part_of_speech.type) is String
    assert table.c.part_of_speech.type.length == 20
    assert isinstance(table.c.topic_id.type, Uuid) and isinstance(table.c.level_id.type, Uuid)


def test_part_of_speech_values_match_all_contract_values() -> None:
    assert PART_OF_SPEECH_VALUES == (
        "noun", "verb", "adjective", "adverb", "pronoun", "preposition",
        "conjunction", "interjection", "phrase", "other",
    )
    checks = [c for c in _table().constraints if isinstance(c, CheckConstraint)]
    assert len(checks) == 1 and checks[0].name == "ck_vocabularies_part_of_speech_valid"
    for value in PART_OF_SPEECH_VALUES:
        assert f"'{value}'" in str(checks[0].sqltext)
    # Difficulty deliberately has no invented scale or CHECK.
    assert "difficulty" not in str(checks[0].sqltext)


def test_composite_topic_fk_level_fk_and_minimal_indexes() -> None:
    foreign_keys = {c.name: c for c in _table().foreign_key_constraints}
    assert set(foreign_keys) == {"fk_vocabularies_topic_id_level_id_topics", "fk_vocabularies_level_id_levels"}
    composite = foreign_keys["fk_vocabularies_topic_id_level_id_topics"]
    assert list(composite.columns.keys()) == ["topic_id", "level_id"]
    assert [element.target_fullname for element in composite.elements] == ["topics.id", "topics.level_id"]
    assert all(c.ondelete == "RESTRICT" for c in foreign_keys.values())
    assert {index.name: list(index.columns.keys()) for index in _table().indexes} == {
        "ix_vocabularies_topic_id_level_id": ["topic_id", "level_id"],
        "ix_vocabularies_level_id": ["level_id"],
    }
    assert not any(isinstance(c, UniqueConstraint) for c in _table().constraints)
    topic_table = Topic.__table__
    assert isinstance(topic_table, Table)
    keys = {c.name: list(c.columns.keys()) for c in topic_table.constraints if isinstance(c, UniqueConstraint)}
    assert keys == {
        "uq_topics_level_id_order_index": ["level_id", "order_index"],
        "uq_topics_id_level_id": ["id", "level_id"],
    }


def test_relationships_have_one_writer_for_topic_and_level_keys() -> None:
    configure_mappers()
    topic = inspect(Vocabulary).relationships.topic
    level = inspect(Vocabulary).relationships.level
    assert not topic.viewonly and level.viewonly
    assert {(a.name, b.name) for a, b in topic.synchronize_pairs} == {
        ("id", "topic_id"), ("level_id", "level_id"),
    }
    assert topic.back_populates == "vocabularies" and level.back_populates == "vocabularies"
    assert inspect(Level).relationships.vocabularies.viewonly
    parent = inspect(Topic).relationships.vocabularies
    assert parent.passive_deletes == "all"
    for relationship in (parent, inspect(Level).relationships.vocabularies):
        assert "delete" not in relationship.cascade and "delete-orphan" not in relationship.cascade


def test_fresh_registry_configures_without_mapper_warnings() -> None:
    script = (
        "import warnings; from sqlalchemy.exc import SAWarning; "
        "warnings.simplefilter('error', SAWarning); import app.models; "
        "from sqlalchemy.orm import configure_mappers; configure_mappers()"
    )
    result = subprocess.run(
        [sys.executable, "-c", script], cwd=Path(__file__).resolve().parents[1],
        capture_output=True, text=True, check=False,
    )
    assert result.returncode == 0, result.stderr
