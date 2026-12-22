"""Add notification preferences and extend the existing device_tokens table.

Revision ID: e8b6c2d40a17
Revises: d3a9f6b21c80

Android is the only supported platform (contract 7.10; plan MVP Android).
Legacy updated_at is the migration transaction instant, NOT a historical device
refresh. created_at cannot establish the last refresh and is left untouched.
Downgrade loses the new token attributes; nonempty preferences are guarded.
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e8b6c2d40a17"
down_revision: str | None = "d3a9f6b21c80"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # ALTER takes a table lock; retain it through backfill/default/NOT NULL.
    # Never change legacy IDs, ownership, tokens, created_at or their indexes.
    op.add_column("device_tokens", sa.Column("platform", sa.String(7), nullable=True))
    op.add_column("device_tokens", sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True))
    op.execute("UPDATE device_tokens SET platform = 'android', updated_at = CURRENT_TIMESTAMP")
    op.alter_column(
        "device_tokens", "platform", existing_type=sa.String(7),
        nullable=False, server_default=sa.text("'android'"),
    )
    op.alter_column(
        "device_tokens", "updated_at", existing_type=sa.DateTime(timezone=True),
        nullable=False, server_default=sa.func.now(),
    )
    op.create_check_constraint(op.f("ck_device_tokens_platform_valid"), "device_tokens", "platform = 'android'")
    op.create_table(
        "notification_settings",
        sa.Column("user_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("daily_reminder_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("reminder_time", sa.String(5), nullable=False, server_default=sa.text("'20:00'")),
        sa.Column("review_reminder_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.PrimaryKeyConstraint("user_id", name=op.f("pk_notification_settings")),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], ondelete="CASCADE",
            name=op.f("fk_notification_settings_user_id_users"),
        ),
        sa.CheckConstraint(
            "reminder_time ~ '^([01][0-9]|2[0-3]):[0-5][0-9]$'",
            name=op.f("ck_notification_settings_reminder_time_valid"),
        ),
    )


def downgrade() -> None:
    # Guard works online and in generated SQL; no silent preference deletion.
    op.execute("LOCK TABLE notification_settings, device_tokens IN ACCESS EXCLUSIVE MODE")
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM notification_settings) THEN
                RAISE EXCEPTION 'Refusing NotificationSettings downgrade: preferences exist. Preserve/export and reconcile explicitly before retrying; no rows were changed.';
            END IF;
        END $$
    """)
    op.drop_table("notification_settings")
    op.drop_constraint(op.f("ck_device_tokens_platform_valid"), "device_tokens", type_="check")
    op.drop_column("device_tokens", "updated_at")
    op.drop_column("device_tokens", "platform")
