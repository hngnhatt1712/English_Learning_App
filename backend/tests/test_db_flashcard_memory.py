"""Memory fields of the four flashcard endpoints on guarded, migrated scratch PostgreSQL."""
import json
import os
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import pytest

if os.environ.get("ELA_RUN_DB_TESTS") != "1":
    pytest.skip("Set ELA_RUN_DB_TESTS=1 for guarded PostgreSQL", allow_module_level=True)

from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import app
from app.models import Level, ReviewLog, Topic, UserVocabularyProgress, Vocabulary
from app.schemas.vocabulary import SrsRating
from app.services import flashcard_memory, flashcard_service
from app.services.review_scheduler import CardState, plan_review
from tests import test_db_round_api as rounds
from tests import test_db_srs_edges as edges

scratch_engine = edges.scratch_engine
db = edges.db
client = edges.client
content = edges.content
clock = edges.clock
rate, safe_error = edges.rate, edges.safe_error
database_rows, success, failure = edges.reads.database_rows, edges.reads.success, edges.reads.failure
sql_log = rounds.sql_log

NOW = edges.NOW  # 2026-12-02 00:00 in Vietnam
DAY = timedelta(days=1)
LIBRARY, QUEUE = "/api/v1/flashcards", "/api/v1/flashcards/review"
RATINGS = ("again", "hard", "good", "easy")
CONTRACT = Path(__file__).resolve().parents[2] / "docs/api/api-contract.md"


def add_card(db, user, word, steps=(), **values):
    """Store a card rated ``days`` before NOW, or with explicit columns; always due."""
    row = UserVocabularyProgress(
        user_id=user.id, vocabulary_id=word.id, status="in_flashcard", is_in_flashcard=True,
        repetition_count=0, interval=0, ease_factor=Decimal("2.5"), next_review=NOW - 99 * DAY,
    )
    for days, rating in steps:
        flashcard_service._apply_plan(row, plan_review(CardState.from_progress(row), rating, NOW - days * DAY, "fsrs"))
    row.next_review = NOW - 99 * DAY
    for name, value in values.items():
        setattr(row, name, value)
    db.add(row)
    db.commit()
    return row


SM2 = {"status": "review", "repetition_count": 2, "interval": 6, "last_reviewed": NOW - 6 * DAY}
CARD_A = [(7, "good"), (5, "good")]
KINDS = {
    "new": {},
    "reviewed": {"steps": CARD_A},
    "forgotten": {"steps": [(13, "good"), (11, "good"), (0, "again")]},
    "sm2": SM2,
}


def get(client, user, path, **params):
    return success(client.get(path, headers=rounds.headers(user), params=params))


def detail(client, user, word):
    return get(client, user, f"{LIBRARY}/{word.id}/memory")


def by_word(items):
    return {item["vocabulary"]["id"] if "vocabulary" in item else item["id"]: item for item in items}


def add_log(db, user, word, when, **values):
    db.add(ReviewLog(**{
        "user_id": user.id, "vocabulary_id": word.id, "rating": 3, "reviewed_at": when, "interval_after": 6,
        "algorithm": "sm2", **values,
    }))
    db.commit()


@pytest.mark.parametrize("kind", KINDS)
def test_preview_equals_the_interval_of_the_next_rating(db, client, content, srs_algorithm, kind):
    words = content.words[:4]
    for word in words:
        add_card(db, content.a, word, **KINDS[kind])
    before = by_word(get(client, content.a, QUEUE)["items"])
    assert len(before) == 4
    for word, rating in zip(words, RATINGS, strict=True):
        result = success(rate(client, content.a, word.id, rating))
        assert result["intervalDays"] == before[str(word.id)]["intervalPreview"][rating]
        # The rating answers with the state that every later read shows.
        shown, listed = detail(client, content.a, word), by_word(get(client, content.a, LIBRARY)["items"])[str(word.id)]
        assert (shown["memory"], shown["memoryLevel"]) == (result["memory"], result["memoryLevel"])
        assert listed["memoryLevel"] == result["memoryLevel"]
        assert listed["intervalDays"] == shown["intervalDays"] == result["intervalDays"]
        if srs_algorithm == "sm2":
            assert (result["memory"], result["memoryLevel"], listed["retrievability"]) == (None, None, None)
        else:
            assert result["memory"]["retrievability"] == listed["retrievability"] == 1.0
            assert result["memoryLevel"] == ("forgetting" if rating == "again" else "strong")


