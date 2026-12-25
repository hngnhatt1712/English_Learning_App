"""Database schema as each Alembic revision left it, declared by hand.

Tests pinned to an old revision use ``metadata_at(revision)`` instead of the
current models, so a column added later cannot break or silently relax them.

Rules for this file:

- Never build it from ``app.models`` or from a reflected database. A test that
  compares a migrated database with metadata read from that same database, or
  from models that moved on, proves nothing.
- A released revision never changes, so neither does its declaration here. For a
  new migration append its revision to ``REVISIONS`` and guard what it adds with
  ``since(...)``.
"""
import uuid
from collections.abc import Callable

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    Double,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    MetaData,
    Numeric,
    PrimaryKeyConstraint,
    SmallInteger,
    String,
    Table,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
    true,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.schema import SchemaItem

# Revisions whose schema is declared, oldest first.
CONTENT = "34d4bbfb73c6"
PASSWORD_RESET = "7f4a19c8e201"
ACTIVITIES = "c6e8a4b21d90"
VOCABULARIES = "d9f3b7a12e64"
ROUND_PROGRESS = "e4a7c9b20f16"
VOCABULARY_PROGRESS = "f2b8d6a30c95"
REQUIRED_MEDIA = "a1c7e9d42b60"
QUIZ_HISTORY = "b82c4d7a9e31"
GRAMMAR = "d3a9f6b21c80"
NOTIFICATION_SETTINGS = "e8b6c2d40a17"
TOKEN_FINGERPRINT = "9c4e7a1b6d20"
REMINDER_DISPATCH = "af741c9e208b"
REMINDER_RETRY = "b936d04e27ac"
AUTH_VERSION = "c2d8a7e941f0"
FSRS = "e7b31f5c9a48"

REVISIONS = (
    CONTENT, PASSWORD_RESET, ACTIVITIES, VOCABULARIES, ROUND_PROGRESS, VOCABULARY_PROGRESS,
    REQUIRED_MEDIA, QUIZ_HISTORY, GRAMMAR, NOTIFICATION_SETTINGS, TOKEN_FINGERPRINT,
    REMINDER_DISPATCH, REMINDER_RETRY, AUTH_VERSION, FSRS,
)

# A copy of the convention the migrations were released with, not an import.
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}

_VOCABULARY_OWNER = "kind = 'vocabulary_quiz' AND topic_id IS NOT NULL AND grammar_lesson_id IS NULL"


def _id() -> Column:
    # The default runs in Python, as it does in the models: it is not part of the
    # schema, but it lets a test insert a row without naming its id.
    return Column("id", Uuid(), primary_key=True, default=uuid.uuid4, nullable=False)


def _timestamp(name: str, *, now: bool = False) -> Column:
    if now:
        return Column(name, DateTime(timezone=True), server_default=func.now(), nullable=False)
    return Column(name, DateTime(timezone=True), nullable=True)


def _memory_state(stability: str, difficulty: str) -> str:
    return (
        f"({stability} IS NULL AND {difficulty} IS NULL) OR "
        f"({stability} IS NOT NULL AND {difficulty} IS NOT NULL "
        f"AND {stability} BETWEEN 0.001 AND 36500 AND {difficulty} BETWEEN 1 AND 10)"
    )


def metadata_at(revision: str) -> MetaData:
    """Return new metadata describing exactly the schema after ``revision``."""
    if revision not in REVISIONS:
        raise LookupError(f"Revision {revision} is not declared in tests/schema_history.py; add what it changed.")
    position = REVISIONS.index(revision)

    def since(introduced: str) -> bool:
        return REVISIONS.index(introduced) <= position

    metadata = MetaData(naming_convention=NAMING_CONVENTION)
    _accounts(metadata, since)
    _content(metadata, since)
    _learning_progress(metadata, since)
    _quiz_history(metadata, since)
    _notifications(metadata, since)
    return metadata


Since = Callable[[str], bool]


def _when(condition: bool, *items: SchemaItem) -> tuple[SchemaItem, ...]:
    return items if condition else ()


