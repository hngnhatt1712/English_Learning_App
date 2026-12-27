"""Home/Profile parity with real PostgreSQL statistics, never application DB data."""
import os
from datetime import UTC, date, datetime
from unittest.mock import MagicMock

import pytest

if os.environ.get("ELA_RUN_DB_TESTS") != "1":
    pytest.skip("Set ELA_RUN_DB_TESTS=1 for guarded PostgreSQL", allow_module_level=True)

from app.main import app
from app.models import (
    User,
    UserRoundProgress,
    UserTopicProgress,
    UserVocabularyProgress,
)
from app.services import (
    flashcard_service,
    home_service,
    profile_service,
    streak_service,
)
from app.services import learning_statistics_service as statistics
from app.services.level_progress_provider import get_user_level_progress
from tests import test_db_grammar_api as reads
from tests import test_db_learning_statistics as aggregates
from tests import test_db_level_progress as levels

scratch_engine = reads.scratch_engine
db = reads.db
content = reads.content
client = reads.client
vocabulary = aggregates.vocabulary
grammar = aggregates.grammar
NOW = aggregates.NOW
HOME_KEYS = {"username", "level", "streak", "totalStars", "maxStars", "currentTopic", "reviewCount", "flashcardCount"}
PROFILE_KEYS = {"id", "username", "email", "level", "totalStars", "maxStars", "currentStreak", "createdAt"}


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    state = {"now": NOW}

    class FixedClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return state["now"] if tz is None else state["now"].astimezone(tz)

    for module in [home_service, streak_service, statistics, flashcard_service]:
        monkeypatch.setattr(module, "datetime", FixedClock)
    return state


def get(client, user, path, **params):
    response = client.get(f"/api/v1/{path}", params=params,
                          headers={**levels.auth(user), "X-Request-Id": "home-statistics-test"})
    assert response.headers["X-Request-Id"] == "home-statistics-test"
    return reads.success(response)


def views(client, user):
    home = get(client, user, "home")
    profile = get(client, user, "profile")
    catalog = get(client, user, "levels")["items"]
    progress = get(client, user, "progress")
    assert set(home) == HOME_KEYS and set(profile) == PROFILE_KEYS
    assert home["totalStars"] == profile["totalStars"] == progress["totalStars"] == sum(item["stars"] for item in catalog)
    assert home["maxStars"] == profile["maxStars"] == progress["maxStars"] == sum(item["maxStars"] for item in catalog)
    assert home["streak"]["current"] == profile["currentStreak"]
    assert home["flashcardCount"] == progress["vocabulary"]["inFlashcard"]
    assert home["reviewCount"] == progress["vocabulary"]["dueToday"]
    assert home["level"] == profile["level"]
    if home["level"] is not None:
        brief = home["level"]
        level = next(item for item in catalog if item["id"] == brief["id"])
        detail = next(item for item in progress["levels"] if item["levelId"] == brief["id"])
        assert brief["stars"] == level["stars"] == detail["stars"]
        assert brief["maxStars"] == level["maxStars"] == detail["maxStars"]
        assert brief["progressPercent"] == detail["progressPercent"]
        assert level["status"] == detail["status"]
    return home, profile, catalog, progress


@pytest.mark.parametrize("selected", [False, True])
def test_new_user_full_shape_and_zero_statistics(db, content, client, selected):
    content.a.selected_level_id = content.levels[0].id if selected else None
    db.flush()
    home, profile, catalog, progress = views(client, content.a)
    assert home["totalStars"] == 0 and home["maxStars"] == 135
    assert home["reviewCount"] == home["flashcardCount"] == 0
    assert home["streak"] == {"current": 0, "lastLearningDate": None, "learnedToday": False}
    assert progress["recentQuizzes"] == []
    if selected:
        assert home["currentTopic"]["isNew"] and home["level"]["stars"] == 0
    else:
        assert home["level"] is None and profile["level"] is None and home["currentTopic"] is None
        assert all(item["status"] == "unlocked" for item in catalog)


def test_empty_learning_catalog_does_not_hardcode_mvp_maximum(db, client):
    user = User(username="empty_home", email="empty_home@example.test", password_hash="test-hash")
    db.add(user)
    db.flush()
    home, profile, catalog, progress = views(client, user)
    assert home["maxStars"] == profile["maxStars"] == progress["maxStars"] == 0
    assert home["level"] is None and home["currentTopic"] is None and catalog == []


