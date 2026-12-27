"""Presentation patch acceptance on an isolated, migrated PostgreSQL schema."""
import json
import os
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4
from urllib.parse import urlsplit

import pytest
from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, update
from sqlalchemy.orm import Session
from sqlalchemy.schema import CreateSchema, DropSchema
from sqlalchemy.sql.dml import Update

from app.api import questions as question_api, rounds
from app.core import dependencies
from app.core.config import settings
from app.database.seeds.levels import seed_levels
from app.database.session import get_db
from app.models import Activity, Question, Topic, User, UserRoundProgress, UserTopicProgress
from app.seeds import content_seed, round4_presentation, sprint5_seed, sprint6_seed
from tests import db_guard

needs_db = pytest.mark.skipif(os.environ.get('ELA_RUN_DB_TESTS') != '1',
                              reason='PostgreSQL tests disabled (set ELA_RUN_DB_TESTS=1)')


@pytest.fixture
def db(monkeypatch):
    target = db_guard.scratch_url(db_guard.real_url())
    db_guard.assert_scratch(target, db_guard.real_url().database)
    schema = 'presentation_' + uuid4().hex
    admin = create_engine(target)
    isolated = target.update_query_dict({'options': f'-csearch_path={schema}'})
    engine = create_engine(isolated)
    with admin.begin() as connection:
        connection.execute(CreateSchema(schema))
    try:
        with monkeypatch.context() as patch:
            patch.setattr(settings, 'DATABASE_URL', isolated.render_as_string(hide_password=False))
            cfg = Config()
            cfg.set_main_option('script_location', str(Path('alembic').resolve()))
            command.upgrade(cfg, 'head')
        with Session(engine) as session:
            seed_levels(session)
            content_seed.run(session, apply=True)
            sprint5_seed.run(session, apply=True)
            sprint6_seed.run(session, apply=True)
            session.commit()
            yield session
    finally:
        engine.dispose()
        with admin.begin() as connection:
            connection.execute(DropSchema(schema, cascade=True))
        admin.dispose()


