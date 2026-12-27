"""Offline metadata checks; PostgreSQL behaviour is covered separately."""
import uuid

import pytest
from sqlalchemy import (
    CheckConstraint,
    ColumnDefault,
    String,
    Table,
    UniqueConstraint,
    Uuid,
    inspect,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import configure_mappers

from app import models
from app.database.base import Base
from app.models.activity import ROUND_TYPE_VALUES, Activity
from app.models.lesson import Lesson
from app.models.question import (
    QUESTION_PURPOSE_VALUES,
    QUESTION_SOURCE_VALUES,
    QUESTION_TYPE_VALUES,
    Question,
)
from app.models.topic import Topic


def _table(model: type[Base]) -> Table:
    table = model.__table__
    assert isinstance(table, Table)
    return table


def test_registry_and_mappers_include_new_content_only() -> None:
    configure_mappers()
    assert models.Activity is Activity
    assert models.Question is Question
    assert {"activities", "questions"} <= Base.metadata.tables.keys()
    assert not {"answers", "user_progress"} & Base.metadata.tables.keys()
    assert "grammar_lessons" in Base.metadata.tables
    assert "grammar_lesson" in inspect(Question).relationships


@pytest.mark.parametrize("model", [Activity, Question])
def test_uuid_defaults_and_no_unrequested_content_fields(model: type[Base]) -> None:
    column = _table(model).c.id
    assert isinstance(column.type, Uuid) and column.type.as_uuid
    assert not column.nullable
    assert isinstance(column.default, ColumnDefault)
    assert callable(column.default.arg)
    assert isinstance(column.default.arg(None), uuid.UUID)
    assert not {"created_at", "updated_at", "order", "order_index", "correct_answer"} & set(
        _table(model).c.keys()
    )


def test_activity_columns_and_unique_cover_lesson_lookups() -> None:
    table = _table(Activity)
    assert set(table.c.keys()) == {"id", "lesson_id", "round_number", "round_type", "title"}
    assert all(not column.nullable for column in table.c)
    uniques = [c for c in table.constraints if isinstance(c, UniqueConstraint)]
    assert [(c.name, list(c.columns.keys())) for c in uniques] == [
        ("uq_activities_lesson_id_round_number", ["lesson_id", "round_number"])
    ]
    assert not table.indexes
    assert {str(c.name) for c in table.constraints if isinstance(c, CheckConstraint)} == {
        "ck_activities_round_number_range", "ck_activities_round_type_valid",
        "ck_activities_round_number_type_match",
    }


def test_question_columns_types_and_indexes() -> None:
    table = _table(Question)
    assert set(table.c.keys()) == {
        "id", "type", "prompt", "explanation", "image_url", "audio_url", "payload",
        "source", "purpose", "activity_id", "topic_id", "grammar_lesson_id",
    }
    assert {c.name for c in table.c if not c.nullable} == {"id", "type", "prompt", "payload", "source"}
    assert isinstance(table.c.payload.type, JSONB)
    assert table.c.payload.type.none_as_null
    assert {index.name: list(index.columns.keys()) for index in table.indexes} == {
        "ix_questions_activity_id": ["activity_id"],
        "ix_questions_topic_id": ["topic_id"],
        "ix_questions_grammar_lesson_id": ["grammar_lesson_id"],
    }
    assert {fk.target_fullname for fk in table.c.grammar_lesson_id.foreign_keys} == {"grammar_lessons.id"}


def test_lowercase_values_use_strings_and_checks_without_native_enum_types() -> None:
    assert ROUND_TYPE_VALUES == ("learn", "recognition", "matching", "application", "review")
    assert QUESTION_TYPE_VALUES == (
        "learn_card", "multiple_choice", "picture_choice", "matching", "fill_blank",
        "translate", "sentence_order", "sentence_correction", "sentence_completion",
    )
    assert QUESTION_SOURCE_VALUES == ("round", "vocabulary_quiz", "grammar")
    assert QUESTION_PURPOSE_VALUES == ("practice", "quiz")
    for table, name, values in (
        (_table(Activity), "round_type", ROUND_TYPE_VALUES),
        (_table(Question), "type", QUESTION_TYPE_VALUES),
        (_table(Question), "source", QUESTION_SOURCE_VALUES),
        (_table(Question), "purpose", QUESTION_PURPOSE_VALUES),
    ):
        assert type(table.c[name].type) is String
        check = next(c for c in table.constraints if c.name == f"ck_{table.name}_{name}_valid")
        assert isinstance(check, CheckConstraint)
        for value in values:
            assert f"'{value}'" in str(check.sqltext)


def test_relationships_preserve_restrict_even_for_loaded_children() -> None:
    configure_mappers()
    for parent, name, child, inverse in (
        (Lesson, "activities", Activity, "lesson"),
        (Activity, "questions", Question, "activity"),
        (Topic, "questions", Question, "topic"),
    ):
        relationship = inspect(parent).relationships[name]
        assert relationship.mapper.class_ is child
        assert relationship.back_populates == inverse
        assert relationship.passive_deletes == "all"
        assert "delete" not in relationship.cascade
        assert "delete-orphan" not in relationship.cascade
        assert inspect(child).relationships[inverse].back_populates == name
    for model in (Activity, Question):
        assert all(fk.ondelete == "RESTRICT" for fk in _table(model).foreign_keys)


def test_repr_does_not_include_internal_answers() -> None:
    question = Question(type="multiple_choice", source="round", payload={"correctOptionId": "secret"})
    assert "correctOptionId" not in repr(question)
    assert "secret" not in repr(question)
