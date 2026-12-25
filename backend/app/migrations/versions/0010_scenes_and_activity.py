"""Scene numbers, more kinds of values, and the log of commands."""

import sqlalchemy as sa
from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None

# These were plain numbers before.
# These could not be used before. The last import must not count them as deleted by the admin.
NEW_MAIN_TYPES = ("18", "20", "232", "251")
RETYPED = {"scene": ("17", "17.001"), "kelvin": ("7.600",)}


def upgrade() -> None:
    with op.batch_alter_table("device") as table:
        table.add_column(sa.Column("number", sa.Integer(), nullable=True))
    op.create_table(
        "activity",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("at", sa.DateTime(), nullable=False),
        sa.Column("who", sa.String(200), nullable=False),
        sa.Column("is_panel", sa.Boolean(), nullable=False),
        sa.Column("device", sa.String(200), nullable=False),
        sa.Column("room", sa.String(200), nullable=True),
        sa.Column("slot", sa.String(32), nullable=True),
        sa.Column("value_type", sa.String(16), nullable=False),
        sa.Column("unit", sa.String(16), nullable=True),
        sa.Column("value", sa.JSON(), nullable=False),
        sa.Column("error", sa.String(64), nullable=True),
    )
    op.create_index("ix_activity_at", "activity", ["at"])
    for value_type, types in RETYPED.items():
        for dpt in types:
            op.execute(
                sa.text(
                    "UPDATE datapoint SET value_type = :value_type"
                    " WHERE json_extract(options, '$.dpt') = :dpt"
                ).bindparams(value_type=value_type, dpt=dpt)
            )
    _forget_types(op.get_bind())


def _forget_types(connection: sa.Connection) -> None:
    table = sa.table(
        "project_import", sa.column("driver_id", sa.Integer()), sa.column("project", sa.JSON())
    )
    for row in connection.execute(sa.select(table)).all():
        for address in row.project["addresses"]:
            if str(address.get("dpt")).split(".")[0] in NEW_MAIN_TYPES:
                address["dpt"] = None
        connection.execute(
            table.update().where(table.c.driver_id == row.driver_id).values(project=row.project)
        )


def downgrade() -> None:
    op.execute("UPDATE datapoint SET value_type = 'number' WHERE value_type IN ('scene', 'kelvin')")
    op.drop_table("activity")
    with op.batch_alter_table("device") as table:
        table.drop_column("number")
