"""Offline acceptance for the complete official Round 1–4 dataset."""

from collections import Counter
from dataclasses import replace
from pathlib import Path
from uuid import uuid5

import pytest

from app.schemas.question_payload import validate_payload
from app.seeds.sprint5_seed import TOPIC_KEYS
from app.seeds.sprint6_seed import (
    TOPIC_BY_KEY,
    SeedQuestion,
    _validate_question,
    build_content,
    render_preview,
)
from app.services.round_content import scoring_units


@pytest.fixture(scope="module")
def official():
    return build_content()


def test_official_seed_and_review_preview_are_deterministic(official):
    assert official == build_content()
    assert len(official.legacy.activities) == 45
    assert len(official.legacy.vocabulary) == 90
    assert len(official.legacy.questions) == 180
    assert len(official.questions) == 90
    preview = Path(__file__).resolve().parents[1] / "scripts" / "seed_preview_round3_4.md"
    assert preview.read_text(encoding="utf-8") == render_preview(official)


@pytest.mark.parametrize("code", TOPIC_KEYS)
def test_official_round_coverage_and_pairs(official, code):
    topic = TOPIC_BY_KEY[TOPIC_KEYS[code]]
    questions = [q for q in official.questions if q.topic_code == code]
    vocabulary = {r["word"]: r["meaning"] for r in official.legacy.vocabulary if r["topic_id"] == topic.id}
    covered = []
    units: Counter[int] = Counter()
    for question in questions:
        payload = question.payload
        units[question.round_number] += scoring_units(validate_payload(question.kind, payload))
        assert question.row(topic.id)["id"] == uuid5(topic.id, f"question:{question.key}")
        if question.kind == "matching":
            left = {item["id"]: item["text"] for item in payload["left"]}
            right = {item["id"]: item["text"] for item in payload["right"]}
            assert len(left) == len(right) == 5
            assert all(vocabulary[left[p["leftId"]]] == right[p["rightId"]] for p in payload["correctPairs"])
            covered.extend(left.values())
        assert question.row(topic.id)["explanation"] is None
    assert Counter(covered) == Counter(vocabulary.keys())
    assert units == {3: 10, 4: 8}
    assert Counter(q.kind for q in questions) == {"matching": 2, "fill_blank": 3, "translate": 3, "sentence_order": 2}


@pytest.mark.parametrize(("kind", "replace_payload", "message"), [
    ("fill_blank", {"acceptedAnswers": ["name", " NAME "]}, "Duplicate normalized"),
    ("fill_blank", {"sentence": "The ___ is ___."}, "Expected one blank"),
    ("fill_blank", {"wordBank": ["name", "NAME"]}, "unique terms"),
    ("translate", {"acceptedAnswers": ["An unrelated answer."]}, "missing"),
])
def test_extra_seed_invariants(official, kind, replace_payload, message):
    question = next(q for q in official.questions if q.kind == kind)
    with pytest.raises(ValueError, match=message):
        _validate_question(replace(question, payload={**question.payload, **replace_payload}))


@pytest.mark.parametrize("kind", ["translate", "sentence_order"])
def test_seed_rejects_duplicate_sequences(official, kind):
    question: SeedQuestion = next(q for q in official.questions if q.kind == kind)
    payload = question.payload
    with pytest.raises(ValueError, match="Duplicate accepted sequence"):
        _validate_question(replace(question, payload={**payload, "acceptedSequences": payload["acceptedSequences"] * 2}))


def test_seed_rejects_sentence_order_stored_in_answer_order(official):
    question = next(q for q in official.questions if q.kind == "sentence_order")
    with pytest.raises(ValueError, match="Stored token order"):
        _validate_question(replace(question, payload={
            **question.payload, "tokens": question.payload["tokens"][::-1],
        }))
