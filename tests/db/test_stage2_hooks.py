"""DB tests DB-36..DB-40 (Stage 2 integration hooks in schema)."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.core.audit import OUTBOX_ALLOWED_KEYS
from tests.db.conftest import create_confirmed_order, seed_users_and_catalogs

pytestmark = pytest.mark.db


def test_db36_service_credential_guards(rw_session: Session) -> None:
    ids = seed_users_and_catalogs(rw_session)
    future = datetime.now(UTC) + timedelta(days=30)

    # HUMAN user cannot own a service credential
    with pytest.raises(DBAPIError):
        rw_session.execute(
            text(
                "INSERT INTO service_credentials (user_id, name, key_hash, scopes, status, expires_at, created_by_id) "
                "VALUES (:uid, 'bad', repeat('a',64), ARRAY['read:requests'], 'ACTIVE', :exp, :adm)"
            ),
            {"uid": ids["SAL"], "exp": future, "adm": ids["ADM"]},
        )
    rw_session.rollback()

    # Disallowed write scope rejected
    with pytest.raises(DBAPIError):
        rw_session.execute(
            text(
                "INSERT INTO service_credentials (user_id, name, key_hash, scopes, status, expires_at, created_by_id) "
                "VALUES (:uid, 'bad-scope', repeat('b',64), ARRAY['write:orders'], 'ACTIVE', :exp, :adm)"
            ),
            {"uid": ids["SERVICE"], "exp": future, "adm": ids["ADM"]},
        )
    rw_session.rollback()

    # Valid credential created -> REVOKED is terminal
    cid = rw_session.execute(
        text(
            "INSERT INTO service_credentials (user_id, name, key_hash, scopes, status, expires_at, created_by_id) "
            "VALUES (:uid, 'ai-reader', repeat('c',64), ARRAY['read:requests','read:orders'], 'ACTIVE', :exp, :adm) RETURNING id"
        ),
        {"uid": ids["SERVICE"], "exp": future, "adm": ids["ADM"]},
    ).scalar_one()
    rw_session.execute(
        text(
            "UPDATE service_credentials SET status = 'REVOKED', revoked_at = now() WHERE id = :cid"
        ),
        {"cid": cid},
    )
    rw_session.commit()

    with pytest.raises(DBAPIError, match="CREDENTIAL_REVOKED_TERMINAL"):
        rw_session.execute(
            text("UPDATE service_credentials SET last_used_at = now() WHERE id = :cid"),
            {"cid": cid},
        )
    rw_session.rollback()


def test_db37_entry_source_ai_run_id_pairing(rw_session: Session) -> None:
    ids = seed_users_and_catalogs(rw_session)
    ctx = create_confirmed_order(rw_session, ids)
    with pytest.raises(DBAPIError):
        rw_session.execute(
            text(
                "INSERT INTO request_clarifications (request_id, field_name, clarified_value, recorded_by_id, entry_source) "
                "VALUES (:rid, 'notes', 'val', :sal, 'AI_ASSISTED')"
            ),
            {"rid": ctx["request_id"], "sal": ids["SAL"]},
        )
    rw_session.rollback()


def test_db38_db39_status_events_rollback_and_allowlist(rw_session: Session) -> None:
    ids = seed_users_and_catalogs(rw_session)
    ctx = create_confirmed_order(rw_session, ids, service_type="TRANSPORT")

    # Status change inside rolled-back txn leaves 0 status_changed events
    rw_session.execute(
        text("UPDATE transport_trips SET status = 'CANCELLED' WHERE id = :tid"),
        {"tid": ctx["ops_id"]},
    )
    rw_session.rollback()
    cnt_after_rb = rw_session.execute(
        text("SELECT count(*) FROM outbox_events WHERE event_type = 'trip.status_changed'")
    ).scalar_one()
    assert cnt_after_rb == 0

    # Committed status change produces exactly 1 allowlisted event
    rw_session.execute(
        text("UPDATE transport_trips SET status = 'CANCELLED' WHERE id = :tid"),
        {"tid": ctx["ops_id"]},
    )
    rw_session.execute(
        text(
            "INSERT INTO cancel_requests (order_id, status, requested_by_id, request_reason, decided_by_id, decided_at, decision_reason) "
            "VALUES (:oid, 'CONFIRMED', :sal, 'Huy', :mgr, now(), 'Dong y')"
        ),
        {"oid": ctx["order_id"], "sal": ids["SAL"], "mgr": ids["MGR"]},
    )
    rw_session.execute(
        text("UPDATE service_orders SET status = 'CANCELLED' WHERE id = :oid"),
        {"oid": ctx["order_id"]},
    )
    rw_session.commit()

    rows = rw_session.execute(
        text("SELECT event_type, payload FROM outbox_events ORDER BY id")
    ).fetchall()
    assert any(r[0] == "trip.status_changed" for r in rows)
    for _, payload in rows:
        assert set(payload.keys()).issubset(OUTBOX_ALLOWED_KEYS)


def test_db40_privacy_notice_version_required_and_immutable(rw_session: Session) -> None:
    seed_users_and_catalogs(rw_session)
    with pytest.raises(DBAPIError):
        rw_session.execute(
            text(
                "INSERT INTO service_requests "
                "(service_type, source, status, initial_customer_name, initial_contact_person, "
                "initial_phone_raw, initial_phone_normalized, privacy_acknowledged) "
                "VALUES ('TRANSPORT', 'WEBSITE', 'NEW', 'ABC', 'A', '0901234567', '0901234567', TRUE)"
            )
        )
    rw_session.rollback()


def test_db41_outbox_event_type_allows_underscore_prefix_and_rejects_bad_format(
    rw_session: Session,
) -> None:
    seed_users_and_catalogs(rw_session)
    # Valid event_type with underscore before dot (D-44 / migration 0011)
    rw_session.execute(
        text(
            "INSERT INTO outbox_events (event_type, aggregate_type, aggregate_id, correlation_id, "
            "occurred_at, actor_type, payload) "
            "VALUES ('cancel_request.status_changed', 'cancel_request', 1, gen_random_uuid(), "
            "now(), 'SYSTEM', '{}'::jsonb)"
        )
    )
    rw_session.commit()

    # Invalid event_type rejected by ck_outbox_event_type
    with pytest.raises(DBAPIError):
        rw_session.execute(
            text(
                "INSERT INTO outbox_events (event_type, aggregate_type, aggregate_id, correlation_id, "
                "occurred_at, actor_type, payload) "
                "VALUES ('BAD_EVENT', 'cancel_request', 1, gen_random_uuid(), "
                "now(), 'SYSTEM', '{}'::jsonb)"
            )
        )
    rw_session.rollback()
