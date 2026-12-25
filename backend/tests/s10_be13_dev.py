"""Explicit BE-13 dev gates, protected backup, forward migration and preservation.

Run only in the user-authorized BE-13 task. Never print configuration/secrets.
"""
import argparse
import hashlib
import json
import subprocess
from datetime import UTC, datetime
from pathlib import Path

from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url
from sqlalchemy.pool import NullPool

import app.models  # noqa: F401
from alembic import command
from app.core.config import settings
from app.database.base import Base

ROOT = Path(__file__).resolve().parents[2]
DOCS = ROOT / "docs/backend"
POINTER = DOCS / "sprint-10-be13-backup.json"
CONTAINER = "english_learning_app_db"
HEAD = "c2d8a7e941f0"


def save(path, value):
    path.write_text(json.dumps(value, indent=2, default=str) + "\n", encoding="utf8")


def identity(conn):
    result = dict(conn.execute(text("SELECT current_database() db,current_schema() schema,"
        "pg_is_in_recovery() recovery,current_setting('server_version') version,"
        "current_setting('search_path') search_path,current_setting('TimeZone') timezone")).mappings().one())
    result["system_identifier"] = conn.scalar(text("SELECT system_identifier::text FROM pg_control_system()"))
    return result


def gate():
    url = make_url(settings.DATABASE_URL)
    assert settings.ENV == "development"
    assert url.host == "127.0.0.1" and url.port == 5432 and url.database == "english_learning_app"
    assert url.username is not None
    info = json.loads(subprocess.run(["docker", "inspect", CONTAINER], capture_output=True, text=True,
                                    check=True, timeout=20).stdout)[0]
    assert info["Config"]["Image"] == "postgres:17"
    assert {tuple(sorted(binding.items())) for binding in info["NetworkSettings"]["Ports"]["5432/tcp"]} == {
        tuple(sorted({"HostIp": "127.0.0.1", "HostPort": "5432"}.items()))}
    # Compare the actual server system ID over both application TCP and container-local psql.
    result = subprocess.run(["docker", "exec", CONTAINER, "psql", "-U", url.username, "-d", url.database,
                             "-Atc", "SELECT system_identifier::text FROM pg_control_system()"],
                            capture_output=True, text=True, check=True, timeout=20)
    engine = create_engine(url, hide_parameters=True, poolclass=NullPool)
    with engine.connect() as conn, conn.begin():
        conn.execute(text("SET TRANSACTION READ ONLY"))
        current = identity(conn)
        assert current["db"] == url.database and current["schema"] == "public" and current["recovery"] is False
        assert current["system_identifier"] == result.stdout.strip()
    return engine, url, current, info["Id"]


def snapshot(conn, columns=None):
    inspector = inspect(conn)
    if columns is None:
        columns = {table: [c["name"] for c in inspector.get_columns(table, schema="public")]
                   for table in inspector.get_table_names(schema="public") if table != "alembic_version"}
    quote = conn.dialect.identifier_preparer.quote
    result = {}
    for table, names in columns.items():
        fields = ",".join(quote(name) for name in names)
        row = conn.execute(text(f"SELECT count(*) n,md5(coalesce(string_agg(d,' ' ORDER BY d),'')) digest "
            f"FROM (SELECT md5(to_jsonb(t)::text) d FROM (SELECT {fields} FROM public.{quote(table)}) t) q")).mappings().one()
        result[table] = dict(row)
    return {"columns": columns, "tables": result}


