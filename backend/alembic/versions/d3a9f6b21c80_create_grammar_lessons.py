"""Create Grammar content and attach existing question/attempt owner columns.

Revision ID: d3a9f6b21c80
Revises: b82c4d7a9e31
Create Date: 2026-11-30

Guards also run when an offline SQL script is applied. Alembic/PostgreSQL owns
the transaction; no content or history is deleted or repaired automatically.
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d3a9f6b21c80"
down_revision: str | None = "b82c4d7a9e31"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_VOCABULARY_OWNER = "kind = 'vocabulary_quiz' AND topic_id IS NOT NULL AND grammar_lesson_id IS NULL"
_QUIZ_OWNER = (
    f"({_VOCABULARY_OWNER}) OR "
    "(kind = 'grammar_quiz' AND grammar_lesson_id IS NOT NULL AND topic_id IS NULL)"
)


def upgrade() -> None:
    # No target lessons exist at the parent revision. Existing owner IDs cannot
    # be repaired safely here, and must fail before any DDL or history changes.
    op.execute("LOCK TABLE questions, quiz_attempts IN ACCESS EXCLUSIVE MODE")
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM questions WHERE grammar_lesson_id IS NOT NULL) THEN
                RAISE EXCEPTION 'Cannot add Grammar FK: questions has orphan grammar_lesson_id values. Reconcile content explicitly; no rows were changed.';
            END IF;
            IF EXISTS (SELECT 1 FROM quiz_attempts WHERE grammar_lesson_id IS NOT NULL) THEN
                RAISE EXCEPTION 'Cannot add Grammar FK: quiz_attempts has orphan grammar_lesson_id values. Reconcile history explicitly; no rows were changed.';
            END IF;
        END $$
    """)
    op.create_table(
        "grammar_lessons",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("level_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("title", sa.String(100), nullable=False),
        sa.Column("explanation", sa.Text(), nullable=False),
        sa.Column("example", sa.Text(), nullable=False),
        sa.Column("order_index", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_grammar_lessons")),
        sa.ForeignKeyConstraint(
            ["level_id"], ["levels.id"], name=op.f("fk_grammar_lessons_level_id_levels"), ondelete="RESTRICT",
        ),
    )
    op.create_index("ix_grammar_lessons_level_id_order_index", "grammar_lessons", ["level_id", "order_index"])
    op.drop_constraint(op.f("ck_quiz_attempts_kind_owner_match"), "quiz_attempts", type_="check")
    op.create_check_constraint(op.f("ck_quiz_attempts_kind_owner_match"), "quiz_attempts", _QUIZ_OWNER)
    op.create_foreign_key(
        "fk_questions_grammar_lesson_id_grammar_lessons", "questions", "grammar_lessons",
        ["grammar_lesson_id"], ["id"], ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_quiz_attempts_grammar_lesson_id_grammar_lessons", "quiz_attempts", "grammar_lessons",
        ["grammar_lesson_id"], ["id"], ondelete="RESTRICT",
    )
    op.create_index("ix_quiz_attempts_grammar_lesson_id", "quiz_attempts", ["grammar_lesson_id"])


def downgrade() -> None:
    op.execute("LOCK TABLE grammar_lessons, questions, quiz_attempts IN ACCESS EXCLUSIVE MODE")
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM grammar_lessons)
                OR EXISTS (SELECT 1 FROM questions WHERE source = 'grammar' OR grammar_lesson_id IS NOT NULL)
                OR EXISTS (SELECT 1 FROM quiz_attempts WHERE kind = 'grammar_quiz' OR grammar_lesson_id IS NOT NULL)
            THEN
                RAISE EXCEPTION 'Refusing Grammar downgrade: Grammar lessons, questions or quiz history exist. Preserve/export and reconcile them explicitly before retrying; no rows were changed.';
            END IF;
        END $$
    """)
    op.drop_index("ix_quiz_attempts_grammar_lesson_id", table_name="quiz_attempts")
    op.drop_constraint("fk_quiz_attempts_grammar_lesson_id_grammar_lessons", "quiz_attempts", type_="foreignkey")
    op.drop_constraint("fk_questions_grammar_lesson_id_grammar_lessons", "questions", type_="foreignkey")
    op.drop_constraint(op.f("ck_quiz_attempts_kind_owner_match"), "quiz_attempts", type_="check")
    op.create_check_constraint(op.f("ck_quiz_attempts_kind_owner_match"), "quiz_attempts", _VOCABULARY_OWNER)
    op.drop_index("ix_grammar_lessons_level_id_order_index", table_name="grammar_lessons")
    op.drop_table("grammar_lessons")
