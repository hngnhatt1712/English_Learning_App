"""Grammar list/detail through real auth, D22 and PostgreSQL; never application DB."""
import copy
import os
from datetime import date, datetime, timezone
from decimal import Decimal
from unittest.mock import MagicMock
from uuid import UUID, uuid4

import pytest

if os.environ.get("ELA_RUN_DB_TESTS") != "1":
    pytest.skip("Set ELA_RUN_DB_TESTS=1 for guarded PostgreSQL", allow_module_level=True)

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.database.base import Base
from app.database.session import get_db
from app.main import app
from app.models import (
    GrammarLesson,
    Question,
    QuizAnswer,
    QuizAttempt,
    UserTopicProgress,
)
from app.services import grammar_service
from app.services.level_progress_provider import get_user_level_progress
from tests import test_db_level_progress as levels
from tests.conftest import assert_envelope, assert_error

scratch_engine = levels.scratch_engine
db = levels.db
content = levels.content
PATH = "/api/v1/grammar"
SUMMARY_KEYS = {"id", "levelId", "title", "orderIndex", "bestScorePercent"}
DETAIL_KEYS = {"id", "levelId", "title", "explanation", "example", "practiceQuestionCount",
               "quizQuestionCount", "bestScorePercent"}
PAYLOAD = {"options": [{"id": "right", "text": "goes"}, {"id": "wrong", "text": "go"}],
           "correctOptionId": "right"}


@pytest.fixture
def client(db, monkeypatch):
    monkeypatch.setattr("app.core.jwt._get_secret", lambda: "test-only-" + "grammar" * 8)
    monkeypatch.setitem(app.dependency_overrides, get_db, lambda: db)

    def forbidden_connection(*args, **kwargs):
        pytest.fail("An application database connection was attempted")

    monkeypatch.setattr("app.database.session.engine.connect", forbidden_connection)
    with TestClient(app) as value:
        yield value


def success(response):
    assert response.status_code == 200, response.text
    assert_envelope(response.json())
    return response.json()["data"]


def failure(response, status, kind, field=None, code=None):
    assert response.status_code == status, response.text
    body = response.json()
    assert_error(body, kind, code)
    assert response.headers["X-Request-Id"] == body["error"]["traceId"]
    if field:
        assert any(item["field"] == field for item in body["error"]["errors"])
    return body


def get(client, user, lesson=None, **params):
    path = PATH if lesson is None else f"{PATH}/{lesson.id}"
    return client.get(path, headers=levels.auth(user), params=params)


@pytest.fixture
def catalog(db, content):
    groups = []
    for n, level in enumerate(content.levels):
        rows = [GrammarLesson(
            id=UUID(int=10000 + n * 10 + i), level_id=level.id, title=f"Grammar {n}.{i}",
            explanation=f"## Nội dung {n}.{i}\n\nDùng **Markdown**.\n", example="- She **goes** home. — Cô ấy về nhà.\n",
            order_index=order,
        ) for i, order in enumerate([2, 1, 2])]
        db.add_all(list(reversed(rows)))
        groups.append(rows)
    db.flush()
    # Counts deliberately differ from the seed's 5/10, with other owners nearby.
    for lesson, practice, quiz in [(groups[0][0], 2, 3), (groups[0][1], 0, 1), (groups[1][0], 4, 2)]:
        for purpose, count in [("practice", practice), ("quiz", quiz)]:
            db.add_all([Question(
                source="grammar", grammar_lesson_id=lesson.id, purpose=purpose, type="multiple_choice",
                prompt="Private question", explanation="Private feedback", payload=copy.deepcopy(PAYLOAD),
            ) for _ in range(count)])
    topic = content.topics[0][0]
    db.add_all([
        Question(source="round", activity_id=content.rounds[topic.id][0].id, type="learn_card",
                 prompt="Private Round", payload={"vocabularyId": str(content.words[topic.id][0].id)}),
        Question(source="vocabulary_quiz", topic_id=topic.id, type="multiple_choice",
                 prompt="Private Vocabulary", payload=copy.deepcopy(PAYLOAD)),
    ])
    db.flush()
    return groups


