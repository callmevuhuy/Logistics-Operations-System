-- G9 Views (section 4.3) and strict least-privilege DB role grants (section 1.1)

-- Derived order balance, payment status & overdue flag (BR-13, PAY-01..04)
CREATE OR REPLACE VIEW v_order_balance AS
SELECT
    so.id AS order_id,
    so.code AS order_code,
    so.customer_id,
    so.service_type,
    so.status AS order_status,
    so.quoted_amount,
    so.approved_surcharge_total,
    CASE
        WHEN so.status = 'CANCELLED' THEN 0::BIGINT
        ELSE so.quoted_amount + so.approved_surcharge_total
    END AS receivable,
    so.collected_total,
    CASE
        WHEN so.status = 'CANCELLED' THEN 0::BIGINT
        ELSE (so.quoted_amount + so.approved_surcharge_total) - so.collected_total
    END AS outstanding,
    so.original_due_date,
    so.due_date,
    CASE
        WHEN so.status = 'CANCELLED' THEN 'NOT_APPLICABLE'
        WHEN so.collected_total = 0 THEN 'UNPAID'
        WHEN so.collected_total < (so.quoted_amount + so.approved_surcharge_total) THEN 'PARTIALLY_PAID'
        ELSE 'PAID'
    END AS payment_status,
    CASE
        WHEN so.status = 'CANCELLED' THEN FALSE
        WHEN fn_local_today() > so.due_date
             AND ((so.quoted_amount + so.approved_surcharge_total) - so.collected_total) > 0
        THEN TRUE
        ELSE FALSE
    END AS is_overdue
FROM service_orders so;

-- Derived active trip assignment (BR-07, BR-08)
CREATE OR REPLACE VIEW v_trip_assignment AS
SELECT
    tt.id AS trip_id,
    rb.id AS booking_id,
    rb.vehicle_id,
    v.code AS vehicle_code,
    v.plate_raw,
    rb.driver_id,
    d.code AS driver_code,
    d.name AS driver_name,
    rb.start_at,
    rb.end_at,
    rb.proposed_end_at,
    rb.status AS booking_status
FROM transport_trips tt
LEFT JOIN resource_bookings rb
    ON rb.transport_trip_id = tt.id AND rb.status IN ('HELD','IN_USE')
LEFT JOIN vehicles v ON v.id = rb.vehicle_id
LEFT JOIN drivers d ON d.id = rb.driver_id;

-- Derived active rental assignment
CREATE OR REPLACE VIEW v_rental_assignment AS
SELECT
    rr.id AS rental_record_id,
    rb.id AS booking_id,
    rb.vehicle_id,
    v.code AS vehicle_code,
    v.plate_raw,
    rb.start_at,
    rb.end_at,
    rb.proposed_end_at,
    rb.status AS booking_status
FROM rental_records rr
LEFT JOIN resource_bookings rb
    ON rb.rental_record_id = rr.id AND rb.status IN ('HELD','IN_USE')
LEFT JOIN vehicles v ON v.id = rb.vehicle_id;

-- Derived operational flags (TRN-05, RNT-04)
CREATE OR REPLACE VIEW v_trip_flags AS
SELECT
    tt.id AS trip_id,
    tt.order_id,
    tt.status,
    EXISTS (
        SELECT 1 FROM incidents i WHERE i.trip_id = tt.id AND i.status = 'OPEN'
    ) AS has_open_incident,
    (
        tt.status NOT IN ('DELIVERED','COMPLETED','CANCELLED')
        AND now() > tt.planned_end_at
    ) AS is_operational_overdue
FROM transport_trips tt;

CREATE OR REPLACE VIEW v_rental_flags AS
SELECT
    rr.id AS rental_record_id,
    rr.order_id,
    rr.status,
    (
        rr.status = 'HANDED_OVER' AND now() > rr.rental_end_at
    ) AS is_overdue,
    GREATEST(
        0,
        ceil(EXTRACT(EPOCH FROM (COALESCE(rr.returned_at, now()) - rr.rental_end_at)) / 60.0)
    )::INTEGER AS late_duration_minutes
