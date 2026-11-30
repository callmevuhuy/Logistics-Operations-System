-- G9 Database Triggers #1..#32 (docs/09_ERD_AND_DB_DESIGN.md v2.1 section 4.1)

-- #1 Immutable code trigger attachments
DO $$
DECLARE
    t TEXT;
BEGIN
    FOREACH t IN ARRAY ARRAY[
        'customers','service_requests','quotes','service_orders','surcharges',
        'vehicles','drivers','transport_trips','rental_records','warehouse_lots',
        'warehouse_documents','adjustment_requests','payments',
        'catalog_vehicle_types','catalog_units','warehouse_info'
    ]
    LOOP
        EXECUTE format('DROP TRIGGER IF EXISTS %I_immutable_code ON %I;', t, t);
        EXECUTE format(
            'CREATE TRIGGER %I_immutable_code BEFORE UPDATE ON %I FOR EACH ROW EXECUTE FUNCTION trg_immutable_code();',
            t, t
        );
    END LOOP;
END $$;

-- #2 Append-only trigger attachments (11 tables)
DO $$
DECLARE
    t TEXT;
BEGIN
    FOREACH t IN ARRAY ARRAY[
        'audit_log','communication_logs','request_clarifications','trip_milestones',
        'handover_reports','handover_report_notes','quote_responses','outbox_events',
        'cms_page_revisions','attachments','order_due_date_history'
    ]
    LOOP
        EXECUTE format('DROP TRIGGER IF EXISTS %I_append_only ON %I;', t, t);
        EXECUTE format(
            'CREATE TRIGGER %I_append_only BEFORE UPDATE OR DELETE ON %I FOR EACH ROW EXECUTE FUNCTION trg_append_only();',
            t, t
        );
    END LOOP;
END $$;

-- #3 Quote immutability & quote line lock
CREATE OR REPLACE FUNCTION trg_quote_immutability()
RETURNS TRIGGER AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        IF OLD.status <> 'DRAFT' THEN
            RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'QUOTE_IMMUTABLE';
        END IF;
        RETURN OLD;
    END IF;

    IF OLD.status <> 'DRAFT' THEN
        IF NEW.request_id IS DISTINCT FROM OLD.request_id
           OR NEW.customer_id IS DISTINCT FROM OLD.customer_id
           OR NEW.version_no IS DISTINCT FROM OLD.version_no
           OR NEW.previous_quote_id IS DISTINCT FROM OLD.previous_quote_id
           OR NEW.service_type IS DISTINCT FROM OLD.service_type
           OR NEW.planned_start_at IS DISTINCT FROM OLD.planned_start_at
           OR NEW.planned_end_at IS DISTINCT FROM OLD.planned_end_at
           OR NEW.valid_until IS DISTINCT FROM OLD.valid_until
           OR NEW.terms_and_conditions IS DISTINCT FROM OLD.terms_and_conditions
           OR NEW.total_amount IS DISTINCT FROM OLD.total_amount
           OR NEW.pdf_sha256 IS DISTINCT FROM OLD.pdf_sha256
           OR NEW.pdf_storage_key IS DISTINCT FROM OLD.pdf_storage_key
           OR NEW.sent_at IS DISTINCT FROM OLD.sent_at
           OR NEW.sent_by_id IS DISTINCT FROM OLD.sent_by_id
           OR NEW.created_by_id IS DISTINCT FROM OLD.created_by_id
           OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
            RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'QUOTE_IMMUTABLE';
        END IF;
        IF NOT (OLD.status = 'SENT' AND NEW.status IN ('ACCEPTED','REJECTED','SUPERSEDED')) THEN
            RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'QUOTE_INVALID_TRANSITION';
        END IF;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER quotes_immutability
BEFORE UPDATE OR DELETE ON quotes
FOR EACH ROW EXECUTE FUNCTION trg_quote_immutability();

CREATE OR REPLACE FUNCTION trg_quote_line_draft_only()
RETURNS TRIGGER AS $$
DECLARE
    v_qid BIGINT := COALESCE(NEW.quote_id, OLD.quote_id);
    v_status VARCHAR(16);
BEGIN
    SELECT status INTO v_status FROM quotes WHERE id = v_qid;
    IF v_status IS NULL OR v_status <> 'DRAFT' THEN
        RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'QUOTE_NOT_DRAFT';
    END IF;
    RETURN COALESCE(NEW, OLD);
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER quote_lines_draft_only
BEFORE INSERT OR UPDATE OR DELETE ON quote_lines
FOR EACH ROW EXECUTE FUNCTION trg_quote_line_draft_only();

-- #3b Quote DRAFT -> SENT guard
CREATE OR REPLACE FUNCTION trg_quote_issue_guard()
RETURNS TRIGGER AS $$
DECLARE
    v_sum BIGINT;
    v_pos_cnt INTEGER;
    v_missing TEXT[];
    v_cust_status VARCHAR(16);
BEGIN
    IF OLD.status = 'DRAFT' AND NEW.status = 'SENT' THEN
        SELECT COALESCE(SUM(line_total), 0),
               COUNT(*) FILTER (WHERE line_total > 0)
        INTO v_sum, v_pos_cnt
        FROM quote_lines WHERE quote_id = NEW.id;

        IF v_sum <= 0 OR v_pos_cnt = 0 THEN
            RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'QUOTE_ZERO_TOTAL';
        END IF;
        IF NEW.total_amount <> v_sum THEN
            RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'QUOTE_TOTAL_MISMATCH';
        END IF;

        v_missing := fn_request_missing_fields(NEW.request_id);
        IF cardinality(v_missing) > 0 THEN
            RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'REQUEST_INCOMPLETE';
        END IF;

        SELECT status INTO v_cust_status FROM customers WHERE id = NEW.customer_id;
        IF v_cust_status IS DISTINCT FROM 'ACTIVE' THEN
            RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'CUSTOMER_INACTIVE';
        END IF;

        IF NEW.valid_until < fn_local_today() THEN
            RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'QUOTE_EXPIRED';
        END IF;

        NEW.sent_at := COALESCE(NEW.sent_at, now());
        NEW.sent_by_id := COALESCE(NEW.sent_by_id, fn_app_actor_id());
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER quotes_issue_guard
BEFORE UPDATE OF status ON quotes
FOR EACH ROW EXECUTE FUNCTION trg_quote_issue_guard();

-- #4 Service order snapshot & derived totals protection
CREATE OR REPLACE FUNCTION trg_order_snapshot_immutability()
RETURNS TRIGGER AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'ORDER_DELETE_FORBIDDEN';
    END IF;
    IF NEW.service_request_id IS DISTINCT FROM OLD.service_request_id
       OR NEW.quote_id IS DISTINCT FROM OLD.quote_id
       OR NEW.customer_id IS DISTINCT FROM OLD.customer_id
       OR NEW.service_type IS DISTINCT FROM OLD.service_type
       OR NEW.quoted_amount IS DISTINCT FROM OLD.quoted_amount
       OR NEW.order_snapshot IS DISTINCT FROM OLD.order_snapshot
       OR NEW.original_due_date IS DISTINCT FROM OLD.original_due_date
       OR NEW.confirmed_at IS DISTINCT FROM OLD.confirmed_at
       OR NEW.confirmed_by_id IS DISTINCT FROM OLD.confirmed_by_id THEN
        RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'ORDER_SNAPSHOT_IMMUTABLE';
    END IF;

    IF OLD.status IN ('COMPLETED','CANCELLED') AND NEW.status IS DISTINCT FROM OLD.status THEN
        RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'ORDER_TERMINAL_STATE';
    END IF;

    IF pg_trigger_depth() <= 1 AND (
        NEW.approved_surcharge_total IS DISTINCT FROM OLD.approved_surcharge_total
        OR NEW.collected_total IS DISTINCT FROM OLD.collected_total
    ) THEN
        RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'DERIVED_COLUMN_PROTECTED';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER service_orders_snapshot_immutability
