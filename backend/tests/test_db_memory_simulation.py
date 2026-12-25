"""The simulation needs a signed-in user but never touches learning data; guarded scratch PostgreSQL."""
import os

import pytest

if os.environ.get("ELA_RUN_DB_TESTS") != "1":
    pytest.skip("Set ELA_RUN_DB_TESTS=1 for guarded PostgreSQL", allow_module_level=True)

from tests import test_db_flashcard_memory as cards

scratch_engine, db, client = cards.scratch_engine, cards.db, cards.client
content, clock = cards.content, cards.clock
PATH = "/api/v1/flashcards/memory/simulate"
BODY = {"targetRetention": 0.9, "reviews": [{"day": 0, "rating": "easy"}] * 20}


def test_only_the_sign_in_query_runs_and_nothing_changes(db, client, content, srs_algorithm):
    for word, kind in zip(content.words, cards.KINDS):
        cards.add_card(db, content.a, word, **cards.KINDS[kind])
    before, headers = cards.database_rows(db), cards.rounds.headers(content.a)
    db.expunge_all()  # Nothing may be served from this session's memory.
    with cards.sql_log(db) as statements:
        data = cards.success(client.post(PATH, json=BODY, headers=headers))
    [statement] = statements
    assert statement.lstrip().upper().startswith("SELECT") and "FROM users" in statement
    assert "user_vocabulary_progress" not in statement and "review_logs" not in statement
    assert len(data["fsrs"]["reviews"]) == len(data["sm2"]["reviews"]) == 20
    assert not db.dirty and not db.new and cards.database_rows(db) == before


def test_sign_in_is_required_before_validation(client):
    for headers in ({}, {"Authorization": "Bearer invalid"}):
        for body in (BODY, {"targetRetention": 5}):
            cards.failure(client.post(PATH, json=body, headers=headers), 401, "unauthorized")