@needs_db
def test_patch_idempotency_progress_rollback_and_public_media(db, monkeypatch):
    targets = list(db.scalars(select(Activity).where(Activity.round_number == 4)))
    questions = list(db.scalars(select(Question).where(Question.activity_id.in_([a.id for a in targets]))))
    for q in questions:
        q.image_url = None
        if q.type != 'translate':
            q.prompt = 'Complete the sentence.' if q.type == 'fill_blank' else 'Put the words in order.'
    user = User(id=uuid4(), username='presentation_test', email='presentation@example.test', password_hash='test-only',
                current_streak=4, last_learning_date=datetime(2026, 11, 28).date())
    db.add(user)
    for topic in db.scalars(select(Topic)):
        db.add(UserTopicProgress(user_id=user.id, topic_id=topic.id, status='completed', stars=15))
    for activity in db.scalars(select(Activity)):
        db.add(UserRoundProgress(user_id=user.id, round_id=activity.id, attempts=2, stars=3, best_score=100,
                                status='completed', completed_at=datetime(2026, 11, 28, tzinfo=UTC)))
    db.commit()
    before = {q.id: (q.activity_id, json.dumps(q.payload, sort_keys=True), q.prompt, q.image_url) for q in questions}
    other = [(q.id, q.prompt, q.payload, q.image_url) for q in db.scalars(select(Question).where(
        Question.activity_id.not_in([a.id for a in targets])))]
    progress = list(db.execute(select(UserRoundProgress.__table__)))
    assert round4_presentation.run(db) == 72
    execute = db.execute
    writes = 0

    def injected(statement, *args, **kwargs):
        nonlocal writes
        if isinstance(statement, Update):
            writes += 1
            if writes == 2:
                raise RuntimeError('Injected presentation write failure')
        return execute(statement, *args, **kwargs)

    with pytest.raises(RuntimeError), db.begin_nested(), monkeypatch.context() as patch:
        patch.setattr(db, 'execute', injected)
        round4_presentation.run(db, apply=True)
    db.expire_all()
    assert {q.id: (q.activity_id, json.dumps(q.payload, sort_keys=True), q.prompt, q.image_url) for q in questions} == before
    assert round4_presentation.run(db, apply=True) == 72
    db.commit()
    assert round4_presentation.run(db, apply=True) == 0
    db.commit()
    for q in questions:
        if q.type != 'translate':
            q.prompt = q.prompt.encode('ascii', errors='replace').decode('ascii')
    db.commit()
    assert round4_presentation.run(db) == 45
    assert round4_presentation.run(db, apply=True) == 45
    db.commit()
    assert round4_presentation.run(db) == 0
    assert list(db.execute(select(UserRoundProgress.__table__))) == progress
    assert (user.current_streak, str(user.last_learning_date)) == (4, '2026-11-28')
    assert [(q.id, q.prompt, q.payload, q.image_url) for q in db.scalars(select(Question).where(
        Question.activity_id.not_in([a.id for a in targets])))] == other
    for q in questions:
        assert (q.activity_id, json.dumps(q.payload, sort_keys=True)) == before[q.id][:2]
    app = FastAPI()
    app.include_router(rounds.router, prefix='/api/v1')
    app.include_router(question_api.router, prefix='/api/v1')
    app.mount('/static', StaticFiles(directory=Path('app/static')))
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[dependencies.get_current_user] = lambda: user
    def no_answers(value):
        if isinstance(value, dict):
            assert not any(k.startswith(('correct', 'accepted')) or k in {'isCorrect', 'explanation'} for k in value)
            for v in value.values():
                no_answers(v)
        elif isinstance(value, list):
            for v in value:
                no_answers(v)
    with TestClient(app) as client:
        for activity in targets:
            response = client.get(f'/api/v1/rounds/{activity.id}')
            assert response.status_code == 200, response.text
            data = response.json()['data']
            assert data['totalQuestions'] == 8
            no_answers(data)
            answers = []
            for q in data['questions']:
                assert client.get(urlsplit(q['imageUrl']).path).status_code == 200
                if q['type'] != 'translate':
                    assert q['prompt'] not in {'Complete the sentence.', 'Put the words in order.'}
                payload = db.get_one(Question, UUID(q['id'])).payload
                answer = {'type': q['type']}
                answer.update({'text': payload['acceptedAnswers'][0]} if q['type'] == 'fill_blank'
                              else {'tokenIds': payload['acceptedSequences'][0]})
                checked = client.post(f"/api/v1/questions/{q['id']}/check", json={'answer': answer})
                assert checked.status_code == 200 and checked.json()['data']['isCorrect']
                if q['type'] == 'translate':
                    typed = client.post(f"/api/v1/questions/{q['id']}/check", json={
                        'answer': {'type': 'translate', 'text': payload['acceptedAnswers'][0]}})
                    assert typed.status_code == 200 and typed.json()['data']['isCorrect']
                answers.append({'questionId': q['id'], 'answer': answer})
            submitted = client.post(f'/api/v1/rounds/{activity.id}/submit', json={'answers': answers})
            assert submitted.status_code == 200, submitted.text
            result = submitted.json()['data']
            assert (result['correctCount'], result['totalQuestions'], result['scorePercent'], result['stars']) == (8, 8, 100, 3)


def test_presentation_media_and_original_payloads():
    content = sprint6_seed.build_content()
    raw = json.loads(Path('app/seeds/sprint6_round4.v1.json').read_text(encoding='utf-8'))
    for q in content.questions:
        if q.round_number == 4:
            assert (Path('app/static') / q.image_url).is_file()
            assert raw[q.topic_code]['presentation'][q.key]['image'] == q.image_url


def test_corrupt_vietnamese_is_rejected(tmp_path):
    raw = json.loads(Path('app/seeds/sprint6_round4.v1.json').read_text(encoding='utf-8'))
    entry = raw['1.1']['presentation']['fill-2']
    entry['meaning'] = entry['meaning'].encode('ascii', errors='replace').decode('ascii')
    source = tmp_path / 'invalid.json'
    source.write_text(json.dumps(raw), encoding='utf-8')
    with pytest.raises(sprint6_seed.Sprint6SeedError, match='Unicode'):
        sprint6_seed.build_content(source)
