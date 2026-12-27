"""Seed Final Review questions from official Round 2–4 content in the dev database."""

import argparse
import sys
from collections import Counter, defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from uuid import UUID, uuid5

from alembic.runtime.migration import MigrationContext
from sqlalchemy import or_, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.models.activity import ROUND_TYPE_VALUES, Activity
from app.models.question import Question
from app.schemas.question_payload import (
    MatchingPayload,
    PictureChoicePayload,
    validate_payload,
)
from app.seeds import sprint6_seed
from app.seeds.content_seed import (
    SeedConflictError,
    SeedPostConditionError,
    apply_default_timeouts,
    get_head_revision,
    load_state,
    verify_final_state,
)
from app.seeds.sprint5_seed import STATIC_ROOT, TOPIC_KEYS
from app.services.round_content import question_dto, scoring_units
from app.services.round_service import GRADED_QUESTION_TYPES_BY_ROUND
from app.utils.media import validate_media_path

RECOGNITION_TYPES = ("multiple_choice", "picture_choice")
# One vocabulary word for each Recognition type. Keep the choice stable if the Sprint 5 CSV is reordered.
REVIEW_RECOGNITION_WORDS = {
    "1.1": ("brother", "mother"),
    "1.2": ("dance", "sleep"),
    "1.3": ("coffee", "milk"),
    "2.1": ("station", "airport"),
    "2.2": ("manager", "laptop"),
    "2.3": ("headache", "hospital"),
    "3.1": ("concert", "cinema"),
    "3.2": ("algorithm", "satellite"),
    "3.3": ("volunteer", "forest"),
}
REVIEW_SOURCE_KEYS = ("matching-1", "fill-1", "translate-1", "order-1")
EXPECTED_TYPES = (*RECOGNITION_TYPES, "matching", "fill_blank", "translate", "sentence_order")


@dataclass(frozen=True)
class Source:
    id: UUID
    activity_id: UUID
    kind: str


@dataclass(frozen=True)
class TopicPlan:
    label: str
    before: Counter[str]
    after: Counter[str]
    matching_pairs: int
    inserts: list[Question]
    retained_ids: list[UUID]

    def summary(self) -> str:
        kinds = " ".join(f"{kind}={self.after[kind]}" for kind in EXPECTED_TYPES)
        extra = f"; retained={','.join(map(str, self.retained_ids))}" if self.retained_ids else ""
        total_units = self.after.total() - self.after["matching"] + self.matching_pairs
        return (
            f"{self.label}: before={self.before.total()} inserted={len(self.inserts)} "
            f"after={self.after.total()} {kinds} matching_pairs={self.matching_pairs} units={total_units}{extra}"
        )


def _activities(session: Session) -> dict[tuple[str, int], UUID]:
    verify_final_state(load_state(session))
    lesson_codes = {sprint6_seed.LESSON_BY_KEY[key].id: code for code, key in TOPIC_KEYS.items()}
    grouped: dict[tuple[str, int], list[Activity]] = defaultdict(list)
    for activity in session.scalars(select(Activity).where(Activity.lesson_id.in_(lesson_codes))):
        grouped[lesson_codes[activity.lesson_id], activity.round_number].append(activity)
    result, problems = {}, []
    for lesson_id, code in lesson_codes.items():
        for number, kind in enumerate(ROUND_TYPE_VALUES, 1):
            candidates = grouped[code, number]
            if len(candidates) != 1 or candidates[0].round_type != kind:
                actual = ", ".join(f"{row.id} ({row.round_type})" for row in candidates) or "none"
                problems.append(f"Topic {code}, Lesson {lesson_id}, Round {number}: expected one {kind}; found {actual}")
            else:
                result[code, number] = candidates[0].id
    if problems:
        raise SeedConflictError("\n".join(problems))
    return result


