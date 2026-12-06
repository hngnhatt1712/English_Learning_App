"""Short-transaction SQL for atomic planning, claim, marker and settlement."""
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from uuid import UUID

from sqlalchemy import (
    DateTime,
    and_,
    case,
    cast,
    delete,
    func,
    or_,
    select,
    tuple_,
    update,
)
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import (
    DeviceToken,
    ReminderAttempt,
    ReminderEvent,
    ReminderReceipt,
    User,
)
from app.services.notification_failure import SendFailure

LEASE = timedelta(minutes=2)


@dataclass(frozen=True)
class ReceiptKey:
    event_id: UUID
    device_id: UUID
    generation: int

    def predicate(self):
        return and_(ReminderReceipt.event_id == self.event_id,
                    ReminderReceipt.device_id == self.device_id,
                    ReminderReceipt.generation == self.generation)


def event_id_for(db: Session, user_id: UUID, day: date, kind: str) -> UUID | None:
    if db.scalar(select(User.id).where(User.id == user_id).with_for_update(read=True)) is None:
        return None
    values = {"user_id": user_id, "kind": kind, "business_date": day}
    inserted = db.scalar(insert(ReminderEvent).values(**values).on_conflict_do_nothing(
        constraint="uq_reminder_event_day").returning(ReminderEvent.id))
    if inserted is not None:
        return inserted
    return db.scalars(select(ReminderEvent.id).filter_by(**values)).one()


def retry_ready(now):
    r = ReminderReceipt
    return and_(r.state == "failed", r.next_attempt_at <= now, r.attempt_count < 3)


def available_devices(user_id: UUID, day: date, kind: str, now=None):
    # New bindings naturally have no receipt. A stale claimed row may be
    # recovered only before a marker. Failed rows require a due retry schedule.
    event = ReminderEvent
    receipt = ReminderReceipt
    return (select(DeviceToken.id, DeviceToken.generation)
            .outerjoin(event, and_(event.user_id == DeviceToken.user_id, event.business_date == day,
                                   event.kind == kind))
            .outerjoin(receipt, and_(receipt.event_id == event.id, receipt.device_id == DeviceToken.id,
                                     receipt.generation == DeviceToken.generation))
            .where(DeviceToken.user_id == user_id, or_(receipt.state.is_(None), receipt.state == "pending",
                   and_(receipt.state == "claimed", receipt.lease_until <= func.clock_timestamp()),
                   retry_ready(now if now is not None else func.clock_timestamp()))))


def count_available(db: Session, user_id: UUID, day: date, kind: str, *, now=None) -> int:
    return db.scalars(select(func.count()).select_from(available_devices(user_id, day, kind, now).subquery())).one()


def binding_page(db: Session, user_id: UUID, day: date, kind: str, after: UUID | None, size: int, *, now=None):
    query = available_devices(user_id, day, kind, now)
    if after is not None:
        query = query.where(DeviceToken.id > after)
    return db.execute(query.order_by(DeviceToken.id).limit(size)).all()


def claim(db: Session, key: ReceiptKey, worker: UUID, *, now: datetime | None = None) -> int | None:
    receipt = ReminderReceipt
    lease_clock = func.clock_timestamp()
    claimable = and_(receipt.attempt_count < 3, or_(
        receipt.state == "pending", and_(receipt.state == "claimed", receipt.lease_until <= lease_clock),
        retry_ready(now if now is not None else lease_clock)))
    stmt = insert(receipt).values(event_id=key.event_id, device_id=key.device_id, generation=key.generation,
                                  state="claimed", worker=worker, version=1, lease_until=lease_clock + LEASE)
    stmt = stmt.on_conflict_do_update(index_elements=[receipt.event_id, receipt.device_id, receipt.generation],
                                     set_={"version": receipt.version + 1, "worker": worker, "state": "claimed",
                                           "lease_until": lease_clock + LEASE, "attempt_id": None,
                                           "marked_at": None, "settled_at": None, "next_attempt_at": None},
                                     where=claimable)
    return db.scalar(stmt.returning(receipt.version))


def owned_claim(key: ReceiptKey, worker: UUID, version: int):
    r = ReminderReceipt
    return update(r).where(key.predicate(), r.worker == worker, r.version == version,
                           r.state == "claimed", r.attempt_id.is_(None), r.lease_until > func.clock_timestamp())


def release(db: Session, key: ReceiptKey, worker: UUID, version: int) -> None:
    db.execute(owned_claim(key, worker, version).values(state="pending", worker=None, lease_until=None))


