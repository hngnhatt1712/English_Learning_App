"""The steps between the downloaded files and ``summary.json`` (plan B2, B5 to B10)."""
import csv
import json
import platform
from collections.abc import Callable, Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict
from importlib.metadata import version
from pathlib import Path
from typing import Any

import numpy as np

from research.fsrs.ev01 import analysis, metrics, sm2
from research.fsrs.ev01.analysis import METHODS
from research.fsrs.ev01.history import save_history, to_user_data
from research.fsrs.ev01.settings import (
    BOOTSTRAP_STREAM,
    CHECK_STREAM,
    DATASET,
    Settings,
    StudyError,
    Workspace,
    locked_plan_hash,
    sha256,
    write_json,
)
from research.fsrs.ev01.source import clean_user, read_selection

COMPARISONS = (("FSRS-D", "SM2"), ("FSRS-O", "FSRS-D"), ("FSRS-D", "AVG"))
CALIBRATION_METHODS = ("SM2", "FSRS-D", "FSRS-O")
MAX_DAY_MISMATCH = 0.001
LEAK_MARGIN = 0.002
SUPPLEMENT_LAMBDAS = (0.0078125, 0.03125, 0.125, 0.5, 2.0, 8.0, 32.0, 128.0, 512.0)
Say = Callable[[str], None]


def prepare(place: Workspace, settings: Settings, say: Say = print) -> None:
    """Clean every chosen user and write the filter table. No prediction is made here."""
    locked_plan_hash(place)
    selection = read_selection(place)
    users = []
    for entry in selection["users"]:
        path = place.raw / entry["path"]
        if sha256(path) != entry["sha256"]:
            raise StudyError(f"{entry['code']}: the raw file changed after the download")
        history, counts = clean_user(path, entry["userId"], settings)
        dataset = to_user_data(history).dataset
        save_history(history, _prepared(place, entry["code"]))
        users.append({"code": entry["code"], **counts.as_dict(),
                      "scoredTrain": int(dataset.scored_train.sum()),
                      "scoredTest": int(dataset.scored_test.sum())})
    groups = {}
    for name, letter in (("tuning", "C"), ("report", "U")):
        members = [user for user in users if user["code"][0] == letter]
        total = {key: sum(user[key] for user in members) for key in members[0] if key != "code"}
        share = total["different_days"] / max(total["compared_days"], 1)
        groups[name] = {
            "users": len(members), **total, "differentDayShare": share,
            "usersOverDayLimit": [user["code"] for user in members
                                  if user["different_days"] > MAX_DAY_MISMATCH * user["compared_days"]],
            "cappedUsers": [user["code"] for user in members if user["kept_reviews"] < user["clean_reviews"]],
        }
        say(f"{name}: {len(members)} users, {total['raw_reviews']:,} raw and {total['kept_reviews']:,} kept "
            f"reviews, {share:.4%} of the day gaps differ")
        if share > MAX_DAY_MISMATCH:
            raise StudyError(f"{name}: day_offset and elapsed_days disagree too often, find out why first")
    replaced = [{key: entry[key] for key in ("code", "scoredTrain", "scoredTest")}
                for entry in selection["replaced"]]
    write_json({"groups": groups, "replaced": replaced, "users": users}, place.data / "filters.json")