FROM rental_records rr;

-- Derived warehouse stock & lot age (BR-10, BR-11, WHS-04)
CREATE OR REPLACE VIEW v_lot_stock AS
SELECT
    ll.id AS lot_line_id,
    ll.lot_id,
    wl.code AS lot_code,
    wl.customer_id,
    wl.status AS lot_status,
    ll.item_code,
    ll.item_name,
    ll.unit_id,
    cu.code AS unit_code,
    cu.name AS unit_name,
    ll.planned_qty,
    ll.on_hand,
    COALESCE(SUM(wdl.quantity) FILTER (WHERE wd.doc_type = 'INBOUND' AND wd.status = 'POSTED'), 0)::BIGINT AS total_inbound,
    COALESCE(SUM(wdl.quantity) FILTER (WHERE wd.doc_type = 'OUTBOUND' AND wd.status = 'POSTED'), 0)::BIGINT AS total_outbound,
    COALESCE(SUM(wdl.quantity) FILTER (WHERE wd.doc_type = 'ADJUST_REDUCE_INBOUND' AND wd.status = 'POSTED'), 0)::BIGINT AS total_adj_reduce_inbound,
    COALESCE(SUM(wdl.quantity) FILTER (WHERE wd.doc_type = 'ADJUST_REVERSE_OUTBOUND' AND wd.status = 'POSTED'), 0)::BIGINT AS total_adj_reverse_outbound,
    wl.first_inbound_at,
    CASE
        WHEN wl.first_inbound_at IS NOT NULL AND ll.on_hand > 0
        THEN GREATEST(0, (fn_local_today() - (wl.first_inbound_at AT TIME ZONE 'Asia/Ho_Chi_Minh')::DATE))
        ELSE NULL
    END AS lot_age_days
FROM lot_lines ll
JOIN warehouse_lots wl ON wl.id = ll.lot_id
JOIN catalog_units cu ON cu.id = ll.unit_id
LEFT JOIN warehouse_document_lines wdl ON wdl.lot_line_id = ll.id
LEFT JOIN warehouse_documents wd ON wd.id = wdl.document_id
GROUP BY ll.id, wl.id, cu.id;

-- Dashboard summary views (M9 ADM-05 / Stage 2 MAA-01)
CREATE OR REPLACE VIEW v_dashboard_summary AS
SELECT
    now() AS snapshot_at,
    (SELECT count(*) FROM service_requests WHERE status = 'NEW') AS new_requests_count,
    (SELECT count(*) FROM service_requests WHERE status NOT IN ('CONFIRMED','CLOSED_LOST') AND assignee_id IS NULL) AS unassigned_requests_count,
    (SELECT count(*) FROM service_orders WHERE status IN ('CONFIRMED','IN_PROGRESS')) AS active_orders_count,
    (SELECT count(*) FROM transport_trips WHERE status IN ('PICKED_UP','IN_TRANSIT')) AS active_trips_count,
    (SELECT count(*) FROM v_trip_flags WHERE is_operational_overdue) AS overdue_trips_count,
    (SELECT count(*) FROM rental_records WHERE status = 'HANDED_OVER') AS active_rentals_count,
    (SELECT count(*) FROM v_rental_flags WHERE is_overdue) AS overdue_rentals_count,
    (SELECT count(*) FROM vehicles WHERE status = 'MAINTENANCE') AS maintenance_vehicles_count,
    (SELECT count(DISTINCT vehicle_id) FROM resource_bookings WHERE status = 'IN_USE') AS in_use_vehicles_count,
    (SELECT count(*) FROM warehouse_lots WHERE status = 'IN_STORAGE') AS active_lots_count,
    (SELECT COALESCE(SUM(outstanding), 0)::BIGINT FROM v_order_balance WHERE order_status <> 'CANCELLED') AS total_outstanding_vnd,
    (SELECT count(*) FROM v_order_balance WHERE is_overdue) AS overdue_payment_orders_count;

