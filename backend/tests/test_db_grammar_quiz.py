"""Fixed Grammar question sets through real auth/D22 and isolated PostgreSQL."""
import copy
import os
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import pytest

if os.environ.get("ELA_RUN_DB_TESTS") != "1":
    pytest.skip("Set ELA_RUN_DB_TESTS=1 for guarded PostgreSQL", allow_module_level=True)

from app.models import GrammarLesson, Question, UserTopicProgress
from app.repositories.grammar_repository import GrammarRepository
from app.services import grammar_service
from app.services.level_progress_provider import get_user_level_progress
from tests import test_db_grammar_api as reads
from tests import test_db_level_progress as levels

scratch_engine = reads.scratch_engine
db = reads.db
content = reads.content
client = reads.client
TYPES = ("multiple_choice", "sentence_correction", "sentence_completion", "fill_blank")


def payload(kind, bank=True):
    if kind == "fill_blank":
        return {"sentence": "She ___ every day.", "wordBank": ["walks", "walk"] if bank else None,
                "acceptedAnswers": ["walks"]}
    result = {"options": [{"id": "o1", "text": "walks"}, {"id": "o2", "text": "walk"}],
              "correctOptionId": "o1"}
    if kind == "sentence_completion":
        result["sentence"] = "She ___ every day."
    return result


@pytest.fixture
def sets(db, content):
    lessons = [GrammarLesson(id=uuid4(), level_id=content.levels[n].id, title=f"Set {i}",
                             explanation="Lesson Markdown", example="Example Markdown", order_index=i + 1)
               for i, n in enumerate([0, 0, 2])]
    db.add_all(lessons)
    db.flush()
    rows = {}
    for lesson, practice, quiz in [(lessons[0], 4, 6), (lessons[1], 1, 2), (lessons[2], 4, 4)]:
        for purpose, count in [("practice", practice), ("quiz", quiz)]:
            group = [Question(
                id=uuid4(), grammar_lesson_id=lesson.id, source="grammar", purpose=purpose,
                type=TYPES[i % 4], prompt="Complete the sentence." if i % 4 != 1 else "She walk every day.",
                payload=payload(TYPES[i % 4], bank=purpose == "practice"),
                explanation="Private answer explanation", image_url=None, audio_url=None,
            ) for i in range(count)]
            rows[lesson.id, purpose] = group
            db.add_all(group)
    topic = content.topics[0][0]
    db.add_all([
        Question(source="round", activity_id=content.rounds[topic.id][0].id, type="learn_card",
                 prompt="Round only", payload={"vocabularyId": str(content.words[topic.id][0].id)}),
        Question(source="vocabulary_quiz", topic_id=topic.id, type="multiple_choice",
                 prompt="Vocabulary only", payload=payload("multiple_choice")),
    ])
    db.flush()
    return SimpleNamespace(lessons=lessons, rows=rows)


def get(client, user, lesson_id, **params):
    return client.get(f"/api/v1/grammar/{lesson_id}/quiz", headers=levels.auth(user), params=params)


def assert_public(value):
    if isinstance(value, dict):
        for key, child in value.items():
            assert not key.startswith(("correct", "accepted"))
            assert key not in {"payload", "isCorrect", "explanation", "quizAttempts", "quizAnswers"}
            assert_public(child)
    elif isinstance(value, list):
        for child in value:
            assert_public(child)


@pytest.mark.parametrize("authorization", [None, "Bearer invalid-token"])
def test_authentication_required(client, sets, authorization):
    headers = {} if authorization is None else {"Authorization": authorization}
    response = client.get(f"/api/v1/grammar/{sets.lessons[0].id}/quiz", headers=headers)
    reads.failure(response, 401, "unauthorized")


def test_path_uuid_and_missing_lesson(client, content):
    reads.failure(get(client, content.a, "invalid"), 422, "validation-error", "grammarLessonId", "INVALID_FORMAT")
    reads.failure(get(client, content.a, uuid4()), 404, "not-found")


@pytest.mark.parametrize("mode", ["", "Practice", "review", "learn", "QUIZ"])
def test_invalid_mode_uses_validation_envelope(client, content, sets, mode):
    reads.failure(get(client, content.a, sets.lessons[0].id, mode=mode),
                  422, "validation-error", "mode", "INVALID_ENUM")