def _accounts(metadata: MetaData, since: Since) -> None:
    Table(
        "users", metadata,
        _id(),
        Column("username", String(50), nullable=False),
        Column("email", String(255), nullable=False),
        Column("password_hash", String(255), nullable=False),
        Column(
            "selected_level_id", Uuid(),
            ForeignKey("levels.id", ondelete="SET NULL", name="fk_users_selected_level_id_levels"), nullable=True,
        ),
        Column("current_streak", Integer(), server_default=text("0"), nullable=False),
        Column("last_learning_date", Date(), nullable=True),
        _timestamp("created_at", now=True),
        _timestamp("password_changed_at"),
        *_when(
            since(AUTH_VERSION),
            Column("auth_version", BigInteger(), server_default="0", nullable=False),
            CheckConstraint("auth_version >= 0", name="auth_version_nonnegative"),
        ),
        Index("ix_users_username", "username", unique=True),
        Index("ix_users_email", "email", unique=True),
    )
    if since(PASSWORD_RESET):
        Table(
            "password_reset_requests", metadata,
            _id(),
            Column(
                "user_id", Uuid(),
                ForeignKey("users.id", ondelete="CASCADE", name="fk_password_reset_requests_user_id_users"),
                nullable=False,
            ),
            Column("otp_hash", String(128), nullable=False),
            Column("otp_expires_at", DateTime(timezone=True), nullable=False),
            Column("attempts", Integer(), server_default=text("0"), nullable=False),
            Column("reset_token_hash", String(128), nullable=True),
            _timestamp("reset_token_expires_at"),
            _timestamp("consumed_at"),
            _timestamp("created_at", now=True),
            Index("ix_password_reset_requests_user_id_created_at", "user_id", "created_at"),
            Index("ix_password_reset_requests_reset_token_hash", "reset_token_hash"),
        )


def _content(metadata: MetaData, since: Since) -> None:
    Table(
        "levels", metadata,
        _id(),
        Column("name", String(100), nullable=False),
        Column("description", Text(), nullable=True),
        Column("order_index", Integer(), nullable=False),
        UniqueConstraint("order_index", name="uq_levels_order_index"),
    )
    Table(
        "topics", metadata,
        _id(),
        Column(
            "level_id", Uuid(),
            ForeignKey("levels.id", ondelete="RESTRICT", name="fk_topics_level_id_levels"), nullable=False,
        ),
        Column("name", String(100), nullable=False),
        Column("description", Text(), nullable=True),
        Column("order_index", Integer(), nullable=False),
        Column("theme_key", String(50), server_default=text("'default'"), nullable=False),
        CheckConstraint("order_index >= 1", name="order_index_positive"),
        UniqueConstraint("level_id", "order_index", name="uq_topics_level_id_order_index"),
        *_when(since(VOCABULARIES), UniqueConstraint("id", "level_id", name="uq_topics_id_level_id")),
    )
    Table(
        "lessons", metadata,
        _id(),
        Column(
            "topic_id", Uuid(),
            ForeignKey("topics.id", ondelete="RESTRICT", name="fk_lessons_topic_id_topics"), nullable=False,
        ),
        Column("title", String(100), nullable=False),
        Column("description", Text(), nullable=True),
        Column("order_index", Integer(), nullable=False),
        CheckConstraint("order_index >= 1", name="order_index_positive"),
        UniqueConstraint("topic_id", "order_index", name="uq_lessons_topic_id_order_index"),
    )
    if since(ACTIVITIES):
        _activities_and_questions(metadata, since)
    if since(VOCABULARIES):
        Table(
            "vocabularies", metadata,
            _id(),
            Column("word", Text(), nullable=False),
            Column("meaning", Text(), nullable=False),
            Column("part_of_speech", String(20), nullable=False),
            Column("phonetic", Text(), nullable=not since(REQUIRED_MEDIA)),
            Column("example", Text(), nullable=True),
            Column("image_url", Text(), nullable=True),
            Column("audio_url", Text(), nullable=not since(REQUIRED_MEDIA)),
            Column("difficulty", Text(), nullable=True),
            Column("topic_id", Uuid(), nullable=False),
            Column("level_id", Uuid(), nullable=False),
            CheckConstraint(
                "part_of_speech IN ('noun', 'verb', 'adjective', 'adverb', 'pronoun', "
                "'preposition', 'conjunction', 'interjection', 'phrase', 'other')",
                name="part_of_speech_valid",
            ),
            ForeignKeyConstraint(
                ["topic_id", "level_id"], ["topics.id", "topics.level_id"],
                name="fk_vocabularies_topic_id_level_id_topics", ondelete="RESTRICT",
            ),
            ForeignKeyConstraint(
                ["level_id"], ["levels.id"], name="fk_vocabularies_level_id_levels", ondelete="RESTRICT",
            ),
            Index("ix_vocabularies_topic_id_level_id", "topic_id", "level_id"),
            Index("ix_vocabularies_level_id", "level_id"),
        )
    if since(GRAMMAR):
        Table(
            "grammar_lessons", metadata,
            _id(),
            Column(
                "level_id", Uuid(),
                ForeignKey("levels.id", ondelete="RESTRICT", name="fk_grammar_lessons_level_id_levels"),
                nullable=False,
            ),
            Column("title", String(100), nullable=False),
            Column("explanation", Text(), nullable=False),
            Column("example", Text(), nullable=False),
            Column("order_index", Integer(), nullable=False),
            Index("ix_grammar_lessons_level_id_order_index", "level_id", "order_index"),
        )


