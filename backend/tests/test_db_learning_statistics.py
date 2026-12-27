"""Vocabulary C6/review parity and Grammar O13 using real isolated PostgreSQL."""
import os
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from unittest.mock import MagicMock
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest

if os.environ.get("ELA_RUN_DB_TESTS") != "1":
    pytest.skip("Set ELA_RUN_DB_TESTS=1 for guarded PostgreSQL", allow_module_level=True)

from sqlalchemy import select

from app.main import app
from app.models import GrammarLesson, Question, QuizAnswer, QuizAttempt, UserRoundProgress, UserVocabularyProgress, Vocabulary
from app.repositories.learning_statistics_repository import LearningStatisticsRepository
from app.services import flashcard_service, grammar_submission_service
from app.services import learning_statistics_service as statistics
from app.services.level_progress_provider import get_user_level_progress
from tests import test_db_grammar_api as reads
from tests import test_db_grammar_quiz as quiz
from tests import test_db_grammar_submit as submit
from tests import test_db_level_progress as levels
from tests import test_db_progress_api as progress

scratch_engine = reads.scratch_engine
db = reads.db
content = reads.content
client = reads.client
sets = quiz.sets
NOW = datetime(2026, 12, 1, 17, 0, tzinfo=UTC)


class FixedClock(datetime):
    @classmethod
    def now(cls, tz=None):
        return NOW if tz is None else NOW.astimezone(tz)


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    monkeypatch.setattr(statistics, "datetime", FixedClock)
    monkeypatch.setattr(flashcard_service, "datetime", FixedClock)


def get(client, user):
    response = client.get("/api/v1/progress", headers={**levels.auth(user), "X-Request-Id": "statistics-test"})
    data = reads.success(response)
    assert response.headers["X-Request-Id"] == "statistics-test"
    return data


@pytest.fixture
def vocabulary(db, content):
    words = [word for level in content.topics[:2] for topic in level for word in content.words[topic.id]]
    specs = [
        (1, "new", False, NOW - timedelta(days=1), NOW),
        (2, "skipped", False, NOW - timedelta(days=1), NOW),
        (3, "in_flashcard", True, NOW, None),
        (4, "learning", True, NOW + timedelta(microseconds=1), NOW),
        (5, "review", True, NOW - timedelta(days=4), NOW),
        (6, "mastered", True, NOW, NOW),
        (7, "review", True, None, NOW),
        (8, "in_flashcard", True, NOW + timedelta(days=1), NOW),
        (9, "learning", True, NOW, NOW),
    ]
    # Legal legacy timestamps prove added_at is not a substitute for the flag.
    for index, status, flag, due, added in specs:
        db.add(UserVocabularyProgress(user_id=content.a.id, vocabulary_id=words[index].id, status=status,
                                      is_in_flashcard=flag, next_review=due, added_to_flashcard_at=added))
    db.add_all([UserVocabularyProgress(user_id=content.b.id, vocabulary_id=word.id, status="review",
                                       is_in_flashcard=True, next_review=NOW - timedelta(days=1)) for word in words[:10]])
    db.flush()
    return words


def add_attempt(db, user, lesson, score, *, total=10):
    score = Decimal(str(score))
    attempt = QuizAttempt(user_id=user.id, kind="grammar_quiz", grammar_lesson_id=lesson.id,
                          total_questions=total, correct_count=int(score * total / 100), score_percent=score,
                          completed_at=NOW)
    db.add(attempt)
    db.flush()
    return attempt


@pytest.fixture
def grammar(db, content):
    lessons = [GrammarLesson(id=uuid4(), level_id=content.levels[level].id, title=f"Stats {i}",
                             explanation="Markdown", example="Example", order_index=i + 1)
               for i, level in enumerate([0, 0, 1, 2, 2])]
    db.add_all(lessons)
    db.flush()
    # Two distinct lessons attempted: retry best=80 and a blank attempt at a locked Level=0.
    early = add_attempt(db, content.a, lessons[0], 20)
    best = add_attempt(db, content.a, lessons[0], 80)
    add_attempt(db, content.a, lessons[3], 0)
    other = add_attempt(db, content.b, lessons[0], 100)
    questions = [Question(id=uuid4(), grammar_lesson_id=lessons[0].id, source="grammar", purpose="quiz",
                          type="multiple_choice", prompt="Choose", explanation="Feedback",
                          payload=quiz.payload("multiple_choice")) for _ in range(10)]
    db.add_all(questions)
    db.flush()
    for attempt, count in [(early, 2), (best, 8), (other, 10)]:
        db.add_all([QuizAnswer(attempt_id=attempt.id, question_id=q.id, is_correct=True,
                               answer={"type": "multiple_choice", "optionId": "o1"}) for q in questions[:count]])
    # A Vocabulary attempt must not enter the Grammar aggregate.
    db.add(QuizAttempt(user_id=content.a.id, kind="vocabulary_quiz", topic_id=content.topics[0][0].id,
                       total_questions=5, correct_count=5, score_percent=Decimal("100.0"), completed_at=NOW))
    db.flush()
    return lessons


