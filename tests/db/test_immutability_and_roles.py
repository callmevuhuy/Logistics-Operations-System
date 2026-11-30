"""DB tests DB-01, DB-02, DB-27, DB-28, DB-29, DB-31, DB-32, DB-33, DB-35 (as app_rw)."""

import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.core.errors import ValidationAppError
from app.core.idempotency import run_idempotent
from tests.db.conftest import create_confirmed_order, seed_users_and_catalogs

pytestmark = pytest.mark.db


def test_db01_immutable_code(rw_session: Session) -> None:
    ids = seed_users_and_catalogs(rw_session)
    with pytest.raises(DBAPIError, match="CODE_IMMUTABLE"):
        rw_session.execute(
            text("UPDATE customers SET code = 'CUS-999999' WHERE id = :cid"),
            {"cid": ids["customer"]},
        )
    rw_session.rollback()


def test_db02_append_only_tables(rw_session: Session, owner_engine: Engine) -> None:
    ids = seed_users_and_catalogs(rw_session)
    ctx = create_confirmed_order(rw_session, ids)

    cid = str(uuid.uuid4())
    # audit_log
    aid = rw_session.execute(
        text(
            "INSERT INTO audit_log (correlation_id, actor_user_id, actor_type, object_type, object_id, action) "
            "VALUES (:cid, :adm, 'HUMAN', 'TEST', 1, 'CREATE') RETURNING id"
        ),
        {"cid": cid, "adm": ids["ADM"]},
    ).scalar_one()
    # communication_logs
    clid = rw_session.execute(
        text(
            "INSERT INTO communication_logs (request_id, channel, summary, occurred_at, created_by_id) "
            "VALUES (:rid, 'PHONE', 'Goi xac nhan', now(), :sal) RETURNING id"
        ),
        {"rid": ctx["request_id"], "sal": ids["SAL"]},
    ).scalar_one()
    # request_clarifications
    rcid = rw_session.execute(
        text(
            "INSERT INTO request_clarifications (request_id, field_name, clarified_value, recorded_by_id) "
            "VALUES (:rid, 'notes', 'Lam ro', :sal) RETURNING id"
        ),
        {"rid": ctx["request_id"], "sal": ids["SAL"]},
    ).scalar_one()
    # outbox_events
    oid = rw_session.execute(
        text(
            "INSERT INTO outbox_events (event_type, aggregate_type, aggregate_id, correlation_id, occurred_at, actor_type, payload) "
            "VALUES ('request.created', 'request', :rid, :cid, now(), 'HUMAN', '{}'::jsonb) RETURNING id"
        ),
        {"rid": ctx["request_id"], "cid": cid},
    ).scalar_one()
    # cms_page + revision
    pid = rw_session.execute(
        text(
            "INSERT INTO cms_pages (slug, page_type, title, body_html, status, created_by_id, updated_by_id) "
            "VALUES ('about', 'ABOUT', 'Gioi thieu', '<p>Hi</p>', 'DRAFT', :adm, :adm) RETURNING id"
        ),
        {"adm": ids["ADM"]},
    ).scalar_one()
    revid = rw_session.execute(
        text(
            "INSERT INTO cms_page_revisions (cms_page_id, version_no, title, body_html, status, changed_by_id) "
            "VALUES (:pid, 1, 'Gioi thieu', '<p>Hi</p>', 'DRAFT', :adm) RETURNING id"
        ),
        {"pid": pid, "adm": ids["ADM"]},
    ).scalar_one()
    # attachments
    attid = rw_session.execute(
        text(
            "INSERT INTO attachments (quote_response_id, original_filename, storage_key, mime_type, size_bytes, sha256, uploaded_by_id) "
            "SELECT id, 'proof.pdf', 'k1', 'application/pdf', 100, repeat('a',64), :sal FROM quote_responses WHERE quote_id = :qid RETURNING id"
        ),
        {"sal": ids["SAL"], "qid": ctx["quote_id"]},
    ).scalar_one()
    # trip_milestone (trip must be ASSIGNED first)
    veh_id = rw_session.execute(
        text(
            "INSERT INTO vehicles (plate_raw, plate_normalized, vehicle_type_id, capacity_kg, status, created_by_id, updated_by_id) "
            "VALUES ('51C-111.11', '51C11111', :vt, 2000, 'ACTIVE', :dsp, :dsp) RETURNING id"
        ),
        {"vt": ids["vehicle_type"], "dsp": ids["DSP"]},
    ).scalar_one()
    drv_id = rw_session.execute(
        text(
            "INSERT INTO drivers (name, phone_raw, phone_normalized, status, created_by_id, updated_by_id) "
            "VALUES ('TX1', '0903334444', '0903334444', 'ACTIVE', :dsp, :dsp) RETURNING id"
        ),
        {"dsp": ids["DSP"]},
    ).scalar_one()
    rw_session.execute(
        text(
            "INSERT INTO resource_bookings (vehicle_id, driver_id, transport_trip_id, start_at, end_at, status, created_by_id) "
            "VALUES (:v, :d, :tid, now(), now() + interval '4 hours', 'HELD', :dsp)"
        ),
        {"v": veh_id, "d": drv_id, "tid": ctx["ops_id"], "dsp": ids["DSP"]},
    )
    rw_session.execute(
        text("UPDATE transport_trips SET status = 'ASSIGNED' WHERE id = :tid"),
        {"tid": ctx["ops_id"]},
    )
    tmid = rw_session.execute(
        text(
            "INSERT INTO trip_milestones (trip_id, milestone_type, occurred_at, recorded_by_id) "
            "VALUES (:tid, 'PICKED_UP', now(), :dsp) RETURNING id"
        ),
        {"tid": ctx["ops_id"], "dsp": ids["DSP"]},
    ).scalar_one()
    rw_session.commit()

    # Verify UPDATE/DELETE blocked on append-only tables (first by app_rw grants, second by triggers)
    for tbl, pk in (
        ("audit_log", aid),
        ("communication_logs", clid),
        ("request_clarifications", rcid),
        ("outbox_events", oid),
        ("cms_page_revisions", revid),
        ("attachments", attid),
        ("trip_milestones", tmid),
    ):
        with pytest.raises(DBAPIError, match="permission denied"):
            rw_session.execute(text(f"DELETE FROM {tbl} WHERE id = :id"), {"id": pk})
        rw_session.rollback()

        with owner_engine.connect() as oconn:
            with pytest.raises(DBAPIError, match="APPEND_ONLY_VIOLATION"):
                oconn.execute(text(f"DELETE FROM {tbl} WHERE id = :id"), {"id": pk})
            oconn.rollback()

    with pytest.raises(DBAPIError, match="permission denied"):
        rw_session.execute(
            text("UPDATE quote_responses SET summary = 'hacked' WHERE quote_id = :qid"),
            {"qid": ctx["quote_id"]},
        )
    rw_session.rollback()

    with owner_engine.connect() as oconn:
        with pytest.raises(DBAPIError, match="APPEND_ONLY_VIOLATION"):
            oconn.execute(
                text("UPDATE quote_responses SET summary = 'hacked' WHERE quote_id = :qid"),
                {"qid": ctx["quote_id"]},
            )
        oconn.rollback()


