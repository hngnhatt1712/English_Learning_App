"""Add FSRS memory state to vocabulary progress and create review_logs.

Revision ID: e7b31f5c9a48
Revises: c2d8a7e941f0
Create Date: 2026-12-23

No backfill: existing cards keep NULL until their next rating (contract 16.7).
CHECK bounds are literal numbers so later code changes cannot alter this revision.
The downgrade guard also runs when an offline SQL script is applied.
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "e7b31f5c9a48"
down_revision: str | None = "c2d8a7e941f0"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _memory_state_check(stability: str, difficulty: str) -> str:
    # Keep IS NOT NULL: PostgreSQL accepts a CHECK that evaluates to NULL, so
    # without it a row could store stability while difficulty is missing.
    return (
        f"({stability} IS NULL AND {difficulty} IS NULL) OR "
        f"({stability} IS NOT NULL AND {difficulty} IS NOT NULL "
        f"AND {stability} BETWEEN 0.001 AND 36500 AND {difficulty} BETWEEN 1 AND 10)"
    )


def upgrade() -> None:
    op.add_column("user_vocabulary_progress", sa.Column("stability", sa.Double(), nullable=True))
    op.add_column("user_vocabulary_progress", sa.Column("difficulty", sa.Double(), nullable=True))
    op.create_check_constraint(
        op.f("ck_user_vocabulary_progress_memory_state_valid"), "user_vocabulary_progress",
        _memory_state_check("stability", "difficulty"),
    )
    op.create_table(
        "review_logs",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("user_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("vocabulary_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("rating", sa.SmallInteger(), nullable=False),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("elapsed_days", sa.Integer(), nullable=True),
        sa.Column("stability_before", sa.Double(), nullable=True),
        sa.Column("difficulty_before", sa.Double(), nullable=True),
        sa.Column("predicted_r", sa.Double(), nullable=True),
        sa.Column("stability_after", sa.Double(), nullable=True),
        sa.Column("difficulty_after", sa.Double(), nullable=True),
        sa.Column("interval_after", sa.Integer(), nullable=False),
        sa.Column("algorithm", sa.String(16), nullable=False),
        sa.Column("params_version", sa.String(64), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_review_logs")),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_review_logs_user_id_users"), ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["vocabulary_id"], ["vocabularies.id"],
            name=op.f("fk_review_logs_vocabulary_id_vocabularies"), ondelete="RESTRICT",
        ),
        sa.CheckConstraint("rating BETWEEN 1 AND 4", name=op.f("ck_review_logs_rating_range")),
        sa.CheckConstraint("elapsed_days >= 0", name=op.f("ck_review_logs_elapsed_days_nonnegative")),
        sa.CheckConstraint("interval_after >= 0", name=op.f("ck_review_logs_interval_after_nonnegative")),
        sa.CheckConstraint(
            "predicted_r > 0 AND predicted_r <= 1", name=op.f("ck_review_logs_predicted_r_range"),
        ),
        sa.CheckConstraint(
            "predicted_r IS NULL OR (elapsed_days IS NOT NULL AND stability_before IS NOT NULL)",
            name=op.f("ck_review_logs_predicted_r_has_prior_state"),
        ),
        sa.CheckConstraint(
            _memory_state_check("stability_before", "difficulty_before"),
            name=op.f("ck_review_logs_state_before_valid"),
        ),
        sa.CheckConstraint(
            _memory_state_check("stability_after", "difficulty_after"),
            name=op.f("ck_review_logs_state_after_valid"),
        ),
        sa.CheckConstraint(
            "(algorithm = 'fsrs' AND stability_after IS NOT NULL AND params_version IS NOT NULL) OR "
            "(algorithm = 'sm2' AND stability_after IS NULL AND predicted_r IS NULL AND params_version IS NULL)",
            name=op.f("ck_review_logs_algorithm_fields_consistent"),
        ),
    )
    op.create_index(
        "ix_review_logs_user_id_vocabulary_id_reviewed_at", "review_logs",
        ["user_id", "vocabulary_id", "reviewed_at"],
    )


def downgrade() -> None:
    op.execute("LOCK TABLE user_vocabulary_progress, review_logs IN ACCESS EXCLUSIVE MODE")
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM review_logs) THEN
                RAISE EXCEPTION 'Refusing FSRS downgrade: review_logs contains review history. Export and reconcile it explicitly before retrying; no rows were changed.';
            END IF;
            IF EXISTS (SELECT 1 FROM user_vocabulary_progress WHERE stability IS NOT NULL OR difficulty IS NOT NULL) THEN
                RAISE EXCEPTION 'Refusing FSRS downgrade: user_vocabulary_progress contains stability/difficulty values. Export and reconcile them explicitly before retrying; no rows were changed.';
            END IF;
        END $$
    """)
    op.drop_index("ix_review_logs_user_id_vocabulary_id_reviewed_at", table_name="review_logs")
    op.drop_table("review_logs")
    op.drop_constraint(
        op.f("ck_user_vocabulary_progress_memory_state_valid"), "user_vocabulary_progress", type_="check",
    )
    op.drop_column("user_vocabulary_progress", "difficulty")
    op.drop_column("user_vocabulary_progress", "stability")
