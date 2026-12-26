"""Verify Vocabulary Quiz generation, grading and insert-only transaction behavior."""

import csv
import re
from collections import Counter
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from copy import deepcopy
from dataclasses import replace
from typing import Any
from uuid import UUID, uuid5

import pytest
from app.models.question import Question
from app.schemas.question import CheckAnswerRequest
from app.seeds import sprint5_seed, sprint6_seed
from app.seeds import sprint8_seed as seed
from app.seeds.content_data import LESSONS, TOPICS
from app.services.round_content import question_dto, stored_payload
from app.services.round_service import grade_question
from app.utils.answer_text import normalize_answer_text

ROOT = sprint5_seed.STATIC_ROOT
TOPIC_NAMES = {UUID(int=1): "First", UUID(int=2): "Second"}


@pytest.fixture(scope="module")
def official() -> sprint5_seed.SeedRows:
    return sprint5_seed.build_seed_rows()


@pytest.fixture
def words(official: sprint5_seed.SeedRows) -> list[seed.Word]:
    result = []
    for index, topic in enumerate(TOPIC_NAMES, 1):
        for n in range(10):
            asset = official.vocabulary[(index - 1) * 10 + n]
            result.append(seed.Word(
                UUID(int=1000 * index + n), topic, f"group{index} item{n}",
                f"Meaning {n}" if n < 2 else f"Meaning {index}-{n}",
                "noun" if n < 5 else "verb", "phonetic", asset["audio_url"], asset["image_url"],
                f"I use GROUP{index} ITEM{n} and group{index} item{n}.",
            ))
    return result


def encode(rows: Sequence[dict[str, Any]]) -> str:
    return seed.canonical([{**row, "id": str(row["id"]), "topic_id": str(row["topic_id"])} for row in rows])


def test_determinism_and_stable_ids(words: list[seed.Word]) -> None:
    media = seed.validate_words(words, TOPIC_NAMES, ROOT)
    generated = seed.generate(words, media)
    assert encode(generated.rows) == encode(seed.generate(words, media).rows)
    assert encode(generated.rows) == encode(seed.generate(words[::-1], media).rows)
    ids = {row["id"] for row in generated.rows}
    assert len(ids) == len(generated.rows) == 80
    first = words[0]
    edited = replace(first, word="new term", meaning="New meaning", example="This is a new term.")
    assert ids == {row["id"] for row in seed.generate([edited, *words[1:]], media).rows}
    new_id = replace(edited, id=UUID(int=9000))
    ids_after = {row["id"] for row in seed.generate([new_id, *words[1:]], media).rows}
    assert ids - ids_after == {seed.question_id(first.id, kind) for kind in seed.KINDS}
    assert ids_after - ids == {seed.question_id(new_id.id, kind) for kind in seed.KINDS}
    for kind in seed.KINDS[:2]:
        assert {row["payload"]["correctOptionId"] for row in generated.rows if row["type"] == kind} == {
            "o1", "o2", "o3", "o4",
        }


def test_same_topic_content_and_ids(words: list[seed.Word]) -> None:
    media = seed.validate_words(words, TOPIC_NAMES, ROOT)
    rows = {row["id"]: row for row in seed.generate(words, media).rows}
    for word in words:
        group = [other for other in words if other.topic_id == word.topic_id]
        for kind in seed.KINDS:
            row = rows[seed.question_id(word.id, kind)]
            seed.validate_question(row, ROOT)
            assert row["source"] == seed.SOURCE and row["topic_id"] == word.topic_id
            assert row["activity_id"] is row["grammar_lesson_id"] is row["purpose"] is None
            payload = row["payload"]
            if kind in seed.KINDS[:2]:
                key, values, correct = (
                    ("text", {v.meaning for v in group}, word.meaning) if kind == "multiple_choice"
                    else ("imageUrl", {v.image_url for v in group}, word.image_url)
                )
                options = {item["id"]: item[key] for item in payload["options"]}
                assert set(options) == {"o1", "o2", "o3", "o4"}
                assert len({normalize_answer_text(value) for value in options.values()}) == 4
                assert set(options.values()) <= values
                assert options[payload["correctOptionId"]] == correct
            elif kind == "fill_blank":
                assert payload["sentence"] == f"I use ___ and {word.word}."
                preferred = {v.word for v in group if v.part_of_speech == word.part_of_speech}
                assert set(payload["wordBank"]) <= preferred
                assert payload["acceptedAnswers"] == [word.word] and word.word in payload["wordBank"]
            else:
                tokens = {item["id"]: item["text"] for item in payload["tokens"]}
                assert list(tokens) == [f"t{n}" for n in range(1, len(tokens) + 1)]
                assert set(tokens.values()) <= {token for v in group for token in v.word.split()}
                correct_ids = payload["acceptedSequences"][0]
                assert len(correct_ids) == len(set(correct_ids))
                assert [tokens[key] for key in correct_ids] == word.word.split()
                noise = [value for key, value in tokens.items() if key not in correct_ids]
                assert len(noise) <= 2 and not set(noise).intersection(word.word.split())
                assert payload["direction"] == "vi_to_en" and payload["sourceText"] == word.meaning


