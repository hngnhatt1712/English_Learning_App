"""Unit tests for the Topic and Lesson seed planner, runner, and CLI (no database connection)."""
from __future__ import annotations

import io
import os
import uuid
from contextlib import redirect_stdout
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Self

import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy.dialects import postgresql

from app.seeds import content_seed
from app.seeds.content_data import LESSONS, LEVEL_ID_BY_ORDER, TOPICS
from app.seeds.content_seed import (
    ExistingState,
    LessonRecord,
    LevelMissingError,
    LevelRecord,
    SchemaNotAtHeadError,
    SeedConflictError,
    SeedPostConditionError,
    TopicRecord,
    UnexpectedRowsError,
    build_lesson_upsert,
    build_topic_upsert,
    get_head_revision,
    main,
    plan_changes,
    run,
    verify_final_state,
)

FAKE_HEAD = "34d4bbfb73c6"
FAKE_DB_NAME = "owla_test_db"
FAKE_USER = "seed_test_user"
FAKE_PASS = "s3cr3t-pass"
FAKE_URL = f"postgresql+psycopg2://{FAKE_USER}:{FAKE_PASS}@localhost:5432/{FAKE_DB_NAME}"


def _levels_state() -> dict[uuid.UUID, LevelRecord]:
    return {
        lvl_id: LevelRecord(id=lvl_id, order_index=order_idx)
        for order_idx, lvl_id in LEVEL_ID_BY_ORDER.items()
    }


def _empty_state() -> ExistingState:
    return ExistingState(levels=_levels_state(), topics={}, lessons={})


def _complete_state() -> ExistingState:
    topics = {
        t.id: TopicRecord(
            id=t.id,
            level_id=LEVEL_ID_BY_ORDER[t.level_order],
            name=t.name,
            description=t.description,
            order_index=t.order_index,
            theme_key=t.theme_key,
        )
        for t in TOPICS
    }
    topic_id_by_key = {t.key: t.id for t in TOPICS}
    lessons = {
        les.id: LessonRecord(
            id=les.id,
            topic_id=topic_id_by_key[les.topic_key],
            title=les.title,
            description=les.description,
            order_index=les.order_index,
        )
        for les in LESSONS
    }
    return ExistingState(levels=_levels_state(), topics=topics, lessons=lessons)


class _FakeSession:
    """In-memory session double that records statements, flush, commit, and rollback."""

    def __init__(
        self,
        *,
        alembic_versions: list[str] | None = None,
        initial_state: ExistingState | None = None,
        after_state: ExistingState | None = None,
        fail_on: str | None = None,
    ) -> None:
        self.alembic_versions = [FAKE_HEAD] if alembic_versions is None else alembic_versions
        self.initial_state = _empty_state() if initial_state is None else initial_state
        self.after_state = _complete_state() if after_state is None else after_state
        self.fail_on = fail_on
        self.executed_statements: list[Any] = []
        self.write_tables: list[str] = []
        self.flushes = 0
        self.commits = 0
        self.rollbacks = 0
        self.state_loads = 0

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_exc: object) -> None:
        return None

    def execute(self, statement: Any) -> list[tuple[str]]:
        sql_str = str(statement)
        if "alembic_version" in sql_str:
            return [(v,) for v in self.alembic_versions]
        self.executed_statements.append(statement)
        table_name = getattr(getattr(statement, "table", None), "name", "")
        if table_name:
            self.write_tables.append(table_name)
        if self.fail_on == "execute":
            raise RuntimeError("simulated execute failure")
        return []

    def flush(self) -> None:
        self.flushes += 1
        if self.fail_on == "flush":
            raise RuntimeError("simulated flush failure")

    def commit(self) -> None:
        self.commits += 1
        if self.fail_on == "commit":
            raise RuntimeError("simulated commit failure")

    def rollback(self) -> None:
        self.rollbacks += 1

    def loader(self, _session: Any, _data: Any) -> ExistingState:
        self.state_loads += 1
        return self.initial_state if self.state_loads == 1 else self.after_state