def tune(place: Workspace, settings: Settings, *, jobs: int, say: Say = print) -> None:
    """Choose the SM-2 variant and ``lam`` on the tuning group, then lock them in ``config.json``."""
    plan = locked_plan_hash(place)
    selection = read_selection(place)
    codes = _codes(selection, "C")
    paths = [_prepared(place, code) for code in codes]
    with ProcessPoolExecutor(jobs) as pool:
        by_user = list(pool.map(analysis.tune_variants, paths))
        variants = {
            variant.name: _mean([losses[variant.name] for losses in by_user]) for variant in sm2.VARIANTS
        }
        lambdas: dict[float, float] = {}
        wanted = [float(value) for value in settings.lambdas]
        extensions = 0
        while wanted:
            tasks = [(path, lam) for lam in wanted for path in paths]
            losses = list(pool.map(analysis.tune_lambda, *zip(*tasks, strict=True)))
            for index, lam in enumerate(wanted):
                lambdas[lam] = _mean(losses[index * len(paths):(index + 1) * len(paths)])
                say(f"lam {lam:g}: {lambdas[lam]:.6f}")
            wanted = _extension(lambdas) if extensions < settings.max_lambda_extensions else []
            extensions += bool(wanted)
    lam = min(sorted(lambdas), key=lambdas.__getitem__)
    chosen = min(variants, key=variants.__getitem__)
    document = {
        "notice": "Chosen on the tuning group only. The report refuses to run without this file.",
        "dataset": DATASET, "revision": selection["revision"], "planSha256": plan,
        "selectionSeed": selection["seed"], "settings": asdict(settings), "tuningUsers": codes,
        "sm2Variant": chosen, "sm2VariantLoss": variants,
        "lam": lam, "lamLoss": {f"{key:g}": lambdas[key] for key in sorted(lambdas)},
        "lamExtensions": extensions, "lamAtEdge": bool(lam in (min(lambdas), max(lambdas))),
        "tuningUserLoss": dict(zip(codes, by_user, strict=True)),
    }
    if place.config.exists() and json.loads(place.config.read_text(encoding="utf-8")) != _as_json(document):
        raise StudyError(f"{place.config} is locked and this run gave something else; it was not changed")
    write_json(document, place.config)
    say(f"locked: SM-2 variant {chosen} ({variants[chosen]:.4f}), lam {lam:g} ({lambdas[lam]:.4f})")


def report(place: Workspace, settings: Settings, *, jobs: int, say: Say = print) -> None:
    """Evaluate the report group with the locked configuration and write the results."""
    plan = locked_plan_hash(place)
    if not place.config.exists():
        raise StudyError("no locked configuration: run tune first")
    config = json.loads(place.config.read_text(encoding="utf-8"))
    if config["planSha256"] != plan:
        raise StudyError("config.json belongs to another analysis plan")
    if config["settings"] != _as_json(asdict(settings)):
        raise StudyError("config.json was made with other settings")
    selection = read_selection(place)
    codes = _codes(selection, "U")
    if set(codes) & set(config["tuningUsers"]) or _shared_users(selection):
        raise StudyError("a user is in both groups")
    variant, lam = config["sm2Variant"], config["lam"]
    checked = [codes[index] for index in np.sort(np.random.default_rng(
        [settings.seed, CHECK_STREAM]).choice(len(codes), settings.checked_cards, replace=False))]

    def spread(items: Sequence[str]) -> list[list[Any]]:
        return [[_prepared(place, code) for code in items], list(items), [variant] * len(items),
                [lam] * len(items), [settings] * len(items)]

    records, recalled, recall = [], [], []
    with ProcessPoolExecutor(jobs) as pool:
        for record, labels, predictions in pool.map(analysis.report_user, *spread(codes)):
            records.append(record)
            recalled.append(labels)
            recall.append(predictions)
            say(f"{record['code']} done")
        checks = list(pool.map(analysis.check_card, *spread(checked)))
    summary = {
        "notice": "Offline research on real Anki histories. Measures prediction, not learning.",
        "dataset": DATASET, "revision": selection["revision"], "planSha256": plan,
        "configSha256": sha256(place.config), "sm2Variant": variant, "lam": lam,
        "settings": asdict(settings),
        "environment": {"python": platform.python_version()} | {
            name: version(name) for name in ("numpy", "scipy", "pyarrow")
        },
        "filters": {key: value for key, value in json.loads(
            (place.data / "filters.json").read_text(encoding="utf-8")).items() if key != "users"},
        **summarize(records, settings),
        "calibrationCurve": calibration_curve(recalled, recall),
        "scalarCheck": checks,
    }
    write_json(summary, place.summary)
    write_csv(records, place.out / "per-user.csv")
    for item in summary["comparisons"]:
        low, high = item["ci95"]
        say(f"{item['first']} - {item['second']}: {item['mean']:+.4f} [{low:+.4f}; {high:+.4f}], "
            f"first better for {item['firstBetterShare']:.0%}: {item['verdict']}")


