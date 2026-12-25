"""Filters, split, selection and the guards around the data. Every row here is made up."""
import json
from pathlib import Path

import numpy as np
import pytest

from research.fsrs.dataset import build_dataset
from research.fsrs.ev01 import settings as config
from research.fsrs.ev01.fixture import write_fixture, write_user
from research.fsrs.ev01.history import (
    RawRows,
    clean,
    first_scored,
    read_rows,
    to_user_data,
)
from research.fsrs.ev01.settings import (
    FIXTURE_SETTINGS,
    REPO,
    StudyError,
    Workspace,
    workspace,
)
from research.fsrs.ev01.source import (
    FolderSource,
    download,
    draw_order,
    group_codes,
    read_selection,
)


def rows(*reviews: tuple[int, int, int, int]) -> RawRows:
    """Build raw rows from ``(card, day, rating, elapsed_days)`` in time order."""
    return RawRows(*np.array(reviews, dtype=np.int64).T)


def cleaned(raw: RawRows, *, max_reviews: int = 1_000, seed: int = 1):
    return clean(raw, np.random.default_rng(seed), max_reviews=max_reviews)


def cards_of(history) -> list[list[tuple[int, int]]]:
    return [
        list(zip(history.day[history.card == card].tolist(), history.rating[history.card == card].tolist(),
                 strict=True))
        for card in np.unique(history.card)
    ]


def test_card_without_its_first_review_is_dropped_even_if_it_is_reset_later():
    history, counts = cleaned(rows((7, 0, 3, 4), (8, 0, 3, -1), (7, 5, 3, 5), (7, 6, 3, -1), (8, 9, 1, 9)))
    assert cards_of(history) == [[(0, 3), (9, 1)]]
    assert (counts.raw_cards, counts.cards_without_start, counts.reviews_without_start) == (2, 1, 3)
    assert counts.resets == 0  # the reset belongs to the dropped card


def test_reset_card_becomes_two_cards_with_a_fresh_start():
    history, counts = cleaned(rows((5, 0, 3, -1), (5, 3, 4, 3), (5, 10, 2, -1), (5, 12, 3, 2)))
    assert cards_of(history) == [[(0, 3), (3, 4)], [(10, 2), (12, 3)]]
    assert (counts.resets, counts.clean_cards, counts.different_days) == (1, 2, 0)
    assert to_user_data(history).dataset.elapsed_days.tolist() == [[0, 3], [0, 2]]


def test_invalid_rating_removes_the_row_and_the_next_gap_spans_it():
    history, counts = cleaned(rows((1, 0, 3, -1), (1, 2, 0, 2), (1, 7, 3, 5), (1, 8, 5, 1), (1, 9, 1, 1)))
    assert cards_of(history) == [[(0, 3), (7, 3), (9, 1)]]
    assert counts.invalid_ratings == 2
    assert to_user_data(history).dataset.elapsed_days.tolist() == [[0, 7, 2]]


def test_invalid_first_rating_leaves_a_card_without_a_start():
    history, counts = cleaned(rows((1, 0, 0, -1), (1, 2, 3, 2), (1, 3, 3, -1), (1, 4, 3, 1)))
    assert cards_of(history) == [[(3, 3), (4, 3)]]
    assert (counts.invalid_ratings, counts.reviews_after_invalid_start) == (1, 1)


def test_day_differences_are_counted_against_the_column():
    _, counts = cleaned(rows((1, 0, 3, -1), (1, 4, 3, 4), (1, 9, 3, 6), (1, 9, 3, 0)))
    assert (counts.compared_days, counts.different_days) == (3, 1)


def test_reviews_out_of_order_are_an_error():
    with pytest.raises(ValueError, match="chronological"):
        cleaned(rows((1, 5, 3, -1), (2, 4, 3, -1)))


def test_cap_keeps_whole_cards_and_is_repeatable():
    raw = rows(*sorted(
        ((card, card + step, 3, -1 if step == 0 else 1) for card in range(50) for step in range(1 + card % 7)),
        key=lambda review: review[1],
    ))
    whole = {tuple(card) for card in cards_of(cleaned(raw)[0])}
    history, counts = cleaned(raw, max_reviews=60)
    kept = cards_of(history)
    assert 54 <= counts.kept_reviews <= 60 < counts.clean_reviews
    assert {tuple(card) for card in kept} <= whole
    assert kept == cards_of(cleaned(raw, max_reviews=60)[0])
    assert kept != cards_of(cleaned(raw, max_reviews=60, seed=2)[0])


