"""Use a fixed-size unique fingerprint index for long opaque device tokens.

Revision ID: 9c4e7a1b6d20
Revises: e8b6c2d40a17

The old raw B-tree rejects incompressible 4096-character tokens (SQLSTATE 54000).
Rows/keys/timestamps are never rewritten. Build the replacement unique index
before dropping the old one, while holding the table lock. Downgrade likewise
builds the raw index first: if it cannot hold existing long tokens, PostgreSQL
aborts and the entire downgrade rolls back without losing rows or uniqueness.
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "9c4e7a1b6d20"
down_revision: str | None = "e8b6c2d40a17"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("LOCK TABLE device_tokens IN ACCESS EXCLUSIVE MODE")
    # In a UTF8 database, explicit UTF8-to-UTF8 conversion preserves the original
    # bytes and is immutable. No locale/casefold, pgcrypto extension or new column.
    op.execute("""
        DO $$ BEGIN
            IF pg_catalog.current_setting('server_encoding') <> 'UTF8' THEN
                RAISE EXCEPTION 'Device token fingerprint requires a UTF8 database; no token rows were changed.';
            END IF;
        END $$
    """)
    op.execute("""
        CREATE FUNCTION device_token_fingerprint(character varying) RETURNS bytea
        LANGUAGE sql IMMUTABLE STRICT PARALLEL SAFE
        AS $$ SELECT pg_catalog.sha256(pg_catalog.convert_to($1::text, 'UTF8')) $$
    """)
    op.create_index(
        "ix_device_tokens_fcm_token_fingerprint_build", "device_tokens",
        [sa.text("device_token_fingerprint(fcm_token)")], unique=True,
    )
    op.drop_index("ix_device_tokens_fcm_token", table_name="device_tokens")
    op.execute("ALTER INDEX ix_device_tokens_fcm_token_fingerprint_build RENAME TO ix_device_tokens_fcm_token")


def downgrade() -> None:
    op.execute("LOCK TABLE device_tokens IN ACCESS EXCLUSIVE MODE")
    # Real raw-index construction is the preflight; do not guess a character
    # cutoff, truncate tokens or delete rows to make downgrade succeed.
    op.create_index("ix_device_tokens_fcm_token_legacy_build", "device_tokens", ["fcm_token"], unique=True)
    op.drop_index("ix_device_tokens_fcm_token", table_name="device_tokens")
    op.execute("ALTER INDEX ix_device_tokens_fcm_token_legacy_build RENAME TO ix_device_tokens_fcm_token")
    op.execute("DROP FUNCTION device_token_fingerprint(character varying)")
