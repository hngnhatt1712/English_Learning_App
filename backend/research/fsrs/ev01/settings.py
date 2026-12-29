"""Sizes, seeds and folders of the study. The numbers follow the locked analysis plan."""
import hashlib
import json
import os
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[4]
DOCS = REPO / "docs" / "research" / "anki-evaluation"
DATA_DIR_VARIABLE = "FSRS_DATA_DIR"

DATASET = "open-spaced-repetition/anki-revlogs-10k"
REVISION = "75299740cff05894ef42d7ad990666691efdd2da"
MAX_DOWNLOAD_BYTES = 2_000_000_000


class StudyError(RuntimeError):
    """The study cannot go on; the message says what to do."""


@dataclass(frozen=True)
class Settings:
    seed: int = 20261224
    tune_users: int = 20
    report_users: int = 50
    max_reviews: int = 100_000
    min_scored_train: int = 1_000
    min_scored_test: int = 200
    lambdas: tuple[float, ...] = (0.5, 1, 2, 4, 8, 16)
    max_lambda_extensions: int = 3
    review_levels: tuple[int, ...] = (100, 500, 2_000, 10_000)
    resamples: int = 10_000
    checked_cards: int = 3


# Simulated users, only to see that every step runs.
FIXTURE_SETTINGS = Settings(
    tune_users=3, report_users=5, lambdas=(1, 4, 16), max_lambda_extensions=0, review_levels=(100, 500),
    resamples=500,
)

# Every random choice has its own stream, so changing one never moves another.
SAMPLE_STREAM, CARD_STREAM, SHUFFLE_STREAM, BOOTSTRAP_STREAM, CHECK_STREAM = range(5)


@dataclass(frozen=True)
class Workspace:
    """Where one run reads and writes. ``data`` holds user data and never lies in the repo."""

    data: Path
    out: Path
    fixture: bool = False

    def __post_init__(self) -> None:
        reject_repo_path(self.data)

    @property
    def raw(self) -> Path:
        return self.data / "raw"

    @property
    def prepared(self) -> Path:
        return self.data / "prepared"

    @property
    def selection(self) -> Path:
        return self.data / "selection.json"

    @property
    def config(self) -> Path:
        return self.out / "config.json"

    @property
    def summary(self) -> Path:
        return self.out / "summary.json"


def workspace(*, fixture: bool = False, out: Path | None = None) -> Workspace:
    configured = os.environ.get(DATA_DIR_VARIABLE)
    if configured:
        data = Path(configured)
    elif local := os.environ.get("LOCALAPPDATA"):
        data = Path(local) / "OwlaResearch" / "fsrs-ev-01"
    else:
        data = Path.home() / ".local" / "share" / "owla-research" / "fsrs-ev-01"
    if fixture:
        data /= "fixture"
    return Workspace(data=data.resolve(), out=out or (data / "results" if fixture else DOCS), fixture=fixture)


def reject_repo_path(path: Path) -> None:
    """The licence forbids passing the data on, so it must not be able to reach Git."""
    if path.resolve().is_relative_to(REPO):
        raise StudyError(f"{path} is inside the repository. Point {DATA_DIR_VARIABLE} somewhere else.")


def lock_plan(directory: Path = DOCS) -> dict[str, Any]:
    """Record the plan's hash once. A locked plan is never locked again."""
    lock = directory / "analysis-plan.lock.json"
    if lock.exists():
        raise StudyError(f"the plan is already locked: {lock}")
    record = {
        "file": "analysis-plan.md",
        "sha256": sha256(directory / "analysis-plan.md"),
        "lockedAt": datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z"),
    }
    write_json(record, lock)
    return record


def locked_plan_hash(place: Workspace, directory: Path = DOCS) -> str:
    """Return the locked hash, or refuse when the plan is unlocked or was edited afterwards."""
    if place.fixture:
        return "fixture"
    lock = directory / "analysis-plan.lock.json"
    if not lock.exists():
        raise StudyError("the analysis plan is not locked yet: run lock-plan first")
    expected = json.loads(lock.read_text(encoding="utf-8"))["sha256"]
    if sha256(directory / "analysis-plan.md") != expected:
        raise StudyError("analysis-plan.md was edited after it was locked")
    return str(expected)


def sha256(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def write_json(document: Any, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(document, ensure_ascii=False, indent=2, allow_nan=False)
    path.write_text(text + "\n", encoding="utf-8", newline="\n")
