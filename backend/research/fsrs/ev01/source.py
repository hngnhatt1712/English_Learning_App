"""Choose the users and fetch their files, and nothing else (plan B1, phase C)."""
import json
import os
import shutil
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

import numpy as np

from research.fsrs.ev01.history import (
    FilterCounts,
    History,
    UserData,
    clean,
    read_rows,
    to_user_data,
)
from research.fsrs.ev01.settings import (
    CARD_STREAM,
    DATASET,
    MAX_DOWNLOAD_BYTES,
    REVISION,
    SAMPLE_STREAM,
    Settings,
    StudyError,
    Workspace,
    locked_plan_hash,
    sha256,
    write_json,
)

ATTEMPTS = 5


@dataclass(frozen=True)
class RemoteFile:
    path: str
    size: int
    sha256: str | None


class Source(Protocol):
    @property
    def revision(self) -> str: ...

    def files(self) -> dict[int, RemoteFile]: ...

    def fetch(self, file: RemoteFile, directory: Path) -> Path: ...


class HubSource:
    """Hugging Face, always at one commit. The login token stays inside huggingface_hub."""

    revision = REVISION

    def __init__(self) -> None:
        os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")

    def files(self) -> dict[int, RemoteFile]:
        from huggingface_hub import HfApi

        tree: Any = _retry(lambda: list(HfApi().list_repo_tree(
            DATASET, path_in_repo="revlogs", repo_type="dataset", revision=REVISION, recursive=True,
        )))
        return {
            int(entry.path.split("/")[1].removeprefix("user_id=")):
                RemoteFile(entry.path, entry.size, entry.lfs.sha256 if entry.lfs else None)
            for entry in tree if entry.path.endswith("/data.parquet")
        }

    def fetch(self, file: RemoteFile, directory: Path) -> Path:
        from huggingface_hub import hf_hub_download

        # Files land in ``directory`` under their own path. An interrupted download is resumed.
        return Path(_retry(lambda: hf_hub_download(
            DATASET, file.path, repo_type="dataset", revision=REVISION, local_dir=directory,
        )))


@dataclass(frozen=True)
class FolderSource:
    """A local folder with the same layout, for the fixture and the tests."""

    folder: Path
    revision: str = "fixture"

    def files(self) -> dict[int, RemoteFile]:
        return {
            int(path.parent.name.removeprefix("user_id=")):
                RemoteFile(path.relative_to(self.folder).as_posix(), path.stat().st_size, sha256(path))
            for path in self.folder.glob("revlogs/user_id=*/data.parquet")
        }

    def fetch(self, file: RemoteFile, directory: Path) -> Path:
        target = directory / file.path
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(self.folder / file.path, target)
        return target


def draw_order(users: list[int], seed: int) -> list[int]:
    """Return every user in random order: tuning group, report group, then the reserves."""
    return [int(user) for user in np.random.default_rng([seed, SAMPLE_STREAM]).permutation(sorted(users))]


def group_codes(settings: Settings) -> list[str]:
    return [f"C{number:02}" for number in range(1, settings.tune_users + 1)] + [
        f"U{number:02}" for number in range(1, settings.report_users + 1)
    ]


def clean_user(path: Path, user: int, settings: Settings) -> tuple[History, FilterCounts]:
    rng = np.random.default_rng([settings.seed, CARD_STREAM, user])
    return clean(read_rows(path), rng, max_reviews=settings.max_reviews)


def scored_counts(history: History) -> tuple[int, int]:
    """Return how many training and test reviews can be scored. Outcomes are not looked at."""
    if history.card.size == 0:
        return 0, 0
    data: UserData = to_user_data(history)
    return int(data.dataset.scored_train.sum()), int(data.dataset.scored_test.sum())


def download(place: Workspace, source: Source, settings: Settings, say: Callable[[str], None] = print) -> None:
    """Fetch the chosen users and write ``selection.json`` next to the data.

    A user with too few scored reviews is replaced by the next reserve. Running it again reuses
    every file whose checksum is right and gives the same selection.
    """
    plan = locked_plan_hash(place)
    files, codes = source.files(), group_codes(settings)
    queue = draw_order(list(files), settings.seed)
    if len(queue) < len(codes):
        raise StudyError(f"{len(codes)} users are needed, the source has {len(queue)}")
    expected = sum(files[user].size for user in queue[:len(codes)])
    say(f"{len(files)} users available. Expected download: {len(codes)} files, {expected / 1e6:.1f} MB, "
        f"plus replacements. Folder: {place.data}")
    if expected > MAX_DOWNLOAD_BYTES:
        raise StudyError("the download would exceed 2 GB")

    reserves, fetched = iter(queue[len(codes):]), 0
    chosen: list[dict[str, Any]] = []
    replaced: list[dict[str, Any]] = []
    for code, first in zip(codes, queue, strict=False):
        user = first
        while True:
            file = files[user]
            fetched += file.size
            if fetched > MAX_DOWNLOAD_BYTES:
                raise StudyError("the replacements would push the download over 2 GB")
            path, digest = _fetch_checked(source, file, place.raw)
            learn, test = scored_counts(clean_user(path, user, settings)[0])
            if learn >= settings.min_scored_train and test >= settings.min_scored_test:
                chosen.append({"code": code, "userId": user, "path": file.path, "sha256": digest,
                               "bytes": file.size})
                break
            replaced.append({"code": code, "userId": user, "scoredTrain": learn, "scoredTest": test})
            say(f"{code}: {learn} scored training and {test} test reviews are too few, taking a reserve")
            replacement = next(reserves, None)
            if replacement is None:
                raise StudyError("no reserve users are left")
            user = replacement
    write_json({
        "notice": "Contains user IDs. Keep this file outside the repository.",
        "dataset": DATASET, "revision": source.revision, "planSha256": plan, "seed": settings.seed,
        "users": chosen, "replaced": replaced,
    }, place.selection)
    say(f"{len(chosen)} users ready, {len(replaced)} replaced, {fetched / 1e6:.1f} MB of raw files")


def read_selection(place: Workspace) -> dict[str, Any]:
    if not place.selection.exists():
        raise StudyError("no users have been chosen yet: run download first")
    return json.loads(place.selection.read_text(encoding="utf-8"))


def _fetch_checked(source: Source, file: RemoteFile, directory: Path) -> tuple[Path, str]:
    cached = directory / file.path
    if cached.exists() and file.sha256 and sha256(cached) == file.sha256:
        return cached, file.sha256
    path = source.fetch(file, directory)
    digest = sha256(path)
    if file.sha256 and digest != file.sha256:
        raise StudyError(f"checksum mismatch, delete the file and try again: {path}")
    return path, digest


def _retry[Result](action: Callable[[], Result]) -> Result:
    from httpx import TransportError

    for attempt in range(ATTEMPTS):
        try:
            return action()
        except (TransportError, ConnectionError, TimeoutError):
            if attempt == ATTEMPTS - 1:
                raise
            time.sleep(2 ** attempt)
    raise AssertionError("unreachable")
