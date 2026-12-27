"""Rebuild app/seeds/content_package.json from the seed scripts, in throwaway containers.

Usage (any folder; needs only Python and Docker):
    python backend/scripts/build_content_package.py            compare with the file in the repository
    python backend/scripts/build_content_package.py --write    replace that file

The seeds accept only 127.0.0.1:5432/english_learning_app. Each step therefore shares the network
of a temporary PostgreSQL container, where that address is the temporary database. No port is
published and .env is never read, so the development database cannot be reached.
"""
import argparse
import json
import os
import secrets
import subprocess
import sys
import time
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
PACKAGE_FILE = BACKEND / "app" / "seeds" / "content_package.json"
DATABASE = "english_learning_app"
POSTGRES_IMAGE = "postgres:17"
POSTGRES_TIMEOUT_SECONDS = 90
CONFIRM = ("--apply", "--confirm-database", DATABASE)
SCHEMA = ("--confirm-schema", "public")
STEPS = (
    ("alembic", "upgrade", "head"),
    ("python", "-m", "app.database.seeds"),
    ("python", "-m", "app.seeds.content_seed", *CONFIRM),
    ("python", "-m", "app.seeds.sprint5_seed", *CONFIRM),
    ("python", "-m", "app.seeds.sprint6_seed", *CONFIRM, *SCHEMA),
    ("python", "-m", "app.seeds.sprint7_seed", *CONFIRM, *SCHEMA),
    ("python", "-m", "app.seeds.sprint8_seed", "--apply"),
    ("python", "-m", "app.seeds.grammar_seed", *CONFIRM, *SCHEMA),
    ("python", "-m", "app.seeds.content_package", "--export"),
)


class BuildError(RuntimeError):
    """A Docker command or a seed step failed."""


def log(message: str) -> None:
    print(message, file=sys.stderr, flush=True)


def docker(*args: str, env: dict[str, str] | None = None) -> bytes:
    """Run one Docker command and return its stdout; show its output only when it fails."""
    result = subprocess.run(["docker", *args], capture_output=True, env={**os.environ, **(env or {})}, check=False)
    if result.returncode != 0:
        sys.stderr.buffer.write(result.stdout[-4000:] + result.stderr[-4000:])
        sys.stderr.flush()
        raise BuildError(f"'docker {args[0]}' exited with code {result.returncode}")
    return result.stdout


def wait_for_postgres(container: str) -> None:
    deadline = time.monotonic() + POSTGRES_TIMEOUT_SECONDS
    # -h matters: while it initializes, the image runs a temporary server on the socket only.
    command = ["docker", "exec", container, "pg_isready", "-h", "127.0.0.1", "-U", "postgres", "-d", DATABASE]
    while subprocess.run(command, capture_output=True, check=False).returncode != 0:
        if time.monotonic() > deadline:
            raise BuildError(f"PostgreSQL was not ready after {POSTGRES_TIMEOUT_SECONDS} seconds")
        time.sleep(1)


def build() -> bytes:
    name = f"owla-content-{secrets.token_hex(6)}"
    image, database, step_container = f"{name}:build", f"{name}-db", f"{name}-step"
    password = secrets.token_hex(24)
    step_env = {
        "ENV": "development",
        "DATABASE_URL": f"postgresql+psycopg2://postgres:{password}@127.0.0.1:5432/{DATABASE}",
        "JWT_SECRET_KEY": secrets.token_hex(32),
        "MEDIA_BASE_URL": "http://10.0.2.2:8000/static/",
    }
    # "--env NAME" copies the value from this process, so no secret appears in a command line.
    names = [part for key in step_env for part in ("--env", key)]
    try:
        log("Building the backend image")
        docker("build", "--platform", "linux/amd64", "-t", image, str(BACKEND))
        log("Starting a temporary PostgreSQL")
        docker("run", "-d", "--name", database, "--env", "POSTGRES_PASSWORD", "--env", "POSTGRES_DB", POSTGRES_IMAGE,
               env={"POSTGRES_PASSWORD": password, "POSTGRES_DB": DATABASE})
        wait_for_postgres(database)
        output = b""
        for step in STEPS:
            log("Running " + " ".join(step))
            output = docker("run", "--rm", "--name", step_container, "--network", f"container:{database}",
                            *names, image, *step, env=step_env)
        return output
    finally:
        # Random names, so these commands can only match what this run created. An early
        # failure means some of them do not exist yet, which is fine.
        log("Removing the temporary containers and image")
        for command in (("rm", "-f", "-v", step_container), ("rm", "-f", "-v", database), ("rmi", "-f", image)):
            subprocess.run(["docker", *command], capture_output=True, check=False)


def describe(package: dict) -> str:
    rows = ", ".join(f"{table}={len(items)}" for table, items in package["tables"].items())
    return f"revision {package['revision']}, sha256 {package['sha256'][:12]}, {rows}"


def main() -> int:
    parser = argparse.ArgumentParser(description="Rebuild the learning content package")
    parser.add_argument("--write", action="store_true", help="Replace the file in the repository")
    write = parser.parse_args().write
    try:
        output = build()
    except (BuildError, OSError) as exc:
        log(f"FAILED: {exc}")
        return 1
    except KeyboardInterrupt:
        log("Cancelled")
        return 1
    built = json.loads(output)
    print(f"Built: {describe(built)}")
    if write:
        PACKAGE_FILE.write_bytes(output)
        print(f"Wrote {PACKAGE_FILE.name}: {len(output)} bytes")
        return 0
    try:
        stored = json.loads(PACKAGE_FILE.read_text(encoding="utf-8"))
        # Not a byte comparison: Git may have changed the line endings.
        same = all(built[key] == stored[key] for key in ("revision", "sha256"))
    except (OSError, ValueError, KeyError, TypeError):
        same = False
    if same:
        print("The package in the repository is up to date.")
        return 0
    print("The package in the repository is missing or out of date. Rebuild it with --write.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
