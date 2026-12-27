"""The steps as a whole, on the simulated fixture."""
import csv
import json

import pytest

from research.fsrs.ev01 import charts, study
from research.fsrs.ev01.fixture import write_fixture
from research.fsrs.ev01.settings import (
    FIXTURE_SETTINGS,
    StudyError,
    Workspace,
    write_json,
)
from research.fsrs.ev01.source import FolderSource, download, read_selection


def quiet(_: str) -> None:
    pass


@pytest.fixture(scope="module")
def tuned(tmp_path_factory) -> Workspace:
    root = tmp_path_factory.mktemp("ev01")
    write_fixture(root / "source")
    place = Workspace(root / "data", root / "out", fixture=True)
    download(place, FolderSource(root / "source"), FIXTURE_SETTINGS, quiet)
    study.prepare(place, FIXTURE_SETTINGS, quiet)
    with pytest.raises(StudyError, match="run tune first"):
        study.report(place, FIXTURE_SETTINGS, jobs=1, say=quiet)
    study.tune(place, FIXTURE_SETTINGS, jobs=2, say=quiet)
    return place


def test_whole_run_gives_the_same_bytes_whatever_the_number_of_jobs(tuned):
    study.report(tuned, FIXTURE_SETTINGS, jobs=1, say=quiet)
    names = ("summary.json", "per-user.csv")
    first = [(tuned.out / name).read_bytes() for name in names]
    study.report(tuned, FIXTURE_SETTINGS, jobs=3, say=quiet)
    assert [(tuned.out / name).read_bytes() for name in names] == first

    summary = json.loads(first[0])
    assert set(summary["methods"]) == {"AVG", "SM2", "FSRS-D", "FSRS-O"}
    assert [(row["first"], row["second"]) for row in summary["comparisons"]] == list(study.COMPARISONS)
    assert len(summary["sm2Variants"]) == 8
    assert not any(row["leakSuspected"] for row in summary["shuffledLabels"])
    assert all(row["largestRecallDifference"] < 1e-9 and row["largestIntervalDifference"] == 0
               for row in summary["scalarCheck"])
    # Results name users by code only.
    text = first[0].decode() + first[1].decode() + tuned.config.read_text(encoding="utf-8")
    assert "userId" not in text and "user_id" not in text and "card_id" not in text
    rows = list(csv.DictReader(first[1].decode().splitlines()))
    assert [row["code"] for row in rows] == ["U01", "U02", "U03", "U04", "U05"]

    charts.draw_all(tuned)
    for name in ("calibration.png", "logloss.png", "reviews-needed.png"):
        header = (tuned.out / name).read_bytes()[:24]
        assert (int.from_bytes(header[16:20]), int.from_bytes(header[20:24])) == (1920, 1080)


def test_configuration_uses_the_tuning_group_only(tuned):
    config = json.loads(tuned.config.read_text(encoding="utf-8"))
    assert config["tuningUsers"] == list(config["tuningUserLoss"]) == ["C01", "C02", "C03"]
    assert config["sm2VariantLoss"][config["sm2Variant"]] == min(config["sm2VariantLoss"].values())
    assert config["lamLoss"][f"{config['lam']:g}"] == min(config["lamLoss"].values())


def test_locked_configuration_is_not_overwritten(tuned):
    original = tuned.config.read_text(encoding="utf-8")
    try:
        study.tune(tuned, FIXTURE_SETTINGS, jobs=2, say=quiet)  # the same result is fine
        write_json(json.loads(original) | {"lam": 99.0}, tuned.config)
        with pytest.raises(StudyError, match="locked"):
            study.tune(tuned, FIXTURE_SETTINGS, jobs=2, say=quiet)
        assert json.loads(tuned.config.read_text(encoding="utf-8"))["lam"] == 99.0
    finally:
        tuned.config.write_text(original, encoding="utf-8", newline="\n")


@pytest.mark.parametrize("change, message", [
    ({"planSha256": "other"}, "another analysis plan"), ({"settings": {}}, "other settings"),
])
def test_report_refuses_a_foreign_configuration(tuned, change, message):
    original = tuned.config.read_text(encoding="utf-8")
    try:
        write_json(json.loads(original) | change, tuned.config)
        with pytest.raises(StudyError, match=message):
            study.report(tuned, FIXTURE_SETTINGS, jobs=1, say=quiet)
    finally:
        tuned.config.write_text(original, encoding="utf-8", newline="\n")


def test_report_refuses_a_user_in_both_groups(tuned):
    original = read_selection(tuned)
    users = [dict(entry) for entry in original["users"]]
    users[-1]["userId"] = users[0]["userId"]
    try:
        write_json(original | {"users": users}, tuned.selection)
        with pytest.raises(StudyError, match="both groups"):
            study.report(tuned, FIXTURE_SETTINGS, jobs=1, say=quiet)
    finally:
        write_json(original, tuned.selection)


def test_lambda_list_grows_only_at_its_ends():
    assert study._extension({1.0: 0.3, 2.0: 0.2, 4.0: 0.3}) == []
    assert study._extension({1.0: 0.3, 2.0: 0.2}) == [4.0, 8.0]
    assert study._extension({1.0: 0.1, 2.0: 0.2}) == [0.5, 0.25]


def test_enough_reviews_needs_every_longer_history_to_be_better():
    def rows(*verdicts: str) -> list[dict]:
        return [{"reviews": 10 ** index, "verdict": verdict} for index, verdict in enumerate(verdicts)]

    assert study._enough(rows("better", "no clear difference", "better", "better")) == 100
    assert study._enough(rows("better", "better")) == 1
    assert study._enough(rows("better", "worse")) is None


def test_supplement_picks_one_lambda_per_level(tuned):
    study.report(tuned, FIXTURE_SETTINGS, jobs=2, say=quiet)
    study.supplement(tuned, FIXTURE_SETTINGS, jobs=2, say=quiet)
    result = json.loads((tuned.out / "supplement.json").read_text(encoding="utf-8"))
    assert [row["reviews"] for row in result["levels"]] == [100, 500]
    for row in result["levels"]:
        assert row["tuningLoss"][f"{row['lam']:g}"] == min(row["tuningLoss"].values())
        assert row["mean"] == pytest.approx(row["meanFitted"] - row["meanDefault"])
    study.diagnose(tuned, FIXTURE_SETTINGS, jobs=2, say=quiet)
    latest = json.loads((tuned.out / "diagnosis.json").read_text(encoding="utf-8"))
    assert [(row["reviews"], row["lam"]) for row in latest["levels"]] == [
        (row["reviews"], row["lam"]) for row in result["levels"]
    ]
    assert latest["levels"][0]["mean"] != result["levels"][0]["mean"]