def test_new_user_with_no_grammar_has_zero_counters_and_null_average(client, content):
    data = get(client, content.a)
    assert data["vocabulary"] == {"learned": 0, "inFlashcard": 0, "learning": 0, "review": 0,
                                  "mastered": 0, "skipped": 0, "dueToday": 0}
    assert data["grammar"] == {"lessonsTotal": 0, "lessonsAttempted": 0, "averageBestScorePercent": None}
    assert data["recentQuizzes"] == []


def test_vocabulary_counters_are_separate_user_scoped_and_do_not_create_progress(db, client, content, vocabulary):
    before = reads.database_rows(db)
    data = get(client, content.a)
    assert data["vocabulary"] == {"learned": 8, "inFlashcard": 7, "learning": 2, "review": 2,
                                  "mastered": 1, "skipped": 1, "dueToday": 4}
    assert get(client, content.b)["vocabulary"] == {"learned": 10, "inFlashcard": 10, "learning": 0,
                                                  "review": 10, "mastered": 0, "skipped": 0, "dueToday": 10}
    assert db.get(UserVocabularyProgress, (content.a.id, vocabulary[0].id)) is None
    assert reads.database_rows(db) == before


def test_due_and_library_totals_match_existing_endpoints_before_pagination(client, content, vocabulary):
    data = get(client, content.a)["vocabulary"]
    for page in [1, 3, 10]:
        due = reads.success(client.get("/api/v1/flashcards/review", headers=levels.auth(content.a),
                                       params={"page": page, "limit": 1}))
        assert due["total"] == data["dueToday"] == 4
        assert len(due["items"]) <= 1
    library = reads.success(client.get("/api/v1/flashcards", headers=levels.auth(content.a), params={"limit": 1}))
    assert library["total"] == data["inFlashcard"] == 7


@pytest.mark.parametrize("delta,expected", [(-1, 1), (0, 4), (1, 5)])
def test_due_boundary_uses_one_aware_instant_and_preserves_review_rule(db, content, vocabulary, delta, expected):
    cutoff = NOW + timedelta(microseconds=delta)
    assert statistics.get_vocabulary_statistics(db, content.a.id, now=cutoff).due_today == expected
    local = cutoff.astimezone(ZoneInfo("Asia/Ho_Chi_Minh"))
    assert statistics.get_vocabulary_statistics(db, content.a.id, now=local).due_today == expected


def test_stats_clock_is_called_once_and_naive_cutoff_is_rejected(db, content, vocabulary, monkeypatch):
    clock = MagicMock(wraps=FixedClock)
    monkeypatch.setattr(statistics, "datetime", clock)
    assert statistics.get_vocabulary_statistics(db, content.a.id).due_today == 4
    clock.now.assert_called_once_with(UTC)
    with pytest.raises(ValueError, match="aware"):
        statistics.get_vocabulary_statistics(db, content.a.id, now=NOW.replace(tzinfo=None))


def test_grammar_scope_distinct_best_scores_zero_and_history_fanout(db, client, content, grammar):
    data = get(client, content.a)
    assert data["grammar"] == {"lessonsTotal": 5, "lessonsAttempted": 2, "averageBestScorePercent": 40.0}
    assert get_user_level_progress(db, content.a).status_of(content.levels[2].id) == "locked"
    reads.failure(reads.get(client, content.a, grammar[3]), 403, "level-locked")
    assert get(client, content.b)["grammar"] == {"lessonsTotal": 5, "lessonsAttempted": 1,
                                               "averageBestScorePercent": 100.0}
    detail = reads.success(reads.get(client, content.a, grammar[0]))
    assert detail["bestScorePercent"] == 80.0
    # No selection-based filter is introduced when switching Level.
    content.a.selected_level_id = content.levels[1].id
    db.flush()
    assert get(client, content.a)["grammar"] == data["grammar"]


@pytest.mark.parametrize("attempted", [False, True])
def test_unattempted_is_null_but_all_zero_best_scores_are_zero(db, client, content, attempted):
    lesson = GrammarLesson(level_id=content.levels[2].id, title="Zero", explanation="Markdown", example="Example", order_index=1)
    db.add(lesson)
    db.flush()
    if attempted:
        add_attempt(db, content.a, lesson, 0)
    assert get(client, content.a)["grammar"] == {
        "lessonsTotal": 1, "lessonsAttempted": int(attempted), "averageBestScorePercent": 0.0 if attempted else None,
    }


@pytest.mark.parametrize("scores,expected", [([2.0, 2.5], 2.3), ([10.0, 10.1], 10.1), ([0, 0], 0.0),
                                           ([80, 0], 40.0), ([99.9, 100], 100.0)])
def test_decimal_half_up_of_per_lesson_maxima(db, content, scores, expected):
    lessons = [GrammarLesson(level_id=content.levels[0].id, title=f"Round {i}", explanation="Markdown",
                             example="Example", order_index=i + 1) for i in range(len(scores))]
    db.add_all(lessons)
    db.flush()
    for lesson, score in zip(lessons, scores, strict=True):
        add_attempt(db, content.a, lesson, score, total=1000)
    total, attempted, average = LearningStatisticsRepository(db).grammar_totals(content.a.id)
    assert (total, attempted) == (len(scores), len(scores)) and isinstance(average, Decimal)
    assert statistics.get_grammar_statistics(db, content.a.id).average_best_score_percent == expected


