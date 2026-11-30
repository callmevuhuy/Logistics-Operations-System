"""G9 Rules: functions, 32 triggers, views, and DB role grants.

Revision ID: 0010_g9_rules
Revises: 0009_g8_files
Create Date: 2026-11-30
"""

from collections.abc import Sequence
from pathlib import Path

from alembic import op

revision: str = "0010_g9_rules"
down_revision: str | Sequence[str] | None = "0009_g8_files"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SQL_DIR = Path(__file__).resolve().parent.parent / "sql"


def upgrade() -> None:
    for fname in ("010_functions.sql", "011_triggers.sql", "012_views_and_grants.sql"):
        op.execute((SQL_DIR / fname).read_text(encoding="utf-8"))


def downgrade() -> None:
    op.execute(
        """
        DROP VIEW IF EXISTS v_dashboard_summary;
        DROP VIEW IF EXISTS v_lot_stock;
        DROP VIEW IF EXISTS v_rental_flags;
        DROP VIEW IF EXISTS v_trip_flags;
        DROP VIEW IF EXISTS v_rental_assignment;
        DROP VIEW IF EXISTS v_trip_assignment;
        DROP VIEW IF EXISTS v_order_balance;
        """
    )

    op.execute(
        """
        DROP TRIGGER IF EXISTS service_credentials_guard ON service_credentials;
        DROP TRIGGER IF EXISTS users_last_admin_guard ON users;
        DROP TRIGGER IF EXISTS user_roles_last_admin_guard ON user_roles;
        DROP TRIGGER IF EXISTS service_orders_due_date_history ON service_orders;
        DROP TRIGGER IF EXISTS service_orders_ops_coherence ON service_orders;
        DROP TRIGGER IF EXISTS transport_trips_ops_coherence ON transport_trips;
        DROP TRIGGER IF EXISTS rental_records_ops_coherence ON rental_records;
        DROP TRIGGER IF EXISTS warehouse_lots_ops_coherence ON warehouse_lots;
        DROP TRIGGER IF EXISTS surcharges_role_guard ON surcharges;
        DROP TRIGGER IF EXISTS adjustment_requests_role_guard ON adjustment_requests;
        DROP TRIGGER IF EXISTS cancel_requests_role_guard ON cancel_requests;
        DROP TRIGGER IF EXISTS req_whs_details_lines_guard ON request_warehouse_details;
        DROP TRIGGER IF EXISTS quote_responses_after_guard ON quote_responses;
        DROP TRIGGER IF EXISTS quote_responses_before_guard ON quote_responses;
        DROP TRIGGER IF EXISTS company_contacts_guard ON company_contacts;
        DROP TRIGGER IF EXISTS cms_pages_guard ON cms_pages;
        DROP TRIGGER IF EXISTS handover_reports_require_evidence ON handover_reports;
        DROP TRIGGER IF EXISTS trip_milestones_require_evidence ON trip_milestones;
        DROP TRIGGER IF EXISTS surcharges_require_evidence ON surcharges;
        DROP TRIGGER IF EXISTS trip_milestones_guard ON trip_milestones;
        DROP TRIGGER IF EXISTS handover_reports_guard ON handover_reports;
        DROP TRIGGER IF EXISTS warehouse_lots_close_guard ON warehouse_lots;
        DROP TRIGGER IF EXISTS warehouse_documents_post ON warehouse_documents;
        DROP TRIGGER IF EXISTS warehouse_document_lines_guard ON warehouse_document_lines;
        DROP TRIGGER IF EXISTS warehouse_documents_link_guard ON warehouse_documents;
        DROP TRIGGER IF EXISTS resource_bookings_guard ON resource_bookings;
        DROP TRIGGER IF EXISTS service_orders_status_guard ON service_orders;
        DROP TRIGGER IF EXISTS surcharges_guard ON surcharges;
        DROP TRIGGER IF EXISTS payments_guard ON payments;
        DROP TRIGGER IF EXISTS surcharges_order_totals_sync ON surcharges;
        DROP TRIGGER IF EXISTS payments_order_totals_sync ON payments;
        DROP TRIGGER IF EXISTS cancel_requests_immutability ON cancel_requests;
        DROP TRIGGER IF EXISTS adjustment_requests_immutability ON adjustment_requests;
        DROP TRIGGER IF EXISTS catalog_units_name_immutability ON catalog_units;
        DROP TRIGGER IF EXISTS lot_lines_immutability ON lot_lines;
        DROP TRIGGER IF EXISTS req_whs_immutable_payload ON request_warehouse_details;
        DROP TRIGGER IF EXISTS req_rnt_immutable_payload ON request_rental_details;
        DROP TRIGGER IF EXISTS req_trn_immutable_payload ON request_transport_details;
        DROP TRIGGER IF EXISTS service_requests_immutable_intake ON service_requests;
        DROP TRIGGER IF EXISTS surcharges_immutability ON surcharges;
        DROP TRIGGER IF EXISTS payments_immutability ON payments;
        DROP TRIGGER IF EXISTS warehouse_document_lines_draft_only ON warehouse_document_lines;
        DROP TRIGGER IF EXISTS warehouse_documents_immutability ON warehouse_documents;
        DROP TRIGGER IF EXISTS service_orders_snapshot_immutability ON service_orders;
        DROP TRIGGER IF EXISTS quotes_issue_guard ON quotes;
        DROP TRIGGER IF EXISTS quote_lines_draft_only ON quote_lines;
        DROP TRIGGER IF EXISTS quotes_immutability ON quotes;
        """
    )

    op.execute(
        """
        DO $$
        DECLARE t TEXT;
        BEGIN
            FOREACH t IN ARRAY ARRAY[
                'service_requests','quotes','service_orders','surcharges','cancel_requests',
                'payments','transport_trips','incidents','rental_records',
                'warehouse_lots','warehouse_documents','adjustment_requests','resource_bookings'
            ] LOOP
                EXECUTE format('DROP TRIGGER IF EXISTS %I_emit_status_event ON %I;', t, t);
            END LOOP;
            FOREACH t IN ARRAY ARRAY[
                'audit_log','communication_logs','request_clarifications','trip_milestones',
                'handover_reports','handover_report_notes','quote_responses','outbox_events',
                'cms_page_revisions','attachments','order_due_date_history'
            ] LOOP
                EXECUTE format('DROP TRIGGER IF EXISTS %I_append_only ON %I;', t, t);
            END LOOP;
            FOREACH t IN ARRAY ARRAY[
                'customers','service_requests','quotes','service_orders','surcharges',
                'vehicles','drivers','transport_trips','rental_records','warehouse_lots',
                'warehouse_documents','adjustment_requests','payments',
                'catalog_vehicle_types','catalog_units','warehouse_info'
            ] LOOP
                EXECUTE format('DROP TRIGGER IF EXISTS %I_immutable_code ON %I;', t, t);
            END LOOP;
        END $$;
        """
    )

    for fn in (
        "trg_service_credential_guard()",
        "trg_emit_status_event()",
        "trg_ops_status_coherence()",
        "trg_due_date_history()",
        "trg_last_admin_guard()",
        "trg_decision_role_guard()",
        "trg_request_whs_lines()",
        "trg_quote_response_after()",
        "trg_quote_response_before()",
        "trg_cms_guard()",
        "trg_require_evidence()",
        "trg_trip_milestone_guard()",
        "trg_rental_report_guard()",
        "trg_lot_close_guard()",
        "trg_whs_post()",
        "trg_whs_line_guard()",
        "trg_whs_link_guard()",
        "trg_booking_guard()",
        "trg_order_status_guard()",
        "trg_surcharge_guard()",
        "trg_payment_guard()",
        "trg_order_totals_sync()",
        "trg_decision_immutability()",
        "trg_catalog_unit_name_immutability()",
        "trg_lot_line_immutability()",
        "trg_immutable_detail_payload()",
        "trg_immutable_intake()",
        "trg_surcharge_immutability()",
        "trg_payment_immutability()",
        "trg_whs_doc_line_draft_only()",
        "trg_whs_doc_immutability()",
        "trg_order_snapshot_immutability()",
        "trg_quote_issue_guard()",
        "trg_quote_line_draft_only()",
        "trg_quote_immutability()",
        "fn_request_missing_fields(BIGINT)",
        "fn_user_has_role(BIGINT, TEXT)",
    ):
        op.execute(f"DROP FUNCTION IF EXISTS {fn}")
