"""Devices, their datapoints, and sorting and hiding of spaces."""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("space", sa.Column("position", sa.Integer(), nullable=False, server_default="0"))
    op.add_column(
        "space", sa.Column("hidden", sa.Boolean(), nullable=False, server_default=sa.false())
    )
    # Until now the order of the import was the order of the ids.
    op.execute("UPDATE space SET position = id")
    op.create_table(
        "device",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("space_id", sa.Integer(), nullable=True),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("favorite", sa.Boolean(), nullable=False),
        sa.Column("hidden", sa.Boolean(), nullable=False),
        sa.Column("confirm", sa.Boolean(), nullable=False),
        sa.Column("inverted", sa.Boolean(), nullable=False),
        sa.Column("source_id", sa.String(100), nullable=True),
        sa.ForeignKeyConstraint(["space_id"], ["space.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "device_binding",
        sa.Column("device_id", sa.Integer(), nullable=False),
        sa.Column("slot", sa.String(32), nullable=False),
        sa.Column("datapoint_id", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["datapoint_id"], ["datapoint.id"]),
        sa.ForeignKeyConstraint(["device_id"], ["device.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("device_id", "slot"),
    )
    op.create_index("ix_device_binding_datapoint_id", "device_binding", ["datapoint_id"])


def downgrade() -> None:
    op.drop_table("device_binding")
    op.drop_table("device")
    op.drop_column("space", "hidden")
    op.drop_column("space", "position")
