"""Persistent retry budget, immutable attempt markers and registration refresh revision."""
import sqlalchemy as sa

from alembic import op

revision = "b936d04e27ac"
down_revision = "af741c9e208b"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("device_tokens", sa.Column("registration_revision", sa.BigInteger(), nullable=False, server_default="1"))
    op.create_check_constraint("registration_revision_positive", "device_tokens", "registration_revision >= 1")
    op.execute("""CREATE FUNCTION reminder_registration_revision() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN NEW.registration_revision := OLD.registration_revision + 1; RETURN NEW; END $$""")
    op.execute("""CREATE TRIGGER reminder_registration_revision BEFORE UPDATE ON device_tokens
                  FOR EACH ROW EXECUTE FUNCTION reminder_registration_revision()""")
    op.add_column("reminder_receipts", sa.Column("attempt_count", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("reminder_receipts", sa.Column("next_attempt_at", sa.DateTime(timezone=True)))
    op.execute("UPDATE reminder_receipts SET attempt_count=1 WHERE attempt_id IS NOT NULL")
    op.create_check_constraint("attempt_budget", "reminder_receipts", "attempt_count BETWEEN 0 AND 3")
    op.create_check_constraint("retry_schedule", "reminder_receipts",
                               "next_attempt_at IS NULL OR (state = 'failed' AND attempt_count < 3)")
    op.create_index("ix_reminder_retry", "reminder_receipts", ["next_attempt_at"],
                    postgresql_where=sa.text("next_attempt_at IS NOT NULL"))
    op.create_table("reminder_attempts",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("event_id", sa.Uuid(), nullable=False),
        sa.Column("device_id", sa.Uuid(), nullable=False),
        sa.Column("generation", sa.Integer(), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("worker", sa.Uuid(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("registration_revision", sa.BigInteger()),
        sa.Column("marked_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("settled_at", sa.DateTime(timezone=True)),
        sa.Column("outcome", sa.String(12), nullable=False, server_default="marked"),
        sa.Column("category", sa.String(16)),
        sa.Column("provider_code", sa.String(40)),
        sa.Column("provider_type", sa.String(40)),
        sa.Column("reason", sa.String(64)),
        sa.Column("retryable", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("uncertain", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("cleanup_evidence", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("cleanup_result", sa.String(16)),
        sa.Column("retry_after", sa.DateTime(timezone=True)),
        sa.Column("simulated", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.ForeignKeyConstraint(["event_id", "device_id", "generation"],
                                ["reminder_receipts.event_id", "reminder_receipts.device_id", "reminder_receipts.generation"],
                                ondelete="RESTRICT", name="fk_attempt_receipt"),
        sa.UniqueConstraint("event_id", "device_id", "generation", "number", name="uq_attempt_number"),
        sa.CheckConstraint("number BETWEEN 1 AND 3 AND version >= 1", name="budget"),
        sa.CheckConstraint("outcome IN ('marked','accepted','failed','unknown','skipped')", name="outcome"),
        sa.CheckConstraint("(outcome = 'marked') = (settled_at IS NULL)", name="settled"),
    )
    # Preserve the old marker/outcome. Its historical registration revision is unknown.
    op.execute("""INSERT INTO reminder_attempts
        (id,event_id,device_id,generation,number,worker,version,marked_at,settled_at,outcome,
         simulated,uncertain,reason)
        SELECT attempt_id,event_id,device_id,generation,1,worker,version,marked_at,settled_at,state,
               simulated,state IN ('marked','unknown'),'LEGACY_MARKER'
        FROM reminder_receipts WHERE attempt_id IS NOT NULL""")


def downgrade() -> None:
    op.execute("LOCK TABLE reminder_receipts, reminder_attempts IN ACCESS EXCLUSIVE MODE")
    op.execute("""DO $$ BEGIN
        IF EXISTS (SELECT 1 FROM reminder_attempts) OR EXISTS
          (SELECT 1 FROM reminder_receipts WHERE next_attempt_at IS NOT NULL OR attempt_count > 0) THEN
            RAISE EXCEPTION 'Refusing retry downgrade with attempt audit or retry data';
        END IF;
    END $$""")
    op.drop_table("reminder_attempts")
    op.drop_index("ix_reminder_retry", table_name="reminder_receipts")
    op.drop_constraint(op.f("ck_reminder_receipts_retry_schedule"), "reminder_receipts", type_="check")
    op.drop_constraint(op.f("ck_reminder_receipts_attempt_budget"), "reminder_receipts", type_="check")
    op.drop_column("reminder_receipts", "next_attempt_at")
    op.drop_column("reminder_receipts", "attempt_count")
    op.execute("DROP TRIGGER reminder_registration_revision ON device_tokens")
    op.execute("DROP FUNCTION reminder_registration_revision()")
    op.drop_constraint(op.f("ck_device_tokens_registration_revision_positive"), "device_tokens", type_="check")
    op.drop_column("device_tokens", "registration_revision")
