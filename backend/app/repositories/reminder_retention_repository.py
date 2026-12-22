"""Bounded explicit retention; parent and receipt locks serialize against new work."""
from datetime import datetime, timedelta

from sqlalchemy import delete, exists, func, or_, select
from sqlalchemy.orm import Session

from app.models import ReminderAttempt, ReminderEvent, ReminderReceipt
from app.services.streak_service import today_vn


def retain_batch(db: Session, now: datetime, size: int, *, execute: bool) -> dict[str, int]:
    cutoff = now - timedelta(days=30)
    r, e, a = ReminderReceipt, ReminderEvent, ReminderAttempt
    unsafe_history = exists().where(a.event_id == r.event_id, a.device_id == r.device_id,
                                    a.generation == r.generation, a.outcome.in_(("marked", "unknown")))
    safe = (r.state.in_(("accepted", "failed", "skipped")) & (r.settled_at < cutoff) & (
        r.next_attempt_at.is_(None)) & ~unsafe_history)
    has_expired = exists().where(r.event_id == e.id, safe)
    empty = ~exists().where(r.event_id == e.id)
    candidates = select(e.id).where(e.business_date < today_vn(now), or_(
        has_expired, empty & (e.business_date < today_vn(cutoff)))).order_by(e.business_date, e.id).limit(size)
    if execute:
        candidates = candidates.with_for_update(skip_locked=True)
    events = db.scalars(candidates).all()
    result = {"events": 0, "receipts": 0, "attempts": 0}
    for eid in events:
        query = select(r).where(r.event_id == eid, safe).order_by(r.device_id, r.generation).limit(size - result["receipts"])
        if execute:
            query = query.with_for_update(skip_locked=True)
        rows = db.scalars(query).all()
        for row in rows:
            key = (a.event_id == eid) & (a.device_id == row.device_id) & (a.generation == row.generation)
            attempts = db.scalars(select(a.id).where(key)).all()
            result["attempts"] += len(attempts)
            result["receipts"] += 1
            if execute:
                db.execute(delete(a).where(key))
                db.delete(row)
        if execute:
            db.flush()
        remaining = db.scalar(select(r.event_id).where(r.event_id == eid).limit(1))
        if remaining is None:
            result["events"] += 1
            if execute:
                db.execute(delete(e).where(e.id == eid))
        elif not execute:
            # A preview can predict the parent deletion once all current rows
            # are selected, without mutating or expiring caller objects.
            total = db.scalar(select(func.count()).select_from(r).where(r.event_id == eid))
            result["events"] += total == len(rows)
        if result["receipts"] >= size:
            break
    return result