def _activities_and_questions(metadata: MetaData, since: Since) -> None:
    Table(
        "activities", metadata,
        _id(),
        Column(
            "lesson_id", Uuid(),
            ForeignKey("lessons.id", ondelete="RESTRICT", name="fk_activities_lesson_id_lessons"), nullable=False,
        ),
        Column("round_number", Integer(), nullable=False),
        Column("round_type", String(20), nullable=False),
        Column("title", String(100), nullable=False),
        UniqueConstraint("lesson_id", "round_number", name="uq_activities_lesson_id_round_number"),
        CheckConstraint("round_number BETWEEN 1 AND 5", name="round_number_range"),
        CheckConstraint(
            "round_type IN ('learn', 'recognition', 'matching', 'application', 'review')", name="round_type_valid",
        ),
        CheckConstraint(
            "(round_number = 1 AND round_type = 'learn') OR "
            "(round_number = 2 AND round_type = 'recognition') OR "
            "(round_number = 3 AND round_type = 'matching') OR "
            "(round_number = 4 AND round_type = 'application') OR "
            "(round_number = 5 AND round_type = 'review')",
            name="round_number_type_match",
        ),
    )
    Table(
        "questions", metadata,
        _id(),
        Column("type", String(20), nullable=False),
        Column("prompt", Text(), nullable=False),
        Column("explanation", Text(), nullable=True),
        Column("image_url", Text(), nullable=True),
        Column("audio_url", Text(), nullable=True),
        Column("payload", JSONB(none_as_null=True), nullable=False),
        Column("source", String(20), nullable=False),
        Column("purpose", String(20), nullable=True),
        Column("activity_id", Uuid(), nullable=True),
        Column("topic_id", Uuid(), nullable=True),
        Column("grammar_lesson_id", Uuid(), nullable=True),
        ForeignKeyConstraint(
            ["activity_id"], ["activities.id"], name="fk_questions_activity_id_activities", ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["topic_id"], ["topics.id"], name="fk_questions_topic_id_topics", ondelete="RESTRICT",
        ),
        *_when(since(GRAMMAR), ForeignKeyConstraint(
            ["grammar_lesson_id"], ["grammar_lessons.id"],
            name="fk_questions_grammar_lesson_id_grammar_lessons", ondelete="RESTRICT",
        )),
        CheckConstraint(
            "type IN ('learn_card', 'multiple_choice', 'picture_choice', 'matching', "
            "'fill_blank', 'translate', 'sentence_order', 'sentence_correction', "
            "'sentence_completion')",
            name="type_valid",
        ),
        CheckConstraint("source IN ('round', 'vocabulary_quiz', 'grammar')", name="source_valid"),
        CheckConstraint("purpose IS NULL OR purpose IN ('practice', 'quiz')", name="purpose_valid"),
        CheckConstraint(
            "(source = 'round' AND activity_id IS NOT NULL AND topic_id IS NULL "
            "AND grammar_lesson_id IS NULL AND purpose IS NULL) OR "
            "(source = 'vocabulary_quiz' AND topic_id IS NOT NULL AND activity_id IS NULL "
            "AND grammar_lesson_id IS NULL AND purpose IS NULL) OR "
            "(source = 'grammar' AND grammar_lesson_id IS NOT NULL AND activity_id IS NULL "
            "AND topic_id IS NULL AND purpose IS NOT NULL)",
            name="source_owner_match",
        ),
        CheckConstraint("jsonb_typeof(payload) = 'object'", name="payload_object"),
        Index("ix_questions_activity_id", "activity_id"),
        Index("ix_questions_topic_id", "topic_id"),
        Index("ix_questions_grammar_lesson_id", "grammar_lesson_id"),
    )


