"""Grammar storage and migration acceptance on guarded scratch PostgreSQL."""
import json
import os
from datetime import datetime, timezone
from decimal import Decimal
from uuid import uuid4

import pytest

if os.environ.get("ELA_RUN_DB_TESTS") != "1":
    pytest.skip("PostgreSQL tests disabled (set ELA_RUN_DB_TESTS=1)", allow_module_level=True)

from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from psycopg2 import errors
from sqlalchemy import MetaData, Table, delete, insert, inspect, select, text
from sqlalchemy.exc import DBAPIError, IntegrityError

from app.models import GrammarLesson, Level, Question, QuizAnswer, QuizAttempt
from tests import test_db_round_api as rounds
from tests.schema_history import metadata_at
from tests.scratch_schema import scratch_schema
from tests.test_db_activity_question import _violation
from tests.test_db_quiz_history import old_quiz_content
from tests.test_migration_grammar import PREVIOUS, REVISION, render_sql

scratch_engine = rounds.scratch_engine
db = rounds.db
NOW = datetime(2026, 11, 30, 10, tzinfo=timezone.utc)
# Rows at the Grammar revision and its parent go through frozen tables, never the current models.
OLD = metadata_at(PREVIOUS).tables
NEW = metadata_at(REVISION).tables
MARKDOWN = "## Present Simple\n\n**She goes** to school.\n\n- Use the base verb."


def grammar_values(parent_level_id, **values):
    return dict(level_id=parent_level_id, title="Present Simple", explanation=MARKDOWN,
                example="`I work.`", order_index=1) | values


def question_values(grammar_id, **values):
    return dict(
        source="grammar", purpose="quiz", grammar_lesson_id=grammar_id, type="multiple_choice",
        prompt="Choose", explanation="The subject is singular.",
        payload={"options": [{"id": "a", "text": "goes"}], "correctOptionId": "a"},
    ) | values


def attempt_values(user_id, grammar_id, **values):
    return dict(
        user_id=user_id, kind="grammar_quiz", grammar_lesson_id=grammar_id,
        total_questions=1, correct_count=1, score_percent=Decimal("100.0"), completed_at=NOW,
    ) | values


@pytest.fixture
def records(db):
    content = rounds.make_content(db)
    grammar = GrammarLesson(**grammar_values(content.level.id))
    db.add(grammar)
    db.flush()
    return content, grammar


@pytest.mark.parametrize("purpose", ["practice", "quiz"])
def test_markdown_and_grammar_relationships_round_trip(db, records, purpose):
    c, grammar = records
    question = Question(**question_values(grammar.id, purpose=purpose))
    db.add(question)
    if purpose == "quiz":
        attempt = QuizAttempt(**attempt_values(c.a.id, grammar.id), answers=[QuizAnswer(
            question=question, is_correct=True, answer={"type": "multiple_choice", "optionId": "a"},
        )])
        db.add(attempt)
    db.flush()
    db.expire_all()
    assert isinstance(grammar.id, type(uuid4()))
    assert grammar.explanation == MARKDOWN and grammar.example == "`I work.`"
    assert grammar.level is c.level and grammar in c.level.grammar_lessons
    assert question.grammar_lesson is grammar and question in grammar.questions
    if purpose == "quiz":
        assert attempt.grammar_lesson is grammar and attempt in grammar.quiz_attempts
        assert attempt.answers[0].question is question
    # Storage does not invent seed uniqueness rules while O14 remains open.
    db.add(GrammarLesson(**grammar_values(c.level.id)))
    db.flush()


@pytest.mark.parametrize("field", ["level_id", "title", "explanation", "example", "order_index"])
def test_required_grammar_fields(db, records, field):
    c, _ = records
    _violation(db.connection(), insert(GrammarLesson).values(**grammar_values(c.level.id, **{field: None})),
               errors.NotNullViolation)


def test_rejects_missing_level_and_grammar_fk(db, records):
    c, _ = records
    _violation(db.connection(), insert(GrammarLesson).values(**grammar_values(uuid4())),
               errors.ForeignKeyViolation, "fk_grammar_lessons_level_id_levels")
    _violation(db.connection(), insert(Question).values(**question_values(uuid4())),
               errors.ForeignKeyViolation, "fk_questions_grammar_lesson_id_grammar_lessons")
    _violation(db.connection(), insert(QuizAttempt).values(**attempt_values(c.a.id, uuid4())),
               errors.ForeignKeyViolation, "fk_quiz_attempts_grammar_lesson_id_grammar_lessons")


@pytest.mark.parametrize("change,constraint", [
    ({"purpose": None}, "source_owner_match"),
    ({"purpose": "invalid"}, "purpose_valid"),
    ({"grammar_lesson_id": None}, "source_owner_match"),
    ({"source": "round"}, "source_owner_match"),
    ({"source": "vocabulary_quiz"}, "source_owner_match"),
    ({"source": "other"}, "source_owner_match"),
])
def test_question_owner_rules_remain_strict(db, records, change, constraint):
    _, grammar = records
    _violation(db.connection(), insert(Question).values(**question_values(grammar.id, **change)),
               errors.CheckViolation, "ck_questions_" + constraint)