def test_split_is_by_day_and_equal_to_build_dataset():
    raw = rows(*((card, day, 3, -1 if day == card else 1) for day in range(20) for card in range(6) if day >= card))
    history, _ = cleaned(raw)
    data = to_user_data(history)
    days = np.zeros(data.dataset.valid.shape, dtype=np.int64)
    days[data.dataset.valid] = history.day
    assert not set(days[data.dataset.train]) & set(days[data.dataset.test])
    assert days[data.dataset.train].max() < days[data.dataset.test].min()
    assert data.dataset.train.sum() <= 0.8 * data.dataset.valid.sum()

    cards = cards_of(history)
    gaps = [[(0 if i == 0 else day - card[i - 1][0], rating) for i, (day, rating) in enumerate(card)]
            for card in cards]
    same = build_dataset(gaps, [[day for day, _ in card] for card in cards])
    for name in ("elapsed_days", "rating", "valid", "train", "test"):
        assert np.array_equal(getattr(same, name), getattr(data.dataset, name)), name


def test_first_scored_takes_the_earliest_reviews_over_all_cards(tmp_path):
    raw = read_rows(write_user(tmp_path, 1, cards=60))
    data = to_user_data(cleaned(raw)[0])
    part = first_scored(data, 50)
    assert part is not None
    assert part.scored_train.sum() == 50
    assert data.order[part.scored_train].max() < data.order[data.dataset.scored_train & ~part.train].min()
    assert np.array_equal(part.test, data.dataset.test)
    late = first_scored(data, 50, latest=True)
    assert late is not None and late.scored_train.sum() == 50
    assert data.order[late.scored_train].min() > data.order[data.dataset.scored_train & ~late.train].max()
    assert first_scored(data, 10_000) is None


def test_parquet_reader_names_missing_columns(tmp_path):
    import pyarrow as arrow
    from pyarrow import parquet

    parquet.write_table(arrow.table({"card_id": [1], "rating": [3]}), tmp_path / "data.parquet")
    with pytest.raises(ValueError, match="day_offset"):
        read_rows(tmp_path / "data.parquet")


def test_groups_are_disjoint_and_small_users_are_replaced_in_order(tmp_path):
    write_fixture(tmp_path / "source")
    source, place = FolderSource(tmp_path / "source"), Workspace(tmp_path / "data", tmp_path / "out", fixture=True)
    download(place, source, FIXTURE_SETTINGS, say=lambda _: None)
    first = place.selection.read_text(encoding="utf-8")
    selection = read_selection(place)
    users = [entry["userId"] for entry in selection["users"]]
    assert [entry["code"] for entry in selection["users"]] == group_codes(FIXTURE_SETTINGS)
    assert len(set(users)) == len(users) == 8
    small = {entry["userId"] for entry in selection["replaced"]}
    assert small and small <= {5, 10} and not small & set(users)
    queue = draw_order(list(range(1, 13)), FIXTURE_SETTINGS.seed)
    reserves = [user for user in queue[8:] if user in users or user in small]
    assert reserves == queue[8:8 + len(reserves)]
    download(place, source, FIXTURE_SETTINGS, say=lambda _: None)
    assert place.selection.read_text(encoding="utf-8") == first


def test_damaged_cache_is_fetched_again(tmp_path):
    write_fixture(tmp_path / "source")
    source, place = FolderSource(tmp_path / "source"), Workspace(tmp_path / "data", tmp_path / "out", fixture=True)
    download(place, source, FIXTURE_SETTINGS, say=lambda _: None)
    entry = read_selection(place)["users"][0]
    (place.raw / entry["path"]).write_bytes(b"broken")
    download(place, source, FIXTURE_SETTINGS, say=lambda _: None)
    assert config.sha256(place.raw / entry["path"]) == entry["sha256"]


@pytest.mark.parametrize("inside", [REPO, REPO / "data", REPO / "backend" / ".." / "x", REPO / "docs" / "acceptance"])
def test_data_folder_inside_the_repo_is_refused(monkeypatch, inside, tmp_path):
    with pytest.raises(StudyError, match="inside the repository"):
        Workspace(inside, tmp_path)
    monkeypatch.setenv(config.DATA_DIR_VARIABLE, str(inside))
    with pytest.raises(StudyError, match="inside the repository"):
        workspace()


def test_default_data_folder_is_outside_the_repo(monkeypatch, tmp_path):
    monkeypatch.delenv(config.DATA_DIR_VARIABLE, raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    assert workspace().data.is_relative_to(tmp_path)


def test_plan_is_locked_once_and_edits_are_noticed(tmp_path):
    place = Workspace(tmp_path / "data", tmp_path / "out")
    plan: Path = tmp_path / "analysis-plan.md"
    plan.write_text("plan", encoding="utf-8")
    with pytest.raises(StudyError, match="not locked"):
        config.locked_plan_hash(place, tmp_path)
    record = config.lock_plan(tmp_path)
    assert config.locked_plan_hash(place, tmp_path) == record["sha256"]
    with pytest.raises(StudyError, match="already locked"):
        config.lock_plan(tmp_path)
    plan.write_text("other plan", encoding="utf-8")
    with pytest.raises(StudyError, match="edited"):
        config.locked_plan_hash(place, tmp_path)
    assert json.loads((tmp_path / "analysis-plan.lock.json").read_text(encoding="utf-8")) == record
