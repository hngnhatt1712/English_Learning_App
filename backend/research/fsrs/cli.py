"""Command line of the FSRS study.

From backend/: .venv-research/Scripts/python.exe -m research.fsrs.cli study [--quick]
"""
import argparse
import os
import sys
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path

from research.fsrs.chart import draw_learning_curve
from research.fsrs.optimizer import save_json
from research.fsrs.study import MAIN, QUICK_CONFIG, StudyConfig, run_study, write_csv

OUTPUT = Path(__file__).resolve().parents[3] / "docs" / "acceptance" / "fsrs-be-07"


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m research.fsrs.cli")
    commands = parser.add_subparsers(dest="command", required=True)
    study = commands.add_parser("study", help="run the simulated study and write its tables and chart")
    study.add_argument("--quick", action="store_true", help="tiny run to check the setup; proves nothing")
    study.add_argument("--out", type=Path, help=f"output folder, default {OUTPUT} (--quick: its quick/ folder)")
    study.add_argument("--seed", type=int, default=StudyConfig.seed)
    study.add_argument("--lam", type=float, default=StudyConfig.lam, help="penalty weight")
    study.add_argument("--jobs", type=int, default=min(4, os.cpu_count() or 1), help="learners run at once")
    args = parser.parse_args(argv)
    if args.jobs < 1 or args.seed < 0:
        parser.error("--jobs must be at least 1 and --seed must not be negative")

    config = replace(QUICK_CONFIG if args.quick else StudyConfig(), seed=args.seed, lam=args.lam)
    out: Path = args.out or (OUTPUT / "quick" if args.quick else OUTPUT)
    out.mkdir(parents=True, exist_ok=True)
    report = run_study(config, jobs=args.jobs)
    save_json(report, out / "results.json")
    write_csv(report, out)
    main_rows = [row for row in report["summary"] if row["scenario"] == MAIN]
    draw_learning_curve(main_rows, out / "learning_curve.png", lam=config.lam)

    print(f"{'scenario':<17}{'reviews':>8}{'default':>9}{'no pen.':>9}{'penalty':>9}{'truth':>9}{'worst':>9}")
    for row in report["summary"]:
        print(f"{row['scenario']:<17}{row['reviews']:>8}{row['loss_default']:>9.4f}{row['loss_unpenalized']:>9.4f}"
              f"{row['loss_penalized']:>9.4f}{row['loss_truth']:>9.4f}{row['worst_change']:>+9.4f}")
    print(f"\n{report['seconds']:.0f} seconds, written to {out}")
    if args.quick:
        print("Quick run: too small to check the acceptance thresholds.")
        return 0
    for check in report["thresholds"]:
        verdict = "PASS" if check["passed"] else "FAIL"
        print(f"{verdict}  {check['reviews']:>6} reviews: {check['check']} = {check['value']:.4f} ({check['limit']})")
    return 0 if all(check["passed"] for check in report["thresholds"]) else 1


if __name__ == "__main__":
    sys.exit(main())
