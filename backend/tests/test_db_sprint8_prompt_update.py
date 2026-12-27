"""Prompt update of stored Vocabulary Quiz questions on a migrated, isolated PostgreSQL schema."""
from collections import Counter
from datetime import UTC, datetime

import pytest
from app.models import Question, QuizAnswer, QuizAttempt, User
from app.seeds import sprint5_seed, sprint8_prompt_update, sprint8_seed
from app.services.quiz_service import vocabulary_quiz_payload
from app.services.round_content import question_dto
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session
from tests import test_db_level_progress as scratch
from tests.test_db_sprint6_seed import seed_prerequisites

scratch_engine = scratch.scratch_engine
ROOT = sprint5_seed.STATIC_ROOT


@pytest.fixture(scope="module")
def first_rows(scratch_engine):
    """Database left by the first Sprint 8 seed. The update commits, so tests restore it themselves."""
    with Session(scratch_engine) as session:
        seed_prerequisites(session)
    with Session(scratch_engine) as session:
        repo = _repository(session, apply=False)
        words = repo.read_words(repo.topics)
        rows = sprint8_seed.generate(words, sprint8_seed.validate_words(words, repo.topics, ROOT)).rows
    first = {sprint8_seed.question_id(word.id, kind): sprint8_prompt_update.first_prompt(kind, word)
             for word in words for kind in sprint8_seed.KINDS}
    return [{**row, "prompt": first[row["id"]]} for row in rows]


@pytest.fixture
def engine(scratch_engine, first_rows):
    with Session(scratch_engine) as session, session.begin():
        for model in (QuizAnswer, QuizAttempt, User):
            session.execute(delete(model))
        session.execute(delete(Question).where(Question.source == "vocabulary_quiz"))
        session.add_all(Question(**row) for row in first_rows)
        user = User(username="prompt_update", email="prompt_update@example.test", password_hash="test-only",
                    current_streak=0)
        session.add(user)
        session.flush()
        attempt = QuizAttempt(user_id=user.id, kind="vocabulary_quiz", topic_id=first_rows[0]["topic_id"],
                              total_questions=1, correct_count=1, score_percent=100, completed_at=datetime.now(UTC))
        session.add(attempt)
        session.flush()
        session.add(QuizAnswer(attempt_id=attempt.id, question_id=first_rows[0]["id"], is_correct=True,
                               answer={"type": first_rows[0]["type"]}))
    return scratch_engine


def _repository(session, apply):
    topics = {topic.id: topic.name for topic in sprint8_prompt_update.TOPICS}
    return sprint8_seed.PostgresRepository(session, topics, apply=apply)


def _run(engine, apply, backup):
    with Session(engine) as session:
        return sprint8_prompt_update.run(
            _repository(session, apply), static_root=ROOT, backup=backup, emit=lambda _: None)


def _stored(engine):
    with engine.connect() as connection:
        return {row["id"]: dict(row) for row in connection.execute(select(Question.__table__)).mappings()}


def test_update_changes_only_prompts_and_repeats_as_noop(engine):
    before, backups = _stored(engine), []
    assert len(_run(engine, False, backups.append)) == 270
    assert _stored(engine) == before and backups == []

    changes = _run(engine, True, backups.append)
    assert Counter(change.kind for change in changes) == {"multiple_choice": 90, "picture_choice": 90, "fill_blank": 90}
    assert len(backups) == 1 and len(backups[0]) == 360
    after, updated = _stored(engine), {change.id: change.prompt for change in changes}
    assert after == {key: {**row, "prompt": updated.get(key, row["prompt"])} for key, row in before.items()}

    assert _run(engine, True, backups.append) == [] and len(backups) == 1
    assert _stored(engine) == after


def test_public_fill_blank_carries_the_vietnamese_sentence_without_the_answer(engine):
    _run(engine, True, lambda _: None)
    translations = set(sprint8_seed.example_translations().values())
    with Session(engine) as session:
        questions = session.scalars(select(Question).where(
            Question.source == "vocabulary_quiz", Question.type == "fill_blank")).all()
        assert len(questions) == 90
        for question in questions:
            dto = question_dto(question, vocabulary_quiz_payload(question), 1, {})
            assert dto.prompt in translations
            assert set(dto.model_dump(by_alias=True)) == {
                "id", "type", "order", "prompt", "imageUrl", "audioUrl", "sentence", "wordBank"}


@pytest.mark.parametrize("values", [{"prompt": "Edited by a teacher."}, {"explanation": "Edited explanation."}])
def test_unrecognized_content_blocks_the_whole_update(engine, first_rows, values):
    target = first_rows[0]["id"]
    with engine.begin() as connection:
        connection.execute(update(Question).where(Question.id == target).values(**values))
    before, backups = _stored(engine), []
    with pytest.raises(sprint8_seed.SeedError, match=str(target)):
        _run(engine, True, backups.append)
    assert _stored(engine) == before and backups == []


def test_failed_backup_leaves_the_database_unchanged(engine):
    before = _stored(engine)

    def fail(_):
        raise OSError("Backup failed")

    with pytest.raises(OSError, match="Backup failed"):
        _run(engine, True, fail)
    assert _stored(engine) == before


def test_change_outside_the_plan_rolls_back(engine, monkeypatch):
    before, history = _stored(engine), iter([("before",), ("after",)])
    monkeypatch.setattr(sprint8_prompt_update, "_history", lambda _: next(history))
    with pytest.raises(sprint8_seed.SeedError, match="rolled back"):
        _run(engine, True, lambda _: None)
    assert _stored(engine) == before