def supplement(place: Workspace, settings: Settings, *, jobs: int, say: Say = print) -> None:
    """Repeat plan B9 with one ``lam`` per history length, chosen on the tuning group.

    This was added after the plan was locked; see ``analysis-plan-changes.md``.
    """
    locked_plan_hash(place)
    if not place.summary.exists():
        raise StudyError("no results yet: run report first")
    summary = json.loads(place.summary.read_text(encoding="utf-8"))
    selection = read_selection(place)
    tuning = [_prepared(place, code) for code in _codes(selection, "C")]
    codes = _codes(selection, "U")
    default = _default_losses(place)
    options: dict[str, Any] = {"seed": (settings.seed, BOOTSTRAP_STREAM), "resamples": settings.resamples}
    lambdas = SUPPLEMENT_LAMBDAS[::4] if place.fixture else SUPPLEMENT_LAMBDAS
    rows = []
    with ProcessPoolExecutor(jobs) as pool:
        for count in settings.review_levels:
            tasks = [(path, count, lam) for lam in lambdas for path in tuning]
            losses = list(pool.map(analysis.level_loss, *zip(*tasks, strict=True)))
            by_lambda = {}
            for index, lam in enumerate(lambdas):
                part = [loss for loss in losses[index * len(tuning):(index + 1) * len(tuning)] if loss is not None]
                if part:
                    by_lambda[lam] = _mean(part)
            if not by_lambda:
                continue
            lam = min(by_lambda, key=by_lambda.__getitem__)
            say(f"{count} reviews: lam {lam:g} from the tuning group")
            tested = pool.map(analysis.level_loss, *zip(
                *[(_prepared(place, code), count, lam) for code in codes], strict=True))
            pairs = [(loss, default[code]) for code, loss in zip(codes, tested, strict=True) if loss is not None]
            if pairs:
                fitted, baseline = [pair[0] for pair in pairs], [pair[1] for pair in pairs]
                rows.append({
                    "reviews": count, "lam": lam, **metrics.compare(fitted, baseline, **options),
                    "meanFitted": _mean(fitted), "meanDefault": _mean(baseline),
                    "worstUser": float(np.max(np.subtract(fitted, baseline))),
                    "tuningLoss": {f"{key:g}": value for key, value in by_lambda.items()},
                })
                say(f"{count} reviews: {rows[-1]['mean']:+.4f} {rows[-1]['ci95']} {rows[-1]['verdict']}")
    write_json({
        "notice": "Supplementary analysis, added after the plan was locked: analysis-plan-changes.md.",
        "planSha256": summary["planSha256"], "configSha256": summary["configSha256"],
        "smallestLevelBetterFromThereOn": _enough(rows), "levels": rows,
    }, place.out / "supplement.json")


def diagnose(place: Workspace, settings: Settings, *, jobs: int, say: Say = print) -> None:
    """Repeat the supplement with the latest instead of the first reviews, and nothing else changed.

    A diagnosis thought of after the results were seen; see ``analysis-plan-changes.md``.
    """
    locked_plan_hash(place)
    source = place.out / "supplement.json"
    if not source.exists():
        raise StudyError("no supplementary results yet: run supplement first")
    supplementary = json.loads(source.read_text(encoding="utf-8"))
    codes = _codes(read_selection(place), "U")
    default = _default_losses(place)
    options: dict[str, Any] = {"seed": (settings.seed, BOOTSTRAP_STREAM), "resamples": settings.resamples}
    rows = []
    with ProcessPoolExecutor(jobs) as pool:
        for level in supplementary["levels"]:
            count, lam = level["reviews"], level["lam"]
            losses = pool.map(analysis.level_loss, *zip(
                *[(_prepared(place, code), count, lam, True) for code in codes], strict=True))
            pairs = [(loss, default[code]) for code, loss in zip(codes, losses, strict=True) if loss is not None]
            rows.append({"reviews": count, "lam": lam, **metrics.compare(
                [pair[0] for pair in pairs], [pair[1] for pair in pairs], **options)})
            say(f"latest {count} reviews: {rows[-1]['mean']:+.4f} {rows[-1]['ci95']} {rows[-1]['verdict']}")
    write_json({
        "notice": "Diagnosis added after the results were seen: analysis-plan-changes.md.",
        "planSha256": supplementary["planSha256"], "configSha256": supplementary["configSha256"], "levels": rows,
    }, place.out / "diagnosis.json")