def test_prompts_hold_only_content_and_every_example_is_translated(words: list[seed.Word]) -> None:
    word = words[0]
    assert seed.question_prompt("multiple_choice", word) == word.word
    assert seed.question_prompt("picture_choice", word) == word.word
    # A sentence without an authored translation keeps the generic prompt that clients hide.
    assert seed.question_prompt("fill_blank", word) == "Complete the sentence."
    with sprint5_seed.DATA_FILE.open(encoding="utf-8-sig", newline="") as source:
        examples = [row["example"] for row in csv.DictReader(source)]
    translations = seed.example_translations()
    assert set(translations) == set(examples) and len(examples) == 90
    for example, translation in translations.items():
        assert translation == translation.strip() and translation.endswith(".") and "___" not in translation
        assert not translation.isascii(), translation
        assert seed.question_prompt("fill_blank", replace(word, example=example)) == translation


def test_skip_conditions_and_distractor_fallback(words: list[seed.Word]) -> None:
    first, second, third, fourth, *rest = words
    changed = [
        replace(first, image_url=None, example=f"Only {first.word}s."),
        replace(second, image_url="media/image/missing-file.png", example=" ", meaning="MEANING  0"),
        replace(third, example="An example with ___ already in it."),
        replace(fourth, part_of_speech="phrase"),
        *rest,
    ]
    media = seed.validate_words(changed, TOPIC_NAMES, ROOT)
    generated = seed.generate(changed, media)
    assert generated.skipped == {
        (first.topic_id, "picture_choice", "no image URL"): 1,
        (first.topic_id, "picture_choice", "image file missing"): 1,
        (first.topic_id, "fill_blank", "example does not contain the whole word"): 1,
        (first.topic_id, "fill_blank", "no example"): 1,
        (first.topic_id, "fill_blank", "example already contains a blank"): 1,
    }
    for row in generated.rows:
        seed.validate_question(row, ROOT)
        if row["type"] == "multiple_choice":
            options = [normalize_answer_text(option["text"]) for option in row["payload"]["options"]]
            assert len(set(options)) == 4
        if row["id"] == seed.question_id(fourth.id, "fill_blank"):
            assert len(row["payload"]["wordBank"]) == 4
    assert not {seed.question_id(v.id, "picture_choice") for v in changed[:2]} & {
        row["id"] for row in generated.rows
    }


def test_official_content_and_prior_seed_ids(official: sprint5_seed.SeedRows) -> None:
    names = {topic.id: topic.name for topic in TOPICS}
    words = [seed.Word(**{k: row[k] for k in seed.WORD_COLUMNS if k in row}) for row in official.vocabulary]
    plan = seed.run(FakeRepository(words), topics=names, static_root=ROOT, reserved_ids=seed.prior_seed_ids())
    assert Counter((row["topic_id"], row["type"]) for row in plan.new) == {
        (topic_id, kind): 10 for topic_id in names for kind in seed.KINDS
    }
    images = seed.validate_words(words, names, ROOT)
    before = seed.generate([replace(word, example=None) for word in words], images)
    assert len(before.rows) == 270
    assert encode(before.rows) == encode([row for row in plan.new if row["type"] != "fill_blank"])
    legacy = sprint6_seed.build_content()
    lessons = {lesson.id: lesson.topic_key for lesson in LESSONS}
    activities = {(lessons[row["lesson_id"]], row["round_number"]): row["id"] for row in official.activities}
    old_questions = {row["id"] for row in official.questions} | {
        q.row(activities[sprint5_seed.TOPIC_KEYS[q.topic_code], q.round_number])["id"]
        for q in legacy.questions
    }
    assert old_questions <= seed.prior_seed_ids()
    assert not old_questions & {row["id"] for row in plan.new}