@pytest.mark.parametrize("owner", ["activity_id", "topic_id"])
def test_grammar_question_cannot_have_second_owner(db, records, owner):
    c, grammar = records
    value = c.rounds[0].id if owner == "activity_id" else c.topic.id
    _violation(db.connection(), insert(Question).values(**question_values(grammar.id, **{owner: value})),
               errors.CheckViolation, "ck_questions_source_owner_match")


@pytest.mark.parametrize("kind,has_topic,has_grammar,valid", [
    (kind, topic, grammar, (kind == "vocabulary_quiz" and topic and not grammar)
     or (kind == "grammar_quiz" and grammar and not topic))
    for kind in ("vocabulary_quiz", "grammar_quiz", "unsupported")
    for topic in (False, True) for grammar in (False, True)
])
def test_attempt_kind_owner_matrix(db, records, kind, has_topic, has_grammar, valid):
    c, grammar = records
    statement = insert(QuizAttempt).values(**attempt_values(
        c.a.id, grammar.id if has_grammar else None, kind=kind, topic_id=c.topic.id if has_topic else None,
    ))
    if valid:
        db.execute(statement)
        db.flush()
    else:
        _violation(db.connection(), statement, errors.CheckViolation, "ck_quiz_attempts_kind_owner_match")


@pytest.mark.parametrize("loaded", [False, True])
@pytest.mark.parametrize("child", ["lesson", "question", "attempt"])
def test_parent_delete_is_restricted_without_losing_history(db, records, loaded, child):
    c, grammar = records
    if child == "lesson":
        # A Level with only a Grammar child isolates this FK from Topic/Vocabulary.
        level = Level(name="Grammar only", order_index=c.level.order_index + 1)
        grammar.level = level
        db.add(level)
        db.flush()
    question = Question(**question_values(grammar.id))
    attempt = QuizAttempt(**attempt_values(c.a.id, grammar.id), answers=[QuizAnswer(
        question=question, is_correct=True, answer={"type": "multiple_choice", "optionId": "a"},
    )])
    if child == "question":
        db.add(question)
    elif child == "attempt":
        # Isolate the attempt -> lesson FK using an existing Vocabulary question.
        attempt.answers[0].question = c.choices[0]
        db.add(attempt)
    db.flush()
    parent = level if child == "lesson" else grammar
    if loaded:
        if child == "lesson":
            assert grammar in level.grammar_lessons
        else:
            assert list(grammar.questions if child == "question" else grammar.quiz_attempts)
    else:
        db.expire(parent)
    with pytest.raises(IntegrityError) as caught:
        with db.begin_nested():
            db.delete(parent)
            db.flush()
    assert isinstance(caught.value.orig, errors.ForeignKeyViolation)
    expected = {"lesson": "fk_grammar_lessons_level_id_levels",
                "question": "fk_questions_grammar_lesson_id_grammar_lessons",
                "attempt": "fk_quiz_attempts_grammar_lesson_id_grammar_lessons"}[child]
    assert caught.value.orig.diag.constraint_name == expected
    assert db.get(GrammarLesson, grammar.id) is not None
    if child == "attempt":
        assert db.get(QuizAttempt, attempt.id) is not None and len(attempt.answers) == 1


def rows_snapshot(conn, names):
    metadata = MetaData()
    result = {}
    for name in names:
        table = Table(name, metadata, autoload_with=conn)
        result[name] = sorted(json.dumps(dict(row), default=str, sort_keys=True)
                              for row in conn.execute(select(table)).mappings())
    return result


def columns_snapshot(conn, names):
    # Inspector SQL type objects compare by identity, not by schema semantics.
    return json.dumps({name: inspect(conn).get_columns(name) for name in names}, default=str, sort_keys=True)


def add_attempt(conn, tables, question_id, *, is_correct, **values):
    attempts, answers = tables["quiz_attempts"], tables["quiz_answers"]
    attempt_id = conn.scalar(insert(attempts).values(**attempt_values(**values)).returning(attempts.c.id))
    conn.execute(insert(answers).values(
        attempt_id=attempt_id, question_id=question_id, is_correct=is_correct,
        answer={"type": "multiple_choice", "optionId": "a"},
    ))
    return attempt_id