def _learning_progress(metadata: MetaData, since: Since) -> None:
    Table(
        "user_topic_progress", metadata,
        Column("user_id", Uuid(), nullable=False),
        Column("topic_id", Uuid(), nullable=False),
        Column("status", String(20), nullable=False),
        Column("stars", Integer(), server_default=text("0"), nullable=False),
        _timestamp("updated_at", now=True),
        PrimaryKeyConstraint("user_id", "topic_id"),
        ForeignKeyConstraint(
            ["user_id"], ["users.id"], name="fk_user_topic_progress_user_id_users", ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["topic_id"], ["topics.id"], name="fk_user_topic_progress_topic_id_topics", ondelete="RESTRICT",
        ),
        CheckConstraint("status IN ('locked', 'unlocked', 'completed')", name="status_valid"),
        CheckConstraint("stars >= 0 AND stars <= 15", name="stars_range"),
        Index("ix_user_topic_progress_topic_id", "topic_id"),
    )
    if since(ROUND_PROGRESS):
        Table(
            "user_round_progress", metadata,
            Column("user_id", Uuid(), nullable=False),
            Column("round_id", Uuid(), nullable=False),
            Column("status", String(20), server_default=text("'locked'"), nullable=False),
            Column("best_score", Numeric(4, 1), nullable=True),
            Column("stars", Integer(), server_default=text("0"), nullable=False),
            Column("attempts", Integer(), server_default=text("0"), nullable=False),
            _timestamp("completed_at"),
            _timestamp("updated_at", now=True),
            PrimaryKeyConstraint("user_id", "round_id"),
            ForeignKeyConstraint(
                ["user_id"], ["users.id"], name="fk_user_round_progress_user_id_users", ondelete="CASCADE",
            ),
            ForeignKeyConstraint(
                ["round_id"], ["activities.id"],
                name="fk_user_round_progress_round_id_activities", ondelete="RESTRICT",
            ),
            CheckConstraint("status IN ('locked', 'unlocked', 'completed')", name="status_valid"),
            CheckConstraint("stars >= 0 AND stars <= 3", name="stars_range"),
            CheckConstraint("attempts >= 0", name="attempts_nonnegative"),
            CheckConstraint(
                "best_score IS NULL OR (best_score >= 0 AND best_score <= 100)", name="best_score_range",
            ),
            Index("ix_user_round_progress_round_id", "round_id"),
        )
    if since(VOCABULARY_PROGRESS):
        Table(
            "user_vocabulary_progress", metadata,
            Column("user_id", Uuid(), nullable=False),
            Column("vocabulary_id", Uuid(), nullable=False),
            Column("status", String(20), server_default=text("'new'"), nullable=False),
            Column("is_in_flashcard", Boolean(), server_default=text("false"), nullable=False),
            Column("repetition_count", Integer(), server_default=text("0"), nullable=False),
            Column("interval", Integer(), server_default=text("0"), nullable=False),
            Column("ease_factor", Numeric(), server_default=text("2.5"), nullable=False),
            _timestamp("last_reviewed"),
            _timestamp("next_review"),
            _timestamp("added_to_flashcard_at"),
            PrimaryKeyConstraint("user_id", "vocabulary_id"),
            ForeignKeyConstraint(
                ["user_id"], ["users.id"], name="fk_user_vocabulary_progress_user_id_users", ondelete="CASCADE",
            ),
            ForeignKeyConstraint(
                ["vocabulary_id"], ["vocabularies.id"],
                name="fk_user_vocabulary_progress_vocabulary_id_vocabularies", ondelete="RESTRICT",
            ),
            CheckConstraint(
                "status IN ('new', 'skipped', 'in_flashcard', 'learning', 'review', 'mastered')",
                name="status_valid",
            ),
            CheckConstraint("repetition_count >= 0", name="repetition_count_nonnegative"),
            CheckConstraint("interval >= 0", name="interval_nonnegative"),
            CheckConstraint(
                "ease_factor >= 1.3 AND ease_factor NOT IN "
                "('NaN'::numeric, 'Infinity'::numeric, '-Infinity'::numeric)",
                name="ease_factor_min_finite",
            ),
            CheckConstraint(
                "(status IN ('new', 'skipped') AND is_in_flashcard = false) OR "
                "(status IN ('in_flashcard', 'learning', 'review', 'mastered') AND is_in_flashcard = true)",
                name="status_flashcard_consistent",
            ),
            *_when(
                since(FSRS),
                Column("stability", Double(), nullable=True),
                Column("difficulty", Double(), nullable=True),
                CheckConstraint(_memory_state("stability", "difficulty"), name="memory_state_valid"),
            ),
            Index("ix_user_vocabulary_progress_vocabulary_id", "vocabulary_id"),
        )
    if since(FSRS):
        _review_logs(metadata)