def test_submit_to_progress_keeps_best_and_counts_blank_attempts_without_answer_rows(db, client, content, sets, monkeypatch):
    monkeypatch.setattr(grammar_submission_service, "datetime", FixedClock)
    db.commit()
    first, second = sets.lessons[:2]
    before = get(client, content.a)
    assert before["grammar"] == {"lessonsTotal": 3, "lessonsAttempted": 0, "averageBestScorePercent": None}
    body = submit.submission(first, sets.rows[first.id, "quiz"], 4)
    first_result = reads.success(submit.post(client, content.a, body))
    assert first_result["scorePercent"] == 66.6  # Submit still floors; stats rounding is separate.
    assert get(client, content.a)["grammar"]["averageBestScorePercent"] == 66.6
    body["answers"] = []
    reads.success(submit.post(client, content.a, body))
    reads.success(submit.post(client, content.a, submit.submission(second, [])))
    after = get(client, content.a)
    assert after["grammar"] == {"lessonsTotal": 3, "lessonsAttempted": 2, "averageBestScorePercent": 33.3}
    assert after["levels"] == before["levels"] and after["totalStars"] == before["totalStars"]
    assert len(after["recentQuizzes"]) == 3
    assert [item["scorePercent"] for item in after["recentQuizzes"]].count(0.0) == 2
    assert reads.success(reads.get(client, content.a, first))["bestScorePercent"] == 66.6
    assert reads.success(reads.get(client, content.a, second))["bestScorePercent"] == 0.0


def test_get_is_read_only_with_nonzero_progress_streak_and_history(db, client, content, vocabulary, grammar, monkeypatch):
    first = content.rounds[content.topics[0][0].id][0]
    db.add(UserRoundProgress(user_id=content.a.id, round_id=first.id, status="completed", stars=3, attempts=2))
    content.a.current_streak = 9
    content.a.last_learning_date = NOW.date()
    db.flush()
    before = reads.database_rows(db)
    forbidden = MagicMock(side_effect=AssertionError("GET must not commit"))
    monkeypatch.setattr(db, "commit", forbidden)
    with levels.sql_log(db) as statements:
        data = get(client, content.a)
    assert all(sql.lstrip().upper().startswith("SELECT") for sql in statements)
    assert data["totalStars"] == 3 and len(data["recentQuizzes"]) == 4
    progress.assert_shared_views(client, content.a, data)
    forbidden.assert_not_called()
    assert not db.dirty and not db.new and not db.deleted
    assert reads.database_rows(db) == before


def test_batched_query_count_is_constant_when_both_vocab_and_history_grow(db, client, content, vocabulary, grammar):
    with levels.sql_log(db) as small:
        get(client, content.a)
    topic = content.topics[0][0]
    for i in range(80):
        word = Vocabulary(level_id=topic.level_id, topic_id=topic.id, word=f"Extra {i}", meaning="Meaning",
                          part_of_speech="noun", phonetic="/w/", audio_url="media/audio/test.mp3")
        db.add(word)
        db.flush()
        db.add(UserVocabularyProgress(user_id=content.a.id, vocabulary_id=word.id, status="review",
                                      is_in_flashcard=True, next_review=NOW))
        db.add(GrammarLesson(level_id=content.levels[2].id, title=f"Extra {i}", explanation="Markdown",
                             example="Example", order_index=20 + i))
        add_attempt(db, content.a, grammar[0], 0)
    db.flush()
    with levels.sql_log(db) as large:
        data = get(client, content.a)
    # One fresh User read that checks the token's credential version (S10-BE-10, contract 4.1),
    # seven Level/Topic reads, two aggregates and one history batch.
    assert len(small) == len(large) == 11
    assert len(levels.business_reads_after_auth(small)) == len(levels.business_reads_after_auth(large)) == 10
    assert data["grammar"] == {"lessonsTotal": 85, "lessonsAttempted": 2, "averageBestScorePercent": 40.0}
    assert data["vocabulary"]["dueToday"] == 84 and data["vocabulary"]["learned"] == 88
    aggregates = [sql for sql in large if "max(quiz_attempts.score_percent)" in sql]
    assert len(aggregates) == 1 and "quiz_answers" not in aggregates[0]
    db.expunge(content.a)
    with levels.sql_log(db) as cold:
        get(client, content.a)
    assert len(cold) == 11 and len(levels.business_reads_after_auth(cold)) == 10


def test_openapi_includes_required_learned_and_nullable_average():
    schemas = app.openapi()["components"]["schemas"]
    vocabulary = schemas["VocabularyStatsDto"]
    assert set(vocabulary["properties"]) == set(vocabulary["required"]) == {
        "learned", "inFlashcard", "learning", "review", "mastered", "skipped", "dueToday",
    }
    average = schemas["GrammarStatsDto"]["properties"]["averageBestScorePercent"]
    assert {"type": "null"} in average["anyOf"]