@pytest.mark.parametrize("selected", [False, True])
def test_all_system_stars_are_user_scoped_and_keep_legacy_fallback(db, content, client, grammar, selected):
    first, second = content.topics[0][:2]
    other = content.topics[1][0]
    db.add_all([
        UserTopicProgress(user_id=content.a.id, topic_id=first.id, stars=11, status="unlocked"),
        UserTopicProgress(user_id=content.a.id, topic_id=second.id, stars=9, status="locked"),
        UserRoundProgress(user_id=content.a.id, round_id=content.rounds[second.id][0].id,
                          stars=2, status="completed", attempts=1),
        UserRoundProgress(user_id=content.a.id, round_id=content.rounds[other.id][0].id,
                          stars=3, status="completed", attempts=2),
        UserTopicProgress(user_id=content.b.id, topic_id=first.id, stars=15, status="completed"),
    ])
    content.a.selected_level_id = content.levels[0].id if selected else None
    db.flush()
    home, _profile, catalog, progress = views(client, content.a)
    assert home["totalStars"] == 16  # 11 legacy + 2 Round-backed (not legacy 9) + 3 another Level.
    assert [item["stars"] for item in catalog] == [13, 3, 0]
    assert progress["grammar"]["lessonsAttempted"] == 2  # Quiz scores do not add stars.
    assert views(client, content.b)[0]["totalStars"] == 15
    if selected:
        assert home["level"]["stars"] == 13 and home["level"]["progressPercent"] == 28.9
    else:
        assert home["level"] is None and home["currentTopic"] is None


def test_flashcard_counters_match_review_and_progress_before_pagination(db, content, client, vocabulary):
    home, _, _, progress = views(client, content.a)
    assert (progress["vocabulary"]["learned"], home["flashcardCount"], home["reviewCount"]) == (8, 7, 4)
    for page in [1, 3, 9]:
        review = get(client, content.a, "flashcards/review", page=page, limit=1)
        library = get(client, content.a, "flashcards", page=page, limit=1)
        assert home["reviewCount"] == review["total"] and len(review["items"]) <= 1
        assert home["flashcardCount"] == library["total"] and len(library["items"]) <= 1
    assert views(client, content.b)[0]["reviewCount"] == 10
    # All counters still cover the user when selection is absent.
    content.a.selected_level_id = None
    db.flush()
    unselected = views(client, content.a)[0]
    assert (unselected["reviewCount"], unselected["flashcardCount"]) == (4, 7)


@pytest.mark.parametrize("now,last,current,expected,learned", [
    (NOW, None, 8, 0, False),
    (NOW, date(2026, 12, 2), 8, 8, True),
    (NOW, date(2026, 12, 1), 8, 8, False),
    (NOW, date(2026, 11, 30), 8, 0, False),
    (datetime(2026, 12, 1, 16, 59, 59, tzinfo=UTC), date(2026, 12, 1), 8, 8, True),
    (datetime(2026, 12, 1, 17, tzinfo=UTC), date(2026, 12, 1), 8, 8, False),
])
def test_streak_reads_share_vietnam_day_and_never_reset_storage(db, content, client, clock, now, last, current, expected, learned):
    clock["now"] = now
    content.a.current_streak, content.a.last_learning_date = current, last
    db.flush()
    before = reads.database_rows(db)
    for _ in range(2):
        home, profile, *_ = views(client, content.a)
        assert home["streak"] == {"current": expected, "lastLearningDate": last.isoformat() if last else None,
                                  "learnedToday": learned}
        assert profile["currentStreak"] == expected
    assert reads.database_rows(db) == before
    assert (content.a.current_streak, content.a.last_learning_date) == (current, last)


def test_home_one_cutoff_one_snapshot_and_no_unused_aggregates(db, content, client, vocabulary, monkeypatch):
    provider = MagicMock(wraps=get_user_level_progress)
    cutoff_clock = MagicMock(wraps=home_service.datetime)
    counts = MagicMock(wraps=home_service.get_vocabulary_statistics)
    streak = MagicMock(wraps=home_service.read_streak)
    monkeypatch.setattr(home_service, "datetime", cutoff_clock)
    monkeypatch.setattr(home_service, "get_user_level_progress", provider)
    monkeypatch.setattr(home_service, "get_vocabulary_statistics", counts)
    monkeypatch.setattr(home_service, "read_streak", streak)
    with levels.sql_log(db) as statements:
        home = get(client, content.a, "home")
    provider.assert_called_once_with(db, content.a)
    cutoff_clock.now.assert_called_once_with(UTC)
    assert counts.call_args.kwargs["now"] is streak.call_args.kwargs["now"]
    assert counts.call_args.kwargs["now"] == NOW and home["reviewCount"] == 4
    assert not any("quiz_attempts" in sql or "grammar_lessons" in sql or "quiz_answers" in sql for sql in statements)
    with pytest.raises(ValueError, match="naive"):
        home_service.get_home(db, content.a, now=datetime(2026, 12, 1))  # noqa: DTZ001 - test naive-clock rejection