@pytest.mark.parametrize("mode,size", [("practice", 4), ("quiz", 6)])
def test_fixed_set_filters_and_matches_detail_without_hardcoded_seed_count(client, content, sets, mode, size):
    lesson = sets.lessons[0]
    expected = {str(row.id) for row in sets.rows[lesson.id, mode]}
    all_ids = []
    for _ in range(4):
        data = reads.success(get(client, content.a, lesson.id, mode=mode))
        assert set(data) == {"grammarLessonId", "mode", "totalQuestions", "questions"}
        assert data["grammarLessonId"] == str(lesson.id) and data["mode"] == mode
        assert data["totalQuestions"] == len(data["questions"]) == size
        ids = [question["id"] for question in data["questions"]]
        assert len(ids) == len(set(ids)) and set(ids) == expected
        assert [question["order"] for question in data["questions"]] == list(range(1, size + 1))
        assert_public(data)
        all_ids.append(set(ids))
    assert all(ids == expected for ids in all_ids)
    detail = reads.success(reads.get(client, content.a, lesson))
    assert detail[mode + "QuestionCount"] == size
    other_ids = {str(row.id) for row in sets.rows[lesson.id, "quiz" if mode == "practice" else "practice"]}
    assert not expected.intersection(other_ids)


def test_default_mode_returns_entire_quiz_set_and_other_lesson_stays_separate(client, content, sets):
    first, other = sets.lessons[:2]
    default = reads.success(get(client, content.a, first.id))
    assert default["mode"] == "quiz"
    assert {row["id"] for row in default["questions"]} == {str(row.id) for row in sets.rows[first.id, "quiz"]}
    for mode in ["practice", "quiz"]:
        result = reads.success(get(client, content.a, other.id, mode=mode))
        assert {row["id"] for row in result["questions"]} == {str(row.id) for row in sets.rows[other.id, mode]}


@pytest.mark.parametrize("existing", [None, "practice", "quiz"])
def test_empty_set_returns_metadata_after_access_checks_per_user_decision(db, client, content, existing):
    lesson = GrammarLesson(level_id=content.levels[0].id, title="Empty or partial", explanation="Markdown",
                           example="Example", order_index=20)
    db.add(lesson)
    db.flush()
    if existing:
        db.add(Question(grammar_lesson_id=lesson.id, source="grammar", purpose=existing,
                        type="multiple_choice", prompt="Choose.", payload=payload("multiple_choice")))
        db.flush()
    detail = reads.success(reads.get(client, content.a, lesson))
    for mode in ["practice", "quiz"]:
        result = reads.success(get(client, content.a, lesson.id, mode=mode))
        count = int(existing == mode)
        assert result["totalQuestions"] == len(result["questions"]) == detail[mode + "QuestionCount"] == count
        if not count:
            assert result == {"grammarLessonId": str(lesson.id), "mode": mode, "totalQuestions": 0, "questions": []}
    assert reads.success(get(client, content.a, lesson.id))["totalQuestions"] == int(existing == "quiz")
    lesson.level_id = content.levels[2].id
    db.flush()
    reads.failure(get(client, content.a, lesson.id), 403, "level-locked")


@pytest.mark.parametrize("mode", ["practice", "quiz"])
def test_public_json_for_four_types_and_shuffle_preserve_ids_text_and_payload(db, client, content, sets, mode, monkeypatch):
    monkeypatch.setattr("app.services.grammar_service.random.shuffle", lambda items: items.reverse())
    lesson = sets.lessons[0]
    originals = {str(row.id): copy.deepcopy(row.payload) for row in sets.rows[lesson.id, mode]}
    data = reads.success(get(client, content.a, lesson.id, mode=mode))
    assert {q["type"] for q in data["questions"]} == set(TYPES)
    assert_public(data)
    for q in data["questions"]:
        common = {"id", "order", "type", "prompt", "imageUrl", "audioUrl"}
        specific = {"sentence", "wordBank"} if q["type"] == "fill_blank" else {"options"}
        if q["type"] == "sentence_completion":
            specific.add("sentence")
        assert set(q) == common | specific
        assert q["imageUrl"] is None and q["audioUrl"] is None
        original = originals[q["id"]]
        if "options" in q:
            assert q["options"] == list(reversed(original["options"]))
        if "sentence" in q:
            assert q["sentence"] == original["sentence"]
        if q["type"] == "fill_blank":
            assert q["wordBank"] == original["wordBank"]
    db.expire_all()
    assert {str(row.id): row.payload for row in sets.rows[lesson.id, mode]} == originals


def test_locked_or_missing_lesson_is_rejected_before_loading_questions(client, content, sets, monkeypatch):
    query = MagicMock(side_effect=AssertionError("Questions must not be loaded"))
    monkeypatch.setattr(GrammarRepository, "get_questions", query)
    for mode in ["practice", "quiz"]:
        reads.failure(get(client, content.a, sets.lessons[2].id, mode=mode), 403, "level-locked")
    reads.failure(get(client, content.a, uuid4()), 404, "not-found")
    query.assert_not_called()


