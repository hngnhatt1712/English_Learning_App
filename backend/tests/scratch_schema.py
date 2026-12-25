"""Disposable, randomly named schemas inside the guarded scratch database.

Each schema has its own ``alembic_version``. The connection's ``search_path``
names only that schema, so nothing can be read from or written to ``public``.
"""
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from uuid import uuid4

import pytest
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.pool import NullPool
from sqlalchemy.schema import CreateSchema, DropSchema

from alembic import command
from tests import db_guard


@dataclass(frozen=True)
class ScratchSchema:
    name: str
    engine: Engine
    config: Config

    def upgrade(self, revision: str) -> None:
        self._migrate(command.upgrade, revision)

    def downgrade(self, revision: str) -> None:
        self._migrate(command.downgrade, revision)

    def revision(self) -> str:
        with self.engine.connect() as conn:
            return conn.scalars(text("SELECT version_num FROM alembic_version")).one()

    def _migrate(self, run, revision: str) -> None:
        # alembic/env.py reads settings.DATABASE_URL, so point it here for this command only.
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(db_guard.settings, "DATABASE_URL", self.engine.url.render_as_string(hide_password=False))
            run(self.config, revision)


@contextmanager
def scratch_schema(prefix: str, revision: str = "head", *, timezone: str = "UTC") -> Iterator[ScratchSchema]:
    """Create a schema migrated to ``revision`` and always drop it, whatever a test left in it."""
    real = db_guard.real_url()
    target = db_guard.scratch_url(real)
    db_guard.assert_scratch(target, real.database)
    db_guard.apply_safe_timeouts()
    name = f"{prefix}_{uuid4().hex}"
    admin = create_engine(target, poolclass=NullPool, hide_parameters=True)
    engine = create_engine(
        target.update_query_dict({"options": f"-csearch_path={name} -ctimezone={timezone}"}),
        poolclass=NullPool, hide_parameters=True,
    )
    created = False
    try:
        try:
            with admin.begin() as conn:
                assert conn.scalar(text("SELECT current_database()")) == target.database
                db_guard.assert_primary(conn)
                conn.execute(CreateSchema(name))
                created = True
        except SQLAlchemyError as exc:
            pytest.fail("Scratch PostgreSQL unavailable: " + db_guard.scrub(str(exc), target), pytrace=False)
        with engine.connect() as conn:
            assert conn.scalar(text("SELECT current_database()")) == target.database
            assert conn.scalars(text("SELECT unnest(current_schemas(false))")).all() == [name]
        schema = ScratchSchema(name, engine, db_guard.alembic_config())
        schema.upgrade(revision)
        yield schema
    finally:
        engine.dispose()
        if created:
            with admin.begin() as conn:
                conn.execute(DropSchema(name, cascade=True))
        admin.dispose()
