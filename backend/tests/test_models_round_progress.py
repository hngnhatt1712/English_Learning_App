"""UserRoundProgress metadata and relationship contracts (no database required)."""
import warnings

from sqlalchemy import (
    CheckConstraint,
    ColumnDefault,
    DateTime,
    DefaultClause,
    Numeric,
    String,
    Table,
    UniqueConstraint,
    Uuid,
    inspect,
)
from sqlalchemy.exc import SAWarning
from sqlalchemy.orm import configure_mappers

from app import models
from app.models import Activity, User, UserRoundProgress
from app.models.progress import ROUND_STATUS_VALUES, TOPIC_STATUS_VALUES
from app.schemas.enums import ContentStatus


def progress_table() -> Table:
    table = UserRoundProgress.__table__
    assert isinstance(table, Table)
    return table


def test_registered_progress_uses_composite_pk_without_redundant_unique() -> None:
    table = progress_table()
    assert models.UserRoundProgress is UserRoundProgress
    assert "UserRoundProgress" in models.__all__
    assert table.name == "user_round_progress"
    assert set(table.c.keys()) == {
        "user_id", "round_id", "status", "best_score", "stars", "attempts", "completed_at", "updated_at",
    }
    assert list(table.primary_key.columns.keys()) == ["user_id", "round_id"]
    assert table.primary_key.name == "pk_user_round_progress"
    assert not any(isinstance(c, UniqueConstraint) for c in table.constraints)
    assert {index.name: list(index.columns.keys()) for index in table.indexes} == {
        "ix_user_round_progress_round_id": ["round_id"],
    }
    for name in ("user_id", "round_id"):
        assert isinstance(table.c[name].type, Uuid) and not table.c[name].nullable


def test_numeric_score_nullable_columns_and_aware_timestamps() -> None:
    table = progress_table()
    score = table.c.best_score
    assert isinstance(score.type, Numeric)
    assert (score.type.precision, score.type.scale, score.type.asdecimal) == (4, 1, True)
    assert score.nullable and score.server_default is None
    assert table.c.completed_at.nullable and table.c.completed_at.server_default is None
    assert {column.name for column in table.c if column.nullable} == {"best_score", "completed_at"}
    for name in ("completed_at", "updated_at"):
        column_type = table.c[name].type
        assert isinstance(column_type, DateTime) and column_type.timezone
    timestamp = table.c.updated_at
    assert isinstance(timestamp.server_default, DefaultClause) and str(timestamp.server_default.arg) == "now()"
    assert isinstance(timestamp.onupdate, ColumnDefault) and str(timestamp.onupdate.arg) == "now()"
    assert timestamp.server_onupdate is None  # SQLAlchemy UPDATE expression, not a DB trigger.


def test_status_lowercase_and_python_server_defaults() -> None:
    table = progress_table()
    assert ROUND_STATUS_VALUES == TOPIC_STATUS_VALUES == tuple(item.value for item in ContentStatus)
    assert type(table.c.status.type) is String
    for name, expected in (("status", "locked"), ("stars", 0), ("attempts", 0)):
        column = table.c[name]
        assert isinstance(column.default, ColumnDefault) and column.default.arg == expected
        assert isinstance(column.server_default, DefaultClause)
        assert str(column.server_default.arg) == ("'locked'" if name == "status" else "0")


def test_only_required_domain_checks_and_foreign_key_policies() -> None:
    table = progress_table()
    assert {constraint.name for constraint in table.constraints if isinstance(constraint, CheckConstraint)} == {
        "ck_user_round_progress_status_valid", "ck_user_round_progress_stars_range",
        "ck_user_round_progress_attempts_nonnegative", "ck_user_round_progress_best_score_range",
    }
    foreign_keys = {foreign_key.parent.name: foreign_key for foreign_key in table.foreign_keys}
    assert (foreign_keys["user_id"].target_fullname, foreign_keys["user_id"].ondelete) == ("users.id", "CASCADE")
    assert (foreign_keys["round_id"].target_fullname, foreign_keys["round_id"].ondelete) == ("activities.id", "RESTRICT")


def test_mappers_and_relationships_leave_deletion_to_database() -> None:
    with warnings.catch_warnings():
        warnings.simplefilter("error", SAWarning)
        configure_mappers()
    for parent, child_name in ((User, "user"), (Activity, "activity")):
        relationship = inspect(parent).relationships.round_progress
        assert relationship.mapper.class_ is UserRoundProgress
        assert relationship.back_populates == child_name
        assert relationship.passive_deletes == "all"
        assert "delete" not in relationship.cascade and "delete-orphan" not in relationship.cascade
        inverse = inspect(UserRoundProgress).relationships[child_name]
        assert inverse.mapper.class_ is parent and inverse.back_populates == "round_progress"
