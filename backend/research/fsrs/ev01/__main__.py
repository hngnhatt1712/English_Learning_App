"""Command line of FSRS-EV-01. From backend/:

.venv-research/Scripts/python.exe -m research.fsrs.ev01 run [--fixture] [--jobs N]
"""
import argparse
import os
import sys
import time
from collections.abc import Callable, Sequence
from datetime import datetime
from pathlib import Path

from research.fsrs.ev01 import charts, study
from research.fsrs.ev01.fixture import write_fixture
from research.fsrs.ev01.settings import (
    DATA_DIR_VARIABLE,
    FIXTURE_SETTINGS,
    Settings,
    StudyError,
    lock_plan,
    workspace,
)
from research.fsrs.ev01.source import FolderSource, HubSource, download

STEPS = ("download", "prepare", "tune", "report", "supplement", "diagnose", "charts")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m research.fsrs.ev01",
        epilog=f"User data goes to {DATA_DIR_VARIABLE}, by default a folder under LOCALAPPDATA.",
    )
    parser.add_argument("command", choices=("run", *STEPS, "lock-plan"), help="run does every step in order")
    parser.add_argument("--fixture", action="store_true", help="simulated users, under a minute; proves nothing")
    parser.add_argument("--jobs", type=int, default=min(3, os.cpu_count() or 1), help="users computed at once")
    parser.add_argument("--out", type=Path, help="results folder, default docs/research/anki-evaluation")
    args = parser.parse_args(argv)
    if args.jobs < 1:
        parser.error("--jobs must be at least 1")
    try:
        if args.command == "lock-plan":
            print(lock_plan())
            return 0
        place = workspace(fixture=args.fixture, out=args.out)
        settings = FIXTURE_SETTINGS if args.fixture else Settings()
        place.data.mkdir(parents=True, exist_ok=True)

        def fetch() -> None:
            if args.fixture:
                write_fixture(place.data / "source")
            download(place, FolderSource(place.data / "source") if args.fixture else HubSource(), settings, say)

        def say(text: str) -> None:
            line = f"{datetime.now():%Y-%m-%d %H:%M:%S}  {text}"
            print(line, flush=True)
            with (place.data / "run.log").open("a", encoding="utf-8") as log:
                log.write(line + "\n")

        steps: dict[str, Callable[[], None]] = {
            "download": fetch,
            "prepare": lambda: study.prepare(place, settings, say),
            "tune": lambda: study.tune(place, settings, jobs=args.jobs, say=say),
            "report": lambda: study.report(place, settings, jobs=args.jobs, say=say),
            "supplement": lambda: study.supplement(place, settings, jobs=args.jobs, say=say),
            "diagnose": lambda: study.diagnose(place, settings, jobs=args.jobs, say=say),
            "charts": lambda: charts.draw_all(place),
        }
        for name in STEPS if args.command == "run" else (args.command,):
            started = time.perf_counter()
            say(f"== {name}")
            steps[name]()
            say(f"== {name} finished in {time.perf_counter() - started:.0f} s")
        print(f"Results: {place.out}")
    except StudyError as error:
        print(f"Stopped: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