BEFORE UPDATE OR DELETE ON service_orders
FOR EACH ROW EXECUTE FUNCTION trg_order_snapshot_immutability();

-- #5 Warehouse document & line immutability
CREATE OR REPLACE FUNCTION trg_whs_doc_immutability()
RETURNS TRIGGER AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        IF OLD.status IN ('POSTED','CANCELLED') THEN
            RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'WHS_DOC_IMMUTABLE';
        END IF;
        RETURN OLD;
    END IF;
    IF OLD.status IN ('POSTED','CANCELLED') THEN
        RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'WHS_DOC_IMMUTABLE';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER warehouse_documents_immutability
BEFORE UPDATE OR DELETE ON warehouse_documents
FOR EACH ROW EXECUTE FUNCTION trg_whs_doc_immutability();

CREATE OR REPLACE FUNCTION trg_whs_doc_line_draft_only()
RETURNS TRIGGER AS $$
DECLARE
    v_doc_id BIGINT := COALESCE(NEW.document_id, OLD.document_id);
    v_status VARCHAR(16);
BEGIN
    SELECT status INTO v_status FROM warehouse_documents WHERE id = v_doc_id;
    IF v_status IS NULL OR v_status <> 'DRAFT' THEN
        RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'WHS_DOC_NOT_DRAFT';
    END IF;
    RETURN COALESCE(NEW, OLD);
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER warehouse_document_lines_draft_only
BEFORE UPDATE OR DELETE ON warehouse_document_lines
FOR EACH ROW EXECUTE FUNCTION trg_whs_doc_line_draft_only();

-- #6 Payment immutability
CREATE OR REPLACE FUNCTION trg_payment_immutability()
RETURNS TRIGGER AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'PAYMENT_IMMUTABLE';
    END IF;

    IF pg_trigger_depth() > 1
       AND OLD.entry_type = 'PAYMENT'
       AND OLD.status = 'POSTED'
       AND NEW.status = 'REVERSED'
       AND NEW.order_id = OLD.order_id
       AND NEW.entry_type = OLD.entry_type
       AND NEW.amount = OLD.amount
       AND NEW.payment_method = OLD.payment_method
       AND NEW.reference_no IS NOT DISTINCT FROM OLD.reference_no
       AND NEW.occurred_at = OLD.occurred_at
       AND NEW.entered_at = OLD.entered_at
       AND NEW.note IS NOT DISTINCT FROM OLD.note
       AND NEW.reverses_payment_id IS NOT DISTINCT FROM OLD.reverses_payment_id
       AND NEW.reversal_reason IS NOT DISTINCT FROM OLD.reversal_reason
       AND NEW.recorded_by_id = OLD.recorded_by_id
       AND NEW.created_at = OLD.created_at THEN
        RETURN NEW;
    END IF;

    RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'PAYMENT_IMMUTABLE';
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER payments_immutability
BEFORE UPDATE OR DELETE ON payments
FOR EACH ROW EXECUTE FUNCTION trg_payment_immutability();

-- #7 Surcharge immutability
CREATE OR REPLACE FUNCTION trg_surcharge_immutability()
RETURNS TRIGGER AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'SURCHARGE_IMMUTABLE';
    END IF;
    IF OLD.status IN ('APPROVED','REJECTED') THEN
        RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'SURCHARGE_IMMUTABLE';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER surcharges_immutability
BEFORE UPDATE OR DELETE ON surcharges
FOR EACH ROW EXECUTE FUNCTION trg_surcharge_immutability();

-- #8 Immutable intake fields on service_requests & details
CREATE OR REPLACE FUNCTION trg_immutable_intake()
RETURNS TRIGGER AS $$
BEGIN
    IF NEW.service_type IS DISTINCT FROM OLD.service_type
       OR NEW.source IS DISTINCT FROM OLD.source
       OR NEW.initial_customer_name IS DISTINCT FROM OLD.initial_customer_name
       OR NEW.initial_contact_person IS DISTINCT FROM OLD.initial_contact_person
       OR NEW.initial_phone_raw IS DISTINCT FROM OLD.initial_phone_raw
       OR NEW.initial_phone_normalized IS DISTINCT FROM OLD.initial_phone_normalized
       OR NEW.initial_email IS DISTINCT FROM OLD.initial_email
       OR NEW.initial_notes IS DISTINCT FROM OLD.initial_notes
       OR NEW.privacy_acknowledged IS DISTINCT FROM OLD.privacy_acknowledged
       OR NEW.privacy_notice_version IS DISTINCT FROM OLD.privacy_notice_version
       OR NEW.intake_missing_fields IS DISTINCT FROM OLD.intake_missing_fields
       OR NEW.actor_type_created IS DISTINCT FROM OLD.actor_type_created THEN
        RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'INTAKE_IMMUTABLE';
    END IF;
    IF OLD.status = 'CONFIRMED' AND NEW.status IS DISTINCT FROM 'CONFIRMED' THEN
        RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'REQUEST_CONFIRMED_IMMUTABLE';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER service_requests_immutable_intake
BEFORE UPDATE ON service_requests
FOR EACH ROW EXECUTE FUNCTION trg_immutable_intake();

CREATE OR REPLACE FUNCTION trg_immutable_detail_payload()
RETURNS TRIGGER AS $$
BEGIN
    IF NEW.initial_payload IS DISTINCT FROM OLD.initial_payload
       OR NEW.source IS DISTINCT FROM OLD.source
       OR NEW.service_type IS DISTINCT FROM OLD.service_type THEN
        RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'INTAKE_PAYLOAD_IMMUTABLE';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER req_trn_immutable_payload
BEFORE UPDATE ON request_transport_details
FOR EACH ROW EXECUTE FUNCTION trg_immutable_detail_payload();

CREATE TRIGGER req_rnt_immutable_payload
BEFORE UPDATE ON request_rental_details
FOR EACH ROW EXECUTE FUNCTION trg_immutable_detail_payload();

CREATE TRIGGER req_whs_immutable_payload
BEFORE UPDATE ON request_warehouse_details
FOR EACH ROW EXECUTE FUNCTION trg_immutable_detail_payload();

-- #9 Lot line immutability after transaction
CREATE OR REPLACE FUNCTION trg_lot_line_immutability()
RETURNS TRIGGER AS $$
BEGIN
    IF NEW.item_code IS DISTINCT FROM OLD.item_code OR NEW.unit_id IS DISTINCT FROM OLD.unit_id THEN
        IF EXISTS (SELECT 1 FROM warehouse_document_lines WHERE lot_line_id = OLD.id) THEN
            RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'LOT_LINE_IN_USE';
        END IF;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER lot_lines_immutability
BEFORE UPDATE ON lot_lines
FOR EACH ROW EXECUTE FUNCTION trg_lot_line_immutability();

-- #10 Catalog unit name immutability after use
CREATE OR REPLACE FUNCTION trg_catalog_unit_name_immutability()
RETURNS TRIGGER AS $$
BEGIN
    IF NEW.name IS DISTINCT FROM OLD.name THEN
        IF EXISTS (SELECT 1 FROM lot_lines WHERE unit_id = OLD.id)
           OR EXISTS (SELECT 1 FROM request_warehouse_lines WHERE unit_id = OLD.id) THEN
            RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'UNIT_IN_USE';
        END IF;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER catalog_units_name_immutability