def _sources(content: sprint6_seed.SeedContent, activities: dict[tuple[str, int], UUID]) -> dict[str, list[Source]]:
    by_key = {(question.topic_code, question.key): question for question in content.questions}
    sources = {}
    for code, key in TOPIC_KEYS.items():
        topic_id = sprint6_seed.TOPIC_BY_KEY[key].id
        recognition_id = activities[code, 2]
        chosen = sources[code] = []
        for kind, word in zip(RECOGNITION_TYPES, REVIEW_RECOGNITION_WORDS[code], strict=True):
            vocabulary_id = uuid5(topic_id, f"vocabulary:{word}")
            chosen.append(Source(uuid5(recognition_id, f"question:{vocabulary_id}"), recognition_id, kind))
        for slot in REVIEW_SOURCE_KEYS:
            question = by_key[code, slot]
            activity_id = activities[code, question.round_number]
            chosen.append(Source(question.row(activity_id)["id"], activity_id, question.kind))
    return sources


def _review_units(question: Question, label: str) -> int:
    try:
        allowed = GRADED_QUESTION_TYPES_BY_ROUND["review"]
        if question.type not in allowed:
            raise ValueError(f"unsupported review type {question.type}")
        if question.source != "round" or any(
            value is not None for value in (question.topic_id, question.grammar_lesson_id, question.purpose)
        ):
            raise ValueError("Round Question must have source=round and no topic, grammar lesson or purpose")
        payload = validate_payload(question.type, question.payload)
        media = [question.image_url, question.audio_url]
        if isinstance(payload, PictureChoicePayload):
            media.extend(option.image_url for option in payload.options)
        if isinstance(payload, MatchingPayload):
            media.extend(item.image_url for item in [*payload.left, *payload.right])
        root = STATIC_ROOT.resolve()
        for path in filter(None, media):
            file = (root / validate_media_path(path)).resolve()
            if not file.is_relative_to(root) or not file.is_file() or file.stat().st_size == 0:
                raise ValueError(f"missing or invalid media file {path!r}")
        question_dto(question, payload, 1, {})
        return scoring_units(payload)
    except (ValueError, OSError, AppError) as exc:
        raise SeedConflictError(f"{label}, Question {question.id} ({question.type}): {exc}") from None


def _differences(left: Question, right: Question) -> list[str]:
    return [
        field for field in (*sprint6_seed.QUESTION_IDENTITY, *sprint6_seed.QUESTION_CONTENT)
        if getattr(left, field) != getattr(right, field)
    ]


def _same_exercise(left: Question, right: Question) -> bool:
    return (left.type, left.prompt, left.payload) == (right.type, right.prompt, right.payload)


def _plan_topic(
    label: str, existing: list[Question], desired: list[Question], by_id: dict[UUID, Question],
) -> TopicPlan:
    units = {}
    for index, row in enumerate(existing):
        units[row.id] = _review_units(row, label)
        for previous in existing[:index]:
            if _same_exercise(row, previous):
                raise SeedConflictError(f"{label}: duplicate Questions {row.id} and {previous.id}")

    inserts, retained = [], {row.id for row in existing}
    for row in desired:
        actual = by_id.get(row.id)
        if actual is not None:
            fields = _differences(actual, row)
            if fields:
                raise SeedConflictError(
                    f"{label}, Question {row.id}: existing Activity {actual.activity_id}; "
                    f"differs from seed in {', '.join(fields)}"
                )
        else:
            actual = next((item for item in existing if _same_exercise(item, row)), None)
        if actual is None:
            units[row.id] = _review_units(row, label)
            inserts.append(row)
        elif actual.id == row.id:
            retained.discard(actual.id)

    after = [*existing, *inserts]
    return TopicPlan(
        label, Counter(q.type for q in existing), Counter(q.type for q in after),
        sum(units[q.id] for q in after if q.type == "matching"), inserts, sorted(retained),
    )