# ---------------------------------------------------------------------------
# Planner tests
# ---------------------------------------------------------------------------


def test_plan_on_empty_state_inserts_everything() -> None:
    plan = plan_changes(_empty_state())
    assert plan.topic_counts.inserted == 9
    assert plan.topic_counts.updated == 0
    assert plan.topic_counts.unchanged == 0
    assert plan.lesson_counts.inserted == 9
    assert plan.lesson_counts.updated == 0
    assert plan.lesson_counts.unchanged == 0
    assert len(plan.topics_to_upsert) == 9
    assert len(plan.lessons_to_upsert) == 9


def test_plan_on_matching_state_is_noop() -> None:
    plan = plan_changes(_complete_state())
    assert plan.topic_counts.inserted == 0
    assert plan.topic_counts.updated == 0
    assert plan.topic_counts.unchanged == 9
    assert plan.lesson_counts.inserted == 0
    assert plan.lesson_counts.updated == 0
    assert plan.lesson_counts.unchanged == 9
    assert plan.topics_to_upsert == ()
    assert plan.lessons_to_upsert == ()
    assert plan.has_changes is False


def test_plan_updates_only_changed_rows() -> None:
    state = _complete_state()
    topics = dict(state.topics)
    t1_id = TOPICS[0].id
    t2_id = TOPICS[1].id
    topics[t1_id] = replace(topics[t1_id], name="Old Name")
    topics[t2_id] = replace(topics[t2_id], theme_key="default")
    mutated = ExistingState(levels=state.levels, topics=topics, lessons=state.lessons)

    plan = plan_changes(mutated)
    assert plan.topic_counts.inserted == 0
    assert plan.topic_counts.updated == 2
    assert plan.topic_counts.unchanged == 7
    assert {r["id"] for r in plan.topics_to_upsert} == {t1_id, t2_id}
    assert plan.lessons_to_upsert == ()


def test_plan_inserts_missing_lesson_only() -> None:
    state = _complete_state()
    lessons = dict(state.lessons)
    missing_id = LESSONS[0].id
    del lessons[missing_id]
    mutated = ExistingState(levels=state.levels, topics=state.topics, lessons=lessons)

    plan = plan_changes(mutated)
    assert plan.topic_counts.unchanged == 9
    assert plan.topics_to_upsert == ()
    assert plan.lesson_counts.inserted == 1
    assert plan.lesson_counts.updated == 0
    assert plan.lesson_counts.unchanged == 8
    assert len(plan.lessons_to_upsert) == 1
    assert plan.lessons_to_upsert[0]["id"] == missing_id


def test_plan_detects_topic_natural_key_conflict() -> None:
    state = _empty_state()
    rogue_id = uuid.UUID("b9999999-0000-4000-8000-000000000099")
    rogue_topic = TopicRecord(
        id=rogue_id,
        level_id=LEVEL_ID_BY_ORDER[1],
        name="Rogue Topic",
        description="Collides on (level 1, order 1)",
        order_index=1,
        theme_key="default",
    )
    mutated = ExistingState(levels=state.levels, topics={rogue_id: rogue_topic}, lessons={})
    with pytest.raises(SeedConflictError):
        plan_changes(mutated)


def test_plan_detects_lesson_natural_key_conflict() -> None:
    state = _complete_state()
    rogue_id = uuid.UUID("c9999999-0000-4000-8000-000000000099")
    rogue_lesson = LessonRecord(
        id=rogue_id,
        topic_id=TOPICS[0].id,
        title="Rogue Lesson",
        description="Collides on (topic 1, order 1)",
        order_index=1,
    )
    lessons = {**state.lessons, rogue_id: rogue_lesson}
    mutated = ExistingState(levels=state.levels, topics=state.topics, lessons=lessons)
    with pytest.raises(SeedConflictError):
        plan_changes(mutated)