-- Least-privilege grants (docs/09 section 1.1)
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM PUBLIC, app_rw, app_ro_analytics;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM PUBLIC, app_rw, app_ro_analytics;

GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO app_rw;
GRANT EXECUTE ON FUNCTION fn_next_code(TEXT), fn_local_today(), fn_user_has_role(BIGINT, TEXT), fn_request_missing_fields(BIGINT) TO app_rw;
GRANT EXECUTE ON FUNCTION fn_local_today(), fn_request_missing_fields(BIGINT) TO app_ro_analytics;

-- Tables where app_rw gets SELECT, INSERT, UPDATE (no DELETE)
GRANT SELECT, INSERT, UPDATE ON
    users, roles, service_credentials,
    catalog_services, catalog_vehicle_types, catalog_units, warehouse_info, company_contacts, cms_pages,
    customers, service_requests, request_transport_details, request_rental_details,
    request_warehouse_details, request_warehouse_lines, request_tokens, quotes,
    surcharges, cancel_requests, payments,
    vehicles, drivers, resource_bookings, transport_trips, incidents,
    rental_records, warehouse_lots, warehouse_documents, adjustment_requests,
    feature_flags
TO app_rw;

-- Derived-column protected tables: explicit UPDATE column whitelist (never on_hand, collected_total, approved_surcharge_total)
GRANT SELECT, INSERT ON service_orders, lot_lines TO app_rw;
GRANT UPDATE (
    status, due_date, sales_notes, completed_at, completed_by_id,
    cancelled_at, cancelled_by_id, cancel_reason, updated_at, version
) ON service_orders TO app_rw;
GRANT UPDATE (item_code, item_name, unit_id, planned_qty, updated_at, version) ON lot_lines TO app_rw;

-- Tables where app_rw also needs DELETE (session cleanup, role revocation, rate-limit, DRAFT edits)
GRANT SELECT, INSERT, UPDATE, DELETE ON
    user_roles, sessions, login_attempts, public_rate_limits,
    idempotency_records, quote_lines, warehouse_document_lines
TO app_rw;
GRANT DELETE ON quotes TO app_rw;

-- Append-only tables: INSERT & SELECT only for app_rw
GRANT SELECT, INSERT ON
    audit_log, outbox_events, request_clarifications, communication_logs,
    quote_responses, order_due_date_history, trip_milestones,
    handover_reports, handover_report_notes, cms_page_revisions, attachments
TO app_rw;

GRANT SELECT ON
    v_order_balance, v_trip_assignment, v_rental_assignment,
    v_trip_flags, v_rental_flags, v_lot_stock, v_dashboard_summary
TO app_rw, app_ro_analytics;

-- Read-only analytics role: SELECT non-secret columns/tables only (doc 09 section 1.1)
GRANT SELECT (id, username, display_name, status, actor_type, created_at, updated_at) ON users TO app_ro_analytics;
GRANT SELECT ON
    roles, user_roles, catalog_services, catalog_vehicle_types, catalog_units,
    warehouse_info, company_contacts, cms_pages, cms_page_revisions,
    customers, service_requests, request_transport_details, request_rental_details,
    request_warehouse_details, request_warehouse_lines, request_clarifications,
    communication_logs, quotes, quote_lines, quote_responses,
    service_orders, surcharges, cancel_requests, payments, order_due_date_history,
    vehicles, drivers, resource_bookings, transport_trips, trip_milestones, incidents,
    rental_records, handover_reports, handover_report_notes,
    warehouse_lots, lot_lines, warehouse_documents, warehouse_document_lines,
    adjustment_requests, audit_log, outbox_events, feature_flags
TO app_ro_analytics;
GRANT SELECT (id, quote_response_id, surcharge_id, trip_milestone_id, incident_id, handover_report_id, warehouse_document_id, adjustment_request_id, original_filename, mime_type, size_bytes, sha256, uploaded_by_id, uploaded_at) ON attachments TO app_ro_analytics;
GRANT SELECT (id, request_id, status, expires_at, issued_by_id, issued_at, revoked_at) ON request_tokens TO app_ro_analytics;