@pytest.mark.parametrize("source", ["round", "vocabulary", "topic"])
def test_d22_rights_after_reselection_match_detail_and_are_user_scoped(db, client, content, sets, source):
    lesson = sets.lessons[2]
    content.a.selected_level_id = content.levels[2].id
    content.progress(db, source, content.a, 3)
    content.a.selected_level_id = content.levels[0].id
    db.flush()
    assert reads.success(reads.get(client, content.a, lesson))["id"] == str(lesson.id)
    assert reads.success(get(client, content.a, lesson.id))["totalQuestions"] == 4
    reads.failure(get(client, content.b, lesson.id), 403, "level-locked")


def test_completed_level_and_no_selected_level_can_read_sets(db, client, content, sets):
    for topic in content.topics[2]:
        db.add(UserTopicProgress(user_id=content.a.id, topic_id=topic.id, status="completed", stars=10))
    db.flush()
    assert reads.success(get(client, content.a, sets.lessons[2].id))["totalQuestions"] == 4
    content.b.selected_level_id = None
    db.flush()
    assert reads.success(get(client, content.b, sets.lessons[2].id))["totalQuestions"] == 4


@pytest.mark.parametrize("bad_type", ["learn_card", "picture_choice", "matching", "translate", "sentence_order"])
def test_unsupported_grammar_type_is_server_error_not_silently_dropped(db, client, content, sets, bad_type):
    bad = sets.rows[sets.lessons[0].id, "quiz"][0]
    bad.type = bad_type
    db.flush()
    response = get(client, content.a, sets.lessons[0].id)
    reads.failure(response, 500, "internal-error")
    assert "Private answer explanation" not in response.text and "correctOptionId" not in response.text
    # The unrelated purpose remains readable; no global question pool is inspected.
    assert reads.success(get(client, content.a, sets.lessons[0].id, mode="practice"))["totalQuestions"] == 4


def test_invalid_payload_reports_safe_server_error_without_shrinking_set(db, client, content, sets):
    bad = sets.rows[sets.lessons[0].id, "quiz"][0]
    bad.payload = {"options": [], "correctOptionId": "private-server-answer"}
    db.flush()
    response = get(client, content.a, sets.lessons[0].id)
    reads.failure(response, 500, "internal-error")
    for private in ["private-server-answer", "payload", "correctOptionId", "options", "acceptedAnswers"]:
        assert private not in response.text


def test_mapping_uses_one_snapshot_and_no_n_plus_one_as_questions_grow(db, client, content, sets, monkeypatch):
    lesson = sets.lessons[0]
    spy = MagicMock(wraps=get_user_level_progress)
    monkeypatch.setattr(grammar_service, "get_user_level_progress", spy)
    with levels.sql_log(db) as small:
        assert reads.success(get(client, content.a, lesson.id))["totalQuestions"] == 6
    spy.assert_called_once()
    db.add_all([Question(grammar_lesson_id=lesson.id, source="grammar", purpose="quiz", type="multiple_choice",
                         prompt="Choose.", explanation="Feedback", payload=payload("multiple_choice")) for _ in range(80)])
    db.flush()
    spy.reset_mock()
    with levels.sql_log(db) as large:
        assert reads.success(get(client, content.a, lesson.id))["totalQuestions"] == 86
    spy.assert_called_once()
    assert len(levels.business_reads_after_auth(small)) == len(levels.business_reads_after_auth(large)) == 6
    assert all(statement.lstrip().upper().startswith("SELECT") for statement in large)
    db.expunge(content.a)
    with levels.sql_log(db) as cold:
        reads.success(get(client, content.a, lesson.id))
    assert len(levels.business_reads_after_auth(cold)) == 6
    assert len(cold) == 7  # Lesson, D22 and question set + one fresh User/av lookup.


def test_get_preserves_all_database_rows_and_check_uses_level_permission(db, client, content, sets):
    before = reads.database_rows(db)
    with levels.sql_log(db) as statements:
        for mode in ["practice", "quiz"]:
            reads.success(get(client, content.a, sets.lessons[0].id, mode=mode))
    assert all(statement.lstrip().upper().startswith("SELECT") for statement in statements)
    assert reads.database_rows(db) == before
    q = sets.rows[sets.lessons[0].id, "practice"][0]
    response = client.post(f"/api/v1/questions/{q.id}/check", headers=levels.auth(content.a),
                           json={"answer": {"type": "multiple_choice", "optionId": "o1"}})
    assert reads.success(response)["isCorrect"] is True
    q = sets.rows[sets.lessons[2].id, "practice"][0]
    response = client.post(f"/api/v1/questions/{q.id}/check", headers=levels.auth(content.a),
                           json={"answer": {"type": "multiple_choice", "optionId": "o1"}})
    reads.failure(response, 403, "level-locked")
    assert "correctAnswer" not in response.text
