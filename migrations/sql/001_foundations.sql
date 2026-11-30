-- G0 Foundations: extensions, domain, native sequences, context helpers, base triggers

CREATE EXTENSION IF NOT EXISTS btree_gist;
CREATE EXTENSION IF NOT EXISTS pg_trgm;

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'service_type_t') THEN
        CREATE DOMAIN service_type_t AS VARCHAR(16)
            CHECK (VALUE IN ('TRANSPORT', 'RENTAL', 'WAREHOUSE'));
    END IF;
END $$;

CREATE SEQUENCE IF NOT EXISTS seq_cus START WITH 1 INCREMENT BY 1;
CREATE SEQUENCE IF NOT EXISTS seq_req START WITH 1 INCREMENT BY 1;
CREATE SEQUENCE IF NOT EXISTS seq_qte START WITH 1 INCREMENT BY 1;
CREATE SEQUENCE IF NOT EXISTS seq_ord START WITH 1 INCREMENT BY 1;
CREATE SEQUENCE IF NOT EXISTS seq_trp START WITH 1 INCREMENT BY 1;
CREATE SEQUENCE IF NOT EXISTS seq_rnt START WITH 1 INCREMENT BY 1;
CREATE SEQUENCE IF NOT EXISTS seq_lot START WITH 1 INCREMENT BY 1;
CREATE SEQUENCE IF NOT EXISTS seq_doc START WITH 1 INCREMENT BY 1;
CREATE SEQUENCE IF NOT EXISTS seq_pay START WITH 1 INCREMENT BY 1;
CREATE SEQUENCE IF NOT EXISTS seq_sur START WITH 1 INCREMENT BY 1;
CREATE SEQUENCE IF NOT EXISTS seq_adj START WITH 1 INCREMENT BY 1;
CREATE SEQUENCE IF NOT EXISTS seq_veh START WITH 1 INCREMENT BY 1;
CREATE SEQUENCE IF NOT EXISTS seq_drv START WITH 1 INCREMENT BY 1;

CREATE OR REPLACE FUNCTION fn_next_code(p_prefix TEXT)
RETURNS VARCHAR(32) AS $$
DECLARE
    v_prefix TEXT := upper(btrim(p_prefix));
    v_seq_name TEXT;
    v_val BIGINT;
BEGIN
    v_seq_name := CASE v_prefix
        WHEN 'CUS' THEN 'seq_cus'
        WHEN 'REQ' THEN 'seq_req'
        WHEN 'QTE' THEN 'seq_qte'
        WHEN 'ORD' THEN 'seq_ord'
        WHEN 'TRP' THEN 'seq_trp'
        WHEN 'RNT' THEN 'seq_rnt'
        WHEN 'LOT' THEN 'seq_lot'
        WHEN 'DOC' THEN 'seq_doc'
        WHEN 'PAY' THEN 'seq_pay'
        WHEN 'SUR' THEN 'seq_sur'
        WHEN 'ADJ' THEN 'seq_adj'
        WHEN 'VEH' THEN 'seq_veh'
        WHEN 'DRV' THEN 'seq_drv'
        ELSE NULL
    END;
    IF v_seq_name IS NULL THEN
        RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'INVALID_CODE_PREFIX';
    END IF;
    EXECUTE format('SELECT nextval(%L)', v_seq_name) INTO v_val;
    RETURN v_prefix || '-' || lpad(v_val::TEXT, 6, '0');
END;
$$ LANGUAGE plpgsql VOLATILE;

CREATE OR REPLACE FUNCTION fn_local_today()
RETURNS DATE AS $$
DECLARE
    v_override TEXT := NULLIF(btrim(current_setting('app.today_override', true)), '');
BEGIN
    IF v_override IS NOT NULL THEN
        RETURN v_override::DATE;
    END IF;
    RETURN (now() AT TIME ZONE 'Asia/Ho_Chi_Minh')::DATE;
END;
$$ LANGUAGE plpgsql STABLE;

CREATE OR REPLACE FUNCTION fn_app_actor_id()
RETURNS BIGINT AS $$
DECLARE
    v_raw TEXT := NULLIF(btrim(current_setting('app.actor_id', true)), '');
BEGIN
    IF v_raw IS NULL THEN
        RETURN NULL;
    END IF;
    RETURN v_raw::BIGINT;
END;
$$ LANGUAGE plpgsql STABLE;

CREATE OR REPLACE FUNCTION fn_app_actor_type()
RETURNS VARCHAR(16) AS $$
DECLARE
    v_raw TEXT := NULLIF(btrim(current_setting('app.actor_type', true)), '');
BEGIN
    IF v_raw IS NULL THEN
        RETURN 'SYSTEM';
    END IF;
    RETURN v_raw;
END;
$$ LANGUAGE plpgsql STABLE;

CREATE OR REPLACE FUNCTION fn_app_correlation_id()
RETURNS UUID AS $$
DECLARE
    v_raw TEXT := NULLIF(btrim(current_setting('app.correlation_id', true)), '');
BEGIN
    IF v_raw IS NULL THEN
        RETURN '00000000-0000-0000-0000-000000000000'::UUID;
    END IF;
    RETURN v_raw::UUID;
EXCEPTION WHEN invalid_text_representation THEN
    RETURN '00000000-0000-0000-0000-000000000000'::UUID;
END;
$$ LANGUAGE plpgsql STABLE;

CREATE OR REPLACE FUNCTION fn_app_change_reason()
RETURNS TEXT AS $$
BEGIN
    RETURN NULLIF(btrim(current_setting('app.change_reason', true)), '');
END;
$$ LANGUAGE plpgsql STABLE;

CREATE OR REPLACE FUNCTION trg_immutable_code()
RETURNS TRIGGER AS $$
BEGIN
    IF NEW.code IS DISTINCT FROM OLD.code THEN
        RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'CODE_IMMUTABLE';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE OR REPLACE FUNCTION trg_append_only()
RETURNS TRIGGER AS $$
BEGIN
    RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'APPEND_ONLY_VIOLATION';
END;
$$ LANGUAGE plpgsql;

REVOKE ALL ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO app_rw, app_ro_analytics;