def test_queue_and_library_values(db, client, content, srs_fsrs):
    expected = {
        "new": (None, "not_reviewed", (0, 1, 2, 8)), "reviewed": (0.9446, "strong", (0, 22, 30, 47)),
        "forgotten": (1.0, "forgetting", (0, 2, 2, 3)), "sm2": (0.9, "strong", (0, 11, 15, 23)),
    }
    for word, kind in zip(content.words, KINDS):
        add_card(db, content.a, word, **KINDS[kind])
    queue, library = by_word(get(client, content.a, QUEUE)["items"]), by_word(get(client, content.a, LIBRARY)["items"])
    for word, kind in zip(content.words, KINDS):
        recall, level, intervals = expected[kind]
        card, item = queue[str(word.id)], library[str(word.id)]
        assert (card["retrievability"], card["memoryLevel"]) == (recall, level)
        assert (item["retrievability"], item["memoryLevel"]) == (recall, level)
        assert card["intervalPreview"] == dict(zip(RATINGS, intervals, strict=True))
        assert "intervalPreview" not in item
    # Null only for the word that was never reviewed; 0 marks "review again today".
    assert [library[str(word.id)]["intervalDays"] for word in content.words[:4]] == [None, 11, 0, 6]


def test_library_interval_does_not_depend_on_the_algorithm(db, client, content, srs_algorithm):
    for word, kind in zip(content.words, KINDS):
        add_card(db, content.a, word, **KINDS[kind])
    library = by_word(get(client, content.a, LIBRARY)["items"])
    for word, interval in zip(content.words, (None, 11, 0, 6)):
        assert library[str(word.id)]["intervalDays"] == detail(client, content.a, word)["intervalDays"] == interval


@pytest.mark.parametrize("steps,level,interval", [
    (["hard"], "strong", 1), (["again", "hard"], "strong", 1), (["good", "again"], "forgetting", 0),
])
def test_hard_is_not_a_lapse_in_any_endpoint(db, client, content, srs_fsrs, steps, level, interval):
    word = content.words[0]
    add_card(db, content.a, word)
    rated = {}
    for rating in steps:
        rated = success(rate(client, content.a, word.id, rating))
    db.get_one(UserVocabularyProgress, (content.a.id, word.id)).next_review = NOW - DAY  # Keep it in the queue.
    db.commit()
    [listed], [queued] = (get(client, content.a, path)["items"] for path in (LIBRARY, QUEUE))
    for shown in (rated, listed, queued, detail(client, content.a, word)):
        assert (shown["memoryLevel"], shown["intervalDays"]) == (level, interval)


def test_detail_of_a_reviewed_card(db, client, content, clock, srs_fsrs):
    word = content.words[0]
    add_card(db, content.a, word)
    for days in (7, 5):
        clock["now"] = NOW - days * DAY
        success(rate(client, content.a, word.id))
    clock["now"] = NOW
    data = detail(client, content.a, word)
    curve = data.pop("curve")
    assert [point["day"] for point in curve] == list(range(23))
    assert [curve[day]["retrievability"] for day in (0, 1, 5, 11, 22)] == [1.0, 0.9869, 0.9446, 0.8998, 0.8456]
    assert data == {
        "vocabularyId": str(word.id), "word": word.word, "meaning": word.meaning, "targetRetention": 0.9,
        "memory": {"stability": 10.96, "difficulty": 2.11, "retrievability": 0.9446}, "memoryLevel": "strong",
        "lastReviewedAt": "2026-11-26T17:00:00Z", "nextReviewAt": "2026-12-07T17:00:00Z",
        "elapsedDays": 5, "intervalDays": 11,
        "history": [
            {"reviewedAt": "2026-11-26T17:00:00Z", "rating": "good", "elapsedDays": 2,
             "predictedRetrievability": 0.9095, "intervalDays": 11},
            {"reviewedAt": "2026-11-24T17:00:00Z", "rating": "good", "elapsedDays": None,
             "predictedRetrievability": None, "intervalDays": 2},
        ],
    }


def test_detail_of_new_and_forgotten_cards(db, client, content, srs_fsrs):
    new, forgotten = content.words[:2]
    add_card(db, content.a, new)
    add_card(db, content.a, forgotten, **KINDS["forgotten"])
    add_log(db, content.a, new, NOW)  # Saved by a rating that finished after the card was read.
    data = detail(client, content.a, new)
    assert data["memoryLevel"] == "not_reviewed" and data["curve"] == data["history"] == []
    assert [data[k] for k in ("memory", "lastReviewedAt", "elapsedDays", "intervalDays")] == [None] * 4
    assert data["nextReviewAt"] is not None

    data = detail(client, content.a, forgotten)
    assert (data["memory"], data["memoryLevel"]) == (
        {"stability": 1.54, "difficulty": 7.39, "retrievability": 1.0}, "forgetting")
    assert (data["elapsedDays"], data["intervalDays"], len(data["curve"])) == (0, 0, 15)
    assert data["history"] == []  # Reviewed before logs existed.


