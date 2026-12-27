"""Simulated learners, the study's bookkeeping and the command line."""
import csv
import json
from dataclasses import replace

import numpy as np
import pytest

from app.services.fsrs_core import DEFAULT_PARAMETERS
from research.fsrs import cli, study, synthetic
from research.fsrs.batch_model import trace
from research.fsrs.objective import LOWER, UPPER

TINY = study.StudyConfig(learners=2, review_counts=(50, 100), test_cards=50)


def test_true_parameters():
    spread = np.array([synthetic.true_parameters(1, learner, 1.5) for learner in range(200)])
    assert ((LOWER <= spread) & (spread <= UPPER)).all()
    assert len({tuple(row) for row in spread}) == 200
    assert tuple(synthetic.true_parameters(1, 0, 0)) == DEFAULT_PARAMETERS


def test_same_seed_same_data_and_separate_streams():
    params = np.array(DEFAULT_PARAMETERS)
    first, again = (synthetic.training_reviews(params, 40, seed=1, learner=0) for _ in range(2))
    assert np.array_equal(first.rating, again.rating) and np.array_equal(first.elapsed_days, again.elapsed_days)
    for other in (
        synthetic.test_reviews(params, 40, seed=1, learner=0),
        synthetic.training_reviews(params, 40, seed=2, learner=0),
        synthetic.training_reviews(params, 40, seed=1, learner=1),
    ):
        assert not np.array_equal(first.rating, other.rating)


def test_simulated_reviews_follow_the_rules():
    truth = synthetic.true_parameters(2, 0, 0.6)
    data = synthetic.simulate(truth, 20_000, np.random.default_rng(2))
    rating, days = data.rating, data.elapsed_days
    after_again = rating[:, :-1] == 1
    same_day = days[:, 1:] == 0
    assert not same_day[~after_again].any()
    assert same_day[after_again].mean() == pytest.approx(0.8, abs=0.01)
    assert (rating[:, 1:][same_day] > 1).all()  # R is 1 on the same day
    grades = rating[:, 1:][rating[:, 1:] > 1]
    assert [(grades == grade).mean() for grade in (2, 3, 4)] == pytest.approx([0.12, 0.75, 0.13], abs=0.01)
    # Memory follows the true parameters: within each band, recall happens as often as R says.
    recall = trace(data, truth).recall_before[data.scored]
    remembered = data.recalled[data.scored]
    for low in (0.6, 0.7, 0.8, 0.9):
        band = (recall >= low) & (recall < low + 0.1)
        assert band.sum() > 500
        assert remembered[band].mean() == pytest.approx(recall[band].mean(), abs=0.03)
    # Planning follows the default parameters: 0.7 to 2.0 times S, whole days, at least one.
    planned = trace(data, DEFAULT_PARAMETERS).stability_before[data.scored]
    actual = days[data.scored]
    assert (actual >= np.maximum(np.floor(0.7 * planned), 1)).all()
    assert (actual <= np.maximum(np.ceil(2.0 * planned), 1)).all()


def test_a_shorter_history_is_the_start_of_the_longer_one():
    long = synthetic.training_reviews(np.array(DEFAULT_PARAMETERS), 30, seed=1, learner=0)
    assert np.array_equal(synthetic.first_cards(long, 10).rating, long.rating[:10])


@pytest.fixture(scope="module")
def report():
    return study.run_study(TINY)


def without_times(report):
    text = json.dumps(report, default=lambda value: pytest.fail(f"not JSON: {value!r}"))

    def clean(value):
        if isinstance(value, dict):
            return {key: clean(item) for key, item in value.items() if "seconds" not in key and key != "environment"}
        return [clean(item) for item in value] if isinstance(value, list) else value

    return clean(json.loads(text))


def test_parallel_and_serial_runs_are_equal(report):
    assert without_times(study.run_study(TINY, jobs=2)) == without_times(report)


def test_summary(report):
    assert len(report["runs"]) == 3 * 2 * 2 and len(report["summary"]) == 3 * 2
    row = report["summary"][0]
    runs = [run for run in report["runs"] if (run["scenario"], run["reviews"]) == ("main", 50)]
    assert row["loss_penalized"] == pytest.approx(np.mean([run["loss_penalized"] for run in runs]))
    change = [run["loss_penalized"] - run["loss_default"] for run in runs]
    assert (row["best_change"], row["worst_change"]) == (min(change), max(change))
    same = [run for run in report["runs"] if run["scenario"] == study.SAME]
    assert all(run["loss_truth"] == run["loss_default"] for run in same)
    assert all(row["gap_closed"] is None for row in report["summary"] if row["scenario"] == study.SAME)


def test_thresholds():
    row = {
        "scenario": study.MAIN, "loss_default": 0.43, "loss_penalized": 0.42, "gap_closed": 0.8,
        "worst_change": 0.005, "max_seconds_penalized": 9.9,
    }
    good = [row | {"reviews": count} for count in (100, 500, 2_000, 10_000)]
    checks = study.check_thresholds(good)
    assert len(checks) == 7 and all(check["passed"] for check in checks)
    bad = row | {"loss_penalized": 0.44, "gap_closed": 0.79, "worst_change": 0.02, "max_seconds_penalized": 10.0}
    checks = study.check_thresholds([bad | {"reviews": count} for count in (100, 2_000, 10_000)])
    assert len(checks) == 7 and not any(check["passed"] for check in checks)
    assert study.check_thresholds([row | {"scenario": study.FAR, "reviews": 100}]) == []


def test_command_line_writes_every_file(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(cli, "QUICK_CONFIG", replace(TINY, scenarios=(study.MAIN,)))
    assert cli.main(["study", "--quick", "--jobs", "1", "--seed", "3", "--out", str(tmp_path / "new")]) == 0
    folder = tmp_path / "new"
    assert {path.name for path in folder.iterdir()} == {
        "results.json", "summary.csv", "learners.csv", "learning_curve.png",
    }
    saved = json.loads((folder / "results.json").read_text(encoding="utf-8"))
    assert saved["config"]["seed"] == 3
    with (folder / "learners.csv").open(encoding="utf-8", newline="") as file:
        assert len(list(csv.DictReader(file))) == 4
    assert (folder / "learning_curve.png").read_bytes().startswith(b"\x89PNG")
    assert "too small" in capsys.readouterr().out


def test_command_line_fails_when_a_threshold_fails(report, tmp_path, monkeypatch):
    failed = {"reviews": 100, "check": "x", "value": 1.0, "limit": "<= 0", "passed": False}
    for passed, code in ((False, 1), (True, 0)):
        monkeypatch.setattr(cli, "run_study", lambda config, jobs, ok=passed: report | {
            "thresholds": [failed | {"passed": ok}],
        })
        assert cli.main(["study", "--out", str(tmp_path)]) == code