def _plan(session: Session, content: sprint6_seed.SeedContent) -> list[TopicPlan]:
    activities = _activities(session)
    source_rows = _sources(content, activities)
    review_ids = {activities[code, 5] for code in TOPIC_KEYS}
    source_ids = {source.id for sources in source_rows.values() for source in sources}
    planned_ids = {uuid5(activities[code, 5], f"question:review:{source.id}")
                   for code, sources in source_rows.items() for source in sources}
    questions = session.scalars(
        select(Question)
        .where(or_(Question.activity_id.in_(review_ids), Question.id.in_(source_ids | planned_ids)))
        .order_by(Question.id)
    ).all()
    by_id = {row.id: row for row in questions}
    plans = []
    for code, key in TOPIC_KEYS.items():
        label = f"{code} {sprint6_seed.TOPIC_BY_KEY[key].name}"
        activity_id = activities[code, 5]
        desired = []
        for source in source_rows[code]:
            original = by_id.get(source.id)
            if original is None or original.activity_id != source.activity_id or original.type != source.kind:
                raise SeedConflictError(
                    f"{label}: expected source Question {source.id} ({source.kind}) in Activity {source.activity_id}"
                )
            units = _review_units(original, label)
            if source.kind == "matching" and units != 5:
                raise SeedConflictError(f"{label}, source Question {source.id}: expected 5 matching pairs, got {units}")
            desired.append(Question(
                id=uuid5(activity_id, f"question:review:{source.id}"), activity_id=activity_id,
                source="round", type=original.type, prompt=original.prompt, payload=original.payload,
                explanation=original.explanation, image_url=original.image_url, audio_url=original.audio_url,
            ))
        existing = [row for row in questions if row.activity_id == activity_id]
        plans.append(_plan_topic(label, existing, desired, by_id))
    return plans


def run(session: Session, *, apply: bool) -> list[TopicPlan]:
    content = sprint6_seed.build_content()
    if apply:
        session.execute(text("LOCK TABLE levels, topics, lessons, activities IN SHARE MODE"))
        session.execute(text("LOCK TABLE questions IN SHARE ROW EXCLUSIVE MODE"))
    plans = _plan(session, content)
    inserts = [question for plan in plans for question in plan.inserts]
    if apply and inserts:
        session.add_all(inserts)
        session.flush()
        if any(plan.inserts for plan in _plan(session, content)):
            raise SeedPostConditionError("Round 5 seed is incomplete after insert")
    return plans


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="Insert missing questions (default is read-only dry-run)")
    parser.add_argument("--confirm-database", help="Required with --apply")
    parser.add_argument("--confirm-schema", help="Required with --apply")
    args = parser.parse_args(argv)
    apply_default_timeouts()
    from app.core.config import settings
    from app.database.session import SessionLocal, engine

    url = engine.url
    database, schema = "english_learning_app", "public"
    if (
        settings.ENV.strip().lower() not in {"dev", "development"}
        or (url.get_backend_name(), url.host, url.port or 5432, url.database)
        != ("postgresql", "127.0.0.1", 5432, database)
    ):
        parser.error("Expected development PostgreSQL at 127.0.0.1:5432/english_learning_app")
    if args.apply and (args.confirm_database, args.confirm_schema) != (database, schema):
        parser.error(f"--apply requires --confirm-database {database} --confirm-schema {schema}")

    try:
        with SessionLocal.begin() as session:
            if not args.apply:
                session.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))
            target = session.execute(text(
                "SELECT current_database(), current_schema(), inet_server_port(), pg_is_in_recovery()"
            )).one()
            if target != (database, schema, 5432, False):
                raise SeedConflictError(f"Expected connected database {database}.{schema} on port 5432; got {tuple(target)}")
            session.execute(text("SET LOCAL search_path TO public"))
            heads = MigrationContext.configure(session.connection()).get_current_heads()
            mode = "apply" if args.apply else "dry-run"
            print(f"target=127.0.0.1:5432/{database}.{schema} revision={','.join(heads)} mode={mode}", flush=True)
            if heads != (get_head_revision(),):
                raise SeedConflictError("Expected the repo Alembic head in the target schema")
            plans = run(session, apply=args.apply)
    except SQLAlchemyError as exc:
        print(f"ERROR: {type(exc).__name__}", file=sys.stderr)
        return 1
    except (ValueError, RuntimeError, OSError, KeyError) as exc:
        print(f"BLOCKED: {exc}", file=sys.stderr)
        return 2

    for plan in plans:
        print(plan.summary())
    print(f"total: before={sum(plan.before.total() for plan in plans)} "
          f"inserted={sum(len(plan.inserts) for plan in plans)} after={sum(plan.after.total() for plan in plans)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