BEFORE UPDATE ON catalog_units
FOR EACH ROW EXECUTE FUNCTION trg_catalog_unit_name_immutability();

-- #11 Decision immutability on adjustment_requests and cancel_requests
CREATE OR REPLACE FUNCTION trg_decision_immutability()
RETURNS TRIGGER AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'DECISION_IMMUTABLE';
    END IF;
    IF TG_TABLE_NAME = 'adjustment_requests' AND OLD.status IN ('APPROVED','REJECTED') THEN
        RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'DECISION_IMMUTABLE';
    END IF;
    IF TG_TABLE_NAME = 'cancel_requests' AND OLD.status IN ('CONFIRMED','REJECTED') THEN
        RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'DECISION_IMMUTABLE';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER adjustment_requests_immutability
BEFORE UPDATE OR DELETE ON adjustment_requests
FOR EACH ROW EXECUTE FUNCTION trg_decision_immutability();

CREATE TRIGGER cancel_requests_immutability
BEFORE UPDATE OR DELETE ON cancel_requests
FOR EACH ROW EXECUTE FUNCTION trg_decision_immutability();

-- #12 Order totals sync (SECURITY DEFINER single writer for collected_total & approved_surcharge_total)
CREATE OR REPLACE FUNCTION trg_order_totals_sync()
RETURNS TRIGGER AS $$
BEGIN
    IF TG_TABLE_NAME = 'payments' THEN
        IF NEW.entry_type = 'PAYMENT' THEN
            UPDATE service_orders
            SET collected_total = collected_total + NEW.amount,
                updated_at = now()
            WHERE id = NEW.order_id;
        ELSIF NEW.entry_type = 'REVERSAL' THEN
            UPDATE service_orders
            SET collected_total = collected_total - NEW.amount,
                updated_at = now()
            WHERE id = NEW.order_id;
        END IF;
    ELSIF TG_TABLE_NAME = 'surcharges' THEN
        IF OLD.status = 'PENDING' AND NEW.status = 'APPROVED' THEN
            UPDATE service_orders
            SET approved_surcharge_total = approved_surcharge_total + NEW.amount,
                updated_at = now()
            WHERE id = NEW.order_id;
        END IF;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp;

CREATE TRIGGER payments_order_totals_sync
AFTER INSERT ON payments
FOR EACH ROW EXECUTE FUNCTION trg_order_totals_sync();

CREATE TRIGGER surcharges_order_totals_sync
AFTER UPDATE OF status ON surcharges
FOR EACH ROW EXECUTE FUNCTION trg_order_totals_sync();

-- #13 Payment insert guard (BR-13, BR-14, PAY-02, PAY-03)
CREATE OR REPLACE FUNCTION trg_payment_guard()
RETURNS TRIGGER AS $$
DECLARE
    v_order_status VARCHAR(16);
    v_src payments%ROWTYPE;
BEGIN
    SELECT status INTO v_order_status FROM service_orders WHERE id = NEW.order_id FOR UPDATE;
    IF v_order_status IS NULL OR v_order_status NOT IN ('CONFIRMED','IN_PROGRESS','COMPLETED') THEN
        RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'ORDER_NOT_PAYABLE';
    END IF;

    IF NEW.entry_type = 'PAYMENT' THEN
        IF NEW.status <> 'POSTED' THEN
            RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'PAYMENT_MUST_START_POSTED';
        END IF;
    ELSIF NEW.entry_type = 'REVERSAL' THEN
        SELECT * INTO v_src FROM payments WHERE id = NEW.reverses_payment_id FOR UPDATE;
        IF NOT FOUND THEN
            RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'REVERSAL_SOURCE_NOT_FOUND';
        END IF;
        IF v_src.entry_type <> 'PAYMENT' OR v_src.status <> 'POSTED' THEN
            RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'ALREADY_REVERSED';
        END IF;
        IF v_src.order_id <> NEW.order_id THEN
            RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'REVERSAL_ORDER_MISMATCH';
        END IF;
        IF v_src.amount <> NEW.amount OR v_src.payment_method <> NEW.payment_method THEN
            RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'REVERSAL_MISMATCH';
        END IF;
        UPDATE payments SET status = 'REVERSED' WHERE id = v_src.id;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp;

CREATE TRIGGER payments_guard
BEFORE INSERT ON payments
FOR EACH ROW EXECUTE FUNCTION trg_payment_guard();

-- #14 Surcharge guard (SAL-08)
CREATE OR REPLACE FUNCTION trg_surcharge_guard()
RETURNS TRIGGER AS $$
DECLARE
    v_order_status VARCHAR(16);
BEGIN
    SELECT status INTO v_order_status FROM service_orders WHERE id = NEW.order_id FOR SHARE;
    IF v_order_status IS NULL OR v_order_status IN ('COMPLETED','CANCELLED') THEN
        RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'SURCHARGE_ORDER_CLOSED';
    END IF;
    IF TG_OP = 'INSERT' AND NEW.status <> 'PENDING' THEN
        RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'SURCHARGE_MUST_START_PENDING';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER surcharges_guard
BEFORE INSERT OR UPDATE ON surcharges
FOR EACH ROW EXECUTE FUNCTION trg_surcharge_guard();

-- #15 Order status guard (BR-06, BR-15, SRS 4.2)
CREATE OR REPLACE FUNCTION trg_order_status_guard()
RETURNS TRIGGER AS $$
DECLARE
    v_ops_status VARCHAR(16);
BEGIN
    IF NEW.status IS NOT DISTINCT FROM OLD.status THEN
        RETURN NEW;
    END IF;

    IF NOT (
        (OLD.status = 'CONFIRMED' AND NEW.status IN ('IN_PROGRESS','CANCELLED'))
        OR (OLD.status = 'IN_PROGRESS' AND NEW.status = 'COMPLETED')
    ) THEN
        RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'ORDER_INVALID_TRANSITION';
    END IF;

    IF NEW.status = 'COMPLETED' THEN
        IF EXISTS (SELECT 1 FROM surcharges WHERE order_id = NEW.id AND status = 'PENDING') THEN
            RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'PENDING_SURCHARGE_BLOCKS_COMPLETE';
        END IF;
        IF NEW.service_type = 'TRANSPORT' THEN
            SELECT status INTO v_ops_status FROM transport_trips WHERE order_id = NEW.id;
        ELSIF NEW.service_type = 'RENTAL' THEN
            SELECT status INTO v_ops_status FROM rental_records WHERE order_id = NEW.id;
        ELSE
            SELECT status INTO v_ops_status FROM warehouse_lots WHERE order_id = NEW.id;
        END IF;
        IF v_ops_status IS DISTINCT FROM 'COMPLETED' THEN
            RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'OPS_NOT_COMPLETED';
        END IF;

    ELSIF NEW.status = 'CANCELLED' THEN
        IF NEW.collected_total > 0 THEN
            RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'ORDER_HAS_PAYMENT';
        END IF;
        IF EXISTS (
            SELECT 1 FROM surcharges WHERE order_id = NEW.id AND status IN ('PENDING','APPROVED')
        ) THEN
            RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'SURCHARGE_BLOCKS_CANCEL';
        END IF;
        IF NOT EXISTS (
            SELECT 1 FROM cancel_requests WHERE order_id = NEW.id AND status = 'CONFIRMED'
        ) THEN
            RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'CANCEL_CONFIRMATION_REQUIRED';
        END IF;

        IF NEW.service_type = 'TRANSPORT' THEN
            SELECT status INTO v_ops_status FROM transport_trips WHERE order_id = NEW.id;
            IF v_ops_status NOT IN ('UNASSIGNED','ASSIGNED','CANCELLED') THEN
                RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'EXECUTION_STARTED';
            END IF;
        ELSIF NEW.service_type = 'RENTAL' THEN
            SELECT status INTO v_ops_status FROM rental_records WHERE order_id = NEW.id;
            IF v_ops_status NOT IN ('UNASSIGNED','RESERVED','CANCELLED') THEN
                RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'EXECUTION_STARTED';
            END IF;
        ELSE
            IF EXISTS (
                SELECT 1
                FROM warehouse_documents wd
                JOIN warehouse_lots wl ON wl.id = wd.lot_id
                WHERE wl.order_id = NEW.id AND wd.doc_type = 'INBOUND' AND wd.status = 'POSTED'
            ) THEN
                RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'EXECUTION_STARTED';
            END IF;
        END IF;

        UPDATE resource_bookings rb
        SET status = 'RELEASED',
            released_at = COALESCE(rb.released_at, now()),
            actual_released_at = COALESCE(rb.actual_released_at, now()),
            release_reason = COALESCE(rb.release_reason, 'ORDER_CANCELLED'),
            updated_at = now()
        WHERE rb.status = 'HELD'
          AND (
              rb.transport_trip_id IN (SELECT id FROM transport_trips WHERE order_id = NEW.id)
              OR rb.rental_record_id IN (SELECT id FROM rental_records WHERE order_id = NEW.id)
          );
    END IF;

    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER service_orders_status_guard