def add_attempt(db, user, score, *, lesson=None, topic=None):
    attempt = QuizAttempt(
        user_id=user.id, kind="grammar_quiz" if lesson else "vocabulary_quiz",
        grammar_lesson_id=lesson.id if lesson else None, topic_id=topic.id if topic else None,
        total_questions=10, correct_count=score // 10, score_percent=Decimal(score),
        completed_at=datetime(2026, 11, 30, 1, 0, tzinfo=timezone.utc),
    )
    db.add(attempt)
    db.flush()
    return attempt


@pytest.fixture
def history(db, content, catalog):
    for score in [50, 80, 70]:
        attempt = add_attempt(db, content.a, score, lesson=catalog[0][0])
    add_attempt(db, content.a, 60, lesson=catalog[0][1])
    add_attempt(db, content.b, 100, lesson=catalog[0][0])
    add_attempt(db, content.a, 100, topic=content.topics[0][0])
    # Quiz history alone is not a new D22 unlock source.
    add_attempt(db, content.a, 100, lesson=catalog[2][0])
    q = db.scalar(select(Question).where(Question.grammar_lesson_id == catalog[0][0].id, Question.purpose == "quiz"))
    db.add(QuizAnswer(attempt_id=attempt.id, question_id=q.id, is_correct=True,
                      answer={"type": "multiple_choice", "optionId": "right"}))
    db.flush()


@pytest.mark.parametrize("detail", [False, True])
@pytest.mark.parametrize("authorization", [None, "Bearer invalid-token"])
def test_authentication_required(client, content, catalog, detail, authorization):
    path = f"{PATH}/{catalog[0][0].id}" if detail else PATH
    headers = {} if authorization is None else {"Authorization": authorization}
    failure(client.get(path, headers=headers), 401, "unauthorized")


def test_default_page_filters_locked_levels_before_total_and_pagination(client, content, catalog):
    data = success(get(client, content.a))
    expected = sorted(catalog[0], key=lambda lesson: (lesson.order_index, lesson.id))
    assert set(data) == {"items", "total", "page", "limit", "totalPages"}
    assert (data["total"], data["page"], data["limit"], data["totalPages"]) == (3, 1, 20, 1)
    assert [item["id"] for item in data["items"]] == [str(row.id) for row in expected]
    assert all(set(item) == SUMMARY_KEYS and item["bestScorePercent"] is None for item in data["items"])
    seen = []
    for page in range(1, 4):
        result = success(get(client, content.a, page=page, limit=1))
        assert (result["total"], result["totalPages"]) == (3, 3)
        seen.extend(item["id"] for item in result["items"])
    assert seen == [str(row.id) for row in expected]
    beyond = success(get(client, content.a, page=4, limit=1))
    assert beyond["items"] == [] and beyond["total"] == 3


def test_explicit_open_level_and_no_selection_keep_stable_cross_level_order(db, client, content, catalog):
    content.a.selected_level_id = None
    db.flush()
    all_items = success(get(client, content.a))["items"]
    expected = [row for group in catalog for row in sorted(group, key=lambda item: (item.order_index, item.id))]
    assert [row["id"] for row in all_items] == [str(row.id) for row in expected]
    result = success(get(client, content.a, levelId=str(content.levels[1].id), limit=1))
    assert result["total"] == 3 and result["totalPages"] == 3
    assert result["items"][0]["levelId"] == str(content.levels[1].id)
    for group in catalog:
        assert success(get(client, content.a, group[0]))["levelId"] == str(group[0].level_id)


def test_locked_and_missing_resources_do_not_leak_content(client, content, catalog):
    failure(get(client, content.a, levelId=str(content.levels[1].id)), 403, "level-locked")
    response = get(client, content.a, catalog[1][0])
    failure(response, 403, "level-locked")
    assert catalog[1][0].explanation not in response.text and "correctOptionId" not in response.text
    failure(get(client, content.a, levelId=str(uuid4())), 404, "not-found")
    failure(client.get(f"{PATH}/{uuid4()}", headers=levels.auth(content.a)), 404, "not-found")


@pytest.mark.parametrize("params,field,code", [
    ({"levelId": "bad-id"}, "levelId", "INVALID_FORMAT"),
    ({"levelId": ""}, "levelId", "INVALID_FORMAT"),
    ({"page": 0}, "page", "MIN_VALUE"), ({"page": -1}, "page", "MIN_VALUE"),
    ({"page": "one"}, "page", "INVALID_FORMAT"),
    ({"limit": 0}, "limit", "MIN_VALUE"), ({"limit": 101}, "limit", "MAX_VALUE"),
    ({"limit": "many"}, "limit", "INVALID_FORMAT"),
])
def test_query_validation_envelope(client, content, params, field, code):
    failure(get(client, content.a, **params), 422, "validation-error", field, code)


