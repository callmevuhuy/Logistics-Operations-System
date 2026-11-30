-- G9 Helper Functions: role lookup and request completeness (D-17)

CREATE OR REPLACE FUNCTION fn_user_has_role(p_user_id BIGINT, p_role_code TEXT)
RETURNS BOOLEAN AS $$
BEGIN
    IF p_user_id IS NULL THEN
        RETURN FALSE;
    END IF;
    RETURN EXISTS (
        SELECT 1
        FROM users u
        JOIN user_roles ur ON ur.user_id = u.id
        JOIN roles r ON r.id = ur.role_id
        WHERE u.id = p_user_id
          AND u.status = 'ACTIVE'
          AND r.code = p_role_code
    );
END;
$$ LANGUAGE plpgsql STABLE;

CREATE OR REPLACE FUNCTION fn_request_missing_fields(p_request_id BIGINT)
RETURNS TEXT[] AS $$
DECLARE
    v_req service_requests%ROWTYPE;
    v_missing TEXT[] := '{}';
    v_trn request_transport_details%ROWTYPE;
    v_rnt request_rental_details%ROWTYPE;
    v_whs request_warehouse_details%ROWTYPE;
    v_line_count INTEGER := 0;
BEGIN
    SELECT * INTO v_req FROM service_requests WHERE id = p_request_id;
    IF NOT FOUND THEN
        RETURN ARRAY['request_not_found'];
    END IF;

    IF v_req.customer_id IS NULL THEN
        v_missing := array_append(v_missing, 'customer_id');
    END IF;

    IF v_req.service_type = 'TRANSPORT' THEN
        SELECT * INTO v_trn FROM request_transport_details WHERE request_id = p_request_id;
        IF NOT FOUND THEN
            v_missing := v_missing || ARRAY[
                'pickup_location', 'delivery_location', 'cargo_description',
                'estimated_weight_kg', 'expected_pickup_at'
            ];
        ELSE
            IF v_trn.pickup_location IS NULL OR length(btrim(v_trn.pickup_location)) = 0 THEN
                v_missing := array_append(v_missing, 'pickup_location');
            END IF;
            IF v_trn.delivery_location IS NULL OR length(btrim(v_trn.delivery_location)) = 0 THEN
                v_missing := array_append(v_missing, 'delivery_location');
            END IF;
            IF v_trn.cargo_description IS NULL OR length(btrim(v_trn.cargo_description)) = 0 THEN
                v_missing := array_append(v_missing, 'cargo_description');
            END IF;
            IF v_trn.estimated_weight_kg IS NULL THEN
                v_missing := array_append(v_missing, 'estimated_weight_kg');
            END IF;
            IF v_trn.expected_pickup_at IS NULL THEN
                v_missing := array_append(v_missing, 'expected_pickup_at');
            END IF;
        END IF;

    ELSIF v_req.service_type = 'RENTAL' THEN
        SELECT * INTO v_rnt FROM request_rental_details WHERE request_id = p_request_id;
        IF NOT FOUND THEN
            v_missing := v_missing || ARRAY[
                'vehicle_type_or_capacity', 'expected_start_at', 'expected_end_at', 'usage_purpose'
            ];
        ELSE
            IF v_rnt.desired_vehicle_type_id IS NULL AND v_rnt.desired_capacity_kg IS NULL THEN
                v_missing := array_append(v_missing, 'vehicle_type_or_capacity');
            END IF;
            IF v_rnt.expected_start_at IS NULL THEN
                v_missing := array_append(v_missing, 'expected_start_at');
            END IF;
            IF v_rnt.expected_end_at IS NULL THEN
                v_missing := array_append(v_missing, 'expected_end_at');
            END IF;
            IF v_rnt.usage_purpose IS NULL OR length(btrim(v_rnt.usage_purpose)) = 0 THEN
                v_missing := array_append(v_missing, 'usage_purpose');
            END IF;
        END IF;

    ELSIF v_req.service_type = 'WAREHOUSE' THEN
        SELECT * INTO v_whs FROM request_warehouse_details WHERE request_id = p_request_id;
        IF NOT FOUND THEN
            v_missing := v_missing || ARRAY[
                'cargo_summary', 'expected_inbound_at', 'warehouse_lines'
            ];
        ELSE
            IF v_whs.cargo_summary IS NULL OR length(btrim(v_whs.cargo_summary)) = 0 THEN
                v_missing := array_append(v_missing, 'cargo_summary');
            END IF;
            IF v_whs.expected_inbound_at IS NULL THEN
                v_missing := array_append(v_missing, 'expected_inbound_at');
            END IF;
            SELECT count(*) INTO v_line_count
            FROM request_warehouse_lines WHERE request_id = p_request_id;
            IF v_line_count = 0 THEN
                v_missing := array_append(v_missing, 'warehouse_lines');
            END IF;
        END IF;
    END IF;

    RETURN v_missing;
END;
$$ LANGUAGE plpgsql STABLE;