BEFORE UPDATE OF status ON service_orders
FOR EACH ROW EXECUTE FUNCTION trg_order_status_guard();

-- #16 Booking guard (BR-08, BR-09)
CREATE OR REPLACE FUNCTION trg_booking_guard()
RETURNS TRIGGER AS $$
DECLARE
    v_veh vehicles%ROWTYPE;
    v_drv drivers%ROWTYPE;
    v_trip transport_trips%ROWTYPE;
    v_rnt rental_records%ROWTYPE;
    v_order_status VARCHAR(16);
BEGIN
    IF NEW.status IN ('HELD','IN_USE') THEN
        SELECT * INTO v_veh FROM vehicles WHERE id = NEW.vehicle_id FOR SHARE;
        IF NOT FOUND OR v_veh.status <> 'ACTIVE' THEN
            RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'VEHICLE_NOT_ACTIVE';
        END IF;

        IF NEW.transport_trip_id IS NOT NULL THEN
            SELECT * INTO v_trip FROM transport_trips WHERE id = NEW.transport_trip_id;
            SELECT status INTO v_order_status FROM service_orders WHERE id = v_trip.order_id;
            IF v_order_status = 'CANCELLED' THEN
                RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'ORDER_CANCELLED';
            END IF;
            IF v_veh.capacity_kg < v_trip.planned_weight_kg THEN
                RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'INSUFFICIENT_CAPACITY';
            END IF;
            SELECT * INTO v_drv FROM drivers WHERE id = NEW.driver_id FOR SHARE;
            IF NOT FOUND OR v_drv.status <> 'ACTIVE' THEN
                RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'DRIVER_NOT_ACTIVE';
            END IF;
        ELSE
            SELECT * INTO v_rnt FROM rental_records WHERE id = NEW.rental_record_id;
            SELECT status INTO v_order_status FROM service_orders WHERE id = v_rnt.order_id;
            IF v_order_status = 'CANCELLED' THEN
                RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'ORDER_CANCELLED';
            END IF;
            IF v_rnt.desired_capacity_kg IS NOT NULL AND v_veh.capacity_kg < v_rnt.desired_capacity_kg THEN
                RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'INSUFFICIENT_CAPACITY';
            END IF;
        END IF;
    END IF;

    IF TG_OP = 'UPDATE' AND OLD.status = 'HELD' AND NEW.status = 'IN_USE' THEN
        IF NEW.transport_trip_id IS NOT NULL THEN
            SELECT status INTO v_order_status FROM transport_trips WHERE id = NEW.transport_trip_id;
            IF v_order_status NOT IN ('PICKED_UP','IN_TRANSIT','DELIVERED') THEN
                RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'TRIP_NOT_PICKED_UP';
            END IF;
        ELSE
            SELECT status INTO v_order_status FROM rental_records WHERE id = NEW.rental_record_id;
            IF v_order_status NOT IN ('HANDED_OVER','RETURNED') THEN
                RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'RENTAL_NOT_HANDED_OVER';
            END IF;
        END IF;
    END IF;

    IF NEW.status = 'RELEASED' THEN
        IF TG_OP = 'UPDATE' AND OLD.status = 'IN_USE' AND NEW.actual_released_at < OLD.start_at THEN
            RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'INVALID_RELEASE_TIME';
        END IF;
    END IF;

    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER resource_bookings_guard
BEFORE INSERT OR UPDATE ON resource_bookings
FOR EACH ROW EXECUTE FUNCTION trg_booking_guard();

-- #17 Warehouse outbound -> transport link guard (WHS-04, Q-15)
CREATE OR REPLACE FUNCTION trg_whs_link_guard()
RETURNS TRIGGER AS $$
DECLARE
    v_lot_cust BIGINT;
    v_trn_cust BIGINT;
    v_trn_status VARCHAR(16);
    v_trip_status VARCHAR(16);
    v_pickup_whs BOOLEAN;
BEGIN
    IF NEW.transport_order_id IS NOT NULL THEN
        IF NEW.doc_type <> 'OUTBOUND' THEN
            RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'LINK_REQUIRES_OUTBOUND';
        END IF;
        SELECT customer_id INTO v_lot_cust FROM warehouse_lots WHERE id = NEW.lot_id;
        SELECT so.customer_id, so.status, tt.status, tt.pickup_is_warehouse
        INTO v_trn_cust, v_trn_status, v_trip_status, v_pickup_whs
        FROM service_orders so
        JOIN transport_trips tt ON tt.order_id = so.id
        WHERE so.id = NEW.transport_order_id;

        IF NOT FOUND THEN
            RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'TRANSPORT_ORDER_NOT_FOUND';
        END IF;
        IF v_lot_cust <> v_trn_cust THEN
            RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'CROSS_CUSTOMER_LINK_FORBIDDEN';
        END IF;
        IF NOT v_pickup_whs THEN
            RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'PICKUP_NOT_WAREHOUSE';
        END IF;
        IF v_trn_status IN ('CANCELLED','COMPLETED') OR v_trip_status IN ('DELIVERED','COMPLETED','CANCELLED') THEN
            RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'TRANSPORT_ORDER_NOT_ELIGIBLE';
        END IF;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER warehouse_documents_link_guard
BEFORE INSERT OR UPDATE ON warehouse_documents
FOR EACH ROW EXECUTE FUNCTION trg_whs_link_guard();

-- #18 Warehouse document line guard (BR-10, BR-12, NEG-13)
CREATE OR REPLACE FUNCTION trg_whs_line_guard()
RETURNS TRIGGER AS $$
DECLARE
    v_doc warehouse_documents%ROWTYPE;
    v_src_doc warehouse_documents%ROWTYPE;
    v_src_line warehouse_document_lines%ROWTYPE;
    v_order_status VARCHAR(16);
    v_adj_sum BIGINT;
