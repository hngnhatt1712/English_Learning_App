"""Export, check or load the learning content package for an empty production database.

Usage (from backend/, or inside the backend image):
    python -m app.seeds.content_package --export   (package on stdout)
    python -m app.seeds.content_package --check
    python -m app.seeds.content_package --load

The seed scripts only accept a development database. Production loads the package built from
them by ``scripts/build_content_package.py``. Existing rows are never changed or completed.
Exit code 1 means a refused or failed run, or content that lacks rows of the package.
"""
import argparse
import hashlib
import json
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from alembic.runtime.migration import MigrationContext
from sqlalchemy import text
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.exc import SQLAlchemyError

from app.seeds.content_seed import apply_default_timeouts, get_head_revision

PACKAGE_FILE = Path(__file__).with_name("content_package.json")
# Parents before children, so foreign keys hold while loading. Never add user or progress tables.
TABLES = ("levels", "topics", "lessons", "activities", "vocabularies", "grammar_lessons", "questions")
LOAD_LOCK_ID = 7_311_030_001

Rows = list[dict[str, Any]]
Tables = dict[str, Rows]


class PackageError(RuntimeError):
    """Refuse a damaged package or a database that must not be exported or loaded."""


@dataclass(frozen=True)
class Package:
    revision: str
    tables: Tables


@dataclass(frozen=True)
class Difference:
    package: int
    database: int
    missing: int
    changed: int
    extra: int


def digest(tables: Tables) -> str:
    """Hash the data, not the file: Git may turn LF into CRLF on checkout."""
    canonical = json.dumps(tables, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def dump_package(package: Package) -> bytes:
    document = {"revision": package.revision, "sha256": digest(package.tables), "tables": package.tables}
    return (json.dumps(document, ensure_ascii=False, sort_keys=True, indent=1) + "\n").encode("utf-8")


def read_package(path: Path) -> Package:
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
        revision, checksum, tables = document["revision"], document["sha256"], document["tables"]
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise PackageError(f"Cannot read the content package ({type(exc).__name__})") from exc
    if not isinstance(tables, dict) or set(tables) != set(TABLES):
        raise PackageError("The content package does not hold exactly the expected tables")
    if digest(tables) != checksum:
        raise PackageError("The content package does not match its sha256")
    return Package(revision, tables)


def read_tables(conn: Connection) -> Tables:
    return {
        table: list(conn.scalars(text(f"SELECT to_jsonb(t) FROM {table} t ORDER BY id")))
        for table in TABLES
    }


def write_tables(conn: Connection, tables: Tables) -> None:
    for table in TABLES:
        # PostgreSQL converts UUID, integer and JSONB values from the table's own row type.
        conn.execute(
            text(
                f"INSERT INTO {table} "
                f"SELECT * FROM jsonb_populate_recordset(NULL::{table}, CAST(:rows AS jsonb))"
            ),
            {"rows": json.dumps(tables[table], ensure_ascii=False)},
        )


def compare(expected: Tables, actual: Tables) -> dict[str, Difference]:
    result = {}
    for table in TABLES:
        wanted = {row["id"]: row for row in expected[table]}
        found = {row["id"]: row for row in actual[table]}
        result[table] = Difference(
            package=len(wanted),
            database=len(found),
            missing=len(wanted.keys() - found.keys()),
            changed=sum(wanted[key] != found[key] for key in wanted.keys() & found.keys()),
            extra=len(found.keys() - wanted.keys()),
        )
    return result


def _require_revision(conn: Connection, revision: str) -> None:
    current = MigrationContext.configure(conn).get_current_heads()
    if current != (revision,):
        raise PackageError(f"Expected database revision {revision}, found {', '.join(current) or 'none'}")


def _read_only(conn: Connection) -> None:
    conn.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))


def export_package(engine: Engine) -> Package:
    revision = get_head_revision()
    with engine.begin() as conn:
        _read_only(conn)
        _require_revision(conn, revision)
        if conn.scalar(text("SELECT EXISTS (SELECT 1 FROM users)")):
            raise PackageError("Refusing to export from a database that has users")
        tables = read_tables(conn)
    empty = [table for table in TABLES if not tables[table]]
    if empty:
        raise PackageError("Refusing to export empty tables: " + ", ".join(empty))
    return Package(revision, tables)


def check(engine: Engine, package: Package) -> dict[str, Difference]:
    with engine.begin() as conn:
        _read_only(conn)
        _require_revision(conn, package.revision)
        return compare(package.tables, read_tables(conn))


def load(engine: Engine, package: Package) -> tuple[bool, dict[str, Difference]]:
    """Fill an empty database in one transaction; return whether rows were written, and the result."""
    with engine.begin() as conn:
        # Taken before reading: a second loader then waits, and sees the finished content.
        conn.execute(text("SELECT pg_advisory_xact_lock(:id)"), {"id": LOAD_LOCK_ID})
        _require_revision(conn, package.revision)
        before = read_tables(conn)
        if any(before.values()):
            return False, compare(package.tables, before)
        write_tables(conn, package.tables)
        after = read_tables(conn)
        if after != package.tables:
            raise PackageError("Loaded content differs from the package; rolled back")
        return True, compare(package.tables, after)


def report(differences: dict[str, Difference]) -> int:
    """Print one line per table and return the exit code."""
    for table, item in differences.items():
        print(f"{table}: package={item.package} database={item.database} "
              f"missing={item.missing} changed={item.changed} extra={item.extra}")
    if any(item.missing for item in differences.values()):
        print("INCOMPLETE: the database lacks rows of the package. Nothing was written.", file=sys.stderr)
        return 1
    if any(item.changed or item.extra for item in differences.values()):
        # Not a failure: a typo fixed by hand must not stop the server from starting.
        print("WARNING: the database content differs from the package. Nothing was overwritten.", file=sys.stderr)
    return 0


def main(argv: Sequence[str] | None = None, *, engine: Engine | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.seeds.content_package", description="Learning content package")
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--export", action="store_true", help="Write the package of a seeded database to stdout")
    modes.add_argument("--check", action="store_true", help="Compare the database with the package (read only)")
    modes.add_argument("--load", action="store_true", help="Load the package into an empty database")
    args = parser.parse_args(argv)
    apply_default_timeouts()
    if engine is None:
        from app.database.session import engine as configured_engine

        engine = configured_engine
    try:
        if args.export:
            # Bytes, so that Windows cannot change the encoding or the line endings.
            sys.stdout.buffer.write(dump_package(export_package(engine)))
            sys.stdout.flush()
            return 0
        package = read_package(PACKAGE_FILE)
        if args.check:
            return report(check(engine, package))
        loaded, differences = load(engine, package)
        print("Loaded the content package." if loaded else "The database already has content.")
        return report(differences)
    except PackageError as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
    except SQLAlchemyError as exc:
        # Only the type: the message can hold the URL, SQL or parameters.
        print(f"ERROR: {type(exc).__name__}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
