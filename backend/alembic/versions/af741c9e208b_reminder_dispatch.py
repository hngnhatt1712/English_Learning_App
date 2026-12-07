"""Dispatch event, registration binding and fenced single-attempt receipt."""
import sqlalchemy as sa

from alembic import op

revision = "af741c9e208b"
down_revision = "9c4e7a1b6d20"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("device_tokens", sa.Column("generation", sa.Integer(), nullable=False, server_default="1"))
    op.create_check_constraint("generation_positive", "device_tokens", "generation >= 1")
    # Cover every owner update, including concurrent upserts and older writers.
    op.execute("""CREATE FUNCTION reminder_binding_generation() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            NEW.generation := OLD.generation + (NEW.user_id IS DISTINCT FROM OLD.user_id)::integer;
            RETURN NEW;
        END $$""")
    op.execute("""CREATE TRIGGER reminder_binding_generation BEFORE UPDATE OF user_id, generation
                  ON device_tokens FOR EACH ROW EXECUTE FUNCTION reminder_binding_generation()""")
    op.create_table("reminder_events",
        sa.Column("id", sa.Uuid(), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("business_date", sa.Date(), nullable=False),
        sa.UniqueConstraint("user_id", "kind", "business_date", name="uq_reminder_event_day"),
        sa.CheckConstraint("kind IN ('daily_reminder','review_due')", name="kind"),
    )
    op.create_table("reminder_receipts",
        sa.Column("event_id", sa.Uuid(), sa.ForeignKey("reminder_events.id", ondelete="RESTRICT"), primary_key=True),
        sa.Column("device_id", sa.Uuid(), primary_key=True),
        sa.Column("generation", sa.Integer(), primary_key=True),
        sa.Column("state", sa.String(12), nullable=False, server_default="pending"),
        sa.Column("version", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("worker", sa.Uuid()),
        sa.Column("lease_until", sa.DateTime(timezone=True)),
        sa.Column("attempt_id", sa.Uuid(), unique=True),
        sa.Column("marked_at", sa.DateTime(timezone=True)),
        sa.Column("settled_at", sa.DateTime(timezone=True)),
        sa.Column("simulated", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.CheckConstraint("generation >= 1 AND version >= 0", name="versions"),
        sa.CheckConstraint("state IN ('pending','claimed','marked','accepted','failed','unknown','skipped')", name="state"),
        sa.CheckConstraint("(state IN ('pending','claimed')) = (attempt_id IS NULL) AND "
                           "(attempt_id IS NULL) = (marked_at IS NULL)", name="marker"),
        sa.CheckConstraint("(state IN ('claimed','marked')) = (lease_until IS NOT NULL) AND "
                           "(state = 'pending') = (worker IS NULL)", name="claim"),
        sa.CheckConstraint("(state IN ('accepted','failed','unknown','skipped')) = (settled_at IS NOT NULL)", name="settled"),
    )
    op.create_index("ix_reminder_marked_expiry", "reminder_receipts", ["lease_until"],
                    postgresql_where=sa.text("state = 'marked'"))


def downgrade() -> None:
    op.execute("LOCK TABLE reminder_events, reminder_receipts IN ACCESS EXCLUSIVE MODE")
    op.execute("""DO $$ BEGIN
        IF EXISTS (SELECT 1 FROM reminder_events) OR EXISTS (SELECT 1 FROM reminder_receipts) THEN
            RAISE EXCEPTION 'Refusing downgrade with reminder ledger data';
        END IF;
    END $$""")
    op.drop_table("reminder_receipts")
    op.drop_table("reminder_events")
    op.execute("DROP TRIGGER reminder_binding_generation ON device_tokens")
    op.execute("DROP FUNCTION reminder_binding_generation()")
    op.drop_constraint(op.f("ck_device_tokens_generation_positive"), "device_tokens", type_="check")
    op.drop_column("device_tokens", "generation")