@pytest.mark.parametrize("interval,days,shown", [(365, 0, 1.0), (1, 723, None), (1, 1000, None)])
def test_longest_curve(db, client, content, srs_fsrs, interval, days, shown):
    add_card(db, content.a, content.words[0], repetition_count=3, interval=interval, stability=365.0, difficulty=5.0,
             last_reviewed=NOW - days * DAY)
    data = detail(client, content.a, content.words[0])
    assert (len(data["curve"]), data["curve"][-1]["day"], data["elapsedDays"]) == (61, 730, days)
    if shown is None:
        shown = round(flashcard_memory.fsrs_core.retrievability(days, 365.0), 4)
    assert data["memory"]["retrievability"] == shown


def test_history_is_limited_ordered_and_not_newer_than_the_card(db, client, content, srs_fsrs):
    word, other = content.words[:2]
    add_card(db, content.a, word, **SM2)
    last = SM2["last_reviewed"]
    for n in range(60):
        add_log(db, content.a, word, last - n * timedelta(hours=1), rating=n % 4 + 1, interval_after=n)
    add_log(db, content.a, word, last + timedelta(microseconds=1), interval_after=777)
    add_log(db, content.a, other, last, interval_after=888)
    add_log(db, content.b, word, last, interval_after=999)
    history = detail(client, content.a, word)["history"]
    assert [item["intervalDays"] for item in history] == list(range(50))
    assert [item["rating"] for item in history[:4]] == list(RATINGS)
    assert {item["predictedRetrievability"] for item in history} == {None}
    repository = flashcard_service.ReviewLogRepository(db)
    assert repository.list_recent(content.a.id, word.id)[0].interval_after == 777  # The old call is unchanged.


def test_detail_in_sm2_mode(db, client, content, clock, monkeypatch, srs_fsrs):
    word, new = content.words[:2]
    for item in (word, new):
        add_card(db, content.a, item)
    success(rate(client, content.a, word.id))
    clock["now"] = NOW + 2 * DAY
    monkeypatch.setattr(settings, "SRS_ALGORITHM", "sm2")
    data = detail(client, content.a, word)
    assert (data["memory"], data["memoryLevel"], data["curve"], data["targetRetention"]) == (None, None, [], 0.9)
    assert (data["elapsedDays"], data["intervalDays"], data["lastReviewedAt"]) == (2, 2, "2026-12-01T17:00:00Z")
    assert [item["rating"] for item in data["history"]] == ["good"]
    success(rate(client, content.a, word.id, "hard"))
    assert [(item["rating"], item["elapsedDays"], item["predictedRetrievability"])
            for item in detail(client, content.a, word)["history"]] == [("hard", 2, None), ("good", None, None)]
    data = detail(client, content.a, new)
    assert [data[k] for k in ("memory", "memoryLevel", "lastReviewedAt", "elapsedDays", "intervalDays")] == [None] * 5
    assert data["curve"] == data["history"] == []


def test_reads_do_not_write_or_lock(db, client, content, srs_algorithm):
    for word, kind in zip(content.words, KINDS):
        add_card(db, content.a, word, **KINDS[kind])
    before = database_rows(db)
    with sql_log(db) as statements:
        get(client, content.a, LIBRARY)
        get(client, content.a, QUEUE)
        for word in content.words[:4]:
            detail(client, content.a, word)
    assert all(sql.lstrip().upper().startswith("SELECT") and "FOR UPDATE" not in sql.upper() for sql in statements)
    assert not db.dirty and not db.new and database_rows(db) == before
    stored = db.get_one(UserVocabularyProgress, (content.a.id, content.words[3].id))
    assert (stored.stability, stored.difficulty) == (None, None)


def add_words(db, content, count):
    words = [Vocabulary(id=uuid4(), topic_id=content.topic.id, level_id=content.level.id, word=f"pear {n}",
                        meaning="quả lê", part_of_speech="noun", phonetic="/peə/",
                        audio_url=f"media/audio/pear{n}.v1.mp3") for n in range(count)]
    db.add_all(words)
    db.flush()
    return words


