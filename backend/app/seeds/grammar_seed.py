"""Guarded, insert-only Grammar seed. Default is a read-only database dry-run.

Run from backend: python -m app.seeds.grammar_seed
Apply requires --apply --confirm-database NAME --confirm-schema SCHEMA.
An existing row must match exactly; neither content nor history is rewritten.
"""
import argparse
import copy
import hashlib
import json
import re
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any, cast
from uuid import NAMESPACE_URL, uuid5

from alembic.runtime.migration import MigrationContext
from sqlalchemy import Table, create_engine, func, inspect, select, text
from sqlalchemy.engine import URL
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.database.seeds.levels import LEVELS
from app.models import GrammarLesson, Level, Question, QuizAnswer, QuizAttempt
from app.schemas.question_payload import validate_payload
from app.seeds.content_seed import get_head_revision
from app.seeds.grammar_content import LESSONS
from app.utils.answer_text import normalize_answer_text

# The later reviewed migrations change notifications, user auth and flashcard review storage only.
REVIEWED_REVISIONS = frozenset({"d3a9f6b21c80", "c2d8a7e941f0", "e7b31f5c9a48"})
NAMESPACE = uuid5(NAMESPACE_URL, "owla/grammar/s9-be-03/v1")
KINDS = {"multiple_choice", "sentence_correction", "sentence_completion", "fill_blank"}
PLACEMENT = {"present-simple": (1, 1), "articles": (1, 2), "present-continuous": (2, 1),
             "past-simple": (2, 2), "future": (3, 1), "prepositions": (3, 2)}
_HTML = re.compile(r"</?[A-Za-z][^>]*>")


class SeedError(ValueError):
    """Refuse unsafe content, an ambiguous target or existing-content drift."""


@dataclass(frozen=True)
class Dataset:
    lessons: list[dict[str, Any]]
    questions: list[dict[str, Any]]


def build_dataset(spec: list[dict[str, Any]] | None = None) -> Dataset:
    authored = copy.deepcopy(LESSONS if spec is None else spec)
    if len(authored) != 6 or {lesson["key"] for lesson in authored} != set(PLACEMENT):
        raise SeedError("The v1 manifest requires the six distinct authored lessons")
    levels = {row["order_index"]: row["id"] for row in LEVELS}
    lessons, questions, signatures = [], [], set()
    choice_number = 0
    for lesson in authored:
        key = lesson["key"]
        if (lesson["level_order"], lesson["order_index"]) != PLACEMENT[key]:
            raise SeedError(f"Unexpected Level/order placement: {key}")
        for field in ("title", "explanation", "example"):
            value = lesson[field]
            if not isinstance(value, str) or not value.strip() or _HTML.search(value):
                raise SeedError(f"Missing/plain-Markdown content required: {key}.{field}")
        if len(lesson["title"]) > 100 or not lesson["explanation"].startswith("## ") or "**" not in lesson["example"]:
            raise SeedError(f"Invalid title or Markdown structure: {key}")
        lesson_id = uuid5(NAMESPACE, "lesson/" + key)
        lessons.append({"id": lesson_id, "level_id": levels[lesson["level_order"]],
                        **{field: lesson[field] for field in ("title", "explanation", "example", "order_index")}})
        seen_types = set()
        for purpose, count in (("practice", 5), ("quiz", 10)):
            items = lesson[purpose]
            if len(items) != count:
                raise SeedError(f"The v1 manifest requires {count} {purpose} questions: {key}")
            for number, item in enumerate(items, 1):
                kind = item["type"]
                if kind not in KINDS:
                    raise SeedError(f"Unsupported Grammar type: {kind}")
                seen_types.add(kind)
                if any(not isinstance(item[field], str) or not item[field].strip() or _HTML.search(item[field])
                       for field in ("prompt", "explanation")):
                    raise SeedError(f"Question text/explanation missing or HTML: {key}/{purpose}/{number}")
                payload = item["payload"]
                try:
                    validate_payload(kind, payload)
                except ValueError as exc:
                    raise SeedError(f"Invalid authored payload: {key}/{purpose}/{number}") from exc
                if _HTML.search(json.dumps(payload, ensure_ascii=False)):
                    raise SeedError("Question payload must not contain HTML")
                if kind != "fill_blank":
                    options = payload["options"]
                    if len(options) < 3 or any(not o["text"].strip() for o in options) or len({normalize_answer_text(o["text"]) for o in options}) != len(options):
                        raise SeedError("Choice questions require three distinct, nonblank authored options")
                    right = next(o["text"] for o in options if o["id"] == payload["correctOptionId"])
                    # Assign local IDs after rotating: the right answer is not always o1.
                    offset = choice_number % len(options)
                    choice_number += 1
                    rotated = options[offset:] + options[:offset]
                    payload["options"] = [{"id": f"o{i}", "text": option["text"]}
                                          for i, option in enumerate(rotated, 1)]
                    payload["correctOptionId"] = next(o["id"] for o in payload["options"] if o["text"] == right)
                else:
                    if any(len(answer) > 100 for answer in payload["acceptedAnswers"]):
                        raise SeedError("Fill answers must fit AnswerDto.text")
                try:
                    validate_payload(kind, payload)
                except ValueError as exc:
                    raise SeedError(f"Invalid payload: {key}/{purpose}/{number}") from exc
                signature = normalize_answer_text(item["prompt"] + " " + payload.get("sentence", ""))
                if signature in signatures:
                    raise SeedError(f"Duplicate question stem: {key}/{purpose}/{number}")
                signatures.add(signature)
                questions.append({
                    "id": uuid5(NAMESPACE, f"question/{key}/{purpose}/{number:02d}"),
                    "grammar_lesson_id": lesson_id, "source": "grammar", "purpose": purpose,
                    "activity_id": None, "topic_id": None, "image_url": None, "audio_url": None,
                    "type": kind, "prompt": item["prompt"], "payload": payload, "explanation": item["explanation"],
                })
        if seen_types != KINDS:
            raise SeedError(f"The authored lesson must cover all four Grammar types: {key}")
    all_ids = [row["id"] for row in lessons + questions]
    if len(all_ids) != 96 or len(set(all_ids)) != 96 or set(all_ids) & set(levels.values()):
        raise SeedError("Seed entity UUIDs collide")
    return Dataset(lessons, questions)