def test_plan_rejects_unexpected_topic() -> None:
    state = _complete_state()
    extra_id = uuid.UUID("b8888888-0000-4000-8000-000000000088")
    extra_topic = TopicRecord(
        id=extra_id,
        level_id=LEVEL_ID_BY_ORDER[1],
        name="Extra Topic 4",
        description="Fourth topic under level 1",
        order_index=4,
        theme_key="default",
    )
    topics = {**state.topics, extra_id: extra_topic}
    mutated = ExistingState(levels=state.levels, topics=topics, lessons=state.lessons)
    with pytest.raises(UnexpectedRowsError):
        plan_changes(mutated)


def test_plan_rejects_unexpected_lesson() -> None:
    state = _complete_state()
    extra_id = uuid.UUID("c8888888-0000-4000-8000-000000000088")
    extra_lesson = LessonRecord(
        id=extra_id,
        topic_id=TOPICS[0].id,
        title="Extra Lesson 2",
        description="Second lesson under topic 1",
        order_index=2,
    )
    lessons = {**state.lessons, extra_id: extra_lesson}
    mutated = ExistingState(levels=state.levels, topics=state.topics, lessons=lessons)
    with pytest.raises(UnexpectedRowsError):
        plan_changes(mutated)


def test_plan_requires_levels() -> None:
    # Missing level 3
    levels_missing = {k: v for k, v in _levels_state().items() if v.order_index != 3}
    with pytest.raises(LevelMissingError):
        plan_changes(ExistingState(levels=levels_missing, topics={}, lessons={}))

    # Wrong order_index on level 1
    levels_wrong_order = dict(_levels_state())
    lvl1_id = LEVEL_ID_BY_ORDER[1]
    levels_wrong_order[lvl1_id] = LevelRecord(id=lvl1_id, order_index=99)
    with pytest.raises(LevelMissingError):
        plan_changes(ExistingState(levels=levels_wrong_order, topics={}, lessons={}))


# ---------------------------------------------------------------------------
# Post-condition verification tests
# ---------------------------------------------------------------------------


def test_verify_final_state_accepts_complete_state() -> None:
    verify_final_state(_complete_state())


@pytest.mark.parametrize(
    "mutator",
    [
        # 1. Level has only 2 topics
        lambda s: ExistingState(
            levels=s.levels,
            topics={k: v for k, v in s.topics.items() if k != TOPICS[0].id},
            lessons=s.lessons,
        ),
        # 2. Topic has 2 lessons
        lambda s: ExistingState(
            levels=s.levels,
            topics=s.topics,
            lessons={
                **s.lessons,
                uuid.UUID("c7777777-0000-4000-8000-000000000077"): LessonRecord(
                    id=uuid.UUID("c7777777-0000-4000-8000-000000000077"),
                    topic_id=TOPICS[0].id,
                    title="Extra",
                    description="Extra",
                    order_index=2,
                ),
            },
        ),
        # 3. Topic has 0 lessons
        lambda s: ExistingState(
            levels=s.levels,
            topics=s.topics,
            lessons={k: v for k, v in s.lessons.items() if k != LESSONS[0].id},
        ),
        # 4. Field value differs from seed
        lambda s: ExistingState(
            levels=s.levels,
            topics={
                **s.topics,
                TOPICS[0].id: replace(s.topics[TOPICS[0].id], theme_key="wrong_theme"),
            },
            lessons=s.lessons,
        ),
    ],
)
def test_verify_final_state_rejects_violations(mutator: Any) -> None:
    bad_state = mutator(_complete_state())
    with pytest.raises(SeedPostConditionError):
        verify_final_state(bad_state)


# ---------------------------------------------------------------------------
# Upsert compilation tests
# ---------------------------------------------------------------------------