def test_db27_immutable_intake(rw_session: Session) -> None:
    ids = seed_users_and_catalogs(rw_session)
    ctx = create_confirmed_order(rw_session, ids)
    with pytest.raises(DBAPIError, match="INTAKE_IMMUTABLE"):
        rw_session.execute(
            text("UPDATE service_requests SET initial_notes = 'changed' WHERE id = :rid"),
            {"rid": ctx["request_id"]},
        )
    rw_session.rollback()

    with pytest.raises(DBAPIError, match="INTAKE_PAYLOAD_IMMUTABLE"):
        rw_session.execute(
            text(
                "UPDATE request_transport_details SET initial_payload = jsonb_build_object('x', 1) "
                "WHERE request_id = :rid"
            ),
            {"rid": ctx["request_id"]},
        )
    rw_session.rollback()


def test_db28_last_admin_guard(rw_session: Session) -> None:
    ids = seed_users_and_catalogs(rw_session)
    with pytest.raises(DBAPIError, match="LAST_ADMIN_PROTECTED"):
        rw_session.execute(
            text("UPDATE users SET status = 'LOCKED' WHERE id = :adm"),
            {"adm": ids["ADM"]},
        )
        rw_session.commit()
    rw_session.rollback()

    with pytest.raises(DBAPIError, match="LAST_ADMIN_PROTECTED"):
        rw_session.execute(
            text("DELETE FROM user_roles WHERE user_id = :adm"),
            {"adm": ids["ADM"]},
        )
        rw_session.commit()
    rw_session.rollback()


