"""Exercise the guarded example backfill without an application database."""

from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from copy import deepcopy
from typing import Any
from uuid import UUID

import pytest
from app.seeds import sprint8_vocabulary_examples as seed

TARGETS = [
    {"id": UUID(int=1), "topic_id": UUID(int=3), "level_id": UUID(int=4), "word": "hat",
     "part_of_speech": "noun", "example": "This is my brother's hat."},
    {"id": UUID(int=2), "topic_id": UUID(int=3), "level_id": UUID(int=4), "word": "shirt",
     "part_of_speech": "noun", "example": "This shirt has buttons."},
]


class FakeExamples:
    def __init__(self) -> None:
        self.rows = [dict(TARGETS[0], example="  "), dict(TARGETS[1], example=None)]
        self.fail_id: UUID | None = None
        self.writes = 0

    @contextmanager
    def transaction(self) -> Iterator[None]:
        before = deepcopy(self.rows)
        try:
            yield
        except Exception:
            self.rows = before
            raise

    def read(self, ids: Sequence[UUID]) -> list[dict[str, Any]]:
        return [row for row in self.rows if row["id"] in ids]

    def update_example(self, change: seed.Change) -> int:
        self.writes += 1
        if change.id == self.fail_id:
            return 0
        for row in self.rows:
            if row["id"] == change.id and (row["example"] is None or not row["example"].strip(" ")):
                row["example"] = change.example
                return 1
        return 0


def test_dry_run_then_backfill_and_rerun() -> None:
    repo = FakeExamples()
    changes = seed.run(repo, TARGETS)
    assert [change.previous for change in changes] == ["  ", None]
    assert repo.writes == 0
    recorded = []
    assert seed.run(repo, TARGETS, apply=True, record=recorded.extend) == changes
    assert recorded == changes and repo.rows == TARGETS and repo.writes == 2
    assert seed.run(repo, TARGETS, apply=True, record=recorded.extend) == []
    assert recorded == changes and repo.writes == 2
    sql = seed.rollback_sql(changes)
    assert "E'  '" in sql and "NULL::text" in sql
    assert "brother''s hat" in sql
    assert "v.example IS NOT DISTINCT FROM changes.applied" in sql


@pytest.mark.parametrize("problem", ["missing", "identity", "nonblank"])
def test_conflicts_stop_all_writes(problem: str) -> None:
    repo = FakeExamples()
    if problem == "missing":
        repo.rows.pop()
        message = "Missing Vocabulary"
    elif problem == "identity":
        repo.rows[1]["level_id"] = UUID(int=5)
        message = "differs in level_id"
    else:
        repo.rows[1]["example"] = "Existing content."
        message = "different nonblank example"
    before = deepcopy(repo.rows)
    with pytest.raises(seed.ExampleSeedError, match=message):
        seed.run(repo, TARGETS, apply=True)
    assert repo.rows == before and repo.writes == 0


def test_row_count_mismatch_rolls_back_all_updates() -> None:
    repo = FakeExamples()
    repo.fail_id = UUID(int=2)
    before = deepcopy(repo.rows)
    recorded: list[seed.Change] = []
    with pytest.raises(seed.ExampleSeedError, match="got 0"):
        seed.run(repo, TARGETS, apply=True, record=recorded.extend)
    assert repo.rows == before and repo.writes == 2 and not recorded


def test_failed_audit_write_rolls_back_all_updates() -> None:
    def fail(_: Sequence[seed.Change]) -> None:
        raise OSError("Cannot record original values")

    repo = FakeExamples()
    before = deepcopy(repo.rows)
    with pytest.raises(OSError, match="Cannot record"):
        seed.run(repo, TARGETS, apply=True, record=fail)
    assert repo.rows == before and repo.writes == 2