BEGIN
    SELECT * INTO v_doc FROM warehouse_documents WHERE id = NEW.document_id;
    IF NOT FOUND OR v_doc.status <> 'DRAFT' THEN
        RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'WHS_DOC_NOT_DRAFT';
    END IF;

    IF v_doc.doc_type IN ('ADJUST_REDUCE_INBOUND','ADJUST_REVERSE_OUTBOUND') THEN
        IF NEW.source_doc_line_id IS NULL THEN
            RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'ADJUSTMENT_SOURCE_LINE_REQUIRED';
        END IF;
        SELECT * INTO v_src_line
        FROM warehouse_document_lines WHERE id = NEW.source_doc_line_id FOR UPDATE;
        SELECT * INTO v_src_doc
        FROM warehouse_documents WHERE id = v_src_line.document_id;

        IF v_src_doc.id <> v_doc.source_document_id OR v_src_doc.status <> 'POSTED' THEN
            RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'ADJUSTMENT_SOURCE_INVALID';
        END IF;
        IF (v_doc.doc_type = 'ADJUST_REDUCE_INBOUND' AND v_src_doc.doc_type <> 'INBOUND')
           OR (v_doc.doc_type = 'ADJUST_REVERSE_OUTBOUND' AND v_src_doc.doc_type <> 'OUTBOUND') THEN
            RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'ADJUSTMENT_DIRECTION_INVALID';
        END IF;

        SELECT so.status INTO v_order_status
        FROM warehouse_lots wl
        JOIN service_orders so ON so.id = wl.order_id
        WHERE wl.id = v_doc.lot_id;
        IF v_order_status <> 'IN_PROGRESS' THEN
            RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'ADJUSTMENT_REQUIRES_IN_PROGRESS';
        END IF;

        SELECT COALESCE(SUM(wdl.quantity), 0) INTO v_adj_sum
        FROM warehouse_document_lines wdl
        JOIN warehouse_documents wd ON wd.id = wdl.document_id
        WHERE wdl.source_doc_line_id = NEW.source_doc_line_id
          AND wd.status = 'POSTED';
        IF v_adj_sum + NEW.quantity > v_src_line.quantity THEN
            RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'ADJUSTMENT_EXCEEDS_SOURCE';
        END IF;
    ELSE
        IF NEW.source_doc_line_id IS NOT NULL THEN
            RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'SOURCE_LINE_ONLY_FOR_ADJUSTMENT';
        END IF;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER warehouse_document_lines_guard
BEFORE INSERT ON warehouse_document_lines
FOR EACH ROW EXECUTE FUNCTION trg_whs_line_guard();

-- #19 Warehouse document post (SECURITY DEFINER single writer for lot_lines.on_hand)
CREATE OR REPLACE FUNCTION trg_whs_post()
RETURNS TRIGGER AS $$
DECLARE
    v_lot warehouse_lots%ROWTYPE;
    v_order_status VARCHAR(16);
    v_line RECORD;
    v_line_cnt INTEGER := 0;
    v_delta INTEGER;
    v_src_line warehouse_document_lines%ROWTYPE;
    v_adj_sum BIGINT;
BEGIN
    IF NOT (OLD.status = 'DRAFT' AND NEW.status = 'POSTED') THEN
        RETURN NEW;
    END IF;

    SELECT * INTO v_lot FROM warehouse_lots WHERE id = NEW.lot_id FOR UPDATE;
    SELECT status INTO v_order_status FROM service_orders WHERE id = v_lot.order_id FOR UPDATE;
    IF v_order_status IN ('COMPLETED','CANCELLED') THEN
        RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'WHS_ORDER_CLOSED';
    END IF;

    FOR v_line IN
        SELECT wdl.*, ll.on_hand AS current_on_hand
        FROM warehouse_document_lines wdl
        JOIN lot_lines ll ON ll.id = wdl.lot_line_id
        WHERE wdl.document_id = NEW.id
        ORDER BY wdl.lot_line_id ASC
        FOR UPDATE OF ll
    LOOP
        v_line_cnt := v_line_cnt + 1;

        IF NEW.doc_type IN ('ADJUST_REDUCE_INBOUND','ADJUST_REVERSE_OUTBOUND') THEN
            SELECT * INTO v_src_line
            FROM warehouse_document_lines WHERE id = v_line.source_doc_line_id FOR UPDATE;
            SELECT COALESCE(SUM(wdl2.quantity), 0) INTO v_adj_sum
            FROM warehouse_document_lines wdl2
            JOIN warehouse_documents wd2 ON wd2.id = wdl2.document_id
            WHERE wdl2.source_doc_line_id = v_line.source_doc_line_id
              AND wd2.status = 'POSTED';
            IF v_adj_sum + v_line.quantity > v_src_line.quantity THEN
                RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'ADJUSTMENT_EXCEEDS_SOURCE';
            END IF;
        END IF;

        IF NEW.doc_type IN ('INBOUND','ADJUST_REVERSE_OUTBOUND') THEN
            v_delta := v_line.quantity;
        ELSE
            v_delta := -v_line.quantity;
        END IF;

        IF v_line.current_on_hand + v_delta < 0 THEN
            RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'STOCK_INSUFFICIENT';
        END IF;

        UPDATE lot_lines
        SET on_hand = on_hand + v_delta,
            updated_at = now()
        WHERE id = v_line.lot_line_id;
    END LOOP;

    IF v_line_cnt = 0 THEN
        RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'WHS_DOC_EMPTY';
    END IF;

    IF NEW.doc_type = 'INBOUND' AND v_lot.status = 'WAITING_RECEIPT' THEN
        UPDATE warehouse_lots
        SET status = 'IN_STORAGE',
            first_inbound_at = COALESCE(first_inbound_at, NEW.occurred_at),
            updated_at = now()
        WHERE id = v_lot.id;

        UPDATE service_orders
        SET status = 'IN_PROGRESS',
            updated_at = now()
        WHERE id = v_lot.order_id AND status = 'CONFIRMED';
    END IF;

    RETURN NEW;
END;
$$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp;

CREATE TRIGGER warehouse_documents_post
BEFORE UPDATE OF status ON warehouse_documents
FOR EACH ROW EXECUTE FUNCTION trg_whs_post();

-- #20 Warehouse lot close guard (WHS-06, NEG-15)
CREATE OR REPLACE FUNCTION trg_lot_close_guard()
RETURNS TRIGGER AS $$
BEGIN
    IF NEW.status = 'COMPLETED' AND OLD.status IS DISTINCT FROM 'COMPLETED' THEN
        IF OLD.status <> 'IN_STORAGE' THEN
            RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'LOT_CLOSE_REQUIRES_IN_STORAGE';
        END IF;
        IF NOT NEW.closed_no_more_receipts OR NEW.closed_at IS NULL OR NEW.closed_by_id IS NULL THEN
            RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'LOT_CLOSE_CONFIRMATION_REQUIRED';
        END IF;
        IF EXISTS (SELECT 1 FROM lot_lines WHERE lot_id = NEW.id AND on_hand > 0) THEN
            RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'LOT_HAS_STOCK';
        END IF;
        IF EXISTS (
            SELECT 1 FROM warehouse_documents WHERE lot_id = NEW.id AND status = 'DRAFT'
        ) THEN
            RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'LOT_HAS_DRAFT_DOCS';
        END IF;
        IF EXISTS (
            SELECT 1 FROM adjustment_requests WHERE lot_id = NEW.id AND status = 'PENDING'
        ) THEN
            RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'LOT_HAS_PENDING_ADJUSTMENTS';
        END IF;
        IF EXISTS (
            SELECT 1 FROM surcharges WHERE order_id = NEW.order_id AND status = 'PENDING'
        ) THEN
            RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'LOT_HAS_PENDING_SURCHARGES';
        END IF;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER warehouse_lots_close_guard
BEFORE UPDATE OF status ON warehouse_lots
FOR EACH ROW EXECUTE FUNCTION trg_lot_close_guard();

-- #21 Rental handover/return report guard (RNT-03/04, NEG-11)
CREATE OR REPLACE FUNCTION trg_rental_report_guard()
RETURNS TRIGGER AS $$
DECLARE
    v_rental_status VARCHAR(16);
    v_handover handover_reports%ROWTYPE;