def test_query_count_does_not_grow_with_cards(db, client, content, srs_algorithm):
    words = add_words(db, content, 20)
    headers, paths = rounds.headers(content.a), (LIBRARY, QUEUE, f"{LIBRARY}/{words[0].id}/memory")

    def measure():
        counts = []
        for path in paths:
            db.expunge_all()  # Nothing may be served from this session's memory.
            with sql_log(db) as statements:
                success(client.get(path, headers=headers))
            counts.append(len(statements))
        return counts

    kinds = list(KINDS.values())
    add_card(db, content.a, words[0], **kinds[3])
    one = measure()
    for n, word in enumerate(words[1:]):
        add_card(db, content.a, word, **kinds[n % 4])
    assert get(client, content.a, QUEUE)["total"] == 20
    assert measure() == one == [3, 3, 3]  # User, then count + page, or card + history.


def test_clock_backwards_is_readable_but_not_ratable(db, client, content, srs_fsrs):
    word = content.words[0]
    add_card(db, content.a, word, CARD_A, last_reviewed=NOW + 3 * DAY)
    before = database_rows(db)
    for item in (get(client, content.a, LIBRARY)["items"][0], get(client, content.a, QUEUE)["items"][0]):
        assert (item["retrievability"], item["memoryLevel"]) == (1.0, "strong")
    assert item["intervalPreview"] == {"again": 0, "hard": 11, "good": 11, "easy": 17}
    data = detail(client, content.a, word)
    assert (data["memory"]["retrievability"], data["elapsedDays"], len(data["curve"])) == (1.0, 0, 23)
    safe_error(rate(client, content.a, word.id))
    assert database_rows(db) == before


def test_one_unusable_card_does_not_break_the_page(db, client, content, caplog, srs_fsrs):
    words = add_words(db, content, 20)
    for word in words:
        add_card(db, content.a, word, CARD_A)
    broken = words[7]
    row = db.get_one(UserVocabularyProgress, (content.a.id, broken.id))
    row.repetition_count = 2147483647
    db.commit()
    add_log(db, content.a, broken, row.last_reviewed)
    caplog.clear()
    library, queue = get(client, content.a, LIBRARY), get(client, content.a, QUEUE)
    for page in (library, queue):
        items = by_word(page["items"])
        assert page["total"] == len(items) == 20
        bad = items.pop(str(broken.id))
        assert (bad["retrievability"], bad["memoryLevel"], bad.get("intervalPreview")) == (None, None, None)
        assert {(item["retrievability"], item["memoryLevel"]) for item in items.values()} == {(0.9446, "strong")}
    assert all("intervalPreview" in card for card in queue["items"])
    data = detail(client, content.a, broken)
    assert (data["memory"], data["memoryLevel"], data["curve"], len(data["history"])) == (None, None, [], 1)
    assert (data["elapsedDays"], data["intervalDays"]) == (5, 11)

    messages = [r.getMessage() for r in caplog.records if r.levelname == "WARNING"]
    assert len(messages) == 3 and all(str(broken.id) in message for message in messages)
    for private in (content.a.email, content.a.username, str(content.a.id), "Bearer", "INTEGER", "2147483647"):
        assert private not in caplog.text
    safe_error(rate(client, content.a, broken.id))


def test_state_without_review_is_unusable(db, client, content, srs_fsrs):
    add_card(db, content.a, content.words[0], stability=5.0, difficulty=5.0)
    data = detail(client, content.a, content.words[0])
    assert [data[k] for k in ("memory", "memoryLevel", "lastReviewedAt", "elapsedDays", "intervalDays")] == [None] * 5
    assert data["curve"] == data["history"] == []


def test_programming_error_is_a_safe_500(db, content, client, monkeypatch, srs_algorithm):
    def broken(*_args):
        raise ValueError("private bug detail")

    word = content.words[0]
    add_card(db, content.a, word)
    monkeypatch.setattr(flashcard_memory, "plan_review", broken)
    with TestClient(app, raise_server_exceptions=False) as failing:
        for path in (LIBRARY, QUEUE, f"{LIBRARY}/{word.id}/memory"):
            response = failing.get(path, headers=rounds.headers(content.a))
            failure(response, 500, "internal-error")
            assert "private" not in response.text


