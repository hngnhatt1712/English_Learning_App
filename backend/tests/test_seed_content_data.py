"""Unit tests for static Topic and Lesson seed data (no database connection)."""
from __future__ import annotations

import importlib
import re
import sys
import uuid
from dataclasses import FrozenInstanceError, replace
from types import MappingProxyType
from typing import Any

import pytest
import sqlalchemy

import app.seeds.content_data as content_data_mod
from app.database.seeds.ids import LEVEL_1_ID, LEVEL_2_ID, LEVEL_3_ID
from app.seeds.content_data import (
    LESSONS,
    LEVEL_ID_BY_ORDER,
    SEED_DATA,
    THEME_KEY_RE,
    TOPICS,
    LessonSeed,
    SeedDataError,
    SeedDataset,
    validate_seed_data,
)


def test_seed_counts() -> None:
    assert len(TOPICS) == 9
    assert len(LESSONS) == 9
    assert len(LEVEL_ID_BY_ORDER) == 3
    assert set(LEVEL_ID_BY_ORDER.keys()) == {1, 2, 3}


def test_topic_order_and_lesson_order() -> None:
    for level_order in (1, 2, 3):
        orders = [t.order_index for t in TOPICS if t.level_order == level_order]
        assert orders == [1, 2, 3]
    for lesson in LESSONS:
        assert lesson.order_index == 1


def test_each_topic_has_exactly_one_lesson() -> None:
    topic_keys = [t.key for t in TOPICS]
    lesson_topic_keys = [les.topic_key for les in LESSONS]
    assert lesson_topic_keys == topic_keys
    for key in topic_keys:
        assert lesson_topic_keys.count(key) == 1


def test_uuid_golden_values() -> None:
    assert LEVEL_ID_BY_ORDER[1] == LEVEL_1_ID == uuid.UUID("a1000000-0000-4000-8000-000000000001")
    assert LEVEL_ID_BY_ORDER[2] == LEVEL_2_ID == uuid.UUID("a1000000-0000-4000-8000-000000000002")
    assert LEVEL_ID_BY_ORDER[3] == LEVEL_3_ID == uuid.UUID("a1000000-0000-4000-8000-000000000003")

    expected_topic_uuids = {
        "l1_self_family": uuid.UUID("b0000000-0000-4000-8000-000000000011"),
        "l1_daily_hobbies": uuid.UUID("b0000000-0000-4000-8000-000000000012"),
        "l1_food_shopping": uuid.UUID("b0000000-0000-4000-8000-000000000013"),
        "l2_travel_directions": uuid.UUID("b0000000-0000-4000-8000-000000000021"),
        "l2_work_study_past": uuid.UUID("b0000000-0000-4000-8000-000000000022"),
        "l2_health_lifestyle": uuid.UUID("b0000000-0000-4000-8000-000000000023"),
        "l3_entertainment_culture": uuid.UUID("b0000000-0000-4000-8000-000000000031"),
        "l3_technology_career": uuid.UUID("b0000000-0000-4000-8000-000000000032"),
        "l3_environment_society": uuid.UUID("b0000000-0000-4000-8000-000000000033"),
    }
    expected_lesson_uuids = {
        "l1_self_family": uuid.UUID("c0000000-0000-4000-8000-000000000011"),
        "l1_daily_hobbies": uuid.UUID("c0000000-0000-4000-8000-000000000012"),
        "l1_food_shopping": uuid.UUID("c0000000-0000-4000-8000-000000000013"),
        "l2_travel_directions": uuid.UUID("c0000000-0000-4000-8000-000000000021"),
        "l2_work_study_past": uuid.UUID("c0000000-0000-4000-8000-000000000022"),
        "l2_health_lifestyle": uuid.UUID("c0000000-0000-4000-8000-000000000023"),
        "l3_entertainment_culture": uuid.UUID("c0000000-0000-4000-8000-000000000031"),
        "l3_technology_career": uuid.UUID("c0000000-0000-4000-8000-000000000032"),
        "l3_environment_society": uuid.UUID("c0000000-0000-4000-8000-000000000033"),
    }

    assert {t.key: t.id for t in TOPICS} == expected_topic_uuids
    assert {les.key: les.id for les in LESSONS} == expected_lesson_uuids


def test_uuids_are_valid_and_unique() -> None:
    all_ids = (
        list(LEVEL_ID_BY_ORDER.values())
        + [t.id for t in TOPICS]
        + [les.id for les in LESSONS]
    )
    assert len(all_ids) == 21
    for item_id in all_ids:
        assert isinstance(item_id, uuid.UUID)
    assert len(set(all_ids)) == len(all_ids)


def test_theme_keys_are_the_agreed_set() -> None:
    expected = {
        "family",
        "daily_life",
        "food",
        "travel",
        "work_study",
        "health",
        "entertainment",
        "technology",
        "environment",
    }
    actual = [t.theme_key for t in TOPICS]
    assert len(actual) == len(set(actual))
    assert set(actual) == expected
    for key in actual:
        assert THEME_KEY_RE.fullmatch(key) is not None
        assert re.fullmatch(r"^[a-z][a-z0-9_]{0,49}$", key) is not None