def _review_logs(metadata: MetaData) -> None:
    Table(
        "review_logs", metadata,
        _id(),
        Column("user_id", Uuid(), nullable=False),
        Column("vocabulary_id", Uuid(), nullable=False),
        Column("rating", SmallInteger(), nullable=False),
        Column("reviewed_at", DateTime(timezone=True), nullable=False),
        Column("elapsed_days", Integer(), nullable=True),
        Column("stability_before", Double(), nullable=True),
        Column("difficulty_before", Double(), nullable=True),
        Column("predicted_r", Double(), nullable=True),
        Column("stability_after", Double(), nullable=True),
        Column("difficulty_after", Double(), nullable=True),
        Column("interval_after", Integer(), nullable=False),
        Column("algorithm", String(16), nullable=False),
        Column("params_version", String(64), nullable=True),
        ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_review_logs_user_id_users", ondelete="CASCADE"),
        ForeignKeyConstraint(
            ["vocabulary_id"], ["vocabularies.id"],
            name="fk_review_logs_vocabulary_id_vocabularies", ondelete="RESTRICT",
        ),
        CheckConstraint("rating BETWEEN 1 AND 4", name="rating_range"),
        CheckConstraint("elapsed_days >= 0", name="elapsed_days_nonnegative"),
        CheckConstraint("interval_after >= 0", name="interval_after_nonnegative"),
        CheckConstraint("predicted_r > 0 AND predicted_r <= 1", name="predicted_r_range"),
        CheckConstraint(
            "predicted_r IS NULL OR (elapsed_days IS NOT NULL AND stability_before IS NOT NULL)",
            name="predicted_r_has_prior_state",
        ),
        CheckConstraint(_memory_state("stability_before", "difficulty_before"), name="state_before_valid"),
        CheckConstraint(_memory_state("stability_after", "difficulty_after"), name="state_after_valid"),
        CheckConstraint(
            "(algorithm = 'fsrs' AND stability_after IS NOT NULL AND params_version IS NOT NULL) OR "
            "(algorithm = 'sm2' AND stability_after IS NULL AND predicted_r IS NULL AND params_version IS NULL)",
            name="algorithm_fields_consistent",
        ),
        Index("ix_review_logs_user_id_vocabulary_id_reviewed_at", "user_id", "vocabulary_id", "reviewed_at"),
    )