def test_path_uuid_validation(client, content):
    failure(client.get(f"{PATH}/not-a-uuid", headers=levels.auth(content.a)),
            422, "validation-error", "grammarLessonId", "INVALID_FORMAT")


def test_empty_grammar_list_uses_common_pagination(client, content):
    for query in [{}, {"levelId": str(content.levels[0].id)}]:
        assert success(get(client, content.a, **query)) == {
            "items": [], "total": 0, "page": 1, "limit": 20, "totalPages": 0,
        }


def test_detail_returns_exact_markdown_and_actual_counts_without_questions(client, content, catalog):
    lesson = catalog[0][0]
    result = success(get(client, content.a, lesson))
    assert set(result) == DETAIL_KEYS
    assert result == {
        "id": str(lesson.id), "levelId": str(lesson.level_id), "title": lesson.title,
        "explanation": lesson.explanation, "example": lesson.example,
        "practiceQuestionCount": 2, "quizQuestionCount": 3, "bestScorePercent": None,
    }
    serialized = str(result)
    for secret in ["payload", "correctOptionId", "acceptedAnswers", "Private question", "Private feedback"]:
        assert secret not in serialized


def test_detail_counts_zero_without_deciding_empty_quiz_or_submit_policy(client, content, catalog):
    for lesson, counts in [(catalog[0][1], (0, 1)), (catalog[0][2], (0, 0))]:
        result = success(get(client, content.a, lesson))
        assert (result["practiceQuestionCount"], result["quizQuestionCount"]) == counts
    # No assertion about GET /quiz or submit: those routes and O14 policy are outside this task.


def test_best_scores_are_user_lesson_and_kind_scoped(client, content, catalog, history):
    for user, expected in [(content.a, 80.0), (content.b, 100.0)]:
        listed = {row["id"]: row for row in success(get(client, user))["items"]}
        assert listed[str(catalog[0][0].id)]["bestScorePercent"] == expected
        assert success(get(client, user, catalog[0][0]))["bestScorePercent"] == expected
        assert listed[str(catalog[0][2].id)]["bestScorePercent"] is None
        assert success(get(client, user, catalog[0][2]))["bestScorePercent"] is None
    assert success(get(client, content.a, catalog[0][1]))["bestScorePercent"] == 60.0
    assert success(get(client, content.b, catalog[0][1]))["bestScorePercent"] is None
    failure(get(client, content.a, catalog[2][0]), 403, "level-locked")


def test_zero_score_is_not_null(db, client, content, catalog):
    add_attempt(db, content.a, 0, lesson=catalog[0][0])
    assert success(get(client, content.a, catalog[0][0]))["bestScorePercent"] == 0.0
    listed = success(get(client, content.a))["items"]
    assert next(row for row in listed if row["id"] == str(catalog[0][0].id))["bestScorePercent"] == 0.0


def test_fractional_history_score_is_returned_without_regrading(db, client, content, catalog):
    attempt = add_attempt(db, content.a, 60, lesson=catalog[0][0])
    attempt.total_questions = 3
    attempt.correct_count = 2
    attempt.score_percent = Decimal("66.6")
    db.flush()
    assert success(get(client, content.a, catalog[0][0]))["bestScorePercent"] == 66.6
    listed = success(get(client, content.a))["items"]
    assert next(row for row in listed if row["id"] == str(catalog[0][0].id))["bestScorePercent"] == 66.6


def test_selected_higher_level_is_accessible_without_opening_middle_level(db, client, content, catalog):
    content.a.selected_level_id = content.levels[2].id
    db.flush()
    assert {item["levelId"] for item in success(get(client, content.a))["items"]} == {
        str(content.levels[n].id) for n in [0, 2]
    }
    assert success(get(client, content.a, catalog[2][0]))["id"] == str(catalog[2][0].id)
    failure(get(client, content.a, levelId=str(content.levels[1].id)), 403, "level-locked")


