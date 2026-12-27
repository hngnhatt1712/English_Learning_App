"""Recent Quiz attempts through real auth and scratch PostgreSQL, never the dev DB."""
import os
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from unittest.mock import MagicMock
from uuid import UUID

import pytest

if os.environ.get("ELA_RUN_DB_TESTS") != "1":
    pytest.skip("Set ELA_RUN_DB_TESTS=1 for guarded PostgreSQL", allow_module_level=True)

from sqlalchemy import select, text

from app.main import app
from app.models import (
    GrammarLesson,
    Question,
    QuizAnswer,
    QuizAttempt,
    UserRoundProgress,
)
from app.repositories.learning_statistics_repository import LearningStatisticsRepository
from app.services import (
    grammar_submission_service,
    quiz_submission_service,
    streak_service,
)
from app.services.level_progress_provider import get_user_level_progress
from tests import test_db_grammar_api as reads
from tests import test_db_grammar_quiz as quiz
from tests import test_db_grammar_submit as grammar_submit
from tests import test_db_learning_statistics as aggregates
from tests import test_db_level_progress as levels
from tests import test_db_progress_api as progress

scratch_engine = reads.scratch_engine
db = reads.db
content = reads.content
client = reads.client
sets = quiz.sets
BASE = datetime(2026, 12, 1, 10, 0, 0, 123456, tzinfo=UTC)
KEYS = {"id", "kind", "title", "scorePercent", "correctCount", "totalQuestions", "completedAt"}


def get(client, user):
    response = client.get("/api/v1/progress", headers={**levels.auth(user), "X-Request-Id": "history-test"})
    data = reads.success(response)
    assert response.headers["X-Request-Id"] == "history-test"
    return data


def without_history(data):
    return {key: value for key, value in data.items() if key != "recentQuizzes"}


@pytest.fixture
def history(db, content):
    topic, locked_topic = content.topics[0][0], content.topics[2][0]
    topic.name, locked_topic.name = "Vocabulary first", "Vocabulary locked"
    lessons = [GrammarLesson(id=UUID(int=501 + n), level_id=content.levels[n * 2].id,
                             title="Grammar first" if n == 0 else "Grammar locked", order_index=1,
                             explanation="Markdown", example="Example") for n in range(2)]
    db.add_all(lessons)
    db.flush()
    pools = {}
    for kind, owners in [("vocabulary_quiz", [topic, locked_topic]), ("grammar_quiz", lessons)]:
        for owner in owners:
            rows = [Question(source="grammar" if kind == "grammar_quiz" else "vocabulary_quiz",
                             type="multiple_choice", prompt="Private prompt", explanation="Private explanation",
                             payload=quiz.payload("multiple_choice"),
                             topic_id=owner.id if kind == "vocabulary_quiz" else None,
                             grammar_lesson_id=owner.id if kind == "grammar_quiz" else None,
                             purpose="quiz" if kind == "grammar_quiz" else None) for _ in range(10)]
            db.add_all(rows)
            pools[kind, owner.id] = rows
    db.flush()
    expected = {content.a.id: [], content.b.id: []}
    attempts = []
    for user_index, user in enumerate([content.a, content.b]):
        for index in range(14 if user_index == 0 else 12):
            kind = "vocabulary_quiz" if index % 2 == 0 else "grammar_quiz"
            owner_index = int(index % 3 == 0)
            if kind == "vocabulary_quiz":
                owner = [topic, locked_topic][owner_index]
                title = owner.name
            else:
                owner = lessons[owner_index]
                title = owner.title
            timestamp = BASE + timedelta(minutes=min(index, 10), days=user_index)
            score = Decimal("100.0") if user_index else Decimal("66.6") if index == 11 else Decimal(0 if index in [10, 12, 13] else index * 10)
            total = 3 if score == Decimal("66.6") else 6 if score == 0 and kind == "grammar_quiz" else 10
            correct = 2 if score == Decimal("66.6") else int(score * total / 100)
            attempt = QuizAttempt(id=UUID(int=1000 + user_index * 1000 + index), user_id=user.id, kind=kind,
                                  topic_id=owner.id if kind == "vocabulary_quiz" else None,
                                  grammar_lesson_id=owner.id if kind == "grammar_quiz" else None,
                                  total_questions=total, correct_count=correct, score_percent=score, completed_at=timestamp)
            db.add(attempt)
            db.flush()
            # Grammar can omit answers; Vocabulary still records every submitted question.
            sent = correct if kind == "grammar_quiz" else total
            for number, question in enumerate(pools[kind, owner.id][:sent]):
                right = number < correct
                db.add(QuizAnswer(attempt_id=attempt.id, question_id=question.id, is_correct=right,
                                  answer={"type": "multiple_choice", "optionId": "o1" if right else "o2"}))
            expected[user.id].append({
                "id": str(attempt.id), "kind": kind, "title": title,
                "scorePercent": float(score), "correctCount": correct, "totalQuestions": total,
                "completedAt": timestamp.isoformat().replace("+00:00", "Z"),
            })
            attempts.append(attempt)
    db.flush()
    for rows in expected.values():
        rows.sort(key=lambda row: (row["completedAt"], row["id"]), reverse=True)
    return expected, attempts, lessons