def _quiz_history(metadata: MetaData, since: Since) -> None:
    if not since(QUIZ_HISTORY):
        return
    owner = _VOCABULARY_OWNER
    if since(GRAMMAR):
        owner = (
            f"({_VOCABULARY_OWNER}) OR "
            "(kind = 'grammar_quiz' AND grammar_lesson_id IS NOT NULL AND topic_id IS NULL)"
        )
    Table(
        "quiz_attempts", metadata,
        _id(),
        Column("user_id", Uuid(), nullable=False),
        Column("kind", String(20), nullable=False),
        Column("topic_id", Uuid(), nullable=True),
        Column("grammar_lesson_id", Uuid(), nullable=True),
        Column("total_questions", Integer(), nullable=False),
        Column("correct_count", Integer(), nullable=False),
        Column("score_percent", Numeric(4, 1), nullable=False),
        Column("completed_at", DateTime(timezone=True), nullable=False),
        ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_quiz_attempts_user_id_users", ondelete="CASCADE"),
        ForeignKeyConstraint(["topic_id"], ["topics.id"], name="fk_quiz_attempts_topic_id_topics", ondelete="RESTRICT"),
        CheckConstraint(owner, name="kind_owner_match"),
        CheckConstraint("total_questions > 0", name="total_questions_positive"),
        CheckConstraint("correct_count BETWEEN 0 AND total_questions", name="correct_count_range"),
        CheckConstraint("score_percent BETWEEN 0 AND 100", name="score_percent_range"),
        Index("ix_quiz_attempts_user_id_completed_at", "user_id", "completed_at"),
        Index("ix_quiz_attempts_topic_id", "topic_id"),
        *_when(
            since(GRAMMAR),
            ForeignKeyConstraint(
                ["grammar_lesson_id"], ["grammar_lessons.id"],
                name="fk_quiz_attempts_grammar_lesson_id_grammar_lessons", ondelete="RESTRICT",
            ),
            Index("ix_quiz_attempts_grammar_lesson_id", "grammar_lesson_id"),
        ),
    )
    Table(
        "quiz_answers", metadata,
        _id(),
        Column("attempt_id", Uuid(), nullable=False),
        Column("question_id", Uuid(), nullable=False),
        Column("is_correct", Boolean(), nullable=False),
        Column("answer", JSONB(none_as_null=True), nullable=False),
        ForeignKeyConstraint(
            ["attempt_id"], ["quiz_attempts.id"], name="fk_quiz_answers_attempt_id_quiz_attempts", ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["question_id"], ["questions.id"], name="fk_quiz_answers_question_id_questions", ondelete="RESTRICT",
        ),
        UniqueConstraint("attempt_id", "question_id", name="uq_quiz_answers_attempt_id_question_id"),
        CheckConstraint("jsonb_typeof(answer) = 'object'", name="answer_object"),
        Index("ix_quiz_answers_question_id", "question_id"),
    )


def _notifications(metadata: MetaData, since: Since) -> None:
    tokens = Table(
        "device_tokens", metadata,
        _id(),
        Column(
            "user_id", Uuid(),
            ForeignKey("users.id", ondelete="CASCADE", name="fk_device_tokens_user_id_users"), nullable=False,
        ),
        Column("fcm_token", String(4096), nullable=False),
        _timestamp("created_at", now=True),
        *_when(
            since(NOTIFICATION_SETTINGS),
            Column("platform", String(7), server_default=text("'android'"), nullable=False),
            _timestamp("updated_at", now=True),
            CheckConstraint("platform = 'android'", name="platform_valid"),
        ),
        *_when(
            since(REMINDER_DISPATCH),
            Column("generation", Integer(), server_default=text("1"), nullable=False),
            CheckConstraint("generation >= 1", name="generation_positive"),
        ),
        *_when(
            since(REMINDER_RETRY),
            Column("registration_revision", BigInteger(), server_default="1", nullable=False),
            CheckConstraint("registration_revision >= 1", name="registration_revision_positive"),
        ),
        Index("ix_device_tokens_user_id", "user_id"),
    )
    token = tokens.c.fcm_token
    Index(
        "ix_device_tokens_fcm_token",
        func.device_token_fingerprint(token) if since(TOKEN_FINGERPRINT) else token,
        unique=True,
    )
    if since(NOTIFICATION_SETTINGS):
        Table(
            "notification_settings", metadata,
            Column(
                "user_id", Uuid(),
                ForeignKey("users.id", ondelete="CASCADE", name="fk_notification_settings_user_id_users"),
                primary_key=True, nullable=False,
            ),
            Column("daily_reminder_enabled", Boolean(), server_default=true(), nullable=False),
            Column("reminder_time", String(5), server_default=text("'20:00'"), nullable=False),
            Column("review_reminder_enabled", Boolean(), server_default=true(), nullable=False),
            CheckConstraint("reminder_time ~ '^([01][0-9]|2[0-3]):[0-5][0-9]$'", name="reminder_time_valid"),
        )
    if since(REMINDER_DISPATCH):
        _reminder_ledger(metadata, since)


