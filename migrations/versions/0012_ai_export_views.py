"""H-07: Anonymized Stage 2 analytics export views (ai_export_*) granted to app_ro_analytics.

Revision ID: 0012_ai_export_views
Revises: 0011_fix_outbox_event_type_regex
Create Date: 2026-11-30
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0012_ai_export_views"
down_revision: str | Sequence[str] | None = "0011_fix_outbox_event_type_regex"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE OR REPLACE VIEW ai_export_requests AS
        SELECT
            encode(sha256(('req:' || sr.id::text)::bytea), 'hex') AS request_ref,
            sr.service_type,
            sr.source,
            sr.status,
            cardinality(sr.intake_missing_fields) AS intake_missing_count,
            sr.intake_missing_fields,
            sr.privacy_notice_version,
            sr.created_at,
            sr.updated_at
        FROM service_requests sr
        WHERE sr.source <> 'WEBSITE' OR sr.privacy_notice_version IS NOT NULL;
        """
    )
    op.execute(
        """
        CREATE OR REPLACE VIEW ai_export_orders AS
        SELECT
            encode(sha256(('ord:' || so.id::text)::bytea), 'hex') AS order_ref,
            encode(sha256(('req:' || so.service_request_id::text)::bytea), 'hex') AS request_ref,
            so.service_type,
            so.status,
            so.quoted_amount,
            so.approved_surcharge_total,
            so.collected_total,
            (so.quoted_amount + so.approved_surcharge_total - so.collected_total) AS outstanding,
            so.original_due_date,
            so.due_date,
            so.committed_start_at,
            so.committed_end_at,
            so.confirmed_at,
            so.completed_at,
            so.cancelled_at
        FROM service_orders so;
        """
    )
    op.execute(
        """
        CREATE OR REPLACE VIEW ai_export_warehouse_ledger AS
        SELECT
            encode(sha256(('lot:' || wl.id::text)::bytea), 'hex') AS lot_ref,
            encode(sha256(('doc:' || wd.id::text)::bytea), 'hex') AS document_ref,
            wd.doc_type,
            wd.status,
            cu.code AS unit_code,
            wdl.quantity,
            wd.occurred_at,
            wd.entered_at,
            wd.posted_at
        FROM warehouse_documents wd
        JOIN warehouse_lots wl ON wl.id = wd.lot_id
        JOIN warehouse_document_lines wdl ON wdl.document_id = wd.id
        JOIN lot_lines ll ON ll.id = wdl.lot_line_id
        JOIN catalog_units cu ON cu.id = ll.unit_id;
        """
    )
    op.execute(
        "GRANT SELECT ON ai_export_requests, ai_export_orders, ai_export_warehouse_ledger "
        "TO app_ro_analytics;"
    )


def downgrade() -> None:
    op.execute("DROP VIEW IF EXISTS ai_export_warehouse_ledger;")
    op.execute("DROP VIEW IF EXISTS ai_export_orders;")
    op.execute("DROP VIEW IF EXISTS ai_export_requests;")
