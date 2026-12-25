"""Run the whole backend suite, database tests included, with one command.

From backend/: python -m tests.run_all [--jobs 4] [--reverse] [--no-db] [--junit DIR]

The scratch database is created when it is missing, and then dropped at the end.
An existing one is reused and kept. The exit code is 0 only if every test passed
and the tests left nothing behind in the scratch database.
"""
import argparse
import os
import subprocess
import sys
import time
from collections.abc import Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.engine import URL

from tests import db_guard

TESTS = Path(__file__).resolve().parent
LEFTOVERS = {
    "schema": "SELECT nspname FROM pg_namespace WHERE nspname <> 'public' AND nspname <> 'information_schema' "
              "AND nspname NOT LIKE 'pg\\_%'",
    "public object": "SELECT relname FROM pg_class WHERE relnamespace = 'public'::regnamespace",
    "public function": "SELECT proname FROM pg_proc WHERE pronamespace = 'public'::regnamespace",
    "connection": "SELECT pid::text FROM pg_stat_activity "
                  "WHERE datname = current_database() AND pid <> pg_backend_pid()",
}


def shards(files: Sequence[str], jobs: int) -> list[list[str]]:
    """Deal files out in turn. Neighbouring slow database files land in different processes."""
    return [part for index in range(jobs) if (part := list(files[index::jobs]))]


def leftovers(target: URL) -> list[str]:
    engine = db_guard._engine(target)
    try:
        found: list[str] = []
        for _ in range(10):  # A connection needs a moment to disappear after its client exits.
            with engine.connect() as conn:
                found = [f"{kind} {name}" for kind, sql in LEFTOVERS.items() for name in conn.scalars(text(sql))]
            if not any(item.startswith("connection") for item in found):
                break
            time.sleep(1)
        return found
    finally:
        engine.dispose()


def run_pytest(parts: list[list[str]], environment: Mapping[str, str], junit: Path | None) -> bool:
    env = {**environment, "PYTHONDONTWRITEBYTECODE": "1", "PYTHONUTF8": "1"}
    single = len(parts) == 1  # Prints live. Several processes are printed one after the other at the end.

    def run(number: int) -> tuple[int, bytes]:
        command = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "--tb=short"]
        if junit:
            command.append(f"--junitxml={junit / f'junit-{number}.xml'}")
        done = subprocess.run([*command, *parts[number - 1]], cwd=TESTS.parent, env=env, stdin=subprocess.DEVNULL,
                              stdout=None if single else subprocess.PIPE,
                              stderr=None if single else subprocess.STDOUT, check=False)
        return done.returncode, done.stdout or b""

    with ThreadPoolExecutor(len(parts)) as pool:
        results = list(pool.map(run, range(1, len(parts) + 1)))
    for number, (code, output) in enumerate(results, 1):
        if not single:
            print(f"===== process {number}/{len(parts)}, exit code {code} =====")
            print(output.decode("utf-8", errors="replace"), flush=True)
    return all(code == 0 for code, _ in results)


def main() -> int:
    parser = argparse.ArgumentParser(prog="python -m tests.run_all")
    parser.add_argument("--jobs", type=int, default=1, choices=range(1, 9), metavar="1-8")
    parser.add_argument("--reverse", action="store_true", help="run the files in reverse order")
    parser.add_argument("--no-db", action="store_true", help="skip every test that needs PostgreSQL")
    parser.add_argument("--junit", type=Path, metavar="DIR", help="write one JUnit XML file per process")
    args = parser.parse_args()
    files = sorted(f"tests/{path.name}" for path in TESTS.glob("test_*.py"))
    if args.reverse:
        files.reverse()
    if args.junit:
        args.junit = args.junit.resolve()
        args.junit.mkdir(parents=True, exist_ok=True)
    parts = shards(files, args.jobs)
    # Copied before apply_safe_timeouts(): the tests see the same variables as under plain pytest.
    environment = {key: value for key, value in os.environ.items() if key != "ELA_RUN_DB_TESTS"}
    if args.no_db:
        return 0 if run_pytest(parts, environment, args.junit) else 1

    db_guard.apply_safe_timeouts()
    real = db_guard.real_url()
    created = not db_guard.scratch_exists(real)
    target = db_guard.create_scratch_database(real) if created else db_guard.scratch_url(real)
    try:
        before = [] if created else leftovers(target)
        if before:
            print("Scratch database is not empty, refusing to start:", *before, sep="\n  ")
            return 1
        passed = run_pytest(parts, {**environment, "ELA_RUN_DB_TESTS": "1"}, args.junit)
        left = leftovers(target)
        print("Scratch database after the run:", *(left or ["clean"]), sep="\n  ")
        return 0 if passed and not left else 1
    finally:
        if created:
            db_guard.drop_scratch_database(target, real.database or "")


if __name__ == "__main__":
    sys.exit(main())
