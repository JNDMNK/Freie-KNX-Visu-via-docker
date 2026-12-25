"""Schedules, and in the log what gave a command."""

import sqlalchemy as sa
from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "schedule",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("days", sa.JSON(), nullable=False),
        sa.Column("start", sa.String(16), nullable=False),
        sa.Column("minute", sa.Integer(), nullable=False),
        sa.Column("offset", sa.Integer(), nullable=False),
        sa.Column("earliest", sa.Integer(), nullable=True),
        sa.Column("latest", sa.Integer(), nullable=True),
        sa.Column("last_run_at", sa.DateTime(), nullable=True),
        sa.Column("last_error", sa.String(64), nullable=True),
    )
    op.create_table(
        "schedule_action",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "schedule_id",
            sa.Integer(),
            sa.ForeignKey("schedule.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column(
            "device_id",
            sa.Integer(),
            sa.ForeignKey("device.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("slot", sa.String(32), nullable=False),
        sa.Column("value", sa.JSON(), nullable=False),
    )
    op.create_index("ix_schedule_action_schedule_id", "schedule_action", ["schedule_id"])
    op.create_index("ix_schedule_action_device_id", "schedule_action", ["device_id"])
    with op.batch_alter_table("activity") as table:
        table.add_column(sa.Column("source", sa.String(16), nullable=False, server_default="user"))
    op.execute("UPDATE activity SET source = 'panel' WHERE is_panel")
    with op.batch_alter_table("activity") as table:
        table.drop_column("is_panel")
        table.alter_column("source", server_default=None)


def downgrade() -> None:
    with op.batch_alter_table("activity") as table:
        table.add_column(sa.Column("is_panel", sa.Boolean(), nullable=False, server_default="0"))
    op.execute("UPDATE activity SET is_panel = 1 WHERE source = 'panel'")
    with op.batch_alter_table("activity") as table:
        table.drop_column("source")
        table.alter_column("is_panel", server_default=None)
    op.drop_table("schedule_action")
    op.drop_table("schedule")