def test_detail_errors_do_not_reveal_whose_word_it_is(db, client, content, srs_algorithm):
    saved, foreign, removed, never_added = content.words[:4]
    add_card(db, content.a, saved)
    add_card(db, content.b, foreign, **SM2)
    add_card(db, content.a, removed, **{**SM2, "status": "skipped", "is_in_flashcard": False})
    add_log(db, content.a, removed, SM2["last_reviewed"])
    headers = {**rounds.headers(content.a), "X-Request-Id": "same"}
    bodies = []
    for word_id in (uuid4(), never_added.id, removed.id, foreign.id):
        response = client.get(f"{LIBRARY}/{word_id}/memory", headers=headers)
        bodies.append(failure(response, 404, "not-found"))
    assert all(body == bodies[0] for body in bodies)

    path = f"{LIBRARY}/{saved.id}/memory"
    failure(client.get(path), 401, "unauthorized")
    failure(client.get(path, headers={"Authorization": "Bearer invalid"}), 401, "unauthorized")
    failure(client.get(f"{LIBRARY}/bad-id/memory"), 401, "unauthorized")
    failure(client.get(f"{LIBRARY}/bad-id/memory", headers=headers), 422, "validation-error",
            "vocabularyId", "INVALID_FORMAT")


def contract_examples():
    section = CONTRACT.read_text(encoding="utf-8").split("### 7.7. Flashcard & SRS", 1)[1]
    section = section.split("**`POST /flashcards/memory/simulate`**", 1)[0]
    return [json.loads(block.split("```", 1)[0]) for block in section.split("```json")[1:]]


def test_contract_examples_are_real_responses(db, client, content, clock, monkeypatch, srs_fsrs):
    library, queue, request, good, again, reviewed, new = contract_examples()
    monkeypatch.setattr(settings, "MEDIA_BASE_URL", "https://owla.example/static/")
    vietnam, user = ZoneInfo("Asia/Ho_Chi_Minh"), content.a
    ids = [UUID(f"8b1dcca7-7d82-4a59-aa2c-00000000000{n}") for n in range(1, 5)]
    db.add(Level(id=ids[2], name="Contract", order_index=content.level.order_index + 1))
    db.flush()
    db.add(Topic(id=ids[0], level_id=ids[2], name="Greetings", order_index=1))
    db.flush()
    words = [
        Vocabulary(id=ids[1], topic_id=ids[0], level_id=ids[2], word="hello", meaning="xin chào",
                   part_of_speech="interjection", phonetic="/həˈloʊ/", example="Hello, how are you?",
                   audio_url="media/audio/hello.v1.mp3"),
        Vocabulary(id=ids[3], topic_id=ids[0], level_id=ids[2], word="apple", meaning="quả táo",
                   part_of_speech="noun", phonetic="/ˈæp.əl/", audio_url="media/audio/apple.v1.mp3"),
    ]
    db.add_all(words)
    db.commit()

    # Good, Good, Again, Good gives S = 1.5712 and D = 7.3801, two days before the example.
    now = datetime(2026, 10, 4, 10, tzinfo=timezone.utc)
    row = add_card(db, user, words[0])
    last = datetime(2026, 10, 2, 9, tzinfo=timezone.utc)
    history: list[tuple[int, SrsRating]] = [(13, "good"), (11, "good"), (0, "again"), (0, "good")]
    for days, rating in history:
        flashcard_service._apply_plan(row, plan_review(CardState.from_progress(row), rating, last - days * DAY, "fsrs"))
    columns = ("repetition_count", "interval", "ease_factor", "last_reviewed", "next_review", "status", "stability",
               "difficulty")
    stored = {name: getattr(row, name) for name in columns}
    user.current_streak, user.last_learning_date = 2, date(2026, 10, 3)
    db.commit()
    clock["now"] = now
    headers = rounds.headers(user)
    query = {"topicId": str(ids[0]), "search": "hello", "page": 1, "limit": 20}
    assert client.get(LIBRARY, headers=headers, params=query).json() == library
    assert client.get(QUEUE, headers=headers, params={"page": 1, "limit": 1}).json() == queue
    assert request == {"vocabularyId": str(ids[1]), "rating": "good"}
    assert client.post(QUEUE, headers=headers, json=request).json() == good
    for name, value in stored.items():
        setattr(row, name, value)
    db.commit()
    assert success(client.post(QUEUE, headers=headers, json={**request, "rating": "again"})) == again

    clock["now"] = datetime(2026, 12, 26, 12, tzinfo=timezone.utc)
    add_card(db, user, words[1], next_review=clock["now"])
    assert detail(client, user, words[1]) == new
    for day in (26, 28):
        clock["now"] = datetime(2026, 12, day, 13, tzinfo=timezone.utc)
        success(rate(client, user, ids[3]))
    clock["now"] = datetime(2027, 1, 2, 9, tzinfo=vietnam)
    data = detail(client, user, words[1])
    assert len(data["curve"]) == 23 and data["curve"][-1]["day"] == 22
    assert {**data, "curve": data["curve"][:2]} == reviewed
