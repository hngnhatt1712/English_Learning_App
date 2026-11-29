"""Guarded, update-only presentation patch for existing official Round 4 rows."""
import argparse
import hashlib
import json
from pathlib import Path
from uuid import uuid4

from sqlalchemy import create_engine
from sqlalchemy import select, text, update
from sqlalchemy.orm import Session
from alembic.runtime.migration import MigrationContext

from app.models import Question
from app.core.config import settings
from app.seeds.content_seed import get_head_revision
from app.seeds.sprint6_seed import (
    QUESTION_CONTENT, QUESTION_IDENTITY, Sprint6SeedError, _activity_targets, build_content,
)


def run(session: Session, *, apply: bool = False) -> int:
    """Validate every target before writing; the caller owns commit and rollback."""
    content = build_content()
    if MigrationContext.configure(session.connection()).get_current_heads() != (get_head_revision(),):
        raise Sprint6SeedError("Expected current Alembic head")
    if apply:
        session.execute(text("LOCK TABLE questions IN SHARE ROW EXCLUSIVE MODE"))
    targets, missing = _activity_targets(session, content.legacy)
    if missing:
        raise Sprint6SeedError("Existing official activities are required")
    planned = [q.row(targets[q.topic_code, 4]) for q in content.questions if q.round_number == 4]
    activity_ids = {row["activity_id"] for row in planned}
    rows = session.scalars(select(Question).where(Question.activity_id.in_(activity_ids))).all()
    by_id = {row.id: row for row in rows}
    if set(by_id) != {row["id"] for row in planned}:
        raise Sprint6SeedError("Round 4 contains missing or unofficial question IDs")
    changes = []
    for expected in planned:
        row = by_id[expected["id"]]
        immutable = (*QUESTION_IDENTITY, *(key for key in QUESTION_CONTENT if key not in {"prompt", "image_url"}))
        if any(getattr(row, key) != expected[key] for key in immutable):
            raise Sprint6SeedError(f"Question {row.id}: content conflict outside presentation")
        legacy_prompt = {"fill_blank": "Complete the sentence.", "sentence_order": "Put the words in order.",
                         "translate": "Translate into English."}[row.type]
        # Recognize only the exact ASCII artifact from the first presentation authoring pass.
        encoded_legacy = expected["prompt"].encode('ascii', errors='replace').decode('ascii')
        if row.prompt not in {legacy_prompt, expected["prompt"], encoded_legacy} or row.image_url not in {None, expected["image_url"]}:
            raise Sprint6SeedError(f"Question {row.id}: unrecognized existing presentation")
        if row.prompt != expected["prompt"] or row.image_url != expected["image_url"]:
            changes.append(expected)
    if apply:
        for expected in changes:
            session.execute(update(Question).where(Question.id == expected["id"]).values(
                prompt=expected["prompt"], image_url=expected["image_url"],
            ))
        session.flush()
    return len(changes)


def protected_snapshot(session: Session) -> str:
    """Hash immutable content/progress without emitting private user data."""
    queries = [
        "SELECT id, current_streak, last_learning_date FROM users ORDER BY id",
        *[f"SELECT * FROM {table} ORDER BY 1, 2" for table in
          ("user_round_progress", "user_topic_progress", "user_vocabulary_progress")],
        "SELECT q.* FROM questions q LEFT JOIN activities a ON q.activity_id=a.id "
        "WHERE a.round_number IS DISTINCT FROM 4 ORDER BY q.id",
        "SELECT id, activity_id, type, source, payload, explanation, audio_url FROM questions "
        "WHERE activity_id IN (SELECT id FROM activities WHERE round_number=4) ORDER BY id",
    ]
    snapshot = [[tuple(row) for row in session.execute(text(query))] for query in queries]
    return hashlib.sha256(json.dumps(snapshot, default=str, sort_keys=True).encode()).hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply', action='store_true')
    parser.add_argument('--confirm-database')
    parser.add_argument('--confirm-schema')
    args = parser.parse_args()
    engine = create_engine(settings.DATABASE_URL, connect_args={'connect_timeout': 5})
    try:
        with Session(engine) as session, session.begin():
            database, schema = session.execute(text('SELECT current_database(), current_schema()')).one()
            print(f'Target database={database}, schema={schema}')
            count = run(session)
            print(f'Plan: update={count}, unchanged={72-count}, insert=0, delete=0')
            if not args.apply:
                return
            if (args.confirm_database, args.confirm_schema) != (database, schema):
                raise Sprint6SeedError('Explicit target confirmation is required')
            before = protected_snapshot(session)
            rows = session.execute(text('SELECT q.* FROM questions q JOIN activities a '
                                        'ON q.activity_id=a.id WHERE a.round_number=4 ORDER BY q.id')).mappings().all()
            backup = Path(__file__).resolve().parents[2] / 'backups' / f'round4_presentation_{uuid4().hex}.json'
            backup.parent.mkdir(exist_ok=True)
            backup.write_text(json.dumps([dict(row) for row in rows], default=str, ensure_ascii=False, indent=2), encoding='utf-8')
            print(f'Question backup: {backup}')
            assert run(session, apply=True) == count
            session.expire_all()
            assert protected_snapshot(session) == before
            assert run(session) == 0
            print('Protected content/progress unchanged; post-apply dry-run=0')
        print('Transaction committed')
    finally:
        engine.dispose()


if __name__ == '__main__':
    main()
