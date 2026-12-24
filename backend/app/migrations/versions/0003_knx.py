"""Encrypted driver secrets and driver-specific datapoint options."""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("driver_instance", sa.Column("secrets", sa.Text(), nullable=True))
    op.add_column("datapoint", sa.Column("options", sa.JSON(), nullable=False, server_default="{}"))


def downgrade() -> None:
    op.drop_column("datapoint", "options")
    op.drop_column("driver_instance", "secrets")