@pytest.mark.parametrize("count", [0, 1, 9, 10])
def test_empty_or_short_history_returns_every_attempt_without_padding(db, client, content, count):
    expected = []
    for index in range(count):
        attempt = QuizAttempt(id=UUID(int=100 + index), user_id=content.a.id, kind="vocabulary_quiz",
                              topic_id=content.topics[0][0].id, total_questions=10, correct_count=0,
                              score_percent=Decimal("0.0"), completed_at=BASE + timedelta(seconds=index))
        db.add(attempt)
        expected.append(str(attempt.id))
    db.flush()
    result = get(client, content.a)["recentQuizzes"]
    assert [row["id"] for row in result] == list(reversed(expected))
    assert all(set(row) == KEYS for row in result)


def test_mixed_history_filters_user_before_top_ten_and_keeps_stable_ties(db, client, content, history):
    expected, _attempts, lessons = history
    for user in [content.a, content.b]:
        first = get(client, user)["recentQuizzes"]
        assert first == expected[user.id][:10] and len(first) == 10
        assert get(client, user)["recentQuizzes"] == first
        assert {row["kind"] for row in first} == {"vocabulary_quiz", "grammar_quiz"}
        assert len({row["id"] for row in first}) == 10
    recent = get(client, content.a)["recentQuizzes"]
    assert [row["id"] for row in recent[:4]] == [str(UUID(int=i)) for i in [1013, 1012, 1011, 1010]]
    assert recent[0]["scorePercent"] == 0.0  # Latest attempt is not replaced by a lesson's best score.
    assert {row["title"] for row in recent} == {"Vocabulary first", "Vocabulary locked", "Grammar first", "Grammar locked"}
    assert all(set(row) == KEYS for row in recent)
    assert get_user_level_progress(db, content.a).status_of(content.levels[2].id) == "locked"
    reads.failure(reads.get(client, content.a, lessons[1]), 403, "level-locked")
    assert any(row["title"] == "Grammar locked" for row in recent)
    # Changing selection cannot remove history.
    content.a.selected_level_id = content.levels[1].id
    db.flush()
    assert get(client, content.a)["recentQuizzes"] == recent