def test_topic_upsert_compiles_to_on_conflict_do_update() -> None:
    plan = plan_changes(_empty_state())
    stmt = build_topic_upsert(plan.topics_to_upsert[:1])
    compiled = str(stmt.compile(dialect=postgresql.dialect()))
    assert "INSERT INTO topics" in compiled
    assert "ON CONFLICT (id) DO UPDATE SET" in compiled
    set_clause = compiled.split("ON CONFLICT (id) DO UPDATE SET", 1)[1]
    for col in ("level_id", "name", "description", "order_index", "theme_key"):
        assert f"{col} = excluded.{col}" in set_clause
    assert "id = excluded.id" not in set_clause
    assert TOPICS[0].name not in compiled


def test_lesson_upsert_compiles_to_on_conflict_do_update() -> None:
    plan = plan_changes(_empty_state())
    stmt = build_lesson_upsert(plan.lessons_to_upsert[:1])
    compiled = str(stmt.compile(dialect=postgresql.dialect()))
    assert "INSERT INTO lessons" in compiled
    assert "ON CONFLICT (id) DO UPDATE SET" in compiled
    set_clause = compiled.split("ON CONFLICT (id) DO UPDATE SET", 1)[1]
    for col in ("topic_id", "title", "description", "order_index"):
        assert f"{col} = excluded.{col}" in set_clause
    assert "id = excluded.id" not in set_clause
    assert LESSONS[0].title not in compiled


# ---------------------------------------------------------------------------
# Runner transaction & error-handling tests
# ---------------------------------------------------------------------------


def test_run_dry_run_writes_nothing() -> None:
    session = _FakeSession(initial_state=_empty_state())
    report = run(
        session,
        apply=False,
        head_provider=lambda: FAKE_HEAD,
        state_loader=session.loader,
    )
    assert report.applied is False
    assert report.topic_counts.inserted == 9
    assert report.lesson_counts.inserted == 9
    assert session.write_tables == []
    assert session.flushes == 0
    assert session.commits == 0
    assert session.rollbacks == 0


def test_run_apply_writes_in_foreign_key_order() -> None:
    session = _FakeSession(initial_state=_empty_state(), after_state=_complete_state())
    report = run(
        session,
        apply=True,
        head_provider=lambda: FAKE_HEAD,
        state_loader=session.loader,
    )
    assert report.applied is True
    assert session.write_tables == ["topics", "lessons"]
    assert session.flushes == 1
    assert session.commits == 1
    assert session.rollbacks == 0


def test_run_apply_second_time_executes_no_writes() -> None:
    session = _FakeSession(initial_state=_complete_state(), after_state=_complete_state())
    report = run(
        session,
        apply=True,
        head_provider=lambda: FAKE_HEAD,
        state_loader=session.loader,
    )
    assert report.applied is False
    assert report.topic_counts.unchanged == 9
    assert report.lesson_counts.unchanged == 9
    assert session.write_tables == []
    assert session.flushes == 0
    assert session.commits == 0
    assert session.rollbacks == 0


def test_run_rolls_back_when_execute_fails() -> None:
    session = _FakeSession(initial_state=_empty_state(), fail_on="execute")
    with pytest.raises(RuntimeError, match="simulated execute failure"):
        run(session, apply=True, head_provider=lambda: FAKE_HEAD, state_loader=session.loader)
    assert session.rollbacks == 1
    assert session.commits == 0


def test_run_rolls_back_when_flush_fails() -> None:
    session = _FakeSession(initial_state=_empty_state(), fail_on="flush")
    with pytest.raises(RuntimeError, match="simulated flush failure"):
        run(session, apply=True, head_provider=lambda: FAKE_HEAD, state_loader=session.loader)
    assert session.rollbacks == 1
    assert session.commits == 0


def test_run_rolls_back_when_commit_fails() -> None:
    session = _FakeSession(initial_state=_empty_state(), fail_on="commit")
    with pytest.raises(RuntimeError, match="simulated commit failure"):
        run(session, apply=True, head_provider=lambda: FAKE_HEAD, state_loader=session.loader)
    assert session.rollbacks == 1
    assert session.commits == 1


