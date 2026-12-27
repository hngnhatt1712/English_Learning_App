"""Run-owned PostgreSQL acceptance with pre-import guards and reviewable receipts.

From backend: python -B tests/run_sprint10_acceptance.py [--run] [--select NODE ...]
Default is collection only. This harness never reads application dotenv/credentials.
"""
import argparse
import json
import os
import re
import secrets
import subprocess
import sys
import time
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
ARTIFACTS = BACKEND.parent / "docs" / "backend"
SUITE = Path(__file__).with_name("sprint10_suite.json")
CHILD = r'''
import importlib.metadata as metadata, json, os, platform, re, sys, time
from pathlib import Path
from pydantic_settings.sources import DotEnvSettingsSource
DotEnvSettingsSource._read_env_files = lambda self: {}
from sqlalchemy import Engine, event
@event.listens_for(Engine, 'do_connect')
def gate(dialect, rec, args, params):
    assert os.environ['ACCEPT_RUN'] == '1', 'Collection must not connect to a DB'
    assert not args and params.get('host') == '127.0.0.1'
    assert str(params.get('port')) == os.environ['ACCEPT_PORT']
    assert params.get('dbname') == os.environ['ACCEPT_DB'], 'Only run-owned scratch DB allowed'
def audit(name, args):
    if name == 'open':
        value = str(args[0]).replace('\\', '/').lower()
        assert not value.endswith(('/backend/.env', '/owla-backend.json')), 'Real configuration forbidden'
    if name == 'socket.connect':
        address = args[1]
        assert isinstance(address, tuple) and address[0] in ('127.0.0.1', '::1'), 'External network forbidden'
sys.addaudithook(audit)
import pytest
out = Path(os.environ['ACCEPT_OUT'])
label = os.environ['ACCEPT_LABEL']
class Receipt:
    def __init__(self):
        self.started = time.monotonic()
        self.reports = []
        self.warnings = []
        self.failures = []
    def pytest_collection_finish(self, session):
        nodes = [item.nodeid for item in session.items]
        versions = {p: metadata.version(p) for p in ('fastapi','sqlalchemy','psycopg2-binary','PyJWT','pytest','firebase-admin','python-dotenv','starlette','httpx')}
        data = {'selected': len(nodes), 'node_ids': nodes, 'python': platform.python_version(), 'packages': versions}
        (out / (label + '-collection.json')).write_text(json.dumps(data, indent=2, ensure_ascii=True)+'\n', encoding='utf8')
        from app.main import app
        spec = app.openapi()
        (out / (label + '-openapi.json')).write_text(json.dumps(spec, indent=2, ensure_ascii=True)+'\n', encoding='utf8')
        print('COLLECTED', len(nodes), flush=True)
    def pytest_runtest_logreport(self, report):
        self.reports.append({'node': report.nodeid, 'when': report.when, 'outcome': report.outcome, 'seconds': report.duration})
        if report.failed:
            locations = []
            for entry in getattr(getattr(report.longrepr, 'reprtraceback', None), 'reprentries', []):
                location = getattr(entry, 'reprfileloc', None)
                if location is not None:
                    locations.append({'file': str(location.path), 'line': location.lineno})
            message = getattr(getattr(report.longrepr, 'reprcrash', None), 'message', '')
            comparison = re.search(r'assert ([0-9,\[\] ]{1,60}) == ([0-9,\[\] ]{1,60})', message)
            self.failures.append({'node': report.nodeid, 'when': report.when, 'locations': locations,
                                  'numeric_comparison': comparison.group(0) if comparison else None})
        if report.when == 'call' and len([r for r in self.reports if r['when']=='call']) % 50 == 0:
            count = sum(r['when']=='call' for r in self.reports)
            (out / (label + '-progress.json')).write_text(json.dumps({'completed_calls': count, 'seconds': round(time.monotonic()-self.started,2)}), encoding='utf8')
            print('PROGRESS_CALLS', count, flush=True)
    def pytest_warning_recorded(self, warning_message, when, nodeid, location):
        self.warnings.append({'category': warning_message.category.__name__, 'file': warning_message.filename, 'line': warning_message.lineno, 'node': nodeid})
    def pytest_sessionfinish(self, session, exitstatus):
        terminal = session.config.pluginmanager.getplugin('terminalreporter')
        counts = {key: len(terminal.stats.get(key, [])) for key in ('passed','failed','error','skipped','deselected')}
        data = {'selected': len(session.items), 'collected': session.testscollected, **counts,
                'warning_count': len(self.warnings), 'warnings': self.warnings, 'exit_code': int(exitstatus),
                'seconds': round(time.monotonic()-self.started, 2), 'failures': self.failures, 'reports': self.reports}
        (out / (label + '-result.json')).write_text(json.dumps(data, indent=2, ensure_ascii=True)+'\n', encoding='utf8')
        print('RECEIPT', json.dumps({k:v for k,v in data.items() if k not in ('warnings','failures','reports')}), flush=True)
sys.exit(pytest.main(['-q','-p','no:cacheprovider','--tb=short',*sys.argv[1:]], plugins=[Receipt()]))
'''