def test_db29_cms_guard(rw_session: Session) -> None:
    ids = seed_users_and_catalogs(rw_session)
    rw_session.execute(
        text(
            "INSERT INTO cms_pages (slug, page_type, service_type, title, body_html, status, published_at, created_by_id, updated_by_id) "
            "VALUES ('svc-trn', 'SERVICE_TRANSPORT', 'TRANSPORT', 'Van tai', '<p>OK</p>', 'PUBLISHED', now(), :adm, :adm)"
        ),
        {"adm": ids["ADM"]},
    )
    cid = rw_session.execute(
        text(
            "INSERT INTO company_contacts (contact_type, label, value, status, created_by_id, updated_by_id) "
            "VALUES ('PHONE', 'Hotline', '0909000111', 'ACTIVE', :adm, :adm) RETURNING id"
        ),
        {"adm": ids["ADM"]},
    ).scalar_one()
    rw_session.commit()

    with pytest.raises(DBAPIError, match="LAST_SERVICE_PAGE_PROTECTED"):
        rw_session.execute(text("UPDATE cms_pages SET status = 'HIDDEN' WHERE slug = 'svc-trn'"))
        rw_session.commit()
    rw_session.rollback()

    with pytest.raises(DBAPIError, match="LAST_CONTACT_PROTECTED"):
        rw_session.execute(
            text("UPDATE company_contacts SET status = 'INACTIVE' WHERE id = :cid"),
            {"cid": cid},
        )
        rw_session.commit()
    rw_session.rollback()


def test_db31_idempotency_actor_scope_and_no_raw_token(rw_session: Session) -> None:
    raw_tok = "super-secret-public-token-123456"
    s1, b1, sec1, rep1 = run_idempotent(
        rw_session,
        scope="PUB_SUBMIT",
        idempotency_key="k-1",
        actor_key="ip:hash1",
        request_payload={"phone": "0901234567"},
        fn=lambda: (201, {"request_code": "REQ-000001"}, raw_tok),
    )
    rw_session.commit()
    assert not rep1 and s1 == 201 and sec1 == raw_tok

    # Verify raw token is NOT in response_body in DB
    stored = rw_session.execute(
        text("SELECT response_body::text FROM idempotency_records WHERE idempotency_key = 'k-1'")
    ).scalar_one()
    assert raw_tok not in stored

    # Different actor with same key executes independently
    s2, b2, sec2, rep2 = run_idempotent(
        rw_session,
        scope="PUB_SUBMIT",
        idempotency_key="k-1",
        actor_key="ip:hash2",
        request_payload={"phone": "0909999999"},
        fn=lambda: (201, {"request_code": "REQ-000002"}, "other-tok"),
    )
    assert not rep2 and b2["request_code"] == "REQ-000002"

    # Same actor + key + different payload -> IDEMPOTENCY_KEY_REUSED
    with pytest.raises(ValidationAppError) as exc_info:
        run_idempotent(
            rw_session,
            scope="PUB_SUBMIT",
            idempotency_key="k-1",
            actor_key="ip:hash1",
            request_payload={"phone": "0900000000"},
            fn=lambda: (201, {}, None),
        )
    assert exc_info.value.code == "IDEMPOTENCY_KEY_REUSED"


def test_db32_privilege_separation_and_analytics_role(
    rw_session: Session, analytics_engine: Engine
) -> None:
    ids = seed_users_and_catalogs(rw_session)
    ctx = create_confirmed_order(rw_session, ids, service_type="WAREHOUSE")

    # app_rw cannot DDL, TRUNCATE, DELETE orders, or UPDATE derived columns
    for stmt in (
        "CREATE TABLE evil (id int)",
        "TRUNCATE service_orders",
        f"DELETE FROM service_orders WHERE id = {ctx['order_id']}",
        f"UPDATE service_orders SET collected_total = 999 WHERE id = {ctx['order_id']}",
        f"UPDATE lot_lines SET on_hand = 999 WHERE id = {ctx['lot_line_id']}",
    ):
        with pytest.raises(DBAPIError):
            rw_session.execute(text(stmt))
        rw_session.rollback()

    # app_ro_analytics cannot read secret columns/tables
    with analytics_engine.connect() as conn:
        for secret_stmt in (
            "SELECT password_hash FROM users",
            "SELECT * FROM sessions",
            "SELECT token_hash FROM request_tokens",
            "SELECT * FROM idempotency_records",
            "SELECT storage_key FROM attachments",
            "SELECT key_hash FROM service_credentials",
        ):
            with pytest.raises(DBAPIError):
                conn.execute(text(secret_stmt))
            conn.rollback()


def test_db33_all_guard_triggers_enabled(rw_session: Session) -> None:
    disabled = rw_session.execute(
        text(
            "SELECT tgname FROM pg_trigger t "
            "JOIN pg_class c ON c.oid = t.tgrelid "
            "JOIN pg_namespace n ON n.oid = c.relnamespace "
            "WHERE n.nspname = 'public' AND NOT t.tgisinternal AND t.tgenabled <> 'O'"
        )
    ).fetchall()
    assert disabled == []