def assert_target(url: URL, environment: str) -> None:
    if environment.lower() not in {"development", "dev", "test", "testing"}:
        raise SeedError("Only an explicitly configured development/test environment is allowed")
    if not url.drivername.startswith("postgresql") or url.host not in {"localhost", "127.0.0.1", "::1"}:
        raise SeedError("This seed requires the verified local PostgreSQL development target")
    if not url.database or any(word in url.database.lower() for word in ("prod", "live", "staging")):
        raise SeedError("Database name is missing or indicates a shared/production target")


def _preflight(session: Session, confirm_database: str | None, confirm_schema: str | None, apply: bool) -> tuple[str, str, str]:
    connection = session.connection()
    url = connection.engine.url
    assert_target(url, settings.ENV)
    actual = session.execute(text("SELECT current_database(), current_schema(), pg_is_in_recovery()")).one()
    database, schema, replica = actual
    if database != url.database or not schema or replica:
        raise SeedError("Connected database/schema/primary does not match the configured target")
    if apply and (database, schema) != (confirm_database, confirm_schema):
        raise SeedError("Apply requires matching --confirm-database and --confirm-schema")
    revision = get_head_revision()
    if revision not in REVIEWED_REVISIONS or MigrationContext.configure(connection).get_current_heads() != (revision,):
        raise SeedError("Grammar seed requires matching checkout and database heads at a reviewed revision")
    inspector = inspect(connection)
    for model in (GrammarLesson, Level, Question, QuizAttempt, QuizAnswer):
        table = cast(Table, model.__table__)
        if not inspector.has_table(table.name):
            raise SeedError(f"Missing table: {table.name}")
        columns = {c["name"]: c for c in inspector.get_columns(table.name)}
        for column in table.c:
            stored = columns.get(column.name)
            if stored is None or stored["nullable"] != column.nullable or stored["type"].compile(dialect=connection.dialect) != column.type.compile(dialect=connection.dialect):
                raise SeedError(f"Column schema differs: {table.name}.{column.name}")
    for table_name, field, target in (("grammar_lessons", "level_id", "levels"),
                                      ("questions", "grammar_lesson_id", "grammar_lessons"),
                                      ("quiz_attempts", "grammar_lesson_id", "grammar_lessons")):
        if not any(fk["constrained_columns"] == [field] and fk["referred_table"] == target
                   and fk.get("referred_schema") in {None, schema}
                   and fk.get("options", {}).get("ondelete") == "RESTRICT"
                   for fk in inspector.get_foreign_keys(table_name)):
            raise SeedError(f"Required RESTRICT FK is missing: {table_name}.{field}")
    required_checks = {"questions": {"ck_questions_source_owner_match", "ck_questions_purpose_valid", "ck_questions_payload_object"},
                       "quiz_attempts": {"ck_quiz_attempts_kind_owner_match"}}
    for table_name, names in required_checks.items():
        if not names <= {check["name"] for check in inspector.get_check_constraints(table_name)}:
            raise SeedError(f"Required owner/payload CHECK missing: {table_name}")
    actual_levels = [dict(row) for row in session.execute(select(Level.id, Level.name, Level.order_index)).mappings()]
    expected_levels = [{field: row[field] for field in ("id", "name", "order_index")} for row in LEVELS]
    if sorted(actual_levels, key=lambda r: r["order_index"]) != expected_levels:
        raise SeedError("Level UUID/name/order mapping is missing, changed or ambiguous; no Level writes allowed")
    return revision, database, schema