BEGIN
    SELECT status INTO v_rental_status
    FROM rental_records WHERE id = NEW.rental_record_id FOR SHARE;
    IF NOT FOUND THEN
        RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'RENTAL_NOT_FOUND';
    END IF;

    IF NEW.report_type = 'HANDOVER' THEN
        IF v_rental_status <> 'RESERVED' THEN
            RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'RENTAL_NOT_RESERVED';
        END IF;
    ELSIF NEW.report_type = 'RETURN' THEN
        IF v_rental_status <> 'HANDED_OVER' THEN
            RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'RENTAL_NOT_HANDED_OVER';
        END IF;
        SELECT * INTO v_handover
        FROM handover_reports
        WHERE rental_record_id = NEW.rental_record_id AND report_type = 'HANDOVER';
        IF NOT FOUND THEN
            RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'HANDOVER_REPORT_MISSING';
        END IF;
        IF NEW.odometer_km < v_handover.odometer_km THEN
            RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'RETURN_ODOMETER_LOWER';
        END IF;
        IF NEW.occurred_at < v_handover.occurred_at THEN
            RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'RETURN_BEFORE_HANDOVER';
        END IF;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER handover_reports_guard
BEFORE INSERT ON handover_reports
FOR EACH ROW EXECUTE FUNCTION trg_rental_report_guard();

-- #22 Trip milestone guard (TRN-03/04, NEG-09)
CREATE OR REPLACE FUNCTION trg_trip_milestone_guard()
RETURNS TRIGGER AS $$
DECLARE
    v_trip_status VARCHAR(16);
    v_last trip_milestones%ROWTYPE;
BEGIN
    SELECT status INTO v_trip_status FROM transport_trips WHERE id = NEW.trip_id FOR SHARE;
    SELECT * INTO v_last
    FROM trip_milestones
    WHERE trip_id = NEW.trip_id
    ORDER BY id DESC LIMIT 1;

    IF v_last.id IS NOT NULL AND NEW.occurred_at < v_last.occurred_at THEN
        RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'MILESTONE_TIME_OUT_OF_ORDER';
    END IF;

    IF NEW.milestone_type = 'PICKED_UP' AND v_trip_status <> 'ASSIGNED' THEN
        RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'TRIP_NOT_ASSIGNED';
    ELSIF NEW.milestone_type = 'IN_TRANSIT' AND v_trip_status <> 'PICKED_UP' THEN
        RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'TRIP_NOT_PICKED_UP';
    ELSIF NEW.milestone_type IN ('DELIVERED','FAILED_DELIVERY') AND v_trip_status <> 'IN_TRANSIT' THEN
        RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'TRIP_NOT_IN_TRANSIT';
    ELSIF NEW.milestone_type = 'COMPLETED' AND v_trip_status <> 'DELIVERED' THEN
        RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'TRIP_NOT_DELIVERED';
    END IF;

    IF NEW.milestone_type = 'DELIVERED' THEN
        IF NEW.party_name IS NULL OR length(btrim(NEW.party_name)) = 0
           OR NEW.delivery_result IS NULL OR length(btrim(NEW.delivery_result)) = 0 THEN
            RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'DELIVERY_FIELDS_REQUIRED';
        END IF;
    END IF;

    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trip_milestones_guard
BEFORE INSERT ON trip_milestones
FOR EACH ROW EXECUTE FUNCTION trg_trip_milestone_guard();

-- #23 Deferred evidence trigger (surcharges, DELIVERED milestone, handover_reports)
CREATE OR REPLACE FUNCTION trg_require_evidence()
RETURNS TRIGGER AS $$
DECLARE
    v_has BOOLEAN := FALSE;
BEGIN
    IF TG_TABLE_NAME = 'surcharges' THEN
        SELECT EXISTS (SELECT 1 FROM attachments WHERE surcharge_id = NEW.id) INTO v_has;
    ELSIF TG_TABLE_NAME = 'trip_milestones' THEN
        IF NEW.milestone_type <> 'DELIVERED' THEN
            RETURN NEW;
        END IF;
        SELECT EXISTS (SELECT 1 FROM attachments WHERE trip_milestone_id = NEW.id) INTO v_has;
    ELSIF TG_TABLE_NAME = 'handover_reports' THEN
        SELECT EXISTS (SELECT 1 FROM attachments WHERE handover_report_id = NEW.id) INTO v_has;
    END IF;

    IF NOT v_has THEN
        RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'EVIDENCE_REQUIRED';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE CONSTRAINT TRIGGER surcharges_require_evidence
AFTER INSERT ON surcharges DEFERRABLE INITIALLY DEFERRED
FOR EACH ROW EXECUTE FUNCTION trg_require_evidence();

CREATE CONSTRAINT TRIGGER trip_milestones_require_evidence
AFTER INSERT ON trip_milestones DEFERRABLE INITIALLY DEFERRED
FOR EACH ROW EXECUTE FUNCTION trg_require_evidence();

CREATE CONSTRAINT TRIGGER handover_reports_require_evidence
AFTER INSERT ON handover_reports DEFERRABLE INITIALLY DEFERRED
FOR EACH ROW EXECUTE FUNCTION trg_require_evidence();

-- #24 Deferred CMS guard (PUB-05, NEG-23)
CREATE OR REPLACE FUNCTION trg_cms_guard()
RETURNS TRIGGER AS $$
BEGIN
    IF TG_TABLE_NAME = 'cms_pages' THEN
        IF OLD.service_type IS NOT NULL AND OLD.status = 'PUBLISHED' THEN
            IF NOT EXISTS (
                SELECT 1 FROM cms_pages WHERE service_type IS NOT NULL AND status = 'PUBLISHED'
            ) THEN
                RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'LAST_SERVICE_PAGE_PROTECTED';
            END IF;
        END IF;
    ELSIF TG_TABLE_NAME = 'company_contacts' THEN
        IF EXISTS (SELECT 1 FROM cms_pages WHERE status = 'PUBLISHED')
           AND OLD.contact_type IN ('PHONE','EMAIL')
           AND OLD.status = 'ACTIVE' THEN
            IF NOT EXISTS (
                SELECT 1 FROM company_contacts
                WHERE contact_type IN ('PHONE','EMAIL') AND status = 'ACTIVE'
            ) THEN
                RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'LAST_CONTACT_PROTECTED';
            END IF;
        END IF;
    END IF;
    RETURN NULL;
END;
$$ LANGUAGE plpgsql;

CREATE CONSTRAINT TRIGGER cms_pages_guard
AFTER UPDATE OR DELETE ON cms_pages DEFERRABLE INITIALLY DEFERRED
FOR EACH ROW EXECUTE FUNCTION trg_cms_guard();

CREATE CONSTRAINT TRIGGER company_contacts_guard
AFTER UPDATE OR DELETE ON company_contacts DEFERRABLE INITIALLY DEFERRED
FOR EACH ROW EXECUTE FUNCTION trg_cms_guard();

-- #25 Quote response guard (BR-04, SAL-05)
CREATE OR REPLACE FUNCTION trg_quote_response_before()
RETURNS TRIGGER AS $$
DECLARE
    v_q quotes%ROWTYPE;
BEGIN
    SELECT * INTO v_q FROM quotes WHERE id = NEW.quote_id FOR SHARE;
    IF NOT FOUND OR v_q.status <> 'SENT' THEN
        RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'QUOTE_NOT_SENT';
    END IF;
    IF fn_local_today() > v_q.valid_until THEN
        RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'QUOTE_EXPIRED';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER quote_responses_before_guard
BEFORE INSERT ON quote_responses
FOR EACH ROW EXECUTE FUNCTION trg_quote_response_before();

