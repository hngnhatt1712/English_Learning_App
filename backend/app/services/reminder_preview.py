"""Observe facts and count dispatchable registrations in one read-only snapshot."""
import re
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import ArgumentError
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool

from app.repositories.reminder_dispatch_repository import count_available
from app.repositories.reminder_preview_repository import list_user_ids
from app.services.notification_facts_service import (
    collect_notification_facts,
    daily_learning_needed,
    review_content_available,
)
from app.services.reminder_policy import eligible_types

MAX_USERS = 500
MAX_BATCH = 100


@dataclass
class PreviewCounts:
    users_observed: int = 0
    users_needing_daily_content: int = 0
    users_with_due_content: int = 0
    users_with_device: int = 0
    more_users: bool = False
    events_planned: int = 0
    recipients_planned: int = 0


class InvalidPreviewTarget(ValueError):
    """The explicitly supplied scratch target failed validation before connect."""


def scratch_target(value: str) -> URL:
    try:
        url = make_url(value)
        if (
            url.drivername in {"postgresql", "postgresql+psycopg2"}
            and url.host in {"127.0.0.1", "::1"}
            and url.port and 0 < url.port <= 65535
            and re.fullmatch(r"[a-z0-9_]{1,52}_scratch_t1", url.database or "")
            and not any(word in (url.database or "") for word in ("prod", "live", "staging"))
            and not url.query
        ):
            return url.set(drivername="postgresql+psycopg2")
    except (ValueError, TypeError, ArgumentError):
        pass
    raise InvalidPreviewTarget("INVALID_SCRATCH_TARGET")


def observe_users(db: Session, cutoff: datetime, *, limit: int, batch_size: int) -> PreviewCounts:
    if not (1 <= limit <= MAX_USERS and 1 <= batch_size <= MAX_BATCH):
        raise ValueError("Invalid preview bounds")
    counts = PreviewCounts()
    after: UUID | None = None
    while counts.users_observed < limit:
        size = min(batch_size, limit - counts.users_observed)
        ids = list_user_ids(db, after=after, limit=size + 1)
        for user_id in ids[:size]:
            facts = collect_notification_facts(db, user_id, now=cutoff)
            if facts is None:
                raise RuntimeError("User missing from preview snapshot")
            counts.users_observed += 1
            counts.users_needing_daily_content += daily_learning_needed(facts)
            counts.users_with_due_content += review_content_available(facts)
            counts.users_with_device += facts.has_registered_device
            for kind in eligible_types(facts, facts.business_date):
                recipients = count_available(db, user_id, facts.business_date, kind, now=cutoff)
                counts.events_planned += bool(recipients)
                counts.recipients_planned += recipients
        counts.more_users = len(ids) > size
        if not counts.more_users:
            break
        after = ids[size - 1]
    return counts


def read_preview(target: str, cutoff: datetime, limit: int, batch_size: int) -> PreviewCounts:
    url = scratch_target(target)
    engine = create_engine(url, poolclass=NullPool, hide_parameters=True,
                           connect_args={"hostaddr": url.host, "connect_timeout": 5})
    try:
        with Session(engine, autoflush=False) as db:
            db.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))
            if db.scalar(text("SELECT current_database()")) != url.database:
                raise InvalidPreviewTarget("SCRATCH_IDENTITY_MISMATCH")
            return observe_users(db, cutoff, limit=limit, batch_size=batch_size)
    finally:
        engine.dispose()