def test_blank_partial_and_answer_fanout_keep_attempt_denominators(db, client, content, history):
    recent = get(client, content.a)["recentQuizzes"]
    blank = next(row for row in recent if row["id"] == str(UUID(int=1013)))
    partial = next(row for row in recent if row["id"] == str(UUID(int=1011)))
    assert (blank["totalQuestions"], blank["correctCount"], blank["scorePercent"]) == (6, 0, 0.0)
    assert (partial["totalQuestions"], partial["correctCount"], partial["scorePercent"]) == (3, 2, 66.6)
    blank_rows = db.scalars(select(QuizAnswer).where(QuizAnswer.attempt_id == UUID(blank["id"]))).all()
    partial_rows = db.scalars(select(QuizAnswer).where(QuizAnswer.attempt_id == UUID(partial["id"]))).all()
    assert len(blank_rows) == 0 and len(partial_rows) == 2
    assert len({row["id"] for row in recent}) == len(recent)  # Other attempts have up to ten answers.


def test_timezone_conversion_preserves_microseconds_and_does_not_touch_storage(db, client, content, history):
    expected = history[0][content.a.id][:10]
    db.execute(text("SET LOCAL TIME ZONE 'Asia/Ho_Chi_Minh'"))
    stored = db.scalar(select(QuizAttempt).where(QuizAttempt.id == UUID(expected[0]["id"])))
    db.refresh(stored)
    assert stored.completed_at.utcoffset() == timedelta(hours=7)
    assert get(client, content.a)["recentQuizzes"] == expected
    assert stored.completed_at.utcoffset() == timedelta(hours=7)  # Mapping did not edit the ORM object.


def test_one_limited_outer_join_query_preserves_other_progress_and_stays_batched(db, client, content, history, monkeypatch):
    before = get(client, content.a)
    spy = MagicMock(wraps=get_user_level_progress)
    monkeypatch.setattr("app.services.progress_service.get_user_level_progress", spy)
    with levels.sql_log(db) as small:
        data = get(client, content.a)
    spy.assert_called_once()
    history_reads = [sql for sql in small if "LEFT OUTER JOIN grammar_lessons" in sql]
    assert len(history_reads) == 1
    sql = " ".join(history_reads[0].split())
    assert "LEFT OUTER JOIN topics" in sql and "quiz_answers" not in sql
    assert "ORDER BY quiz_attempts.completed_at DESC, quiz_attempts.id DESC" in sql and "LIMIT" in sql
    assert "quiz_attempts.user_id =" in sql and "quiz_attempts.kind IN" in sql
    assert "GROUP BY" not in sql and "FROM questions" not in sql and "JOIN questions" not in sql
    assert without_history(data) == without_history(before)
    # Grow the past history and parent content, keeping the top ten and all aggregates unchanged.
    lesson = history[2][0]
    db.add_all([QuizAttempt(user_id=content.a.id, kind="grammar_quiz", grammar_lesson_id=lesson.id,
                            total_questions=10, correct_count=0, score_percent=Decimal("0.0"),
                            completed_at=BASE - timedelta(days=i + 1)) for i in range(80)])
    db.flush()
    spy.reset_mock()
    with levels.sql_log(db) as large:
        expanded = get(client, content.a)
    spy.assert_called_once()
    assert expanded == data
    # Seven Level/Topic, two aggregates, one history batch; fresh auth lookup is separate.
    assert len(levels.business_reads_after_auth(small)) == len(levels.business_reads_after_auth(large)) == 10
    db.expunge(content.a)
    with levels.sql_log(db) as cold:
        get(client, content.a)
    assert len(levels.business_reads_after_auth(cold)) == 10
    assert len(cold) == 11