def summarize(records: Sequence[dict[str, Any]], settings: Settings) -> dict[str, Any]:
    """Average over users, one vote each. Every interval redraws the same users."""
    options: dict[str, Any] = {"seed": (settings.seed, BOOTSTRAP_STREAM), "resamples": settings.resamples}
    loss = {name: [record["methods"][name]["logLoss"] for record in records] for name in METHODS}
    sizes = np.array([record["scoredTest"] for record in records])
    methods = {}
    for name in METHODS:
        areas = [record["methods"][name]["auc"] for record in records]
        methods[name] = {
            "logLoss": metrics.mean_interval(loss[name], **options),
            "calibrationError": metrics.mean_interval(
                [record["methods"][name]["calibrationError"] for record in records], **options),
            "auc": metrics.mean_interval([area for area in areas if area is not None], **options),
            "usersWithoutAuc": sum(area is None for area in areas),
            "logLossPerReview": float(np.dot(loss[name], sizes) / sizes.sum()),
        }
    variants = []
    for variant in sm2.VARIANTS:
        rows = [record["variants"][variant.name] for record in records]
        losses = [row["logLoss"] for row in rows]
        scales = [row["scale"] for row in rows]
        low, high = sm2.SCALE_RANGE
        variants.append({
            "variant": variant.name, "logLoss": metrics.mean_interval(losses, **options),
            "fsrsDefaultMinusThis": metrics.compare(loss["FSRS-D"], losses, **options),
            "medianScale": float(np.median(scales)),
            "scalesAtLimit": sum(scale < low * 1.001 or scale > high * 0.999 for scale in scales),
            "cappedReviews": sum(row["cappedReviews"] for row in rows),
        })
    return {
        "methods": methods,
        "comparisons": [{"first": first, "second": second, **metrics.compare(loss[first], loss[second], **options)}
                        for first, second in COMPARISONS],
        "sm2Variants": variants,
        "optimizerFallbacks": sum(record["optimizer"]["fallback"] is not None for record in records),
        "reviewsNeeded": reviews_needed(records, settings),
        "shuffledLabels": shuffled_labels(records, options),
        "unusualUsers": unusual_users(records),
    }


