"""G1 Identity: users, roles, user_roles, sessions, login_attempts, service_credentials.

Revision ID: 0002_g1_identity
Revises: 0001_g0_foundations
Create Date: 2026-11-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002_g1_identity"
down_revision: str | Sequence[str] | None = "0001_g0_foundations"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("username", sa.String(length=64), nullable=False, unique=True),
        sa.Column("display_name", sa.String(length=200), nullable=False),
        sa.Column("password_hash", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("actor_type", sa.String(length=16), nullable=False, server_default="HUMAN"),
        sa.Column(
            "must_change_password", sa.Boolean(), nullable=False, server_default=sa.text("true")
        ),
        sa.Column("failed_login_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("locked_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by_id", sa.BigInteger(), nullable=True),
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
        sa.UniqueConstraint("id", "actor_type", name="uq_users_id_actor_type"),
        sa.CheckConstraint(
            "username = lower(btrim(username)) AND length(username) BETWEEN 3 AND 64",
            name="ck_users_username_fmt",
        ),
        sa.CheckConstraint(
            "length(btrim(display_name)) BETWEEN 1 AND 200", name="ck_users_display_name"
        ),
        sa.CheckConstraint("status IN ('ACTIVE','LOCKED')", name="ck_users_status"),
        sa.CheckConstraint("actor_type IN ('HUMAN','SERVICE')", name="ck_users_actor_type"),
        sa.CheckConstraint("failed_login_count >= 0", name="ck_users_failed_login_count"),
    )

    op.create_table(
        "roles",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("code", sa.String(length=16), nullable=False, unique=True),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("description", sa.String(length=500), nullable=True),
        sa.CheckConstraint(
            "code IN ('SAL','DSP','WHS','FIN','MGR','ADM')", name="ck_roles_code"
        ),
        sa.CheckConstraint("length(btrim(name)) BETWEEN 1 AND 100", name="ck_roles_name"),
    )

    op.execute(
        """
        INSERT INTO roles (code, name, description) VALUES
            ('SAL', 'Kinh doanh', 'Khách hàng, yêu cầu, báo giá, tạo đơn, đề nghị phụ phí'),
            ('DSP', 'Điều phối', 'Quản lý xe/tài xế, giữ lịch, thực hiện vận tải và thuê xe'),
            ('WHS', 'Nhân viên kho', 'Quản lý lô, lập/xác nhận phiếu nhập xuất, đề nghị điều chỉnh'),
            ('FIN', 'Theo dõi thanh toán', 'Ghi nhận/đảo khoản thu, theo dõi công nợ'),
            ('MGR', 'Quản lý', 'Xem toàn bộ, duyệt phụ phí/điều chỉnh, chốt hủy đơn, xem audit'),
            ('ADM', 'Quản trị hệ thống', 'Tài khoản, vai trò, danh mục, nội dung CMS, service credentials');
        """
    )

    op.create_table(
        "user_roles",
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("role_id", sa.BigInteger(), nullable=False),
        sa.Column(
            "assigned_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("assigned_by_id", sa.BigInteger(), nullable=True),
        sa.PrimaryKeyConstraint("user_id", "role_id"),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], ondelete="RESTRICT", onupdate="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["role_id"], ["roles.id"], ondelete="RESTRICT", onupdate="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["assigned_by_id"], ["users.id"], ondelete="RESTRICT", onupdate="RESTRICT"
        ),
    )

    op.create_table(
        "sessions",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("token_hash", sa.String(length=64), nullable=False, unique=True),
        sa.Column("csrf_token_hash", sa.String(length=64), nullable=False),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "last_seen_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoke_reason", sa.String(length=64), nullable=True),
        sa.Column("ip_address", postgresql.INET(), nullable=True),
        sa.Column("user_agent", sa.String(length=500), nullable=True),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], ondelete="RESTRICT", onupdate="RESTRICT"
        ),
    )
    op.create_index(
        "idx_sessions_active_user",
        "sessions",
        ["user_id"],
        postgresql_where=sa.text("revoked_at IS NULL"),
    )

    op.create_table(
        "login_attempts",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("username", sa.String(length=64), nullable=False),
        sa.Column("ip_address", postgresql.INET(), nullable=True),
        sa.Column("succeeded", sa.Boolean(), nullable=False),
        sa.Column(
            "attempted_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )
    op.create_index("idx_login_attempts_user_time", "login_attempts", ["username", "attempted_at"])

    op.create_table(
        "service_credentials",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("actor_type", sa.String(length=16), nullable=False, server_default="SERVICE"),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("key_hash", sa.String(length=64), nullable=False, unique=True),
        sa.Column("scopes", postgresql.ARRAY(sa.Text()), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by_id", sa.BigInteger(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["user_id", "actor_type"],
            ["users.id", "users.actor_type"],
            ondelete="RESTRICT",
            onupdate="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["created_by_id"], ["users.id"], ondelete="RESTRICT", onupdate="RESTRICT"
        ),
        sa.CheckConstraint("actor_type = 'SERVICE'", name="ck_service_cred_actor_type"),
        sa.CheckConstraint("length(btrim(name)) BETWEEN 1 AND 100", name="ck_service_cred_name"),
        sa.CheckConstraint(
            "cardinality(scopes) > 0 AND scopes <@ ARRAY["
            "'read:requests','read:customers','read:quotes','read:orders','read:fleet',"
            "'read:transport','read:rental','read:warehouse','read:payments',"
            "'read:metrics','read:audit','read:flags','read:attachments']::text[]",
            name="ck_service_cred_scopes",
        ),
        sa.CheckConstraint("status IN ('ACTIVE','REVOKED')", name="ck_service_cred_status"),
        sa.CheckConstraint(
            "(status = 'REVOKED') = (revoked_at IS NOT NULL)",
            name="ck_service_cred_revoked_at",
        ),
    )
    op.create_index(
        "idx_service_cred_user",
        "service_credentials",
        ["user_id"],
        postgresql_where=sa.text("status = 'ACTIVE'"),
    )


def downgrade() -> None:
    op.drop_index("idx_service_cred_user", table_name="service_credentials")
    op.drop_table("service_credentials")
    op.drop_index("idx_login_attempts_user_time", table_name="login_attempts")
    op.drop_table("login_attempts")
    op.drop_index("idx_sessions_active_user", table_name="sessions")
    op.drop_table("sessions")
    op.drop_table("user_roles")
    op.drop_table("roles")
    op.drop_table("users")
