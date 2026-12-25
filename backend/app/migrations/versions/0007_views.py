"""Views and who may see or operate them."""

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def _link(name: str, other: str, target: str, *more: sa.Column[bool]) -> None:
    op.create_table(
        name,
        sa.Column("view_id", sa.Integer(), nullable=False),
        sa.Column(other, sa.Integer(), nullable=False),
        *more,
        sa.ForeignKeyConstraint(["view_id"], ["view.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint([other], [target], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("view_id", other),
    )


def upgrade() -> None:
    op.create_table(
        "view",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("settings", sa.JSON(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    _link("view_space", "space_id", "space.id")
    _link("view_plan", "plan_id", "floor_plan.id")
    _link("view_device", "device_id", "device.id", sa.Column("shown", sa.Boolean(), nullable=False))
    _link("view_grant", "user_id", "user.id", sa.Column("operate", sa.Boolean(), nullable=False))
    op.create_index("ix_view_grant_user_id", "view_grant", ["user_id"])


def downgrade() -> None:
    for name in ("view_grant", "view_device", "view_plan", "view_space", "view"):
        op.drop_table(name)