def run():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", action="store_true")
    parser.add_argument("--select", nargs="+")
    parser.add_argument("--label", help="Unique receipt label for a diagnostic/retest run.")
    args = parser.parse_args()
    suite = json.loads(SUITE.read_text(encoding="utf8"))
    selected = args.select or [item for values in suite["groups"].values() for item in values]
    assert all((BACKEND / item.split("::")[0]).is_file() for item in selected)
    owner = secrets.token_hex(6)
    container = "owla-s10accept-" + owner
    base = "s10accept_" + owner
    scratch = base + "_scratch_t1"
    password = secrets.token_hex(24)
    env = {k: v for k, v in os.environ.items() if k.upper() in {
        "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "PATH", "TEMP", "TMP", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "COMSPEC", "PATHEXT",
    }}
    env.update(POSTGRES_PASSWORD=password, ELA_RUN_DB_TESTS="1", JWT_SECRET_KEY=secrets.token_hex(40),
               ENV="development", MEDIA_BASE_URL="http://10.0.2.2:8000/static/", PYTHONIOENCODING="utf-8",
               PYTHONDONTWRITEBYTECODE="1", PYTEST_DISABLE_PLUGIN_AUTOLOAD="1", ACCEPT_RUN=str(int(args.run)),
               ACCEPT_DB=scratch, ACCEPT_OUT=str(ARTIFACTS))
    label = "sprint-10-" + ("broad" if args.run and not args.select else "retest" if args.run else "inventory")
    if args.label:
        assert re.fullmatch(r"[a-z0-9-]+", args.label), "Unsafe receipt label"
        label = args.label
    env["ACCEPT_LABEL"] = label
    made = False

    def docker(*values):
        return subprocess.run(["docker", *values], capture_output=True, text=True, env=env, timeout=60, check=False)

    cleanup = {"owner": owner, "task": "s10-be12", "container_created": False}
    try:
        port = "9"
        if args.run:
            result = docker("run", "-d", "--name", container, "--label", "owla.owner=" + owner,
                            "--label", "owla.task=s10-be12", "--tmpfs", "/var/lib/postgresql/data",
                            "-p", "127.0.0.1::5432", "-e", "POSTGRES_PASSWORD", "-e", "POSTGRES_DB=" + scratch, "postgres:17")
            assert result.returncode == 0, "Scratch creation failed"
            made = True
            cleanup["container_created"] = True
            info = json.loads(docker("inspect", container).stdout)[0]
            port = info["NetworkSettings"]["Ports"]["5432/tcp"][0]["HostPort"]
            for _ in range(80):
                result = docker("exec", container, "psql", "-U", "postgres", "-d", scratch, "-Atc",
                                "SELECT current_database(),pg_is_in_recovery(),current_setting('server_version')")
                if result.returncode == 0:
                    break
                time.sleep(0.25)
            assert result.returncode == 0 and result.stdout.startswith(scratch + "|f|"), "Scratch identity/primary failed"
            cleanup["server_version"] = result.stdout.strip().split("|")[-1]
            print("SCRATCH", cleanup["server_version"], "owner", owner, flush=True)
        env.update(ACCEPT_PORT=port, DATABASE_URL=f"postgresql+psycopg2://postgres:{password}@127.0.0.1:{port}/{base}")
        command = [sys.executable, "-B", "-c", CHILD, *([] if args.run else ["--collect-only"]), *selected]
        result = subprocess.run(command, cwd=BACKEND, env=env, capture_output=True, text=True, timeout=2400,
                                encoding="utf8", errors="replace", check=False)
        for line in result.stdout.splitlines():
            if line.startswith(("COLLECTED ", "PROGRESS_CALLS ", "RECEIPT ")):
                print(line, flush=True)
        receipt_path = ARTIFACTS / (label + "-result.json")
        if not receipt_path.is_file():
            print("No pytest receipt; child startup/collection failed; exit", result.returncode, flush=True)
            # File/line context only. Never print captured exception/request values.
            for line in result.stderr.splitlines():
                if line.lstrip().startswith('File "'):
                    print(line[:240], flush=True)
        return result.returncode
    finally:
        if made:
            info = json.loads(docker("inspect", container).stdout)[0]
            labels = info["Config"]["Labels"]
            assert labels.get("owla.owner") == owner and labels.get("owla.task") == "s10-be12"
            result = docker("exec", container, "psql", "-U", "postgres", "-d", scratch, "-Atc",
                            "SELECT (SELECT count(*) FROM information_schema.tables WHERE table_schema='public'),"
                            "(SELECT count(*) FROM pg_namespace WHERE nspname LIKE 's10_be02_%' OR nspname LIKE 'd22_%')")
            cleanup["postflight"] = result.stdout.strip()
            assert result.returncode == 0 and cleanup["postflight"] == "0|0", "Owned test schemas remain"
            assert docker("rm", "-f", container).returncode == 0
            assert not docker("ps", "-aq", "--filter", "label=owla.owner=" + owner).stdout.strip()
            cleanup["removed"] = True
        (ARTIFACTS / (label + "-cleanup.json")).write_text(json.dumps(cleanup, indent=2) + "\n", encoding="utf8")
        print("CLEANUP", json.dumps(cleanup), flush=True)


if __name__ == "__main__":
    raise SystemExit(run())