def _reminder_ledger(metadata: MetaData, since: Since) -> None:
    Table(
        "reminder_events", metadata,
        Column("id", Uuid(), primary_key=True, server_default=text("gen_random_uuid()"), nullable=False),
        Column("user_id", Uuid(), ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        Column("kind", String(20), nullable=False),
        Column("business_date", Date(), nullable=False),
        UniqueConstraint("user_id", "kind", "business_date", name="uq_reminder_event_day"),
        CheckConstraint("kind IN ('daily_reminder','review_due')", name="kind"),
    )
    Table(
        "reminder_receipts", metadata,
        Column(
            "event_id", Uuid(), ForeignKey("reminder_events.id", ondelete="RESTRICT"),
            primary_key=True, nullable=False,
        ),
        Column("device_id", Uuid(), primary_key=True, nullable=False),
        Column("generation", Integer(), primary_key=True, autoincrement=False, nullable=False),
        Column("state", String(12), server_default=text("'pending'"), nullable=False),
        Column("version", Integer(), server_default=text("0"), nullable=False),
        Column("worker", Uuid(), nullable=True),
        _timestamp("lease_until"),
        Column("attempt_id", Uuid(), unique=True, nullable=True),
        _timestamp("marked_at"),
        _timestamp("settled_at"),
        Column("simulated", Boolean(), server_default=text("false"), nullable=False),
        CheckConstraint("generation >= 1 AND version >= 0", name="versions"),
        CheckConstraint(
            "state IN ('pending','claimed','marked','accepted','failed','unknown','skipped')", name="state",
        ),
        CheckConstraint(
            "(state IN ('pending','claimed')) = (attempt_id IS NULL) AND "
            "(attempt_id IS NULL) = (marked_at IS NULL)", name="marker",
        ),
        CheckConstraint(
            "(state IN ('claimed','marked')) = (lease_until IS NOT NULL) AND "
            "(state = 'pending') = (worker IS NULL)", name="claim",
        ),
        CheckConstraint(
            "(state IN ('accepted','failed','unknown','skipped')) = (settled_at IS NOT NULL)", name="settled",
        ),
        Index("ix_reminder_marked_expiry", "lease_until", postgresql_where=text("state = 'marked'")),
        *_when(
            since(REMINDER_RETRY),
            Column("attempt_count", Integer(), server_default=text("0"), nullable=False),
            _timestamp("next_attempt_at"),
            CheckConstraint("attempt_count BETWEEN 0 AND 3", name="attempt_budget"),
            CheckConstraint(
                "next_attempt_at IS NULL OR (state = 'failed' AND attempt_count < 3)", name="retry_schedule",
            ),
            Index("ix_reminder_retry", "next_attempt_at", postgresql_where=text("next_attempt_at IS NOT NULL")),
        ),
    )
    if since(REMINDER_RETRY):
        Table(
            "reminder_attempts", metadata,
            _id(),
            Column("event_id", Uuid(), nullable=False),
            Column("device_id", Uuid(), nullable=False),
            Column("generation", Integer(), nullable=False),
            Column("number", Integer(), nullable=False),
            Column("worker", Uuid(), nullable=False),
            Column("version", Integer(), nullable=False),
            Column("registration_revision", BigInteger(), nullable=True),
            Column("marked_at", DateTime(timezone=True), nullable=False),
            _timestamp("settled_at"),
            Column("outcome", String(12), server_default=text("'marked'"), nullable=False),
            Column("category", String(16), nullable=True),
            Column("provider_code", String(40), nullable=True),
            Column("provider_type", String(40), nullable=True),
            Column("reason", String(64), nullable=True),
            Column("retryable", Boolean(), server_default=text("false"), nullable=False),
            Column("uncertain", Boolean(), server_default=text("false"), nullable=False),
            Column("cleanup_evidence", Boolean(), server_default=text("false"), nullable=False),
            Column("cleanup_result", String(16), nullable=True),
            _timestamp("retry_after"),
            Column("simulated", Boolean(), server_default=text("false"), nullable=False),
            ForeignKeyConstraint(
                ["event_id", "device_id", "generation"],
                ["reminder_receipts.event_id", "reminder_receipts.device_id", "reminder_receipts.generation"],
                ondelete="RESTRICT", name="fk_attempt_receipt",
            ),
            UniqueConstraint("event_id", "device_id", "generation", "number", name="uq_attempt_number"),
            CheckConstraint("number BETWEEN 1 AND 3 AND version >= 1", name="budget"),
            CheckConstraint("outcome IN ('marked','accepted','failed','unknown','skipped')", name="outcome"),
            CheckConstraint("(outcome = 'marked') = (settled_at IS NULL)", name="settled"),
        )