def test_populated_parent_upgrade_safe_downgrade_and_reupgrade():
    with scratch_schema("grammar_storage", PREVIOUS) as schema:
        with schema.engine.begin() as conn:
            c = old_quiz_content(conn)
            add_attempt(conn, OLD, c.question_ids[0], is_correct=False, user_id=c.user_id, grammar_id=None,
                        kind="vocabulary_quiz", topic_id=c.topic_id)
        with schema.engine.connect() as conn:
            names = sorted(set(inspect(conn).get_table_names()) - {"alembic_version"})
            before = rows_snapshot(conn, names)
            old_columns = columns_snapshot(conn, names)
            old_fks = inspect(conn).get_foreign_keys("questions")
            old_indexes = inspect(conn).get_indexes("questions")
        schema.upgrade(REVISION)
        assert schema.revision() == REVISION
        with schema.engine.connect() as conn:
            assert rows_snapshot(conn, names) == before
            assert columns_snapshot(conn, names) == old_columns
            assert not compare_metadata(MigrationContext.configure(conn, opts={
                "compare_type": True, "compare_server_default": True,
            }), metadata_at(REVISION))
        with schema.engine.begin() as conn:
            lessons, questions = NEW["grammar_lessons"], NEW["questions"]
            grammar_id = conn.scalar(insert(lessons).values(**grammar_values(c.level_id)).returning(lessons.c.id))
            question_id = conn.scalar(insert(questions).values(**question_values(grammar_id)).returning(questions.c.id))
            attempt_id = add_attempt(conn, NEW, question_id, is_correct=True, user_id=c.user_id, grammar_id=grammar_id)
        with schema.engine.connect() as conn:
            all_names = names + ["grammar_lessons"]
            with_grammar = rows_snapshot(conn, all_names)
        with pytest.raises(DBAPIError, match="Refusing Grammar downgrade"):
            schema.downgrade(PREVIOUS)
        assert schema.revision() == REVISION
        with schema.engine.connect() as conn:
            assert rows_snapshot(conn, all_names) == with_grammar
        # Only remove this test's own Grammar records after verifying refusal/preservation.
        with schema.engine.begin() as conn:
            attempts = NEW["quiz_attempts"]
            conn.execute(delete(attempts).where(attempts.c.id == attempt_id))
            conn.execute(delete(questions).where(questions.c.id == question_id))
            conn.execute(delete(lessons).where(lessons.c.id == grammar_id))
        schema.downgrade(PREVIOUS)
        with schema.engine.connect() as conn:
            assert "grammar_lessons" not in inspect(conn).get_table_names()
            assert rows_snapshot(conn, names) == before
            assert inspect(conn).get_foreign_keys("questions") == old_fks
            assert inspect(conn).get_indexes("questions") == old_indexes
            assert not any(fk["constrained_columns"] == ["grammar_lesson_id"]
                           for fk in inspect(conn).get_foreign_keys("quiz_attempts"))
            _violation(conn, insert(OLD["quiz_attempts"]).values(**attempt_values(c.user_id, uuid4())),
                       errors.CheckViolation, "ck_quiz_attempts_kind_owner_match")
        schema.upgrade(REVISION)
        with schema.engine.connect() as conn:
            assert rows_snapshot(conn, names) == before
            assert not compare_metadata(MigrationContext.configure(conn), metadata_at(REVISION))


@pytest.mark.parametrize("use_offline_sql", [False, True])
@pytest.mark.parametrize("owner", ["questions", "quiz_attempts"])
def test_upgrade_refuses_legacy_orphan_without_modifying_rows(use_offline_sql, owner):
    with scratch_schema("grammar_storage", PREVIOUS) as schema:
        with schema.engine.begin() as conn:
            c = old_quiz_content(conn)
            table = OLD[owner]
            if owner == "questions":
                values = question_values(uuid4(), purpose="practice")
            else:
                # Simulate legacy drift only in this test schema; a valid parent
                # CHECK normally prevents attempts from referencing Grammar at all.
                conn.execute(text("ALTER TABLE quiz_attempts DROP CONSTRAINT ck_quiz_attempts_kind_owner_match"))
                values = attempt_values(c.user_id, uuid4())
            orphan_id = conn.scalar(insert(table).values(**values).returning(table.c.id))
        with schema.engine.connect() as conn:
            names = sorted(set(inspect(conn).get_table_names()) - {"alembic_version"})
            before = rows_snapshot(conn, names)
        with pytest.raises(DBAPIError, match=owner + " has orphan grammar_lesson_id"):
            if use_offline_sql:
                with schema.engine.begin() as conn:
                    conn.exec_driver_sql(render_sql("upgrade"))
            else:
                schema.upgrade(REVISION)
        assert schema.revision() == PREVIOUS
        with schema.engine.connect() as conn:
            assert "grammar_lessons" not in inspect(conn).get_table_names()
            assert rows_snapshot(conn, names) == before
        # Once the orphan is reconciled, the same upgrade goes through.
        with schema.engine.begin() as conn:
            conn.execute(delete(table).where(table.c.id == orphan_id))
            if owner == "quiz_attempts":
                conn.execute(text(
                    "ALTER TABLE quiz_attempts ADD CONSTRAINT ck_quiz_attempts_kind_owner_match "
                    "CHECK (kind = 'vocabulary_quiz' AND topic_id IS NOT NULL AND grammar_lesson_id IS NULL)"
                ))
        schema.upgrade(REVISION)
        assert schema.revision() == REVISION


@pytest.mark.parametrize("with_question", [False, True])
def test_offline_downgrade_refuses_grammar_content(db, records, with_question):
    _, grammar = records
    if with_question:
        db.add(Question(**question_values(grammar.id)))
        db.flush()
    with pytest.raises(DBAPIError, match="Refusing Grammar downgrade"):
        with db.begin_nested():
            db.connection().exec_driver_sql(render_sql("downgrade"))
    assert db.get(GrammarLesson, grammar.id) is not None
    assert inspect(db.connection()).has_table("grammar_lessons")
