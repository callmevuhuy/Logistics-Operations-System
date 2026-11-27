"""M0 foundation: extensions, triggers, audit, outbox, idempotency, sequences, attachments.

Revision ID: 0001_m0_foundation
Revises:
Create Date: 2026-11-27
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001_m0_foundation"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS btree_gist")
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")

    op.execute(
        """
        CREATE OR REPLACE FUNCTION trg_immutable_code()
        RETURNS TRIGGER AS $$
        BEGIN
            IF NEW.code IS DISTINCT FROM OLD.code THEN
                RAISE EXCEPTION 'BR-01 violation: code column on % is immutable', TG_TABLE_NAME;
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
        """
    )

    op.execute(
        """
        CREATE OR REPLACE FUNCTION trg_append_only()
        RETURNS TRIGGER AS $$
        BEGIN
            RAISE EXCEPTION 'Immutability violation: % is append-only', TG_TABLE_NAME;
        END;
        $$ LANGUAGE plpgsql;
        """
    )

    op.create_table(
        "sequence_counters",
        sa.Column("prefix", sa.String(length=16), primary_key=True),
        sa.Column("last_value", sa.BigInteger(), nullable=False, server_default="0"),
    )

    op.create_table(
        "audit_log",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("correlation_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("actor_user_id", sa.BigInteger(), nullable=True),
        sa.Column("actor_type", sa.String(length=16), nullable=False),
        sa.Column("actor_username", sa.String(length=64), nullable=True),
        sa.Column("object_type", sa.String(length=64), nullable=False),
        sa.Column("object_id", sa.BigInteger(), nullable=False),
        sa.Column("object_code", sa.String(length=32), nullable=True),
        sa.Column("action", sa.String(length=64), nullable=False),
        sa.Column("before_data", postgresql.JSONB(), nullable=True),
        sa.Column("after_data", postgresql.JSONB(), nullable=True),
        sa.Column("reason", sa.String(length=2000), nullable=True),
        sa.Column(
            "occurred_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.CheckConstraint(
            "actor_type IN ('HUMAN','SERVICE','PUBLIC','SYSTEM')",
            name="ck_audit_log_actor_type",
        ),
    )
    op.create_index("idx_audit_object", "audit_log", ["object_type", "object_id", "occurred_at"])
    op.create_index("idx_audit_code", "audit_log", ["object_code"])
    op.create_index("idx_audit_actor", "audit_log", ["actor_user_id", "occurred_at"])
    op.create_index("idx_audit_action", "audit_log", ["action", "occurred_at"])
    op.create_index("idx_audit_occurred", "audit_log", ["occurred_at"])
    op.execute(
        """
        CREATE TRIGGER audit_log_append_only
        BEFORE UPDATE OR DELETE ON audit_log
        FOR EACH ROW EXECUTE FUNCTION trg_append_only();
        """
    )

    op.create_table(
        "outbox_events",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("event_type", sa.String(length=64), nullable=False),
        sa.Column("aggregate_type", sa.String(length=64), nullable=False),
        sa.Column("aggregate_id", sa.BigInteger(), nullable=False),
        sa.Column("aggregate_code", sa.String(length=32), nullable=True),
        sa.Column("correlation_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("payload", postgresql.JSONB(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )
    op.create_index("idx_outbox_created", "outbox_events", ["created_at", "id"])
    op.create_index("idx_outbox_aggregate", "outbox_events", ["aggregate_type", "aggregate_id"])
    op.execute(
        """
        CREATE TRIGGER outbox_events_append_only
        BEFORE UPDATE OR DELETE ON outbox_events
        FOR EACH ROW EXECUTE FUNCTION trg_append_only();
        """
    )

    op.create_table(
        "idempotency_records",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("scope", sa.String(length=64), nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=False),
        sa.Column("actor_key", sa.String(length=64), nullable=False),
        sa.Column("request_hash", sa.String(length=64), nullable=False),
        sa.Column("response_status", sa.Integer(), nullable=False),
        sa.Column("response_body", postgresql.JSONB(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("scope", "idempotency_key", name="uq_idempotency_scope_key"),
    )

    op.create_table(
        "attachments",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("entity_type", sa.String(length=32), nullable=False),
        sa.Column("entity_id", sa.BigInteger(), nullable=False),
        sa.Column("original_filename", sa.String(length=255), nullable=False),
        sa.Column("storage_key", sa.String(length=255), nullable=False, unique=True),
        sa.Column("mime_type", sa.String(length=64), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("uploaded_by_id", sa.BigInteger(), nullable=False),
        sa.Column(
            "uploaded_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.CheckConstraint(
            "entity_type IN ('QUOTE_RESPONSE','SURCHARGE','TRIP_MILESTONE','HANDOVER_REPORT','WAREHOUSE_DOC','ADJUSTMENT_REQUEST')",
            name="ck_attachments_entity_type",
        ),
        sa.CheckConstraint(
            "mime_type IN ('application/pdf','image/jpeg','image/png')",
            name="ck_attachments_mime_type",
        ),
        sa.CheckConstraint("size_bytes > 0 AND size_bytes <= 5242880", name="ck_attachments_size"),
    )
    op.create_index("idx_attachments_entity", "attachments", ["entity_type", "entity_id"])

    op.create_table(
        "public_rate_limits",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("bucket_type", sa.String(length=32), nullable=False),
        sa.Column("ip_address", postgresql.INET(), nullable=False),
        sa.Column("window_started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("hit_count", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("blocked_until", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "bucket_type IN ('PUBLIC_SUBMIT','PUBLIC_LOOKUP_FAIL')",
            name="ck_public_rate_bucket",
        ),
        sa.CheckConstraint("hit_count >= 0", name="ck_public_rate_hit_count"),
        sa.UniqueConstraint("bucket_type", "ip_address", name="uq_public_rate_bucket_ip"),
    )

    op.create_table(
        "feature_flags",
        sa.Column("key", sa.String(length=64), primary_key=True),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("description", sa.String(length=500), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("updated_by_id", sa.BigInteger(), nullable=True),
    )


def downgrade() -> None:
    op.drop_table("feature_flags")
    op.drop_table("public_rate_limits")
    op.drop_index("idx_attachments_entity", table_name="attachments")
    op.drop_table("attachments")
    op.drop_table("idempotency_records")
    op.execute("DROP TRIGGER IF EXISTS outbox_events_append_only ON outbox_events")
    op.drop_index("idx_outbox_aggregate", table_name="outbox_events")
    op.drop_index("idx_outbox_created", table_name="outbox_events")
    op.drop_table("outbox_events")
    op.execute("DROP TRIGGER IF EXISTS audit_log_append_only ON audit_log")
    op.drop_index("idx_audit_occurred", table_name="audit_log")
    op.drop_index("idx_audit_action", table_name="audit_log")
    op.drop_index("idx_audit_actor", table_name="audit_log")
    op.drop_index("idx_audit_code", table_name="audit_log")
    op.drop_index("idx_audit_object", table_name="audit_log")
    op.drop_table("audit_log")
    op.drop_table("sequence_counters")
    op.execute("DROP FUNCTION IF EXISTS trg_append_only()")
    op.execute("DROP FUNCTION IF EXISTS trg_immutable_code()")
