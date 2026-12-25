"""Grammar migration graph, offline safety and delete rules."""
import importlib.util
import io
import re
from pathlib import Path

from alembic.operations import Operations
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from app.database.base import Base
from app.models import GrammarLesson, Level, Question, QuizAttempt
from sqlalchemy import inspect
from sqlalchemy.orm import configure_mappers
from tests.test_migration_vocabulary_progress import migration_config

PREVIOUS = "b82c4d7a9e31"
REVISION = "d3a9f6b21c80"


def load_migration():
    path = Path(__file__).resolve().parents[1] / "alembic" / "versions" / f"{REVISION}_create_grammar_lessons.py"
    spec = importlib.util.spec_from_file_location("migration_grammar", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def render_sql(direction):
    buffer = io.StringIO()
    context = MigrationContext.configure(dialect_name="postgresql", opts={
        "as_sql": True, "output_buffer": buffer, "target_metadata": Base.metadata,
    })
    with Operations.context(context):
        getattr(load_migration(), direction)()
    return buffer.getvalue()


def test_single_head_and_offline_scripts_keep_data_guards():
    script = ScriptDirectory.from_config(migration_config())
    heads = script.get_heads()
    assert len(heads) == 1
    # Grammar remains on the single head's ancestry as later sprints extend it.
    assert REVISION in {item.revision for item in script.walk_revisions(base=REVISION, head=heads[0])}
    assert script.get_revision(REVISION).down_revision == PREVIOUS
    for direction, mutation in (("upgrade", "CREATE TABLE"), ("downgrade", "DROP INDEX")):
        sql = render_sql(direction)
        assert sql.index("LOCK TABLE") < sql.index("RAISE EXCEPTION") < sql.index(mutation)
        assert not re.search(r"\b(DELETE FROM|UPDATE \w+ SET|TRUNCATE)\b", sql, re.IGNORECASE)


def test_orm_deletes_cannot_null_or_cascade_protected_content():
    configure_mappers()
    for parent, name, child, inverse in (
        (Level, "grammar_lessons", GrammarLesson, "level"),
        (GrammarLesson, "questions", Question, "grammar_lesson"),
        (GrammarLesson, "quiz_attempts", QuizAttempt, "grammar_lesson"),
    ):
        relation = inspect(parent).relationships[name]
        assert relation.mapper.class_ is child
        assert relation.back_populates == inverse
        assert relation.passive_deletes == "all"
        assert not {"delete", "delete-orphan"} & set(relation.cascade)
        assert inspect(child).relationships[inverse].back_populates == name
