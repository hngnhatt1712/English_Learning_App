"""Clock-independent per-user credential invalidation version."""
import sqlalchemy as sa

from alembic import op

revision = "c2d8a7e941f0"
down_revision = "b936d04e27ac"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("auth_version", sa.BigInteger(), nullable=False, server_default="0"))
    op.create_check_constraint("auth_version_nonnegative", "users", "auth_version >= 0")


def downgrade() -> None:
    op.execute("LOCK TABLE users IN ACCESS EXCLUSIVE MODE")
    # Losing version state while any account exists could revive a revoked JWT
    # after rollback/re-upgrade. Never erase live-account invalidation evidence.
    op.execute("""DO $$ BEGIN
        IF EXISTS (SELECT 1 FROM users) THEN
            RAISE EXCEPTION 'Refusing auth version downgrade while user accounts exist';
        END IF;
    END $$""")
    op.drop_constraint(op.f("ck_users_auth_version_nonnegative"), "users", type_="check")
    op.drop_column("users", "auth_version")