def test_topic_names_match_agreed_list() -> None:
    expected_by_level = {
        1: ["Self & Family", "Daily Routines & Hobbies", "Food & Shopping"],
        2: ["Travel & Directions", "Work, Study & Past Events", "Health & Lifestyle"],
        3: [
            "Entertainment & Culture",
            "Technology, Career & Future",
            "Environment & Society",
        ],
    }
    for level_order, expected_names in expected_by_level.items():
        actual_names = [t.name for t in TOPICS if t.level_order == level_order]
        assert actual_names == expected_names


def test_text_constraints() -> None:
    for topic in TOPICS:
        assert 1 <= len(topic.name) <= 100
        assert len(topic.description.strip()) > 0
    for level_order in (1, 2, 3):
        names = [t.name for t in TOPICS if t.level_order == level_order]
        assert len(names) == len(set(names))
    for lesson in LESSONS:
        assert 1 <= len(lesson.title) <= 100
        assert len(lesson.description.strip()) > 0


def test_references_resolve() -> None:
    topic_keys = {t.key for t in TOPICS}
    for topic in TOPICS:
        assert topic.level_order in {1, 2, 3}
        assert topic.level_order in LEVEL_ID_BY_ORDER
    for lesson in LESSONS:
        assert lesson.topic_key in topic_keys


def test_validate_seed_data_accepts_real_data() -> None:
    validate_seed_data()


def _mutated_dataset(
    *,
    topics: tuple[Any, ...] | None = None,
    lessons: tuple[Any, ...] | None = None,
) -> SeedDataset:
    return SeedDataset(
        level_id_by_order=SEED_DATA.level_id_by_order,
        topics=SEED_DATA.topics if topics is None else topics,
        lessons=SEED_DATA.lessons if lessons is None else lessons,
    )


@pytest.mark.parametrize(
    "bad_dataset",
    [
        # 1. Duplicate UUID between two topics
        _mutated_dataset(
            topics=(replace(TOPICS[0], id=TOPICS[1].id), *TOPICS[1:]),
        ),
        # 2. Missing lesson (only 8 lessons)
        _mutated_dataset(
            lessons=LESSONS[:-1],
        ),
        # 3. Two lessons for one topic (and another topic has 0)
        _mutated_dataset(
            lessons=(replace(LESSONS[0], topic_key=LESSONS[1].topic_key), *LESSONS[1:]),
        ),
        # 4. Invalid theme_key format
        _mutated_dataset(
            topics=(replace(TOPICS[0], theme_key="Bad-Theme!"), *TOPICS[1:]),
        ),
        # 5. Gap in order_index (1, 2, 4)
        _mutated_dataset(
            topics=(TOPICS[0], TOPICS[1], replace(TOPICS[2], order_index=4), *TOPICS[3:]),
        ),
        # 6. Topic name longer than 100 characters
        _mutated_dataset(
            topics=(replace(TOPICS[0], name="X" * 101), *TOPICS[1:]),
        ),
        # 7. Invalid level_order
        _mutated_dataset(
            topics=(replace(TOPICS[0], level_order=4), *TOPICS[1:]),
        ),
    ],
)
def test_validate_seed_data_rejects_violations(bad_dataset: SeedDataset) -> None:
    with pytest.raises(SeedDataError):
        validate_seed_data(bad_dataset)


def test_seed_data_is_immutable() -> None:
    assert isinstance(TOPICS, tuple)
    assert isinstance(LESSONS, tuple)
    assert isinstance(LEVEL_ID_BY_ORDER, MappingProxyType)

    with pytest.raises(FrozenInstanceError):
        TOPICS[0].name = "Mutated"  # type: ignore[misc]  # verifying frozen dataclass raises at runtime
    with pytest.raises(FrozenInstanceError):
        LESSONS[0].title = "Mutated"  # type: ignore[misc]  # verifying frozen dataclass raises at runtime
    with pytest.raises(TypeError):
        LEVEL_ID_BY_ORDER[1] = uuid.uuid4()  # type: ignore[index]  # verifying read-only mapping


def test_importing_seed_data_has_no_side_effects(monkeypatch: pytest.MonkeyPatch) -> None:
    def forbid_engine(*_args: Any, **_kwargs: Any) -> Any:
        raise AssertionError("create_engine must not be called when importing content_data")

    monkeypatch.setattr(sqlalchemy, "create_engine", forbid_engine)
    orig = sys.modules.pop("app.seeds.content_data", None)
    try:
        reloaded = importlib.import_module("app.seeds.content_data")
        assert isinstance(reloaded.LESSONS[0], reloaded.LessonSeed)
        assert isinstance(reloaded.TOPICS[0], reloaded.TopicSeed)
    finally:
        if orig is not None:
            sys.modules["app.seeds.content_data"] = orig