def protected_snapshot(session: Session) -> dict[str, tuple[int, str]]:
    """Hash every non-Grammar content/user/history row without logging its values."""
    connection = session.connection()
    inspector = inspect(connection)
    quote = connection.dialect.identifier_preparer.quote_identifier
    result = {}
    for name in sorted(inspector.get_table_names()):
        if name in {"grammar_lessons", "alembic_version"}:
            continue
        where = "WHERE source <> 'grammar'" if name == "questions" else ""
        statement = f"SELECT count(*), md5(coalesce(string_agg(h, '' ORDER BY h), '')) FROM (SELECT md5(row_to_json(t)::text) h FROM {quote(name)} t {where}) s"
        count, digest = session.execute(text(statement)).one()
        result[name] = (count, digest)
    return result


def _plan(session: Session, dataset: Dataset) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    existing_lessons = [dict(row) for row in session.execute(select(GrammarLesson.__table__)).mappings()]
    lesson_by_id = {row["id"]: row for row in existing_lessons}
    expected_lesson_ids = {row["id"] for row in dataset.lessons}
    expected_question_ids = {row["id"] for row in dataset.questions}
    new_lessons, new_questions = [], []
    for expected in dataset.lessons:
        existing = lesson_by_id.get(expected["id"])
        if existing is not None and existing != expected:
            raise SeedError(f"Existing GrammarLesson differs; retained without overwrite: {expected['id']}")
        if any(row["id"] != expected["id"] and row["level_id"] == expected["level_id"] and
               (normalize_answer_text(row["title"]) == normalize_answer_text(expected["title"])
                or row["order_index"] == expected["order_index"]) for row in existing_lessons):
            raise SeedError(f"Ambiguous existing lesson title/order: {expected['title']}")
        if existing is None:
            new_lessons.append(expected)
    questions = [dict(row) for row in session.execute(select(Question.__table__).where(
        Question.id.in_(expected_question_ids) | Question.grammar_lesson_id.in_(expected_lesson_ids),
    )).mappings()]
    if any(row["id"] not in expected_question_ids for row in questions):
        raise SeedError("Unexpected question in a fixed Practice/Quiz set; retained for manual reconciliation")
    by_id = {row["id"]: row for row in questions}
    for expected in dataset.questions:
        existing = by_id.get(expected["id"])
        if existing is not None and existing != expected:
            references = session.scalar(select(func.count()).select_from(QuizAnswer).where(QuizAnswer.question_id == expected["id"]))
            raise SeedError(f"Existing Question differs; retained without overwrite: {expected['id']}; history_refs={references}")
        if existing is None:
            new_questions.append(expected)
    # UUID uniqueness across entity tables is a seed policy, beyond individual PKs.
    inspector = inspect(session.connection())
    quote = session.connection().dialect.identifier_preparer.quote_identifier
    for name in inspector.get_table_names():
        columns = inspector.get_columns(name)
        if not any(c["name"] == "id" and str(c["type"]) == "UUID" for c in columns):
            continue
        ids = expected_question_ids if name == "grammar_lessons" else expected_lesson_ids if name == "questions" else expected_lesson_ids | expected_question_ids
        if session.scalar(text(f"SELECT count(*) FROM {quote(name)} WHERE id = ANY(:ids)"), {"ids": list(ids)}):
            raise SeedError(f"Generated UUID collides with another entity table: {name}")
    return new_lessons, new_questions


