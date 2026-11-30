"""G5 Fleet: vehicles and drivers.

Revision ID: 0006_g5_fleet
Revises: 0005_g4_sales
Create Date: 2026-11-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006_g5_fleet"
down_revision: str | Sequence[str] | None = "0005_g4_sales"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "vehicles",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column(
            "code",
            sa.String(length=32),
            nullable=False,
            unique=True,
            server_default=sa.text("fn_next_code('VEH')"),
        ),
        sa.Column("plate_raw", sa.String(length=32), nullable=False),
        sa.Column("plate_normalized", sa.String(length=32), nullable=False, unique=True),
        sa.Column("vehicle_type_id", sa.BigInteger(), nullable=False),
        sa.Column("capacity_kg", sa.Numeric(12, 3), nullable=False),
        sa.Column("description", sa.String(length=2000), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("created_by_id", sa.BigInteger(), nullable=False),
        sa.Column("updated_by_id", sa.BigInteger(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.ForeignKeyConstraint(
            ["vehicle_type_id"],
            ["catalog_vehicle_types.id"],
            ondelete="RESTRICT",
            onupdate="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["created_by_id"], ["users.id"], ondelete="RESTRICT", onupdate="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["updated_by_id"], ["users.id"], ondelete="RESTRICT", onupdate="RESTRICT"
        ),
        sa.CheckConstraint("length(btrim(plate_raw)) BETWEEN 1 AND 32", name="ck_veh_plate_raw"),
        sa.CheckConstraint(
            "plate_normalized = upper(regexp_replace(plate_normalized, '[^A-Z0-9]', '', 'g')) "
            "AND length(plate_normalized) BETWEEN 4 AND 32",
            name="ck_veh_plate_norm",
        ),
        sa.CheckConstraint("capacity_kg > 0", name="ck_veh_cap"),
        sa.CheckConstraint("status IN ('ACTIVE','MAINTENANCE','INACTIVE')", name="ck_veh_status"),
    )

    op.create_table(
        "drivers",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column(
            "code",
            sa.String(length=32),
            nullable=False,
            unique=True,
            server_default=sa.text("fn_next_code('DRV')"),
        ),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("phone_raw", sa.String(length=32), nullable=False),
        sa.Column("phone_normalized", sa.String(length=20), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("created_by_id", sa.BigInteger(), nullable=False),
        sa.Column("updated_by_id", sa.BigInteger(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.ForeignKeyConstraint(
            ["created_by_id"], ["users.id"], ondelete="RESTRICT", onupdate="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["updated_by_id"], ["users.id"], ondelete="RESTRICT", onupdate="RESTRICT"
        ),
        sa.CheckConstraint("length(btrim(name)) BETWEEN 1 AND 200", name="ck_drv_name"),
        sa.CheckConstraint(
            r"phone_normalized ~ '^\+?[0-9]{8,15}$'", name="ck_drv_phone"
        ),
        sa.CheckConstraint("status IN ('ACTIVE','INACTIVE')", name="ck_drv_status"),
    )


def downgrade() -> None:
    op.drop_table("drivers")
    op.drop_table("vehicles")