@pytest.mark.parametrize("source", ["round", "vocabulary", "topic"])
def test_d22_keeps_old_level_after_selection_change_without_unlocking_middle(db, client, content, catalog, source):
    content.a.selected_level_id = content.levels[2].id
    content.progress(db, source, content.a, 3)
    content.a.selected_level_id = content.levels[0].id
    db.flush()
    rows = success(get(client, content.a))["items"]
    assert {row["levelId"] for row in rows} == {str(content.levels[n].id) for n in (0, 2)}
    assert success(get(client, content.a, catalog[2][0]))["id"] == str(catalog[2][0].id)
    assert success(get(client, content.a, levelId=str(content.levels[2].id)))["total"] == 3
    failure(get(client, content.a, catalog[1][0]), 403, "level-locked")
    # Other users' progress does not grant access.
    failure(get(client, content.b, catalog[2][0]), 403, "level-locked")


def test_completed_level_and_next_level_are_accessible(db, client, content, catalog):
    for topic in content.topics[1]:
        db.add(UserTopicProgress(user_id=content.a.id, topic_id=topic.id, status="completed", stars=10))
    db.flush()
    assert success(get(client, content.a))["total"] == 9
    for n in [1, 2]:
        assert success(get(client, content.a, catalog[n][0]))["levelId"] == str(content.levels[n].id)


@pytest.mark.parametrize("detail", [False, True])
def test_one_snapshot_and_fixed_query_count_as_lessons_grow(db, client, content, catalog, history, monkeypatch, detail):
    spy = MagicMock(wraps=get_user_level_progress)
    monkeypatch.setattr(grammar_service, "get_user_level_progress", spy)
    lesson = catalog[0][0] if detail else None
    with levels.sql_log(db) as small:
        success(get(client, content.a, lesson, limit=100) if not detail else get(client, content.a, lesson))
    spy.assert_called_once()
    for i in range(80):
        db.add(GrammarLesson(level_id=content.levels[0].id, title=f"Extra {i}", order_index=3 + i,
                             explanation="Markdown", example="Example"))
    db.flush()
    spy.reset_mock()
    with levels.sql_log(db) as large:
        success(get(client, content.a, lesson, limit=100) if not detail else get(client, content.a, lesson))
    spy.assert_called_once()
    # Four D22 reads plus three Grammar reads. No arbitrary query budget or per-row fetches.
    assert len(levels.business_reads_after_auth(small)) == len(levels.business_reads_after_auth(large)) == 7
    assert all(statement.lstrip().upper().startswith("SELECT") for statement in large)
    db.expunge(content.a)
    with levels.sql_log(db) as cold:
        success(get(client, content.a, lesson))
    assert len(levels.business_reads_after_auth(cold)) == 7
    assert len(cold) == 8  # Seven business reads plus one fresh User/av lookup, warm or cold.


def database_rows(db):
    return {table.name: copy.deepcopy(db.execute(select(table).order_by(*table.primary_key)).mappings().all())
            for table in Base.metadata.sorted_tables}


def test_gets_do_not_write_or_change_any_existing_rows(db, client, content, catalog, history):
    content.a.current_streak = 7
    content.a.last_learning_date = date(2026, 11, 28)
    db.flush()
    before = database_rows(db)
    with levels.sql_log(db) as statements:
        success(get(client, content.a))
        success(get(client, content.a, catalog[0][0]))
        failure(get(client, content.a, catalog[1][0]), 403, "level-locked")
    assert all(statement.lstrip().upper().startswith("SELECT") for statement in statements)
    assert database_rows(db) == before


def test_grammar_question_check_uses_level_permission(client, content, catalog, db):
    q = db.scalar(select(Question).where(Question.grammar_lesson_id == catalog[0][0].id))
    response = client.post(f"/api/v1/questions/{q.id}/check", headers=levels.auth(content.a),
                           json={"answer": {"type": "multiple_choice", "optionId": "right"}})
    assert success(response)["isCorrect"] is True
    locked = db.scalar(select(Question).where(Question.grammar_lesson_id == catalog[1][0].id))
    response = client.post(f"/api/v1/questions/{locked.id}/check", headers=levels.auth(content.a),
                           json={"answer": {"type": "multiple_choice", "optionId": "right"}})
    failure(response, 403, "level-locked")
    assert "correctAnswer" not in response.text