CREATE OR REPLACE FUNCTION trg_quote_response_after()
RETURNS TRIGGER AS $$
DECLARE
    v_status VARCHAR(16);
BEGIN
    SELECT status INTO v_status FROM quotes WHERE id = NEW.quote_id;
    IF v_status IS DISTINCT FROM NEW.outcome THEN
        RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'QUOTE_RESPONSE_STATUS_MISMATCH';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE CONSTRAINT TRIGGER quote_responses_after_guard
AFTER INSERT ON quote_responses DEFERRABLE INITIALLY DEFERRED
FOR EACH ROW EXECUTE FUNCTION trg_quote_response_after();

-- #26 Deferred WEBSITE warehouse lines guard (PUB-02)
CREATE OR REPLACE FUNCTION trg_request_whs_lines()
RETURNS TRIGGER AS $$
BEGIN
    IF NEW.source = 'WEBSITE' THEN
        IF NOT EXISTS (SELECT 1 FROM request_warehouse_lines WHERE request_id = NEW.request_id) THEN
            RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'WAREHOUSE_LINES_REQUIRED';
        END IF;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE CONSTRAINT TRIGGER req_whs_details_lines_guard
AFTER INSERT OR UPDATE ON request_warehouse_details DEFERRABLE INITIALLY DEFERRED
FOR EACH ROW EXECUTE FUNCTION trg_request_whs_lines();

-- #27 Decision role guard (SAL-08, SAL-09, WHS-05, BR-12)
CREATE OR REPLACE FUNCTION trg_decision_role_guard()
RETURNS TRIGGER AS $$
BEGIN
    IF TG_TABLE_NAME = 'surcharges' THEN
        IF NEW.decided_by_id IS NOT NULL AND NOT fn_user_has_role(NEW.decided_by_id, 'MGR') THEN
            RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'FORBIDDEN_ROLE';
        END IF;
    ELSIF TG_TABLE_NAME = 'adjustment_requests' THEN
        IF TG_OP = 'INSERT' AND NOT fn_user_has_role(NEW.requested_by_id, 'WHS') THEN
            RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'FORBIDDEN_ROLE';
        END IF;
        IF NEW.decided_by_id IS NOT NULL AND NOT fn_user_has_role(NEW.decided_by_id, 'MGR') THEN
            RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'FORBIDDEN_ROLE';
        END IF;
    ELSIF TG_TABLE_NAME = 'cancel_requests' THEN
        IF TG_OP = 'INSERT'
           AND NOT fn_user_has_role(NEW.requested_by_id, 'SAL')
           AND NOT fn_user_has_role(NEW.requested_by_id, 'MGR') THEN
            RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'FORBIDDEN_ROLE';
        END IF;
        IF NEW.decided_by_id IS NOT NULL AND NOT fn_user_has_role(NEW.decided_by_id, 'MGR') THEN
            RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'FORBIDDEN_ROLE';
        END IF;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER surcharges_role_guard
BEFORE INSERT OR UPDATE ON surcharges
FOR EACH ROW EXECUTE FUNCTION trg_decision_role_guard();

CREATE TRIGGER adjustment_requests_role_guard
BEFORE INSERT OR UPDATE ON adjustment_requests
FOR EACH ROW EXECUTE FUNCTION trg_decision_role_guard();

CREATE TRIGGER cancel_requests_role_guard
BEFORE INSERT OR UPDATE ON cancel_requests
FOR EACH ROW EXECUTE FUNCTION trg_decision_role_guard();

-- #28 Deferred last active ADM guard (ADM-02, NEG-22)
CREATE OR REPLACE FUNCTION trg_last_admin_guard()
RETURNS TRIGGER AS $$
BEGIN
    IF EXISTS (SELECT 1 FROM users) AND EXISTS (
        SELECT 1 FROM user_roles ur JOIN roles r ON r.id = ur.role_id WHERE r.code = 'ADM'
    ) THEN
        NULL;
    END IF;
    IF NOT EXISTS (
        SELECT 1
        FROM user_roles ur
        JOIN roles r ON r.id = ur.role_id
        JOIN users u ON u.id = ur.user_id
        WHERE r.code = 'ADM' AND u.status = 'ACTIVE'
    ) THEN
        RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'LAST_ADMIN_PROTECTED';
    END IF;
    RETURN NULL;
END;
$$ LANGUAGE plpgsql;

CREATE CONSTRAINT TRIGGER users_last_admin_guard
AFTER UPDATE OF status ON users DEFERRABLE INITIALLY DEFERRED
FOR EACH ROW
WHEN (NEW.status = 'LOCKED')
EXECUTE FUNCTION trg_last_admin_guard();

CREATE CONSTRAINT TRIGGER user_roles_last_admin_guard
AFTER DELETE ON user_roles DEFERRABLE INITIALLY DEFERRED
FOR EACH ROW EXECUTE FUNCTION trg_last_admin_guard();

-- #29 Order due_date history + outbox event (PAY-04)
CREATE OR REPLACE FUNCTION trg_due_date_history()
RETURNS TRIGGER AS $$
DECLARE
    v_reason TEXT;
    v_actor_id BIGINT;
BEGIN
    IF NEW.due_date IS NOT DISTINCT FROM OLD.due_date THEN
        RETURN NEW;
    END IF;
    IF OLD.status = 'CANCELLED' THEN
        RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'DUE_DATE_ORDER_CANCELLED';
    END IF;
    v_reason := fn_app_change_reason();
    IF v_reason IS NULL THEN
        RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'REASON_REQUIRED';
    END IF;
    v_actor_id := COALESCE(fn_app_actor_id(), NEW.confirmed_by_id);

    INSERT INTO order_due_date_history (order_id, old_due_date, new_due_date, reason, changed_by_id, changed_at)
    VALUES (NEW.id, OLD.due_date, NEW.due_date, v_reason, v_actor_id, now());

    INSERT INTO outbox_events (
        event_type, aggregate_type, aggregate_id, aggregate_code,
        correlation_id, event_version, occurred_at, actor_type, actor_user_id, payload
    ) VALUES (
        'order.due_date_changed', 'service_order', NEW.id, NEW.code,
        fn_app_correlation_id(), 1, now(), fn_app_actor_type(), fn_app_actor_id(),
        jsonb_build_object('old_due_date', OLD.due_date, 'new_due_date', NEW.due_date)
    );
    RETURN NEW;
END;
$$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp;

CREATE TRIGGER service_orders_due_date_history
BEFORE UPDATE OF due_date ON service_orders
FOR EACH ROW EXECUTE FUNCTION trg_due_date_history();

-- #30 Deferred operational status coherence (SRS 4.2)
CREATE OR REPLACE FUNCTION trg_ops_status_coherence()
RETURNS TRIGGER AS $$
DECLARE
    v_order_id BIGINT;
    v_order_status VARCHAR(16);
    v_service_type VARCHAR(16);
    v_ops_status VARCHAR(16);