def test_get_with_history_is_select_only_and_preserves_rows_stats_and_star_views(db, client, content, history, monkeypatch):
    first = content.rounds[content.topics[0][0].id][0]
    db.add(UserRoundProgress(user_id=content.a.id, round_id=first.id, status="completed", stars=2, attempts=1))
    content.a.current_streak = 8
    content.a.last_learning_date = BASE.date()
    db.flush()
    before = reads.database_rows(db)
    forbidden = MagicMock(side_effect=AssertionError("GET must not commit or touch streak"))
    monkeypatch.setattr(db, "commit", forbidden)
    monkeypatch.setattr(streak_service, "touch", forbidden)
    with levels.sql_log(db) as queries:
        data = get(client, content.a)
    assert all(sql.lstrip().upper().startswith("SELECT") for sql in queries)
    progress.assert_shared_views(client, content.a, data)
    assert data["totalStars"] == sum(level["stars"] for level in data["levels"]) == 2
    assert data["vocabulary"] == {"learned": 0, "inFlashcard": 0, "learning": 0, "review": 0,
                                  "mastered": 0, "skipped": 0, "dueToday": 0}
    assert data["grammar"] == {"lessonsTotal": 2, "lessonsAttempted": 2, "averageBestScorePercent": 80.0}
    forbidden.assert_not_called()
    assert not db.dirty and not db.new and not db.deleted and reads.database_rows(db) == before


@pytest.mark.parametrize("title", [None, "", " \t"])
def test_legacy_missing_title_is_safe_content_error_not_a_fake_or_dropped_summary(db, client, content, monkeypatch, title):
    # FK RESTRICT prevents missing parents in valid PostgreSQL data. A row double
    # exercises the service boundary without disabling constraints or corrupting DB rows.
    row = {"id": UUID(int=100), "kind": "grammar_quiz", "title": title, "score_percent": Decimal("0.0"),
           "correct_count": 0, "total_questions": 6, "completed_at": BASE}
    monkeypatch.setattr(LearningStatisticsRepository, "recent_quizzes", lambda *_: [row])
    response = client.get("/api/v1/progress", headers=levels.auth(content.a))
    reads.failure(response, 500, "internal-error")
    assert "Quiz history content" not in response.text and "score_percent" not in response.text


def test_actual_submits_append_separate_recent_items_without_regrading(db, client, content, sets, monkeypatch):
    monkeypatch.setattr(grammar_submission_service, "datetime", aggregates.FixedClock)
    monkeypatch.setattr(quiz_submission_service, "datetime", aggregates.FixedClock)
    db.commit()
    lesson = sets.lessons[0]
    blank = reads.success(grammar_submit.post(client, content.a, grammar_submit.submission(lesson, [])))
    partial = reads.success(grammar_submit.post(client, content.a,
                           grammar_submit.submission(lesson, sets.rows[lesson.id, "quiz"][:4])))
    topic = content.topics[0][0]
    rows = [Question(source="vocabulary_quiz", topic_id=topic.id, type="multiple_choice", prompt="Choose",
                     payload=quiz.payload("multiple_choice")) for _ in range(5)]
    db.add_all(rows)
    db.commit()
    body = {"topicId": str(topic.id), "answers": [{"questionId": str(q.id),
            "answer": {"type": "multiple_choice", "optionId": "o1"}} for q in rows]}
    vocabulary = reads.success(client.post("/api/v1/vocabulary/quiz/submit", headers=levels.auth(content.a), json=body))
    feedback = {r["quizAttemptId"]: r for r in [blank, partial, vocabulary]}
    summaries = get(client, content.a)["recentQuizzes"]
    assert {row["id"] for row in summaries} == set(feedback) and len(summaries) == 3
    for row in summaries:
        expected = feedback[row["id"]]
        for field in ["kind", "scorePercent", "correctCount", "totalQuestions", "completedAt"]:
            assert row[field] == expected[field]
    # Reading must use stored snapshots even if a current payload later becomes unusable.
    sets.rows[lesson.id, "quiz"][0].payload = {"private-answer": "not for history"}
    db.commit()
    assert get(client, content.a)["recentQuizzes"] == summaries


def test_openapi_keeps_exact_quiz_summary_shape_and_top_ten_bound():
    schemas = app.openapi()["components"]["schemas"]
    assert set(schemas["QuizSummaryDto"]["properties"]) == set(schemas["QuizSummaryDto"]["required"]) == KEYS
    assert schemas["ProgressDto"]["properties"]["recentQuizzes"]["maxItems"] == 10
