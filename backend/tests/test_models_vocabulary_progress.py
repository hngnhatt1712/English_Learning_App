"""Vocabulary progress metadata, defaults and mapper contracts."""
import warnings
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    ColumnDefault,
    DateTime,
    DefaultClause,
    Numeric,
    String,
    Table,
    UniqueConstraint,
    Uuid,
    inspect,
)
from sqlalchemy.exc import SAWarning
from sqlalchemy.orm import configure_mappers

from app import models
from app.models import User, UserVocabularyProgress, Vocabulary
from app.models.progress import VOCABULARY_STATUS_VALUES


def progress_table() -> Table:
    table = UserVocabularyProgress.__table__
    assert isinstance(table, Table)
    return table


def test_registry_columns_pk_and_nonredundant_indexes() -> None:
    table = progress_table()
    assert models.UserVocabularyProgress is UserVocabularyProgress
    assert "UserVocabularyProgress" in models.__all__
    assert set(table.c.keys()) == {
        "user_id", "vocabulary_id", "status", "is_in_flashcard", "repetition_count", "interval",
        "ease_factor", "last_reviewed", "next_review", "added_to_flashcard_at",
        "stability", "difficulty",
    }
    assert list(table.primary_key.columns.keys()) == ["user_id", "vocabulary_id"]
    assert table.primary_key.name == "pk_user_vocabulary_progress"
    assert not any(isinstance(c, UniqueConstraint) for c in table.constraints)
    assert {i.name: list(i.columns.keys()) for i in table.indexes} == {
        "ix_user_vocabulary_progress_vocabulary_id": ["vocabulary_id"],
    }
    for name in ("user_id", "vocabulary_id"):
        assert isinstance(table.c[name].type, Uuid) and not table.c[name].nullable


def test_defaults_and_lowercase_status_storage() -> None:
    table = progress_table()
    assert VOCABULARY_STATUS_VALUES == ("new", "skipped", "in_flashcard", "learning", "review", "mastered")
    assert type(table.c.status.type) is String
    for name, expected, sql in (
        ("status", "new", "'new'"), ("is_in_flashcard", False, "false"),
        ("repetition_count", 0, "0"), ("interval", 0, "0"), ("ease_factor", Decimal("2.5"), "2.5"),
    ):
        column = table.c[name]
        assert not column.nullable
        assert isinstance(column.default, ColumnDefault) and column.default.arg == expected
        assert isinstance(column.server_default, DefaultClause) and str(column.server_default.arg) == sql


def test_numeric_has_no_artificial_ceiling_and_timestamps_have_no_automatic_mutation() -> None:
    table = progress_table()
    number = table.c.ease_factor.type
    assert isinstance(number, Numeric) and (number.precision, number.scale, number.asdecimal) == (None, None, True)
    timestamps = {"last_reviewed", "next_review", "added_to_flashcard_at"}
    assert {c.name for c in table.c if c.nullable} == timestamps | {"stability", "difficulty"}
    for name in timestamps:
        column = table.c[name]
        assert isinstance(column.type, DateTime) and column.type.timezone
        assert column.default is column.server_default is column.onupdate is column.server_onupdate is None


def test_db_checks_and_fk_policies() -> None:
    table = progress_table()
    assert {c.name for c in table.constraints if isinstance(c, CheckConstraint)} == {
        "ck_user_vocabulary_progress_status_valid", "ck_user_vocabulary_progress_repetition_count_nonnegative",
        "ck_user_vocabulary_progress_interval_nonnegative", "ck_user_vocabulary_progress_ease_factor_min_finite",
        "ck_user_vocabulary_progress_status_flashcard_consistent",
        "ck_user_vocabulary_progress_memory_state_valid",
    }
    keys = {f.parent.name: f for f in table.foreign_keys}
    assert (keys["user_id"].target_fullname, keys["user_id"].ondelete) == ("users.id", "CASCADE")
    assert (keys["vocabulary_id"].target_fullname, keys["vocabulary_id"].ondelete) == ("vocabularies.id", "RESTRICT")


def test_mappers_and_relationship_deletion_policies() -> None:
    with warnings.catch_warnings():
        warnings.simplefilter("error", SAWarning)
        configure_mappers()
    for parent, child in ((User, "user"), (Vocabulary, "vocabulary")):
        relation = inspect(parent).relationships.vocabulary_progress
        assert relation.mapper.class_ is UserVocabularyProgress and relation.back_populates == child
        assert relation.passive_deletes == "all"
        assert "delete" not in relation.cascade and "delete-orphan" not in relation.cascade
        inverse = inspect(UserVocabularyProgress).relationships[child]
        assert inverse.mapper.class_ is parent and inverse.back_populates == "vocabulary_progress"
