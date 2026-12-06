"""Inspect, preview or explicitly dispatch approved same-day reminders."""
import argparse
import json
import os
from collections.abc import Sequence
from dataclasses import asdict
from datetime import UTC, datetime
from time import monotonic
from uuid import uuid4

from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import ArgumentError
from sqlalchemy.orm import Session

from app.repositories.reminder_retention_repository import retain_batch
from app.services.cli_environment import load_env_file
from app.services.notification_service import NotificationService
from app.services.notification_transport import NotificationTransport
from app.services.reminder_dispatch import DispatchCounts, ReminderDispatcher
from app.services.reminder_preview import (
    MAX_BATCH,
    MAX_USERS,
    InvalidPreviewTarget,
    read_preview,
    scratch_target,
)
from app.services.reminder_runtime import (
    RuntimeConfigError,
    firebase_config,
    firebase_service,
)
from app.services.streak_service import today_vn

TARGET_ENV = "OWLA_REMINDER_SCRATCH_URL"
EXECUTE_ENV = "OWLA_REMINDER_DATABASE_URL"
BLOCKED = 3


def execute_target() -> URL:
    value = os.environ.get(EXECUTE_ENV)
    if not value:
        raise RuntimeConfigError("EXECUTE_TARGET_REQUIRED")
    try:
        url = make_url(value)
        if url.drivername in {"postgresql", "postgresql+psycopg2"} and url.host and url.database:
            return url.set(drivername="postgresql+psycopg2")
    except (ArgumentError, ValueError):
        pass
    raise RuntimeConfigError("INVALID_EXECUTE_TARGET")


class SafeParser(argparse.ArgumentParser):
    def error(self, message: str):
        # argparse normally echoes the offending argument verbatim.
        self.exit(2, "Invalid arguments. See --help.\n")


def main(argv: Sequence[str] | None = None, *, transport: NotificationTransport | None = None) -> int:
    parser = SafeParser(description=__doc__, allow_abbrev=False)
    modes = parser.add_mutually_exclusive_group()
    for flag, help_text in (
        ("preflight", "Report static prerequisites without opening a connection (default)."),
        ("dry-run", f"Observe facts using the explicit {TARGET_ENV} environment variable."),
        ("execute", "Run dispatch with enabled FCM and an explicitly configured database."),
    ):
        modes.add_argument("--" + flag, action="store_const", const=flag, dest="mode", help=help_text)
    parser.set_defaults(mode="preflight")
    parser.add_argument("--limit", type=int, help=f"Cap users (1..{MAX_USERS}). Default: preview 50, execute all pages.")
    parser.add_argument("--batch-size", type=int, default=25, help=f"Users per page (1..{MAX_BATCH}).")
    parser.add_argument("--env-file", help="Load exactly this dotenv file; process environment takes precedence.")
    parser.add_argument("--retention", action="store_true", help="Inspect or explicitly purge expired terminal ledger records.")
    args = parser.parse_args(argv)
    if (args.limit is not None and not 1 <= args.limit <= MAX_USERS) or not 1 <= args.batch_size <= MAX_BATCH:
        parser.error("Invalid scan bounds")

    started = monotonic()
    cutoff = datetime.now(UTC)
    run_id = uuid4()
    report = {
        **asdict(DispatchCounts()),
        "run_id": str(run_id), "mode": args.mode, "cutoff": cutoff.isoformat(),
        "business_date": today_vn(cutoff).isoformat(), "simulated": transport is not None,
        "status": "completed", "open_decisions": {}, "policy_approval": "S10-BE-08B/15",
        "reason": "OK", "preview": None,
        "dry_run_target": "unchecked",
    }
    exit_code = 0
    try:
        load_env_file(args.env_file)
        target = os.environ.get(TARGET_ENV)
        report["dry_run_target"] = "unchecked" if target else "missing"
        if args.retention:
            url = execute_target() if args.mode == "execute" else scratch_target(target) if target else None
            if url is None:
                raise RuntimeConfigError("SCRATCH_TARGET_REQUIRED")
            if args.mode != "preflight":
                engine = create_engine(url, hide_parameters=True)
                try:
                    with Session(engine) as db, db.begin():
                        if args.mode == "dry-run":
                            db.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))
                        report["retention"] = retain_batch(db, cutoff, args.batch_size, execute=args.mode == "execute")
                finally:
                    engine.dispose()
            report["reason"] = "RETENTION_BATCH"
        elif args.mode == "dry-run" and target:
            preview = read_preview(target, cutoff, args.limit or 50, args.batch_size)
            report.update(preview=asdict(preview), dry_run_target="verified", users_observed=preview.users_observed,
                          events_planned=preview.events_planned, recipients_planned=preview.recipients_planned)
        elif args.mode == "dry-run":
            raise RuntimeConfigError("SCRATCH_TARGET_REQUIRED")
        else:
            if args.mode == "preflight" and target:
                scratch_target(target)
                report["dry_run_target"] = "syntax_valid"
            config = firebase_config()
            url = execute_target()
            if args.mode == "execute":
                if transport is not None:
                    url = scratch_target(url.render_as_string(hide_password=False))
                service = NotificationService(transport) if transport is not None else firebase_service(config)
                engine = create_engine(url, hide_parameters=True)
                counts = DispatchCounts()
                try:
                    dispatcher = ReminderDispatcher(engine, service, simulated=transport is not None)
                    dispatcher.run(run_id, cutoff, batch_size=args.batch_size, limit=args.limit, counts=counts)
                finally:
                    report.update(asdict(counts))
                    engine.dispose()
                if counts.failed or counts.unknown or counts.recovered_unknown:
                    report.update(status="partial", reason="DELIVERY_REQUIRES_REVIEW")
                    exit_code = 1
            else:
                report["reason"] = "CONFIG_PRESENT_UNVERIFIED"
    except InvalidPreviewTarget:
        report.update(status="blocked", dry_run_target="invalid", reason="INVALID_SCRATCH_TARGET")
        exit_code = BLOCKED
    except RuntimeConfigError as exc:
        report.update(status="blocked", reason=str(exc))
        exit_code = BLOCKED
    except Exception:  # noqa: BLE001 -- CLI output must redact even unexpected driver errors.
        # Driver, configuration and query exceptions may contain credentials or PII.
        report.update(status="failure", reason="PREVIEW_FAILED" if args.mode == "dry-run" else "DISPATCH_FAILED")
        exit_code = 1
    report["duration_ms"] = round((monotonic() - started) * 1000)
    print(json.dumps(report, sort_keys=True))
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
