import csv
from collections import Counter
from pathlib import Path
from unittest.mock import Mock
from uuid import uuid5

import pytest
from app.models.activity import ROUND_TYPE_VALUES
from app.schemas.question_payload import validate_payload
from app.seeds.content_data import LESSONS, LEVEL_ID_BY_ORDER, TOPICS
from app.seeds.sprint5_seed import (
    CSV_FIELDS,
    DATA_FILE,
    STATIC_ROOT,
    TOPIC_KEYS,
    Sprint5SeedError,
    build_seed_rows,
    run,
)


@pytest.fixture(scope="module")
def rows():
    return build_seed_rows()


@pytest.mark.parametrize("code", TOPIC_KEYS)
def test_each_topic_has_exact_rounds_and_vocabulary_coverage(rows, code):
    topic = next(topic for topic in TOPICS if topic.key == TOPIC_KEYS[code])
    lesson = next(lesson for lesson in LESSONS if lesson.topic_key == topic.key)
    vocabulary = {row["word"]: row for row in rows.vocabulary if row["topic_id"] == topic.id}
    activities = {row["round_number"]: row for row in rows.activities if row["lesson_id"] == lesson.id}
    assert set(activities) == set(range(1, 6))
    assert tuple(activities[number]["round_type"] for number in range(1, 6)) == ROUND_TYPE_VALUES
    assert len(vocabulary) == 10
    assert {row["level_id"] for row in vocabulary.values()} == {LEVEL_ID_BY_ORDER[topic.level_order]}
    for word, item in vocabulary.items():
        assert item["id"] == uuid5(topic.id, f"vocabulary:{word}")
        assert item["image_url"].startswith(f"media/image/{code}/")
        assert item["audio_url"].startswith(f"media/audio/{code}/")

    ids = {activity["id"] for activity in activities.values()}
    questions = [row for row in rows.questions if row["activity_id"] in ids]
    assert Counter(row["type"] for row in questions) == {
        "learn_card": 10,
        "multiple_choice": 5,
        "picture_choice": 5,
    }
    card_ids, targets, correct_positions = set(), set(), set()
    images = {item["image_url"] for item in vocabulary.values()}
    for question in questions:
        kind, payload = question["type"], question["payload"]
        validate_payload(kind, payload)
        assert question["source"] == "round"
        assert all(question[key] is None for key in ("topic_id", "grammar_lesson_id", "purpose"))
        if kind == "learn_card":
            assert question["activity_id"] == activities[1]["id"]
            card_ids.add(payload["vocabularyId"])
        else:
            assert question["activity_id"] == activities[2]["id"]
            word = question["prompt"].split("«")[1].split("»")[0]
            target = vocabulary[word]
            assert question["id"] == uuid5(activities[2]["id"], f"question:{target['id']}")
            targets.add(word)
            field, correct = (
                ("imageUrl", target["image_url"])
                if kind == "picture_choice"
                else (
                    "text",
                    target["meaning"],
                )
            )
            options = payload["options"]
            assert len(options) == len({option["id"] for option in options}) == 4
            assert len({option[field] for option in options}) == 4
            if kind == "picture_choice":
                assert {option[field] for option in options} <= images
            index = next(i for i, option in enumerate(options) if option["id"] == payload["correctOptionId"])
            assert options[index][field] == correct
            correct_positions.add(index)
    assert card_ids == {str(item["id"]) for item in vocabulary.values()}
    assert targets == set(vocabulary)
    assert correct_positions == {0, 1, 2, 3}


def _read_csv():
    with DATA_FILE.open(encoding="utf-8", newline="") as source:
        return list(csv.DictReader(source))


def _write_csv(path, rows):
    with path.open("w", encoding="utf-8", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=CSV_FIELDS)
        writer.writeheader()
        writer.writerows(rows)


def test_explicit_filename_mappings_preserve_words_and_content(rows, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    assert build_seed_rows() == rows
    vocabulary = {row["word"]: row for row in rows.vocabulary}
    assert vocabulary["friend"]["image_url"] == "media/image/1.1/friends.png"
    assert vocabulary["friend"]["audio_url"] == "media/audio/1.1/friend.mp3"
    for kind in ("image", "audio"):
        alias = STATIC_ROOT / vocabulary["wake up"][f"{kind}_url"]
        assert alias.name == f"wake-up{alias.suffix}"
        assert alias.read_bytes() == alias.with_stem("wake up").read_bytes()


@pytest.mark.parametrize("filename", ["missing.mp3", "SOCIETY.mp3"])
def test_invalid_media_in_last_topic_aborts_before_database_access(tmp_path, filename):
    entries = _read_csv()
    entries[-1]["audio_filename"] = filename
    data_path = tmp_path / "vocabulary.csv"
    _write_csv(data_path, entries)
    session = Mock()
    with pytest.raises(Sprint5SeedError) as err:
        run(session, apply=True, data_file=data_path)
    assert f"Topic 3.3, word 'society', audio 'media/audio/3.3/{filename}'" in str(err.value)
    assert "missing exact filename" in str(err.value)
    assert session.mock_calls == []


@pytest.mark.parametrize("content", [b"", b"ID3" + b"\0" * 30, b"text" * 30])
def test_seed_rejects_wrong_or_empty_file(tmp_path, content):
    root = tmp_path / "static"
    image = root / "media/image/1.1/mother.png"
    audio = root / "media/audio/1.1/mother.mp3"
    for path in (image, audio):
        path.parent.mkdir(parents=True)
    image.write_bytes((STATIC_ROOT / image.relative_to(root)).read_bytes())
    audio.write_bytes(content)
    with pytest.raises(Sprint5SeedError, match="mother.*audio.*invalid or truncated"):
        build_seed_rows(static_root=root)


def test_option_ids_follow_option_content_when_reordered(tmp_path, rows):
    entries = _read_csv()
    entries[0]["picture_distractors"] = "friend|name|home"
    path = Path(tmp_path, "vocabulary.csv")
    _write_csv(path, entries)
    changed = build_seed_rows(path)
    assert [row["id"] for row in changed.questions] == [row["id"] for row in rows.questions]
    old, new = rows.questions[1]["payload"], changed.questions[1]["payload"]
    assert old["options"] != new["options"]
    assert {option["id"]: option["imageUrl"] for option in old["options"]} == {
        option["id"]: option["imageUrl"] for option in new["options"]
    }
    assert old["correctOptionId"] == new["correctOptionId"]
