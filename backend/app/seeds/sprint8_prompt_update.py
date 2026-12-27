"""Rewrite the prompts of stored Vocabulary Quiz questions with python -m app.seeds.sprint8_prompt_update.

The Sprint 8 seed only inserts, so databases seeded earlier keep the first prompts. This
update-only step changes questions.prompt by fixed UUID and nothing else.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast
from uuid import UUID, uuid4

from pydantic import ValidationError
from sqlalchemy import Table, select, text, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.models.question import Question
from app.seeds import sprint5_seed
from app.seeds.content_data import TOPICS
from app.seeds.content_seed import apply_default_timeouts
from app.seeds.sprint8_seed import (
    CONTENT,
    IDENTITY,
    KINDS,
    SOURCE,
    PostgresRepository,
    SeedError,
    Word,
    canonical,
    generate,
    question_id,
    validate_words,
)

BACKUP_DIR = Path(__file__).resolve().parents[2] / "backups"


@dataclass(frozen=True)
class Change:
    id: UUID
    kind: str
    previous: str
    prompt: str


def first_prompt(kind: str, word: Word) -> str:
    """Prompt written by the first Sprint 8 seed, the only other value this step replaces."""
    return {
        "multiple_choice": f'What does "{word.word}" mean?',
        "picture_choice": f'Choose the picture for "{word.word}".',
        "fill_blank": "Complete the sentence.",
        "translate": "Translate into English.",
    }[kind]


def plan_prompts(
    words: Sequence[Word], generated: Sequence[Mapping[str, Any]], existing: Sequence[Mapping[str, Any]],
) -> list[Change]:
    """Refuse the whole update when any stored question differs outside its prompt."""
    stored = {row["id"]: row for row in existing}
    first = {question_id(word.id, kind): first_prompt(kind, word) for word in words for kind in KINDS}
    changes, problems = [], []
    for row in generated:
        current = stored.get(row["id"])
        if current is None:
            problems.append(f"Missing question {row['id']}")
        elif any(row[f] != current[f] for f in IDENTITY) or any(
            canonical(row[f]) != canonical(current[f]) for f in CONTENT if f != "prompt"
        ):
            problems.append(f"Question {row['id']} differs outside its prompt")
        elif current["prompt"] == row["prompt"]:
            continue
        elif current["prompt"] != first[row["id"]]:
            problems.append(f"Question {row['id']} has an unrecognized prompt")
        else:
            changes.append(Change(row["id"], row["type"], current["prompt"], row["prompt"]))
    if problems:
        raise SeedError("\n".join(problems))
    return changes


def _all_questions(session: Session) -> dict[UUID, dict[str, Any]]:
    table = cast(Table, Question.__table__)
    return {row["id"]: dict(row) for row in session.execute(select(table)).mappings()}


def _history(session: Session) -> tuple[Any, ...]:
    return tuple(session.execute(text(
        "SELECT (SELECT count(*) FROM quiz_attempts), (SELECT count(*) FROM quiz_answers), "
        "(SELECT md5(coalesce(string_agg(a::text, '|' ORDER BY a::text), '')) FROM quiz_answers a)",
    )).one())


def run(
    repo: PostgresRepository, *, static_root: Path, backup: Callable[[Sequence[Mapping[str, Any]]], None],
    emit: Callable[[str], None] = print,
) -> list[Change]:
    session = repo.session
    with repo.transaction():
        words = repo.read_words(repo.topics)
        generated = generate(words, validate_words(words, repo.topics, static_root.resolve())).rows
        ids = [row["id"] for row in generated]
        changes = plan_prompts(words, generated, repo.read_questions(ids))
        counts = Counter(change.kind for change in changes)
        emit(f"would_update={len(changes)} unchanged={len(ids) - len(changes)} insert=0 delete=0 "
             + " ".join(f"{kind}={counts[kind]}" for kind in KINDS))
        for kind in KINDS:
            for change in [item for item in changes if item.kind == kind][:3]:
                emit(f"  {change.kind} {change.id}: {change.previous!r} -> {change.prompt!r}")
        if not repo.apply or not changes:
            return changes
        before, history = _all_questions(session), _history(session)
        backup([row for row in before.values() if row["source"] == SOURCE])
        table = cast(Table, Question.__table__)
        for change in changes:
            updated = session.scalars(
                update(table).where(table.c.id == change.id, table.c.prompt == change.previous)
                .values(prompt=change.prompt).returning(table.c.id),
            ).all()
            if len(updated) != 1:
                raise SeedError(f"Expected one updated row for {change.id}; got {len(updated)}")
        for change in changes:
            before[change.id]["prompt"] = change.prompt
        if _all_questions(session) != before or _history(session) != history:
            raise SeedError("Something other than the planned prompts changed; rolled back")
        if plan_prompts(words, generated, repo.read_questions(ids)):
            raise SeedError("Stored prompts differ from the plan; rolled back")
    emit(f"updated={len(changes)} total_questions={len(before)} quiz_history=unchanged")
    return changes


def write_backup(rows: Sequence[Mapping[str, Any]]) -> None:
    BACKUP_DIR.mkdir(exist_ok=True)
    path = BACKUP_DIR / f"sprint8_prompts_{uuid4().hex}.json"
    path.write_text(json.dumps(rows, default=str, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Question backup: {path}")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="Update prompts; default is a read-only preview")
    parser.add_argument("--confirm-database", help="Database name, required with --apply")
    args = parser.parse_args(argv)
    try:
        apply_default_timeouts()
        try:
            from app.database.session import SessionLocal
        except ValidationError:
            raise SeedError("Backend settings failed validation") from None
        print("APPLY" if args.apply else "DRY-RUN")
        with SessionLocal() as session:
            if args.apply and args.confirm_database != session.get_bind().engine.url.database:
                raise SeedError("--apply requires --confirm-database with the connected database name")
            repo = PostgresRepository(session, {topic.id: topic.name for topic in TOPICS}, apply=args.apply)
            run(repo, static_root=sprint5_seed.STATIC_ROOT, backup=write_backup)
    except SQLAlchemyError as exc:
        code = getattr(getattr(exc, "orig", None), "pgcode", None)
        print(f"Update failed: {type(exc).__name__}. PostgreSQL SQLSTATE: {code or 'unavailable'}")
        return 1
    except (ValueError, OSError) as exc:
        print(f"Update failed: {exc}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