def test_run_rolls_back_on_post_condition_failure() -> None:
    session = _FakeSession(initial_state=_empty_state(), after_state=_empty_state())
    with pytest.raises(SeedPostConditionError):
        run(session, apply=True, head_provider=lambda: FAKE_HEAD, state_loader=session.loader)
    assert session.rollbacks == 1
    assert session.commits == 0


def test_run_stops_before_any_write_on_conflict() -> None:
    rogue_id = uuid.UUID("b9999999-0000-4000-8000-000000000099")
    rogue_topic = TopicRecord(
        id=rogue_id,
        level_id=LEVEL_ID_BY_ORDER[1],
        name="Conflict",
        description="Conflict",
        order_index=1,
        theme_key="default",
    )
    bad_state = ExistingState(levels=_levels_state(), topics={rogue_id: rogue_topic}, lessons={})
    session = _FakeSession(initial_state=bad_state)
    with pytest.raises(SeedConflictError):
        run(session, apply=True, head_provider=lambda: FAKE_HEAD, state_loader=session.loader)
    assert session.write_tables == []
    assert session.flushes == 0
    assert session.commits == 0


def test_run_refuses_when_schema_not_at_head() -> None:
    session = _FakeSession(alembic_versions=["old_revision"])
    with pytest.raises(SchemaNotAtHeadError, match="alembic upgrade head"):
        run(session, apply=True, head_provider=lambda: FAKE_HEAD, state_loader=session.loader)
    assert session.state_loads == 0
    assert session.write_tables == []


def test_get_head_revision_matches_script_directory() -> None:
    backend_dir = Path(__file__).resolve().parents[1]
    cfg = Config(str(backend_dir / "alembic.ini"))
    cfg.set_main_option("script_location", str(backend_dir / "alembic"))
    expected = ScriptDirectory.from_config(cfg).get_current_head()
    assert get_head_revision() == expected


# ---------------------------------------------------------------------------
# CLI tests
# ---------------------------------------------------------------------------


def _fake_settings() -> SimpleNamespace:
    return SimpleNamespace(DATABASE_URL=FAKE_URL)


def test_cli_defaults_to_dry_run(monkeypatch: pytest.MonkeyPatch) -> None:
    session = _FakeSession(initial_state=_empty_state())
    monkeypatch.setattr(content_seed, "load_state", session.loader)
    buf = io.StringIO()
    with redirect_stdout(buf):
        code = main(
            [],
            session_factory=lambda: session,
            settings_obj=_fake_settings(),
            head_provider=lambda: FAKE_HEAD,
        )
    assert code == 0
    assert session.commits == 0
    assert "mode: dry-run" in buf.getvalue()
    assert "applied: False" in buf.getvalue()


def test_cli_apply_requires_confirm_database() -> None:
    called = False

    def factory() -> _FakeSession:
        nonlocal called
        called = True
        return _FakeSession()

    buf = io.StringIO()
    with redirect_stdout(buf):
        code = main(
            ["--apply"],
            session_factory=factory,
            settings_obj=_fake_settings(),
            head_provider=lambda: FAKE_HEAD,
        )
    assert code == 2
    assert called is False


def test_cli_rejects_wrong_confirm_database() -> None:
    called = False

    def factory() -> _FakeSession:
        nonlocal called
        called = True
        return _FakeSession()

    buf = io.StringIO()
    with redirect_stdout(buf):
        code = main(
            ["--apply", "--confirm-database", "wrong_db"],
            session_factory=factory,
            settings_obj=_fake_settings(),
            head_provider=lambda: FAKE_HEAD,
        )
    assert code == 2
    assert called is False


def test_cli_apply_with_matching_confirmation_writes(monkeypatch: pytest.MonkeyPatch) -> None:
    session = _FakeSession(initial_state=_empty_state(), after_state=_complete_state())
    monkeypatch.setattr(content_seed, "load_state", session.loader)
    buf = io.StringIO()
    with redirect_stdout(buf):
        code = main(
            ["--apply", "--confirm-database", FAKE_DB_NAME],
            session_factory=lambda: session,
            settings_obj=_fake_settings(),
            head_provider=lambda: FAKE_HEAD,
        )
    assert code == 0
    assert session.commits == 1
    assert "applied: True" in buf.getvalue()