BEGIN
    IF TG_TABLE_NAME = 'service_orders' THEN
        v_order_id := NEW.id;
    ELSE
        v_order_id := NEW.order_id;
    END IF;

    SELECT status, service_type INTO v_order_status, v_service_type
    FROM service_orders WHERE id = v_order_id;
    IF NOT FOUND THEN
        RETURN NULL;
    END IF;

    IF v_service_type = 'TRANSPORT' THEN
        SELECT status INTO v_ops_status FROM transport_trips WHERE order_id = v_order_id;
        IF v_ops_status IS NULL THEN
            RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'OPS_RECORD_MISSING';
        END IF;
        IF NOT (
            (v_order_status = 'CONFIRMED' AND v_ops_status IN ('UNASSIGNED','ASSIGNED'))
            OR (v_order_status = 'IN_PROGRESS' AND v_ops_status IN ('PICKED_UP','IN_TRANSIT','DELIVERED'))
            OR (v_order_status = 'COMPLETED' AND v_ops_status = 'COMPLETED')
            OR (v_order_status = 'CANCELLED' AND v_ops_status = 'CANCELLED')
        ) THEN
            RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'OPS_STATUS_COHERENCE_VIOLATION';
        END IF;
    ELSIF v_service_type = 'RENTAL' THEN
        SELECT status INTO v_ops_status FROM rental_records WHERE order_id = v_order_id;
        IF v_ops_status IS NULL THEN
            RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'OPS_RECORD_MISSING';
        END IF;
        IF NOT (
            (v_order_status = 'CONFIRMED' AND v_ops_status IN ('UNASSIGNED','RESERVED'))
            OR (v_order_status = 'IN_PROGRESS' AND v_ops_status IN ('HANDED_OVER','RETURNED'))
            OR (v_order_status = 'COMPLETED' AND v_ops_status = 'COMPLETED')
            OR (v_order_status = 'CANCELLED' AND v_ops_status = 'CANCELLED')
        ) THEN
            RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'OPS_STATUS_COHERENCE_VIOLATION';
        END IF;
    ELSE
        SELECT status INTO v_ops_status FROM warehouse_lots WHERE order_id = v_order_id;
        IF v_ops_status IS NULL THEN
            RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'OPS_RECORD_MISSING';
        END IF;
        IF NOT (
            (v_order_status = 'CONFIRMED' AND v_ops_status = 'WAITING_RECEIPT')
            OR (v_order_status = 'IN_PROGRESS' AND v_ops_status = 'IN_STORAGE')
            OR (v_order_status = 'COMPLETED' AND v_ops_status = 'COMPLETED')
            OR (v_order_status = 'CANCELLED' AND v_ops_status = 'CANCELLED')
        ) THEN
            RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'OPS_STATUS_COHERENCE_VIOLATION';
        END IF;
    END IF;
    RETURN NULL;
END;
$$ LANGUAGE plpgsql;

CREATE CONSTRAINT TRIGGER service_orders_ops_coherence
AFTER INSERT OR UPDATE OF status ON service_orders DEFERRABLE INITIALLY DEFERRED
FOR EACH ROW EXECUTE FUNCTION trg_ops_status_coherence();

CREATE CONSTRAINT TRIGGER transport_trips_ops_coherence
AFTER INSERT OR UPDATE OF status ON transport_trips DEFERRABLE INITIALLY DEFERRED
FOR EACH ROW EXECUTE FUNCTION trg_ops_status_coherence();

CREATE CONSTRAINT TRIGGER rental_records_ops_coherence
AFTER INSERT OR UPDATE OF status ON rental_records DEFERRABLE INITIALLY DEFERRED
FOR EACH ROW EXECUTE FUNCTION trg_ops_status_coherence();

CREATE CONSTRAINT TRIGGER warehouse_lots_ops_coherence
AFTER INSERT OR UPDATE OF status ON warehouse_lots DEFERRABLE INITIALLY DEFERRED
FOR EACH ROW EXECUTE FUNCTION trg_ops_status_coherence();

-- #31 Generic status-change outbox event trigger (Stage 2 hook H-04)
CREATE OR REPLACE FUNCTION trg_emit_status_event()
RETURNS TRIGGER AS $$
DECLARE
    v_agg_type TEXT;
    v_code VARCHAR(32) := NULL;
BEGIN
    IF NEW.status IS NOT DISTINCT FROM OLD.status THEN
        RETURN NEW;
    END IF;

    v_agg_type := CASE TG_TABLE_NAME
        WHEN 'service_requests' THEN 'request'
        WHEN 'quotes' THEN 'quote'
        WHEN 'service_orders' THEN 'order'
        WHEN 'surcharges' THEN 'surcharge'
        WHEN 'cancel_requests' THEN 'cancel_request'
        WHEN 'payments' THEN 'payment'
        WHEN 'transport_trips' THEN 'trip'
        WHEN 'incidents' THEN 'incident'
        WHEN 'rental_records' THEN 'rental'
        WHEN 'warehouse_lots' THEN 'lot'
        WHEN 'warehouse_documents' THEN 'document'
        WHEN 'adjustment_requests' THEN 'adjustment'
        WHEN 'resource_bookings' THEN 'booking'
        ELSE TG_TABLE_NAME
    END;

    IF TG_TABLE_NAME IN (
        'service_requests','quotes','service_orders','surcharges','payments',
        'transport_trips','rental_records','warehouse_lots','warehouse_documents','adjustment_requests'
    ) THEN
        v_code := (to_jsonb(NEW) ->> 'code');
    END IF;

    INSERT INTO outbox_events (
        event_type, aggregate_type, aggregate_id, aggregate_code,
        correlation_id, event_version, occurred_at, actor_type, actor_user_id, payload
    ) VALUES (
        v_agg_type || '.status_changed',
        v_agg_type,
        NEW.id,
        v_code,
        fn_app_correlation_id(),
        1,
        now(),
        fn_app_actor_type(),
        fn_app_actor_id(),
        jsonb_build_object('from', OLD.status, 'to', NEW.status)
    );
    RETURN NEW;
END;
$$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp;

DO $$
DECLARE
    t TEXT;
BEGIN
    FOREACH t IN ARRAY ARRAY[
        'service_requests','quotes','service_orders','surcharges','cancel_requests',
        'payments','transport_trips','incidents','rental_records',
        'warehouse_lots','warehouse_documents','adjustment_requests','resource_bookings'
    ]
    LOOP
        EXECUTE format('DROP TRIGGER IF EXISTS %I_emit_status_event ON %I;', t, t);
        EXECUTE format(
            'CREATE TRIGGER %I_emit_status_event AFTER UPDATE OF status ON %I FOR EACH ROW EXECUTE FUNCTION trg_emit_status_event();',
            t, t
        );
    END LOOP;
END $$;

-- #32 Service credential guard (Stage 2 hook H-01)
CREATE OR REPLACE FUNCTION trg_service_credential_guard()
RETURNS TRIGGER AS $$
DECLARE
    v_user users%ROWTYPE;
BEGIN
    SELECT * INTO v_user FROM users WHERE id = NEW.user_id;
    IF NOT FOUND OR v_user.actor_type <> 'SERVICE' OR v_user.status <> 'ACTIVE' THEN
        RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'CREDENTIAL_OWNER_INVALID';
    END IF;

    IF TG_OP = 'INSERT' THEN
        IF NEW.expires_at <= now() THEN
            RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'CREDENTIAL_ALREADY_EXPIRED';
        END IF;
        IF NEW.status <> 'ACTIVE' THEN
            RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'CREDENTIAL_MUST_START_ACTIVE';
        END IF;
    ELSE
        IF OLD.status = 'REVOKED' THEN
            RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'CREDENTIAL_REVOKED_TERMINAL';
        END IF;
        IF NEW.user_id IS DISTINCT FROM OLD.user_id
           OR NEW.name IS DISTINCT FROM OLD.name
           OR NEW.key_hash IS DISTINCT FROM OLD.key_hash
           OR NEW.scopes IS DISTINCT FROM OLD.scopes
           OR NEW.expires_at IS DISTINCT FROM OLD.expires_at THEN
            RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'CREDENTIAL_IMMUTABLE';
        END IF;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER service_credentials_guard
BEFORE INSERT OR UPDATE ON service_credentials
FOR EACH ROW EXECUTE FUNCTION trg_service_credential_guard();