def test_official_examples_grade_and_serialize(official: sprint5_seed.SeedRows) -> None:
    names = {topic.id: topic.name for topic in TOPICS}
    limits = {topic.id: (8, 10, 14)[topic.level_order - 1] for topic in TOPICS}
    words = [seed.Word(**{k: row[k] for k in seed.WORD_COLUMNS}) for row in official.vocabulary]
    rows = {
        row["id"]: row for row in seed.generate(words, seed.validate_words(words, names, ROOT)).rows
        if row["type"] == "fill_blank"
    }
    assert len(rows) == len(words) == 90
    for word in words:
        example = word.example
        assert example is not None and len(example.split()) <= limits[word.topic_id]
        assert example.isascii() and "___" not in example
        pattern = rf"(?<!\w){re.escape(word.word)}(?!\w)"
        assert len(re.findall(pattern, example, flags=re.IGNORECASE)) == 1
        row = rows[uuid5(seed.QUIZ_NAMESPACE, f"{word.id}:fill_blank:v1")]
        seed.validate_question(row, ROOT)
        question = Question(**row)
        payload = stored_payload(question)
        raw = row["payload"]
        assert raw["sentence"] == re.sub(pattern, "___", example, flags=re.IGNORECASE)
        assert raw["sentence"].count("___") == 1
        assert raw["acceptedAnswers"] == [word.word] and word.word in raw["wordBank"]
        assert len(raw["wordBank"]) == 4
        for item in raw["wordBank"]:
            answer = CheckAnswerRequest.model_validate({"answer": {"type": "fill_blank", "text": item}}).answer
            assert grade_question(question, payload, answer, "answer").is_correct is (item == word.word)
        dto = question_dto(question, payload, 1, {}).model_dump(mode="json", by_alias=True)
        assert_public(dto)
        assert dto["sentence"] == raw["sentence"] and dto["wordBank"] == raw["wordBank"]


def assert_public(value: object) -> None:
    if isinstance(value, dict):
        for key, child in value.items():
            normalized = key.casefold()
            assert not normalized.startswith(("correct", "accepted"))
            assert normalized not in {"explanation", "iscorrect", "is_correct"}
            assert_public(child)
    elif isinstance(value, list):
        for child in value:
            assert_public(child)


def test_grader_and_public_mapper(words: list[seed.Word], monkeypatch: pytest.MonkeyPatch) -> None:
    from app.core.config import settings

    monkeypatch.setattr(settings, "MEDIA_BASE_URL", "https://example.com/static/")
    media = seed.validate_words(words, TOPIC_NAMES, ROOT)
    for row in seed.generate(words, media).rows:
        kind = row["type"]
        payload = row["payload"]
        answers: list[tuple[dict[str, Any], dict[str, Any]]] = []
        if kind in seed.KINDS[:2]:
            right = payload["correctOptionId"]
            wrong = next(item["id"] for item in payload["options"] if item["id"] != right)
            answers.append(({"optionId": right}, {"optionId": wrong}))
        if kind in ("fill_blank", "translate"):
            answers.append(({"text": f"  {payload['acceptedAnswers'][0].upper()}  "}, {"text": "Incorrect"}))
        if kind == "translate":
            right_ids = payload["acceptedSequences"][0]
            wrong_id = next(token["id"] for token in payload["tokens"] if token["id"] not in right_ids)
            answers.append(({"tokenIds": right_ids}, {"tokenIds": [wrong_id]}))
        question = Question(**row)
        validated = stored_payload(question)
        for right_answer, wrong_answer in answers:
            for data, correct in ((right_answer, True), (wrong_answer, False)):
                request = CheckAnswerRequest.model_validate({"answer": {"type": kind, **data}})
                assert grade_question(question, validated, request.answer, "answer").is_correct is correct
        dto = question_dto(question, validated, 1, {}).model_dump(mode="json", by_alias=True)
        assert_public(dto)
        assert dto["id"] == str(question.id)
        if kind == "picture_choice":
            assert {option["imageUrl"] for option in dto["options"]} == {
                f"https://example.com/static/{option['imageUrl']}" for option in payload["options"]
            }
        assert question.payload == row["payload"]