@pytest.mark.parametrize(
    ("exc_to_raise", "expected_code"),
    [
        (SeedConflictError("conflict"), 2),
        (UnexpectedRowsError("unexpected"), 2),
        (LevelMissingError("missing level"), 2),
        (SchemaNotAtHeadError("not at head"), 2),
        (SeedPostConditionError("post condition"), 2),
        (RuntimeError("unexpected crash"), 1),
    ],
)
def test_cli_maps_known_errors_to_exit_code_2(
    monkeypatch: pytest.MonkeyPatch, exc_to_raise: Exception, expected_code: int
) -> None:
    def failing_run(*_args: Any, **_kwargs: Any) -> Any:
        raise exc_to_raise

    monkeypatch.setattr(content_seed, "run", failing_run)
    buf = io.StringIO()
    with redirect_stdout(buf):
        code = main(
            [],
            session_factory=lambda: _FakeSession(),
            settings_obj=_fake_settings(),
            head_provider=lambda: FAKE_HEAD,
        )
    assert code == expected_code


def test_cli_output_never_contains_credentials_or_seed_text(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = _FakeSession(initial_state=_empty_state(), after_state=_complete_state())
    monkeypatch.setattr(content_seed, "load_state", session.loader)
    buf = io.StringIO()
    with redirect_stdout(buf):
        code = main(
            ["--apply", "--confirm-database", FAKE_DB_NAME],
            session_factory=lambda: session,
            settings_obj=_fake_settings(),
            head_provider=lambda: FAKE_HEAD,
        )
    output = buf.getvalue()
    assert code == 0
    assert FAKE_PASS not in output
    assert FAKE_USER not in output
    assert FAKE_URL not in output
    assert f"postgresql+psycopg2://***@localhost:5432/{FAKE_DB_NAME}" in output
    for t in TOPICS:
        assert t.name not in output
        assert t.description not in output


def test_cli_sets_safe_timeout_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("PGCONNECT_TIMEOUT", raising=False)
    monkeypatch.delenv("PGOPTIONS", raising=False)
    session = _FakeSession(initial_state=_complete_state())
    monkeypatch.setattr(content_seed, "load_state", session.loader)
    buf = io.StringIO()
    with redirect_stdout(buf):
        main(
            [],
            session_factory=lambda: session,
            settings_obj=_fake_settings(),
            head_provider=lambda: FAKE_HEAD,
        )
    assert os.environ["PGCONNECT_TIMEOUT"] == "5"
    assert "lock_timeout=5000" in os.environ["PGOPTIONS"]
    assert "statement_timeout=60000" in os.environ["PGOPTIONS"]

    # Does not overwrite existing user-provided values
    monkeypatch.setenv("PGCONNECT_TIMEOUT", "9")
    with redirect_stdout(io.StringIO()):
        main(
            [],
            session_factory=lambda: session,
            settings_obj=_fake_settings(),
            head_provider=lambda: FAKE_HEAD,
        )
    assert os.environ["PGCONNECT_TIMEOUT"] == "9"


def test_seed_sources_contain_no_destructive_or_unsafe_constructs() -> None:
    seeds_dir = Path(__file__).resolve().parents[1] / "app" / "seeds"
    for filename in ("content_data.py", "content_seed.py"):
        source = (seeds_dir / filename).read_text(encoding="utf-8")
        for forbidden in (
            "DELETE",
            "TRUNCATE",
            "DROP",
            ".delete(",
            "create_all",
            "drop_all",
            "text(f",
            "eval(",
            "exec(",
            "subprocess",
            "os.system",
            "pickle",
            "logging",
            "logger",
        ):
            assert forbidden not in source, f"Forbidden construct {forbidden!r} in {filename}"