def token_for_binding(db: Session, key: ReceiptKey, user_id: UUID) -> str | None:
    return db.scalar(select(DeviceToken.fcm_token).where(DeviceToken.id == key.device_id,
                     DeviceToken.generation == key.generation, DeviceToken.user_id == user_id).with_for_update(read=True))


def mark(db: Session, key: ReceiptKey, worker: UUID, version: int, attempt: UUID, *, simulated: bool,
         registration_revision: int | None = None) -> bool:
    now = func.clock_timestamp()
    number = db.scalar(owned_claim(key, worker, version).where(ReminderReceipt.attempt_count < 3).values(
        state="marked", attempt_id=attempt, marked_at=now, lease_until=now + LEASE, simulated=simulated,
        attempt_count=ReminderReceipt.attempt_count + 1,
    ).returning(ReminderReceipt.attempt_count))
    if number is None:
        return False
    db.execute(insert(ReminderAttempt).values(id=attempt, event_id=key.event_id, device_id=key.device_id,
        generation=key.generation, number=number, worker=worker, version=version, marked_at=now,
        registration_revision=registration_revision, simulated=simulated))
    return True


def settle(db: Session, key: ReceiptKey, worker: UUID, version: int, attempt: UUID, outcome: str,
           *, failure: SendFailure | None = None, next_at: datetime | None = None) -> bool:
    r = ReminderReceipt
    # A late certain result can resolve UNKNOWN only for its own original attempt.
    stmt = update(r).where(key.predicate(), r.worker == worker, r.version == version, r.attempt_id == attempt,
                           r.state.in_(("marked", "unknown"))).values(
        state=outcome, settled_at=func.clock_timestamp(), lease_until=None,
        next_attempt_at=cast(case((r.state == "marked", next_at), else_=None), DateTime(timezone=True))).returning(r.attempt_id)
    if db.scalar(stmt) != attempt:
        return False
    values = {"outcome": outcome, "settled_at": func.clock_timestamp(), "uncertain": outcome == "unknown"}
    if failure is not None:
        values.update(category=failure.category, provider_code=failure.provider_code,
            provider_type=failure.provider_type, reason=failure.reason, retryable=failure.retryable,
            uncertain=failure.uncertain, cleanup_evidence=failure.cleanup_evidence, retry_after=failure.retry_after)
    db.execute(update(ReminderAttempt).where(ReminderAttempt.id == attempt).values(**values))
    return True


def binding_revision(db: Session, key: ReceiptKey) -> int:
    return db.scalars(select(DeviceToken.registration_revision).where(DeviceToken.id == key.device_id,
                      DeviceToken.generation == key.generation)).one()


def attempt_number(db: Session, key: ReceiptKey) -> int:
    return db.scalars(select(ReminderReceipt.attempt_count).where(key.predicate())).one()


def scheduled_at(db: Session, key: ReceiptKey) -> datetime | None:
    return db.scalar(select(ReminderReceipt.next_attempt_at).where(key.predicate()))


def cleanup_token(db: Session, key: ReceiptKey, user: UUID, revision: int, token: str, attempt: UUID) -> str:
    t = DeviceToken
    deleted = db.scalar(delete(t).where(t.id == key.device_id, t.user_id == user, t.generation == key.generation,
        t.registration_revision == revision, func.convert_to(t.fcm_token, "UTF8") == func.convert_to(token, "UTF8"))
        .returning(t.id))
    result = "deleted" if deleted is not None else "stale_or_absent"
    db.execute(update(ReminderAttempt).where(ReminderAttempt.id == attempt).values(cleanup_result=result))
    return result


def recover_markers(db: Session, size: int = 100) -> int:
    r = ReminderReceipt
    expired = (select(r.event_id, r.device_id, r.generation)
               .where(r.state == "marked", r.lease_until <= func.clock_timestamp())
               .order_by(r.lease_until, r.event_id, r.device_id, r.generation).limit(size)
               .with_for_update(skip_locked=True))
    stmt = (update(r).where(tuple_(r.event_id, r.device_id, r.generation).in_(expired))
            .values(state="unknown", lease_until=None, settled_at=func.clock_timestamp())
            .returning(r.attempt_id).execution_options(synchronize_session=False))
    attempts = db.scalars(stmt).all()
    if attempts:
        db.execute(update(ReminderAttempt).where(ReminderAttempt.id.in_(attempts))
                   .values(outcome="unknown", uncertain=True, settled_at=func.clock_timestamp(), reason="LEASE_EXPIRED"))
    return len(attempts)