def test_reads_only_select_and_preserve_all_rows_with_nonzero_statistics(db, content, client, vocabulary, grammar, monkeypatch):
    topic = content.topics[0][0]
    db.add(UserRoundProgress(user_id=content.a.id, round_id=content.rounds[topic.id][0].id,
                            status="completed", stars=3, attempts=2))
    content.a.current_streak, content.a.last_learning_date = 7, date(2026, 11, 29)
    db.flush()
    before = reads.database_rows(db)
    forbidden = MagicMock(side_effect=AssertionError("GET must not write or touch streak"))
    monkeypatch.setattr(streak_service, "touch", forbidden)
    monkeypatch.setattr(db, "commit", forbidden)
    for _ in range(2):
        with levels.sql_log(db) as statements:
            home, profile, *_ = views(client, content.a)
        assert all(sql.lstrip().upper().startswith("SELECT") for sql in statements)
        assert home["totalStars"] == 3 and home["streak"]["current"] == profile["currentStreak"] == 0
    forbidden.assert_not_called()
    assert not db.dirty and not db.new and not db.deleted
    assert reads.database_rows(db) == before


def test_query_counts_stay_fixed_as_levels_topics_activities_and_cards_grow(db, content, client, monkeypatch):
    home_spy = MagicMock(wraps=get_user_level_progress)
    profile_spy = MagicMock(wraps=get_user_level_progress)
    monkeypatch.setattr(home_service, "get_user_level_progress", home_spy)
    monkeypatch.setattr(profile_service, "get_user_level_progress", profile_spy)
    measured = []
    for expanded in [False, True]:
        if expanded:
            for order in range(4, 24):
                _topic, _activities, words = levels.add_topic(db, content.levels[0], order, size=5)
                db.add_all(UserVocabularyProgress(user_id=content.a.id, vocabulary_id=word.id,
                           status="review", is_in_flashcard=True, next_review=NOW) for word in words)
            db.flush()
        counts = []
        for path, spy in [("home", home_spy), ("profile", profile_spy)]:
            spy.reset_mock()
            with levels.sql_log(db) as statements:
                get(client, content.a, path)
            spy.assert_called_once()
            assert all(sql.lstrip().upper().startswith("SELECT") for sql in statements)
            counts.append(len(levels.business_reads_after_auth(statements)))
        measured.append(counts)
    assert measured == [[10, 4], [10, 4]]
    for path, expected in [("home", 11), ("profile", 5)]:
        db.expunge_all()
        with levels.sql_log(db) as statements:
            get(client, content.a, path)
        assert len(levels.business_reads_after_auth(statements)) == expected - 1
        assert len(statements) == expected


def test_profile_put_returns_real_statistics_for_new_selection_without_changing_progress(db, content, client, monkeypatch):
    first, second = content.topics[0][0], content.topics[1][0]
    db.add_all([UserRoundProgress(user_id=content.a.id, round_id=content.rounds[topic.id][0].id,
                                status="completed", stars=stars, attempts=1)
                for topic, stars in [(first, 2), (second, 3)]])
    db.commit()
    provider = MagicMock(wraps=get_user_level_progress)
    monkeypatch.setattr(profile_service, "get_user_level_progress", provider)
    response = reads.success(client.put("/api/v1/profile", headers=levels.auth(content.a),
                                       json={"username": "home_changed", "selectedLevelId": str(content.levels[1].id)}))
    provider.assert_called_once()
    home, profile, catalog, progress = views(client, content.a)
    assert response == profile
    assert home["username"] == "home_changed" and profile["totalStars"] == 5
    assert profile["level"]["stars"] == 3 and profile["level"]["progressPercent"] == 6.7
    assert catalog[0]["status"] == "unlocked"  # D22 keeps progress in previous selection.
    assert progress["levels"][0]["stars"] == 2


def test_supplied_profile_snapshot_is_user_scoped_and_does_not_reload(db, content, monkeypatch):
    snapshot = get_user_level_progress(db, content.a)
    forbidden = MagicMock(side_effect=AssertionError("Profile must reuse its snapshot"))
    monkeypatch.setattr(profile_service, "get_user_level_progress", forbidden)
    with levels.sql_log(db) as statements:
        result = profile_service.get_profile(db, content.a, snapshot=snapshot, now=NOW)
        with pytest.raises(ValueError, match="must belong to the requested user"):
            profile_service.get_profile(db, content.b, snapshot=snapshot, now=NOW)
    assert result.id == content.a.id and statements == []
    forbidden.assert_not_called()


def test_auth_and_openapi_shapes_remain_unchanged(client):
    for path in ["home", "profile", "levels", "progress"]:
        reads.failure(client.get(f"/api/v1/{path}"), 401, "unauthorized")
    schemas = app.openapi()["components"]["schemas"]
    assert set(schemas["HomeDto"]["properties"]) == HOME_KEYS
    assert set(schemas["ProfileDto"]["properties"]) == PROFILE_KEYS
