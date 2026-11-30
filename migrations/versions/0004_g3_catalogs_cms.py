"""G3 Catalogs & CMS: services, vehicle types, units, warehouse info, contacts, CMS pages.

Revision ID: 0004_g3_catalogs_cms
Revises: 0003_g2_crosscutting
Create Date: 2026-11-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004_g3_catalogs_cms"
down_revision: str | Sequence[str] | None = "0003_g2_crosscutting"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "catalog_services",
        sa.Column("code", sa.String(length=16), primary_key=True),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("description", sa.String(length=2000), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("updated_by_id", sa.BigInteger(), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.ForeignKeyConstraint(
            ["updated_by_id"], ["users.id"], ondelete="RESTRICT", onupdate="RESTRICT"
        ),
        sa.CheckConstraint(
            "code IN ('TRANSPORT','RENTAL','WAREHOUSE')", name="ck_catalog_services_code"
        ),
        sa.CheckConstraint("length(btrim(name)) BETWEEN 1 AND 200", name="ck_catalog_services_name"),
        sa.CheckConstraint("is_active = TRUE", name="ck_catalog_services_active"),
    )
    op.execute(
        """
        INSERT INTO catalog_services (code, name, description, is_active) VALUES
            ('TRANSPORT', 'Vận tải hàng hóa', 'Vận tải nội địa một điểm lấy và một điểm giao trên mỗi chuyến', TRUE),
            ('RENTAL', 'Cho thuê xe vận tải', 'Cho thuê xe không kèm tài xế theo khung thời gian đặt trước', TRUE),
            ('WAREHOUSE', 'Kho bãi trung chuyển', 'Lưu trữ ngắn hạn theo lô và dòng hàng, nhập xuất từng phần', TRUE);
        """
    )

    op.create_table(
        "catalog_vehicle_types",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("code", sa.String(length=32), nullable=False, unique=True),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("description", sa.String(length=2000), nullable=True),
        sa.Column("default_capacity_kg", sa.Numeric(12, 3), nullable=True),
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
        sa.CheckConstraint("length(btrim(code)) BETWEEN 1 AND 32", name="ck_cvt_code"),
        sa.CheckConstraint("length(btrim(name)) BETWEEN 1 AND 200", name="ck_cvt_name"),
        sa.CheckConstraint(
            "default_capacity_kg IS NULL OR default_capacity_kg > 0", name="ck_cvt_cap"
        ),
        sa.CheckConstraint("status IN ('ACTIVE','INACTIVE')", name="ck_cvt_status"),
    )

    op.create_table(
        "catalog_units",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("code", sa.String(length=32), nullable=False, unique=True),
        sa.Column("name", sa.String(length=200), nullable=False),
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
        sa.CheckConstraint("length(btrim(code)) BETWEEN 1 AND 32", name="ck_cu_code"),
        sa.CheckConstraint("length(btrim(name)) BETWEEN 1 AND 200", name="ck_cu_name"),
        sa.CheckConstraint("status IN ('ACTIVE','INACTIVE')", name="ck_cu_status"),
    )

    op.create_table(
        "warehouse_info",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("code", sa.String(length=32), nullable=False, unique=True),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("address", sa.String(length=500), nullable=False),
        sa.Column("operating_hours", sa.String(length=200), nullable=True),
        sa.Column("contact_phone", sa.String(length=32), nullable=True),
        sa.Column("notes", sa.String(length=2000), nullable=True),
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
        sa.CheckConstraint("length(btrim(code)) BETWEEN 1 AND 32", name="ck_wh_info_code"),
        sa.CheckConstraint("length(btrim(name)) BETWEEN 1 AND 200", name="ck_wh_info_name"),
        sa.CheckConstraint("length(btrim(address)) BETWEEN 1 AND 500", name="ck_wh_info_addr"),
        sa.CheckConstraint("status IN ('ACTIVE','INACTIVE')", name="ck_wh_info_status"),
    )

    op.create_table(
        "company_contacts",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("contact_type", sa.String(length=32), nullable=False),
        sa.Column("label", sa.String(length=200), nullable=False),
        sa.Column("value", sa.String(length=500), nullable=False),
        sa.Column("is_primary", sa.Boolean(), nullable=False, server_default=sa.text("false")),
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
        sa.CheckConstraint(
            "contact_type IN ('PHONE','EMAIL','ADDRESS','SUPPORT_HOURS')",
            name="ck_cc_type",
        ),
        sa.CheckConstraint("length(btrim(label)) BETWEEN 1 AND 200", name="ck_cc_label"),
        sa.CheckConstraint("length(btrim(value)) BETWEEN 1 AND 500", name="ck_cc_value"),
        sa.CheckConstraint("status IN ('ACTIVE','INACTIVE')", name="ck_cc_status"),
    )

    op.create_table(
        "cms_pages",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("slug", sa.String(length=120), nullable=False, unique=True),
        sa.Column("page_type", sa.String(length=32), nullable=False),
        sa.Column("service_type", sa.String(length=16), nullable=True),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("body_html", sa.Text(), nullable=False),
        sa.Column("reference_price_note", sa.String(length=500), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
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
        sa.CheckConstraint(
            "page_type IN ('HOME','ABOUT','SERVICE_TRANSPORT','SERVICE_RENTAL',"
            "'SERVICE_WAREHOUSE','PROCESS','FAQ','CONTACT')",
            name="ck_cms_page_type",
        ),
        sa.CheckConstraint(
            "service_type IS NULL OR service_type IN ('TRANSPORT','RENTAL','WAREHOUSE')",
            name="ck_cms_service_type",
        ),
        sa.CheckConstraint(
            "(CASE page_type "
            "WHEN 'SERVICE_TRANSPORT' THEN service_type = 'TRANSPORT' "
            "WHEN 'SERVICE_RENTAL' THEN service_type = 'RENTAL' "
            "WHEN 'SERVICE_WAREHOUSE' THEN service_type = 'WAREHOUSE' "
            "ELSE service_type IS NULL END) IS TRUE",
            name="ck_cms_page_service_match",
        ),
        sa.CheckConstraint("length(btrim(title)) BETWEEN 1 AND 200", name="ck_cms_title"),
        sa.CheckConstraint("status IN ('DRAFT','PUBLISHED','HIDDEN')", name="ck_cms_status"),
        sa.CheckConstraint(
            "status <> 'PUBLISHED' OR published_at IS NOT NULL", name="ck_cms_published_at"
        ),
    )

    op.create_table(
        "cms_page_revisions",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("cms_page_id", sa.BigInteger(), nullable=False),
        sa.Column("version_no", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("body_html", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("changed_by_id", sa.BigInteger(), nullable=False),
        sa.Column(
            "changed_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.ForeignKeyConstraint(
            ["cms_page_id"], ["cms_pages.id"], ondelete="RESTRICT", onupdate="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["changed_by_id"], ["users.id"], ondelete="RESTRICT", onupdate="RESTRICT"
        ),
        sa.CheckConstraint("version_no >= 1", name="ck_cms_rev_ver"),
        sa.UniqueConstraint("cms_page_id", "version_no", name="uq_cms_page_rev"),
    )


def downgrade() -> None:
    op.drop_table("cms_page_revisions")
    op.drop_table("cms_pages")
    op.drop_table("company_contacts")
    op.drop_table("warehouse_info")
    op.drop_table("catalog_units")
    op.drop_table("catalog_vehicle_types")
    op.drop_table("catalog_services")