def run(session: Session, *, apply: bool = False, confirm_database: str | None = None,
        confirm_schema: str | None = None, spec: list[dict[str, Any]] | None = None,
        emit: Callable[[str], None] = print) -> dict[str, Any]:
    dataset = build_dataset(spec)
    with session.begin():
        mode = "READ WRITE" if apply else "READ ONLY"
        session.execute(text(f"SET TRANSACTION ISOLATION LEVEL REPEATABLE READ {mode}"))
        revision, database, schema = _preflight(session, confirm_database, confirm_schema, apply)
        if apply:
            session.execute(text("SET LOCAL lock_timeout='5s'"))
            session.execute(text("LOCK TABLE levels, grammar_lessons, questions, quiz_attempts, quiz_answers IN SHARE ROW EXCLUSIVE MODE"))
        protected_before = protected_snapshot(session)
        all_lessons_before = [dict(row) for row in session.execute(select(GrammarLesson.__table__)).mappings()]
        grammar_before = [dict(row) for row in session.execute(select(Question.__table__).where(Question.source == "grammar")).mappings()]
        lessons, questions = _plan(session, dataset)
        report = {"mode": "apply" if apply else "dry-run", "revision": revision,
                  "database": database, "schema": schema,
                  "lessons_before": len(all_lessons_before), "questions_before": len(grammar_before),
                  "insert_lessons": len(lessons), "insert_questions": len(questions), "updated": 0,
                  "unchanged_lessons": 6 - len(lessons), "unchanged_questions": 90 - len(questions)}
        for lesson in dataset.lessons:
            counts = Counter(q["purpose"] for q in dataset.questions if q["grammar_lesson_id"] == lesson["id"])
            emit(f"{lesson['level_id']} | {lesson['id']} | {lesson['title']} | practice={counts['practice']} quiz={counts['quiz']}")
        if apply:
            if lessons:
                session.execute(cast(Table, GrammarLesson.__table__).insert(), lessons)
            if questions:
                session.execute(cast(Table, Question.__table__).insert(), questions)
            session.flush()
            if any(_plan(session, dataset)):
                raise SeedError("Post-write content differs from the complete manifest; rollback")
            retained_lessons = [dict(row) for row in session.execute(select(GrammarLesson.__table__).where(
                GrammarLesson.id.in_([r["id"] for r in all_lessons_before]),
            )).mappings()]
            if sorted(retained_lessons, key=lambda r: r["id"]) != sorted(all_lessons_before, key=lambda r: r["id"]):
                raise SeedError("Existing Grammar lessons changed")
            retained = [dict(row) for row in session.execute(select(Question.__table__).where(Question.id.in_([r["id"] for r in grammar_before]))).mappings()]
            if sorted(retained, key=lambda r: r["id"]) != sorted(grammar_before, key=lambda r: r["id"]):
                raise SeedError("Pre-existing Grammar questions changed")
            # The code writes only INSERTs; verify all unrelated/user/history rows too.
            if protected_snapshot(session) != protected_before:
                raise SeedError("Protected content/progress/history changed; rollback")
            report.update(lessons_after=session.scalar(select(func.count()).select_from(GrammarLesson)),
                          questions_after=session.scalar(select(func.count()).select_from(Question).where(Question.source == "grammar")))
        report["manifest_sha256"] = hashlib.sha256(json.dumps(
            {"lessons": dataset.lessons, "questions": dataset.questions}, default=str, ensure_ascii=False, sort_keys=True,
        ).encode()).hexdigest()
        emit(json.dumps(report, ensure_ascii=False, sort_keys=True))
        return report


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--confirm-database")
    parser.add_argument("--confirm-schema")
    args = parser.parse_args(argv)
    from sqlalchemy.engine import make_url
    url = make_url(settings.DATABASE_URL)
    try:
        assert_target(url, settings.ENV)
        engine = create_engine(url, connect_args={"connect_timeout": 5}, hide_parameters=True)
        try:
            with Session(engine) as session:
                run(session, apply=args.apply, confirm_database=args.confirm_database, confirm_schema=args.confirm_schema)
        finally:
            engine.dispose()
    except (SeedError, SQLAlchemyError, ValueError) as exc:
        # Never echo driver errors, URLs, credentials or SQL parameters from a connection failure.
        print(f"REFUSED: {exc}" if isinstance(exc, SeedError) else "REFUSED: Database/validation failure; transaction rolled back.")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