def reviews_needed(records: Sequence[dict[str, Any]], settings: Settings) -> dict[str, Any]:
    """Compare personal with default parameters by history length (plan B9)."""
    options: dict[str, Any] = {"seed": (settings.seed, BOOTSTRAP_STREAM), "resamples": settings.resamples}
    counts = [str(count) for count in settings.review_levels]

    def rows(members: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
        result = []
        for count in counts:
            group = [record for record in members if record["levels"][count] is not None]
            if not group:
                continue
            fitted = [record["levels"][count]["logLoss"] for record in group]
            default = [record["methods"]["FSRS-D"]["logLoss"] for record in group]
            result.append({
                "reviews": int(count), **metrics.compare(fitted, default, **options),
                "meanFitted": _mean(fitted), "meanDefault": _mean(default),
                "worstUser": float(np.max(np.subtract(fitted, default))),
                "fallbacks": sum(record["levels"][count]["fallback"] is not None for record in group),
            })
        return result

    everyone = rows(records)
    full = [record for record in records if record["levels"][counts[-1]] is not None]
    return {"smallestLevelBetterFromThereOn": _enough(everyone), "levels": everyone,
            "sameUsersAtEveryLevel": rows(full) if full else []}


def shuffled_labels(records: Sequence[dict[str, Any]], options: dict[str, Any]) -> list[dict[str, Any]]:
    """With random labels nothing can beat AVG, unless a method has seen the answers."""
    average = [record["shuffled"]["AVG"] for record in records]
    rows = []
    for name in METHODS[1:]:
        row = metrics.compare([record["shuffled"][name] for record in records], average, **options)
        leak = row["mean"] < -LEAK_MARGIN and row["ci95"][1] < 0
        rows.append({"method": name, **row, "leakSuspected": leak})
    return rows


def unusual_users(records: Sequence[dict[str, Any]], count: int = 3) -> dict[str, Any]:
    def change(record: dict[str, Any]) -> float:
        return record["methods"]["FSRS-D"]["logLoss"] - record["methods"]["SM2"]["logLoss"]

    facts = ("code", "cards", "reviews", "scoredTest", "recallTrain", "recallTest", "medianDaysTest",
             "sameDayShare", "hardShare", "easyShare")
    ranked = sorted(records, key=change)
    describe = [{key: record[key] for key in facts} | {"fsrsDefaultMinusSm2": change(record)} for record in ranked]
    return {"fsrsBest": describe[:count], "fsrsWorst": describe[::-1][:count]}


def calibration_curve(
    recalled: Sequence[np.ndarray], recall: Sequence[dict[str, np.ndarray]],
) -> dict[str, list[dict[str, float]]]:
    """Pool the test reviews with weight 1 / (the user's reviews), so every user counts the same."""
    labels = np.concatenate(recalled)
    weights = np.concatenate([np.full(part.size, 1 / part.size) for part in recalled])
    curve = {}
    for name in CALIBRATION_METHODS:
        points = metrics.calibration_bins(np.concatenate([part[name] for part in recall]), labels, weights)
        curve[name] = [{"predicted": float(p), "observed": float(o), "share": float(s)}
                       for p, o, s in zip(*points, strict=True)]
    return curve


def write_csv(records: Sequence[dict[str, Any]], path: Path) -> None:
    rows = []
    for record in records:
        row = {key: value for key, value in record.items() if not isinstance(value, dict)}
        for name in METHODS:
            for key, value in record["methods"][name].items():
                row[f"{key}_{name}"] = value
        for name, result in record["variants"].items():
            row[f"logLoss_SM2[{name}]"] = result["logLoss"]
        for count, result in record["levels"].items():
            row[f"logLoss_FSRS-O_first{count}"] = None if result is None else result["logLoss"]
        row["optimizerFallback"] = record["optimizer"]["fallback"]
        rows.append(row)
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def _enough(rows: Sequence[dict[str, Any]]) -> int | None:
    """Return the shortest history from which on personal parameters are always clearly better."""
    enough = None
    for row in reversed(rows):
        if row["verdict"] != "better":
            break
        enough = row["reviews"]
    return enough


def _extension(lambdas: dict[float, float]) -> list[float]:
    """Return two more values when the best one lies at an end of the list."""
    best, low, high = min(sorted(lambdas), key=lambdas.__getitem__), min(lambdas), max(lambdas)
    if best == high:
        return [high * 2, high * 4]
    return [low / 2, low / 4] if best == low else []


def _default_losses(place: Workspace) -> dict[str, float]:
    with (place.out / "per-user.csv").open(encoding="utf-8", newline="") as file:
        return {row["code"]: float(row["logLoss_FSRS-D"]) for row in csv.DictReader(file)}


def _prepared(place: Workspace, code: str) -> Path:
    return place.prepared / f"{code}.npz"


def _codes(selection: dict[str, Any], letter: str) -> list[str]:
    return [entry["code"] for entry in selection["users"] if entry["code"][0] == letter]


def _shared_users(selection: dict[str, Any]) -> bool:
    users = [entry["userId"] for entry in selection["users"]]
    return len(set(users)) != len(users)


def _as_json(document: Any) -> Any:
    return json.loads(json.dumps(document))


def _mean(values: Sequence[float]) -> float:
    return float(np.mean(values))
