"""Bounded keyset dispatch; every database transaction ends before transport I/O."""
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from random import random
from uuid import UUID, uuid4

from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.repositories import reminder_dispatch_repository as ledger
from app.repositories.reminder_preview_repository import list_user_ids
from app.services.notification_facts_service import collect_notification_facts
from app.services.notification_failure import SendFailure, next_attempt
from app.services.notification_service import NotificationService
from app.services.notification_transport import NotificationTransportError
from app.services.reminder_policy import eligible_types, reminder_payload
from app.services.streak_service import today_vn


def utcnow() -> datetime:
    return datetime.now(UTC)


@dataclass
class DispatchCounts:
    users_observed: int = 0
    events_planned: int = 0
    recipients_planned: int = 0
    claimed: int = 0
    marked: int = 0
    attempted: int = 0
    accepted: int = 0
    skipped: int = 0
    failed: int = 0
    unknown: int = 0
    recovered_unknown: int = 0
    settlement_unconfirmed: int = 0
    retry_scheduled: int = 0
    tokens_cleaned: int = 0
    cleanup_stale: int = 0


class ReminderDispatcher:
    def __init__(self, engine: Engine, service: NotificationService, *, simulated: bool,
                 clock: Callable[[], datetime] = utcnow, jitter: Callable[[], float] = random):
        self.engine = engine
        self.service = service
        self.simulated = simulated
        self.clock = clock
        self.jitter = jitter

    def deliver(self, key: ledger.ReceiptKey, user: UUID, day: date, kind: str,
                worker: UUID, counts: DispatchCounts) -> None:
        with Session(self.engine) as db, db.begin():
            version = ledger.claim(db, key, worker, now=self.clock())
        if version is None:
            counts.skipped += 1
            return
        counts.claimed += 1
        attempt = uuid4()
        with Session(self.engine) as db, db.begin():
            token = ledger.token_for_binding(db, key, user)
            facts = collect_notification_facts(db, user, now=self.clock())
            if token is None or facts is None or kind not in eligible_types(facts, day):
                ledger.release(db, key, worker, version)
                counts.skipped += 1
                return
            local_failure = None
            payload = None
            try:
                payload = reminder_payload(kind, facts.due_count)
                self.service.validate(token=token, payload=payload)
            except ValueError:
                local_failure = SendFailure("payload", reason="LOCAL_VALIDATION")
            revision = ledger.binding_revision(db, key)
            if not ledger.mark(db, key, worker, version, attempt, simulated=self.simulated,
                               registration_revision=revision):
                counts.skipped += 1
                return
        counts.marked += 1
        failure = local_failure
        if local_failure is not None:
            outcome = "failed"
        elif today_vn(self.clock()) != day:
            # Marker committed across midnight. The transport was never invoked.
            outcome = "skipped"
        else:
            counts.attempted += 1
            try:
                assert payload is not None
                self.service.send(token=token, payload=payload)
                outcome = "accepted"
            except NotificationTransportError as exc:
                failure = exc.failure
                if failure is None:
                    failure = SendFailure("payload", reason="LEGACY_REJECTION") if exc.provider_code in {
                        "INVALID_ARGUMENT", "PERMISSION_DENIED", "UNAUTHENTICATED",
                    } else SendFailure("unknown", uncertain=True, reason="TRANSPORT_AMBIGUOUS")
                outcome = "unknown" if failure.uncertain else "failed"
            except Exception:  # noqa: BLE001 -- handoff may already have happened.
                failure = SendFailure("unknown", uncertain=True, reason="TRANSPORT_AMBIGUOUS")
                outcome = "unknown"
        try:
            with Session(self.engine) as db, db.begin():
                settled_cutoff = self.clock()
                next_at = next_attempt(failure, ledger.attempt_number(db, key), settled_cutoff, self.jitter()) if (
                    failure is not None and today_vn(settled_cutoff) == day) else None
                if not ledger.settle(db, key, worker, version, attempt, outcome, failure=failure, next_at=next_at):
                    raise RuntimeError("ATTEMPT_SETTLEMENT_CONFLICT")
                next_at = ledger.scheduled_at(db, key)
                cleanup_result = None
                if failure is not None and failure.cleanup_evidence and not failure.uncertain:
                    cleanup_result = ledger.cleanup_token(db, key, user, revision, token, attempt)
        except Exception:
            # Even a lost COMMIT acknowledgement is ambiguous. Keep the run
            # count separate from durable UNKNOWN and leave recovery to the DB.
            counts.settlement_unconfirmed += 1
            raise
        counts.retry_scheduled += next_at is not None
        counts.tokens_cleaned += cleanup_result == "deleted"
        counts.cleanup_stale += cleanup_result == "stale_or_absent"
        if outcome == "accepted":
            counts.accepted += 1
        elif outcome == "failed":
            counts.failed += 1
        elif outcome == "skipped":
            counts.skipped += 1
        else:
            counts.unknown += 1

    def dispatch_user(self, user: UUID, day: date, worker: UUID, size: int, counts: DispatchCounts) -> None:
        with Session(self.engine) as db:
            kinds = eligible_types(collect_notification_facts(db, user, now=self.clock()), day)
        for kind in kinds:
            after = None
            event_id = None
            while today_vn(self.clock()) == day:
                with Session(self.engine) as db, db.begin():
                    bindings = ledger.binding_page(db, user, day, kind, after, size, now=self.clock())
                    if not bindings:
                        break
                    if event_id is None:
                        event_id = ledger.event_id_for(db, user, day, kind)
                        if event_id is None:
                            break
                        counts.events_planned += 1
                for device_id, generation in bindings:
                    counts.recipients_planned += 1
                    key = ledger.ReceiptKey(event_id, device_id, generation)
                    self.deliver(key, user, day, kind, worker, counts)
                after = bindings[-1][0]
                if len(bindings) < size:
                    break

    def run(self, worker: UUID, cutoff: datetime, *, batch_size: int, limit: int | None,
            counts: DispatchCounts) -> None:
        day = today_vn(cutoff)
        while True:
            with Session(self.engine) as db, db.begin():
                recovered = ledger.recover_markers(db, batch_size)
            counts.recovered_unknown += recovered
            if recovered < batch_size:
                break
        after = None
        while today_vn(self.clock()) == day:
            size = batch_size if limit is None else min(batch_size, limit - counts.users_observed)
            if size <= 0:
                break
            with Session(self.engine) as db:
                users = list_user_ids(db, after=after, limit=size)
            for user in users:
                counts.users_observed += 1
                self.dispatch_user(user, day, worker, batch_size, counts)
            if len(users) < size:
                break
            after = users[-1]