class FakeRepository:
    def __init__(self, words: list[seed.Word]) -> None:
        self.words = words
        self.rows: dict[UUID, dict[str, Any]] = {}
        self.inserted = 0
        self.fail_after_insert = False

    @contextmanager
    def transaction(self) -> Iterator[None]:
        before = deepcopy(self.rows)
        try:
            yield
        except Exception:
            self.rows = before
            raise

    def read_words(self, topics: Mapping[UUID, str]) -> list[seed.Word]:
        return [word for word in self.words if word.topic_id in topics]

    def read_questions(self, ids: Sequence[UUID]) -> list[dict[str, Any]]:
        return [row for key, row in self.rows.items() if key in ids or row["source"] == seed.SOURCE]

    def insert(self, rows: Sequence[dict[str, Any]]) -> set[UUID]:
        inserted = set()
        for row in rows:
            question_id = row["id"]
            if question_id in self.rows:
                continue
            self.rows[question_id] = deepcopy(row)
            inserted.add(question_id)
            self.inserted += 1
            if self.fail_after_insert:
                raise RuntimeError("Simulated write failure")
        return inserted


def test_dry_run_apply_repeat_drift_and_unmatched(words: list[seed.Word]) -> None:
    repo = FakeRepository(words)
    dry = seed.run(repo, topics=TOPIC_NAMES, static_root=ROOT)
    assert len(dry.new) == 80 and repo.inserted == 0
    first = seed.run(repo, apply=True, topics=TOPIC_NAMES, static_root=ROOT)
    assert len(first.new) == 80 and repo.inserted == 80
    drift_id = first.new[0]["id"]
    repo.rows[drift_id]["prompt"] = "Existing content."
    unmatched_id = UUID(int=9001)
    repo.rows[unmatched_id] = {**repo.rows[drift_id], "id": unmatched_id}
    before = deepcopy(repo.rows)
    second = seed.run(repo, apply=True, topics=TOPIC_NAMES, static_root=ROOT)
    assert not second.new and repo.inserted == 80
    assert second.drift == [drift_id] and len(second.unchanged) == 79
    assert second.unmatched == [unmatched_id] and repo.rows == before


@pytest.mark.parametrize("failure", ["collision", "insert", "short", "missing_topic", "bad_audio", "bad_image_path"])
def test_failed_seed_does_not_write(words: list[seed.Word], failure: str) -> None:
    repo = FakeRepository(words)
    if failure == "collision":
        first = seed.generate(words, seed.validate_words(words, TOPIC_NAMES, ROOT)).rows[0]
        repo.rows[first["id"]] = {**first, "source": "round"}
        expected = "UUID conflict"
    elif failure == "insert":
        repo.fail_after_insert = True
        expected = "Simulated write failure"
    elif failure == "short":
        repo.words = [
            replace(word, meaning="Same meaning", image_url=None, example=None)
            if word.topic_id == words[0].topic_id else word for word in words
        ]
        expected = "O12 generated.*First: 10"
    elif failure == "missing_topic":
        repo.words = words[:10]
        expected = "D23: Second has 0 Vocabulary"
    elif failure == "bad_audio":
        repo.words = [replace(words[0], audio_url="media/audio/missing-file.mp3"), *words[1:]]
        expected = "required audio file missing"
    else:
        repo.words = [replace(words[0], image_url="media/../outside.png"), *words[1:]]
        expected = "relative media/"
    before = deepcopy(repo.rows)
    with pytest.raises((ValueError, RuntimeError), match=expected):
        seed.run(repo, apply=True, topics=TOPIC_NAMES, static_root=ROOT)
    assert repo.rows == before
    assert repo.inserted == (1 if failure == "insert" else 0)
