"""Matching check, submit and scoring-unit totals on isolated PostgreSQL."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import date, timedelta
from decimal import Decimal
from threading import Barrier
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Activity, Question, User, UserRoundProgress
from app.repositories.round_repository import RoundRepository
from app.repositories.vocabulary_repository import VocabularyRepository
from app.schemas.round import SubmitRoundRequest
from app.services import lesson_service, round_service, streak_service
from app.services.level_progress_provider import get_user_level_progress
from app.services.round_content import scoring_units, stored_payload
from tests import test_db_round4_api as round4_api
from tests import test_db_round_api as round_api
from tests.test_round_schemas import assert_no_answers

scratch_engine = round_api.scratch_engine
db = round_api.db
client = round_api.client
content = round_api.content


def matching_question(round_id: UUID, size: int = 5) -> Question:
    return Question(
        id=uuid4(), source="round", type="matching", activity_id=round_id,
        prompt="Match the words.", explanation="Private matching feedback",
        payload={
            "left": [{"id": f"l{i}", "text": f"Word {i}"} for i in range(1, size + 1)],
            "right": [{"id": f"r{i}", "imageUrl": f"media/images/item{i}.png"} for i in range(1, size + 1)],
            "correctPairs": [{"leftId": f"l{i}", "rightId": f"r{size + 1 - i}"} for i in range(1, size + 1)],
        },
    )


def open_matching(db: Session, data: round_api.Content) -> Question:
    db.add(UserRoundProgress(user_id=data.a.id, round_id=data.rounds[1].id,
                             status="completed", stars=3, attempts=1))
    question = matching_question(data.rounds[2].id)
    db.add(question)
    db.commit()
    return question


def test_query_counts_as_matching_questions_and_lesson_rounds_grow(db, content):
    data = content
    open_matching(db, data)
    # Start with three activities in the measured lesson, then add the last two.
    for activity in data.rounds[3:]:
        db.delete(activity)
    db.flush()

    def measure():
        with round_api.sql_log(db) as statements:
            round_service.get_round(db, data.a, data.rounds[2].id)
        round_count = len(statements)
        with round_api.sql_log(db) as statements:
            lesson_service.get_lesson_detail(db, data.a.id, data.lesson.id)
        return round_count, len(statements)

    before = measure()
    db.add_all(matching_question(data.rounds[2].id) for _ in range(9))
    for number, kind in [(4, "application"), (5, "review")]:
        db.add(Activity(lesson_id=data.lesson.id, round_number=number, round_type=kind, title=kind))
    db.flush()
    after = measure()
    print(f"Matching GET Round/Lesson query counts: {before} to {after}")
    assert before == after == (10, 12)


def test_check_returns_only_pair_feedback_without_writes(db, content, client):
    question = open_matching(db, content)
    before = round_api.persisted_state(db, content)
    path = f"/api/v1/questions/{question.id}/check"
    for right_id, expected in [("r5", True), ("r1", False), ("r5", True), ("r1", False)]:
        with round_api.sql_log(db) as statements:
            response = client.post(path, headers=round_api.headers(content.a), json={
                "answer": {"type": "matching", "leftId": "l1", "rightId": right_id},
            })
        assert round_api.success(response) == {
            "questionId": str(question.id), "isCorrect": expected, "correctAnswer": None, "explanation": None,
        }
        assert statements and all(stmt.lstrip().upper().startswith("SELECT") for stmt in statements)
    assert round_api.persisted_state(db, content) == before


@pytest.mark.parametrize("answer,field", [
    ({"type": "fill_blank", "text": "word"}, "answer.type"),
    ({"type": "matching", "leftId": "r5", "rightId": "r1"}, "answer.leftId"),
    ({"type": "matching", "leftId": "l1", "rightId": "l2"}, "answer.rightId"),
    ({"type": "matching", "leftId": "l1"}, None),
    ({"type": "matching", "rightId": "r1"}, None),
    ({"type": "matching", "pairs": [{"leftId": "l1", "rightId": "r1"}], "attempts": []}, None),
])
def test_matching_check_rejects_invalid_answers(db, content, client, answer, field):
    question = open_matching(db, content)
    response = client.post(f"/api/v1/questions/{question.id}/check", headers=round_api.headers(content.a),
                           json={"answer": answer})
    round_api.error(response, 422, "validation-error", field)


def test_locked_matching_check_uses_current_users_progress(db, content, client):
    question = open_matching(db, content)
    response = client.post(f"/api/v1/questions/{question.id}/check", headers=round_api.headers(content.b),
                           json={"answer": {"type": "matching", "leftId": "l1", "rightId": "r5"}})
    round_api.error(response, 403, "round-locked")


@pytest.mark.parametrize("mixed", [False, True])
def test_get_totals_match_python_and_sql_with_public_content_only(db, content, client, monkeypatch, mixed):
    first = open_matching(db, content)
    round_id = content.rounds[2].id
    second = matching_question(round_id)
    second.payload["left"][0]["imageUrl"] = "media/images/first.png"
    second.payload["right"][0] = {"id": "r1", "text": "First"}
    db.add(second)
    questions = [first, second]
    if mixed:
        extra = Question(activity_id=round_id, source="round", type="fill_blank", prompt="Complete the phrase.",
                         payload={"sentence": "Good ___.", "acceptedAnswers": ["morning"], "wordBank": None})
        db.add(extra)
        questions.append(extra)
    db.commit()
    before = deepcopy(second.payload)
    monkeypatch.setattr("app.services.round_content.random.shuffle", lambda items: items.reverse())
    monkeypatch.setattr("app.core.config.settings.MEDIA_BASE_URL", "https://cdn.example.test/static/")
    auth = round_api.headers(content.a)
    detail = round_api.success(client.get(f"/api/v1/rounds/{round_id}", headers=auth))
    lesson = round_api.success(client.get(f"/api/v1/lessons/{content.lesson.id}", headers=auth))
    metadata = next(item for item in lesson["rounds"] if item["id"] == str(round_id))
    expected = 11 if mixed else 10
    assert sum(scoring_units(stored_payload(q)) for q in questions) == expected
    assert RoundRepository(db).scoring_unit_counts([round_id]) == {round_id: expected}
    assert metadata["totalQuestions"] == detail["totalQuestions"] == expected
    assert len(detail["questions"]) == len(questions)
    assert_no_answers(detail)
    public = next(q for q in detail["questions"] if q["id"] == str(second.id))
    assert [item["id"] for item in public["left"]] == [item["id"] for item in before["left"]]
    assert [item["id"] for item in public["right"]] == [item["id"] for item in reversed(before["right"])]
    assert public["left"][0]["imageUrl"] == "https://cdn.example.test/static/media/images/first.png"
    assert public["left"][1]["imageUrl"] is None
    assert public["right"][0]["imageUrl"] == "https://cdn.example.test/static/media/images/item5.png"
    assert public["right"][-1]["imageUrl"] is None
    assert second.payload == before
    db.refresh(second)
    assert second.payload == before


@pytest.mark.parametrize("bad", [{}, {"left": None}, {"left": "hidden value"}, {"left": {}}, {"left": []}])
def test_invalid_matching_left_invalidates_whole_round_total(db, content, client, bad):
    valid = open_matching(db, content)
    broken = matching_question(content.rounds[2].id)
    broken.payload = {**{k: v for k, v in valid.payload.items() if k != "left"}, **bad}
    db.add(broken)
    db.commit()
    for path in [f"/api/v1/lessons/{content.lesson.id}", f"/api/v1/rounds/{content.rounds[2].id}"]:
        response = client.get(path, headers=round_api.headers(content.a))
        envelope = round_api.error(response, 500, "internal-error")
        assert envelope["error"]["detail"] == "Learning content is unavailable"
        assert "correctPairs" not in response.text and "hidden value" not in response.text


@pytest.mark.parametrize("round_number", [2, 3])
def test_submit_rejects_mixed_content_even_when_omitted(db, content, client, round_number):
    round_api.complete_first(db, content)
    match = open_matching(db, content)
    activity = content.rounds[round_number - 1]
    match.activity_id = activity.id
    choice = Question(source="round", activity_id=activity.id, type="multiple_choice", prompt="Choose.",
                      payload=content.choices[0].payload)
    db.add(choice)
    db.commit()
    before = round_api.persisted_state(db, content)
    for answers in [
        [{"questionId": str(match.id), "answer": {"type": "matching", "pairs": match.payload["correctPairs"]}}],
        [{"questionId": str(choice.id), "answer": {"type": "multiple_choice", "optionId": "a"}}],
        [],
    ]:
        response = client.post(f"/api/v1/rounds/{activity.id}/submit", headers=round_api.headers(content.a),
                               json={"answers": answers})
        round_api.error(response, 500, "internal-error")
        assert round_api.persisted_state(db, content) == before


def pass_first_two_rounds(client, content):
    auth = round_api.headers(content.a)
    for index in range(len(content.words)):
        round_api.success(round_api.action(client, content, "skip", index))
    first = round_api.success(client.post(f"/api/v1/rounds/{content.rounds[0].id}/submit",
                                          headers=auth, json={"answers": []}))
    assert first["unlocks"]["nextRoundId"] == str(content.rounds[1].id)
    lesson = round_api.success(client.get(f"/api/v1/lessons/{content.lesson.id}", headers=auth))
    assert [r["status"] for r in lesson["rounds"][:3]] == ["completed", "unlocked", "locked"]
    result = round_api.success(client.post(f"/api/v1/rounds/{content.rounds[1].id}/submit",
                                           headers=auth, json=round_api.answers(content)))
    assert result["unlocks"]["nextRoundId"] == str(content.rounds[2].id)
    lesson = round_api.success(client.get(f"/api/v1/lessons/{content.lesson.id}", headers=auth))
    assert [r["status"] for r in lesson["rounds"][:4]] == ["completed", "completed", "unlocked", "locked"]


@pytest.fixture
def matching_round(db, content, client):
    questions = [matching_question(content.rounds[2].id) for _ in range(2)]
    db.add_all(questions)
    db.commit()
    pass_first_two_rounds(client, content)
    return questions


def matching_entry(question):
    return {"questionId": str(question.id),
            "answer": {"type": "matching", "pairs": deepcopy(question.payload["correctPairs"])}}


def assert_pair_feedback(result, question, flags):
    assert result == {
        "questionId": str(question.id), "isCorrect": all(flags), "correctAnswer": None, "explanation": None,
        "pairResults": [{"leftId": item["id"], "isCorrect": flag}
                        for item, flag in zip(question.payload["left"], flags, strict=True)],
    }


def test_first_attempt_per_left_fallback_and_omissions(db, content, client, matching_round):
    first, second = matching_round
    originals = [deepcopy(q.payload) for q in matching_round]
    entry = matching_entry(first)
    pairs = entry["answer"]["pairs"]
    # Swap two valid final partners; neither left item has an attempt.
    pairs[3]["rightId"], pairs[4]["rightId"] = pairs[4]["rightId"], pairs[3]["rightId"]
    entry["answer"]["attempts"] = [
        {"leftId": "l1", "rightId": "r1"}, {"leftId": "l2", "rightId": "r4"},
        {"leftId": "l1", "rightId": "r5"}, {"leftId": "l2", "rightId": "r1"},
        {"leftId": "l1", "rightId": "r5"},
    ]
    auth = round_api.headers(content.a)
    path = f"/api/v1/rounds/{content.rounds[2].id}/submit"
    for answers, flags in [
        ([entry], [False, True, True, False, False]), ([matching_entry(first)], [True] * 5), ([], [False] * 5),
    ]:
        data = round_api.success(client.post(path, headers=auth, json={"answers": answers}))
        results = {r["questionId"]: r for r in data["results"]}
        assert len(data["results"]) == 2
        assert_pair_feedback(results[str(first.id)], first, flags)
        assert_pair_feedback(results[str(second.id)], second, [False] * 5)
        assert (data["correctCount"], data["totalQuestions"], data["scorePercent"]) == (sum(flags), 10, sum(flags) * 10)
    for question, original in zip(matching_round, originals, strict=True):
        assert question.payload == original
        db.refresh(question)
        assert question.payload == original


def test_matching_score_thresholds_and_saved_state(db, content, client, matching_round, monkeypatch):
    auth = round_api.headers(content.a)
    round_id, next_id = (r.id for r in content.rounds[2:4])
    path = f"/api/v1/rounds/{round_id}/submit"
    next_path = f"/api/v1/rounds/{next_id}/submit"
    application = round4_api.make_application_questions(db, next_id)
    db.commit()
    day = date(2026, 1, 10)
    monkeypatch.setattr(streak_service, "today_vn", lambda now=None: day)
    content.a.last_learning_date = day - timedelta(days=1)
    db.commit()
    streak_before = content.a.current_streak
    other_before = (content.b.current_streak, content.b.last_learning_date)
    best_score = best_stars = 0
    completed_at = None
    for attempt, (count, passed, stars) in enumerate([
        (6, False, 0), (7, True, 1), (5, False, 0), (8, True, 2), (9, True, 2), (10, True, 3),
    ], 1):
        first, second = (matching_entry(q) for q in matching_round)
        # The first wrong attempt still costs a point after the user fixes the pair.
        if count < 10:
            second["answer"]["attempts"] = [
                {"leftId": f"l{i}", "rightId": "r2" if i == 5 else "r1"} for i in range(1, 11 - count)
            ]
            second["answer"]["attempts"].append(second["answer"]["pairs"][0])
        else:
            second["answer"]["attempts"] = []
        data = round_api.success(client.post(path, headers=auth, json={"answers": [second, first]}))
        assert (data["correctCount"], data["totalQuestions"], data["scorePercent"]) == (count, 10, count * 10)
        assert (data["passed"], data["stars"], data["passThresholdPercent"]) == (passed, stars, 70)
        results = {r["questionId"]: r for r in data["results"]}
        assert_pair_feedback(results[first["questionId"]], matching_round[0], [True] * 5)
        flags = [False] * (10 - count) + [True] * (count - 5)
        assert_pair_feedback(results[second["questionId"]], matching_round[1], flags)
        assert data["streak"] == {"current": streak_before + 1, "learnedToday": True,
                                  "lastLearningDate": day.isoformat()}
        is_new_best = count * 10 > best_score
        best_score, best_stars = max(best_score, count * 10), max(best_stars, stars)
        assert (data["attempts"], data["bestScorePercent"], data["bestStars"], data["isNewBest"]) == (
            attempt, best_score, best_stars, is_new_best,
        )
        assert data["unlocks"]["nextRoundId"] == (str(next_id) if attempt == 2 else None)
        db.expire_all()
        saved = db.get_one(UserRoundProgress, (content.a.id, round_id))
        assert (saved.attempts, saved.best_score, saved.stars) == (attempt, Decimal(best_score), best_stars)
        assert (content.a.current_streak, content.a.last_learning_date) == (streak_before + 1, day)
        if attempt == 2:
            completed_at = saved.completed_at
            assert completed_at is not None and completed_at.utcoffset() == timedelta(0)
        assert saved.completed_at == completed_at
        lesson = round_api.success(client.get(f"/api/v1/lessons/{content.lesson.id}", headers=auth))
        previous, following = lesson["rounds"][2:4]
        assert (previous["attempts"], previous["bestScorePercent"], previous["stars"]) == (
            attempt, best_score, best_stars,
        )
        assert previous["status"] == ("unlocked" if attempt == 1 else "completed")
        assert following["status"] == ("locked" if attempt == 1 else "unlocked")

    home = round_api.success(client.get("/api/v1/home", headers=auth))
    assert home["currentTopic"]["round"]["id"] == str(next_id)
    topic = round_api.success(client.get(f"/api/v1/topics/{content.topic.id}", headers=auth))
    assert (topic["roundsCompleted"], topic["stars"]) == (3, 9)
    assert db.get_one(UserRoundProgress, (content.a.id, next_id)).status == "unlocked"
    failed = round_api.success(client.post(next_path, headers=auth, json={"answers": []}))
    assert failed["streak"] == {"current": streak_before + 1, "learnedToday": True,
                                "lastLearningDate": day.isoformat()}
    assert failed["attempts"] == 1 and not failed["passed"]
    day += timedelta(days=1)
    answers = [round4_api.entry(question, **round4_api.CANONICAL[key]) for key, question in application.items()]
    result = round_api.success(client.post(next_path, headers=auth, json={"answers": answers}))
    assert result["streak"] == {"current": streak_before + 2, "learnedToday": True, "lastLearningDate": day.isoformat()}
    assert result["unlocks"]["nextRoundId"] == str(content.rounds[4].id)
    lesson = round_api.success(client.get(f"/api/v1/lessons/{content.lesson.id}", headers=auth))
    assert [r["status"] for r in lesson["rounds"]] == ["completed"] * 4 + ["unlocked"]
    home = round_api.success(client.get("/api/v1/home", headers=auth))
    assert home["currentTopic"]["round"]["id"] == str(content.rounds[4].id)
    topic = round_api.success(client.get(f"/api/v1/topics/{content.topic.id}", headers=auth))
    assert (topic["roundsCompleted"], topic["stars"]) == (4, 12)
    assert db.get(UserRoundProgress, (content.b.id, round_id)) is None
    assert db.get(UserRoundProgress, (content.b.id, next_id)) is None
    assert (content.b.current_streak, content.b.last_learning_date) == other_before
    # Isolate progress for each of the two rounds from the earlier rounds and vocabulary.
    for key in (round_id, next_id):
        with db.begin_nested() as savepoint:
            db.execute(round_api.delete(UserRoundProgress).where(
                UserRoundProgress.user_id == content.a.id, UserRoundProgress.round_id != key,
            ))
            db.execute(round_api.delete(round_api.UserVocabularyProgress).where(
                round_api.UserVocabularyProgress.user_id == content.a.id,
            ))
            assert content.level.id in get_user_level_progress(db, content.a).progress_level_ids
            assert content.level.id not in get_user_level_progress(db, content.b).progress_level_ids
            savepoint.rollback()


@pytest.mark.parametrize("existing", [False, True])
def test_invalid_matching_submits_and_locked_round_have_no_effect(db, content, client, matching_round, existing):
    valid, target = (matching_entry(q) for q in matching_round)
    answer = target["answer"]
    pairs = answer["pairs"]
    path = f"/api/v1/rounds/{content.rounds[2].id}/submit"
    auth = round_api.headers(content.a)
    key = (content.a.id, content.rounds[2].id)
    if existing:
        round_api.success(client.post(path, headers=auth, json={"answers": [valid, target]}))
    completed_at = db.get_one(UserRoundProgress, key).completed_at
    before = round_api.persisted_state(db, content)
    for bad in [
        {**answer, "pairs": pairs[:-1]},
        *({**answer, "pairs": [*pairs[:-1], {**pairs[-1], key: value}]} for key, value in [
            ("leftId", "l1"), ("rightId", "r5"), ("leftId", "r1"), ("rightId", "l1")]),
        *({**answer, "attempts": [pairs[0], {**pairs[0], key: "unknown"}]} for key in ["leftId", "rightId"]),
        {"type": "fill_blank", "text": "answer"},
        {**answer, "isCorrect": True}, {**answer, "correctCount": 10}, {**answer, "scorePercent": 100},
    ]:
        response = client.post(path, headers=auth, json={"answers": [valid, {**target, "answer": bad}]})
        round_api.error(response, 422, "validation-error")
        assert round_api.persisted_state(db, content) == before
    for bad_id in [valid["questionId"], str(content.choices[0].id), str(uuid4())]:
        response = client.post(path, headers=auth, json={"answers": [valid, {**target, "questionId": bad_id}]})
        round_api.error(response, 422, "validation-error", "answers.1.questionId")
    response = client.post(path, headers=round_api.headers(content.b), json={"answers": [valid]})
    round_api.error(response, 403, "round-locked")
    assert round_api.persisted_state(db, content) == before
    assert db.get_one(UserRoundProgress, key).completed_at == completed_at


def test_matching_submit_queries_as_questions_and_pairs_grow(db, content, client, matching_round):
    path = f"/api/v1/rounds/{content.rounds[2].id}/submit"
    auth = round_api.headers(content.a)
    user_id = content.a.id

    def measure(questions, *, preload_user):
        answers = [matching_entry(q) for q in questions]
        for entry in answers:
            entry["answer"]["attempts"] = entry["answer"]["pairs"]
        db.expunge_all()
        # Keep a strong reference for the preloaded-user measurement.
        user = db.get(User, user_id) if preload_user else None
        assert (user is not None) == preload_user
        with round_api.sql_log(db) as statements:
            result = round_api.success(client.post(path, headers=auth, json={"answers": answers}))
        assert result["correctCount"] == result["totalQuestions"]
        verbs = [s.split(None, 1)[0].upper() for s in statements]
        return verbs.count("SELECT"), verbs.count("INSERT") + verbs.count("UPDATE"), result["totalQuestions"]

    # Measure the first pass separately; the growth comparison uses matched retry paths.
    first_pass = measure(matching_round, preload_user=False)
    small = [measure(matching_round, preload_user=preload) for preload in (False, True)]
    extra = [matching_question(content.rounds[2].id, size=15) for _ in range(8)]
    db.add_all(extra)
    db.commit()
    large = [measure([*matching_round, *extra], preload_user=preload) for preload in (False, True)]
    for (before, writes, units), (after, more_writes, more_units) in zip(small, large, strict=True):
        assert (units, more_units) == (10, 130)
        assert (before, writes) == (after, more_writes)
    print(f"Matching submit (SELECTs, writes, units): first pass cold={first_pass}; "
          f"retry cold/preloaded={small} for 2 questions, {large} for 10")


def test_matching_submit_rolls_back_after_flushing_progress_unlock_and_streak(
    db, content, client, matching_round, monkeypatch,
):
    auth = round_api.headers(content.a)
    round_id, next_id = (r.id for r in content.rounds[2:4])
    path = f"/api/v1/rounds/{round_id}/submit"
    day = date(2026, 1, 10)
    monkeypatch.setattr(streak_service, "today_vn", lambda: day)
    content.a.last_learning_date = day - timedelta(days=1)
    db.commit()
    before = round_api.persisted_state(db, content)
    previous_streak = content.a.current_streak
    match_key, next_key = (content.a.id, round_id), (content.a.id, next_id)
    assert db.get_one(UserRoundProgress, match_key).completed_at is None
    assert db.get(UserRoundProgress, next_key) is None

    def fail_commit():
        db.flush()
        db.expire_all()
        assert db.get_one(UserRoundProgress, match_key).status == "completed"
        assert db.get_one(UserRoundProgress, next_key).status == "unlocked"
        assert content.a.current_streak == previous_streak + 1 and content.a.last_learning_date == day
        raise RuntimeError("Simulated failure after flush")

    answers = {"answers": [matching_entry(q) for q in matching_round]}
    with monkeypatch.context() as patch:
        patch.setattr(db, "commit", fail_commit)
        round_api.error(client.post(path, headers=auth, json=answers), 500, "internal-error")
    assert round_api.persisted_state(db, content) == before
    assert db.get_one(UserRoundProgress, match_key).completed_at is None
    assert db.get(UserRoundProgress, next_key) is None
    retry = round_api.success(client.post(path, headers=auth, json=answers))
    assert retry["attempts"] == 1 and retry["unlocks"]["nextRoundId"] == str(next_id)


def test_two_concurrent_matching_submits_record_both_attempts(scratch_engine, monkeypatch):
    day = date(2026, 1, 10)
    monkeypatch.setattr(streak_service, "today_vn", lambda: day)
    with Session(scratch_engine, expire_on_commit=False) as setup:
        data = round_api.make_content(setup)
        user_id, other_id = data.a.id, data.b.id
        round_id, next_id = (r.id for r in data.rounds[2:4])
        data.a.last_learning_date = day - timedelta(days=1)
        streak_before = data.a.current_streak
        setup.add(UserRoundProgress(user_id=user_id, round_id=data.rounds[1].id,
                                    status="completed", attempts=1, stars=3))
        questions = [matching_question(round_id) for _ in range(2)]
        setup.add_all(questions)
        setup.commit()
        entries = [matching_entry(question) for question in questions]

    almost = deepcopy(entries)
    almost[0]["answer"]["attempts"] = [{"leftId": "l1", "rightId": "r1"}]
    ready = Barrier(2)

    def submit(answers):
        with Session(scratch_engine) as session:
            user = session.get_one(User, user_id)
            service = round_service.RoundService(session, RoundRepository(session), VocabularyRepository(session))
            body = SubmitRoundRequest.model_validate({"answers": answers})
            ready.wait(timeout=15)
            return service.submit_round(user, round_id, body)

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(submit, answers) for answers in (almost, entries)]
        first, second = sorted((f.result(timeout=30) for f in futures), key=lambda result: result.attempts)
    assert {first.score_percent, second.score_percent} == {90.0, 100.0}
    assert (first.attempts, first.unlocks.next_round_id, first.is_new_best) == (1, next_id, True)
    assert (second.attempts, second.unlocks.next_round_id) == (2, None)
    assert second.is_new_best == (second.score_percent == 100.0)
    assert (second.best_score_percent, second.best_stars) == (100.0, 3)
    with Session(scratch_engine) as session:
        saved = session.get_one(UserRoundProgress, (user_id, round_id))
        assert (saved.attempts, saved.best_score, saved.stars, saved.status) == (2, Decimal(100), 3, "completed")
        assert saved.completed_at is not None
        assert session.get_one(UserRoundProgress, (user_id, next_id)).status == "unlocked"
        assert session.scalar(select(func.count()).select_from(UserRoundProgress).where(
            UserRoundProgress.user_id == user_id, UserRoundProgress.round_id.in_([round_id, next_id]),
        )) == 2
        assert session.get(UserRoundProgress, (other_id, round_id)) is None
        user = session.get_one(User, user_id)
        assert (user.current_streak, user.last_learning_date) == (streak_before + 1, day)