def backup():
    assert not POINTER.exists(), "Existing BE13 backup pointer; do not overwrite/replay"
    engine, url, current, container_id = gate()
    assert url.username is not None
    assert url.database is not None
    run = "s10_be13_" + datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    directory = (ROOT / "backend/backups" / run).resolve()
    assert directory.parent == (ROOT / "backend/backups").resolve()
    directory.mkdir(parents=True, exist_ok=False)
    principal = subprocess.check_output(["whoami"], text=True).strip()
    acl = subprocess.run(["icacls", str(directory), "/inheritance:r", "/grant:r", principal + ":(OI)(CI)F",
                          "*S-1-5-18:(OI)(CI)F"], capture_output=True, check=False)
    assert acl.returncode == 0, "Backup directory ACL failed"
    with engine.connect() as conn, conn.begin():
        conn.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))
        conn.execute(text("SET LOCAL TIME ZONE 'UTC'"))
        before = snapshot(conn)
        revision = conn.execute(text("SELECT version_num FROM alembic_version")).scalars().all()
    save(directory / "before.json", before)
    archive = directory / "before.dump"
    with archive.open("wb") as output:
        result = subprocess.run(["docker", "exec", CONTAINER, "pg_dump", "-U", url.username,
                                 "-d", url.database, "--format=custom"], stdout=output,
                                stderr=subprocess.PIPE, check=False, timeout=120)
    assert result.returncode == 0 and archive.read_bytes()[:5] == b"PGDMP", "Backup failed"
    with archive.open("rb") as stream:
        listed = subprocess.run(["docker", "exec", "-i", CONTAINER, "pg_restore", "--list"], stdin=stream,
                                capture_output=True, check=False, timeout=60)
    assert listed.returncode == 0
    (directory / "archive-list.txt").write_bytes(listed.stdout)
    record = {"run": run, "directory": str(directory), "identity": current, "container_id": container_id,
              "revision_before": revision, "archive_bytes": archive.stat().st_size,
              "archive_sha256": hashlib.sha256(archive.read_bytes()).hexdigest(),
              "archive_list_readable": True, "restore_tested": False, "acl_restricted": True,
              "created_at": datetime.now(UTC).isoformat(), "baseline_counts": {t: v["n"] for t, v in before["tables"].items()}}
    save(POINTER, record)
    engine.dispose()
    print(json.dumps({k: v for k, v in record.items() if k != "directory"}))


def migrate():
    record = json.loads(POINTER.read_text(encoding="utf8"))
    directory = Path(record["directory"])
    assert directory.parent.resolve() == (ROOT / "backend/backups").resolve()
    assert hashlib.sha256((directory / "before.dump").read_bytes()).hexdigest() == record["archive_sha256"]
    engine, _url, current, container_id = gate()
    assert current == record["identity"] and container_id == record["container_id"]
    before = json.loads((directory / "before.json").read_text())
    with engine.connect() as conn, conn.begin():
        conn.execute(text("SET TRANSACTION READ ONLY"))
        conn.execute(text("SET LOCAL TIME ZONE 'UTC'"))
        assert snapshot(conn, before["columns"]) == before, "DB changed since backup; stop writes"
        revision = conn.execute(text("SELECT version_num FROM alembic_version")).scalars().all()
    assert revision == record["revision_before"] and len(revision) == 1
    cfg = Config(str(ROOT / "backend/alembic.ini"))
    cfg.config_file_name = None  # No fileConfig that could disturb the smoke server logger.
    cfg.set_main_option("script_location", str(ROOT / "backend/alembic"))
    script = ScriptDirectory.from_config(cfg)
    assert script.get_heads() == [HEAD]
    path = list(reversed(list(script.iterate_revisions(HEAD, revision[0]))))
    assert [r.revision for r in path] == ["e8b6c2d40a17", "9c4e7a1b6d20", "af741c9e208b", "b936d04e27ac", HEAD]
    command.upgrade(cfg, HEAD)
    with engine.connect() as conn, conn.begin():
        conn.execute(text("SET TRANSACTION READ ONLY"))
        conn.execute(text("SET LOCAL TIME ZONE 'UTC'"))
        assert snapshot(conn, before["columns"]) == before, "Legacy preservation mismatch"
        assert conn.execute(text("SELECT version_num FROM alembic_version")).scalars().all() == [HEAD]
        drift = compare_metadata(MigrationContext.configure(conn, opts={"compare_server_default": True}), Base.metadata)
        assert not drift, "Schema differs from model metadata"
        assert conn.scalar(text("SELECT count(*) FROM users WHERE auth_version <> 0")) == 0
        triggers = conn.execute(text("SELECT tgname FROM pg_trigger WHERE tgrelid='public.device_tokens'::regclass AND NOT tgisinternal ORDER BY tgname")).scalars().all()
        assert triggers == ["reminder_binding_generation", "reminder_registration_revision"]
    result = {"before": revision, "after": [HEAD], "applied": [r.revision for r in path],
              "preserved_old_columns_and_rows": True, "metadata_drift": [], "triggers": triggers,
              "auth_version_backfill_zero": True, "new_settings_rows": 0}
    save(DOCS / "sprint-10-be13-migration.json", result)
    engine.dispose()
    print(json.dumps(result))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=["backup", "migrate"])
    arguments = parser.parse_args()
    try:
        backup() if arguments.phase == "backup" else migrate()
    except Exception as exc:  # noqa: BLE001 - safe boundary, never echo driver credentials
        # Deliberately omit driver/SDK messages, URLs, SQL parameters or credentials.
        print(json.dumps({"status": "failed", "phase": arguments.phase, "type": type(exc).__name__}))
        raise SystemExit(1) from None
