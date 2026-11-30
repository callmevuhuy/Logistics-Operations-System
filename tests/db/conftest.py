"""Shared helpers and fixtures for tests/db (running strictly as least-privileged app_rw)."""

from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker


def reset_test_db(owner_engine: Engine) -> None:
    """Truncate mutable test data using owner connection while keeping roles & catalog_services."""
    tables = [
        "attachments",
        "communication_logs",
        "resource_bookings",
        "adjustment_requests",
        "warehouse_document_lines",
        "warehouse_documents",
        "lot_lines",
        "warehouse_lots",
        "handover_report_notes",
        "handover_reports",
        "rental_records",
        "incidents",
        "trip_milestones",
        "transport_trips",
        "order_due_date_history",
        "payments",
        "cancel_requests",
        "surcharges",
        "service_orders",
        "drivers",
        "vehicles",
        "quote_responses",
        "quote_lines",
        "quotes",
        "request_tokens",
        "request_clarifications",
        "request_warehouse_lines",
        "request_warehouse_details",
        "request_rental_details",
        "request_transport_details",
        "service_requests",
        "customers",
        "cms_page_revisions",
        "cms_pages",
        "company_contacts",
        "warehouse_info",
        "catalog_units",
        "catalog_vehicle_types",
        "public_rate_limits",
        "feature_flags",
        "outbox_events",
        "idempotency_records",
        "audit_log",
        "service_credentials",
        "login_attempts",
        "sessions",
        "user_roles",
        "users",
    ]
    with owner_engine.begin() as conn:
        conn.execute(text(f"TRUNCATE TABLE {', '.join(tables)} RESTART IDENTITY CASCADE"))


@pytest.fixture()
def rw_session(
    owner_engine: Engine, db_session_factory: sessionmaker[Session]
) -> Iterator[Session]:
    """Yield a clean app_rw session with freshly reset database."""
    reset_test_db(owner_engine)
    with db_session_factory() as session:
        yield session


def seed_users_and_catalogs(s: Session) -> dict[str, int]:
    """Insert one ACTIVE user per role (ADM, SAL, DSP, WHS, FIN, MGR) + SERVICE user + catalogs."""
    ids: dict[str, int] = {}
    for code in ("ADM", "SAL", "DSP", "WHS", "FIN", "MGR"):
        uid = s.execute(
            text(
                "INSERT INTO users (username, display_name, password_hash, status, actor_type) "
                "VALUES (:u, :d, 'hash', 'ACTIVE', 'HUMAN') RETURNING id"
            ),
            {"u": f"{code.lower()}1", "d": f"User {code}"},
        ).scalar_one()
        s.execute(
            text(
                "INSERT INTO user_roles (user_id, role_id) "
                "SELECT :uid, id FROM roles WHERE code = :rc"
            ),
            {"uid": uid, "rc": code},
        )
        ids[code] = int(uid)

    svc_uid = s.execute(
        text(
            "INSERT INTO users (username, display_name, password_hash, status, actor_type) "
            "VALUES ('ai_svc', 'AI Service', 'hash', 'ACTIVE', 'SERVICE') RETURNING id"
        )
    ).scalar_one()
    s.execute(
        text(
            "INSERT INTO user_roles (user_id, role_id) "
            "SELECT :uid, id FROM roles WHERE code = 'SAL'"
        ),
        {"uid": svc_uid},
    )
    ids["SERVICE"] = int(svc_uid)

    vt_id = s.execute(
        text(
            "INSERT INTO catalog_vehicle_types (code, name, default_capacity_kg, status, created_by_id, updated_by_id) "
            "VALUES ('TRUCK_2T', 'Xe 2 tấn', 2000, 'ACTIVE', :adm, :adm) RETURNING id"
        ),
        {"adm": ids["ADM"]},
    ).scalar_one()
    ids["vehicle_type"] = int(vt_id)

    unit_id = s.execute(
        text(
            "INSERT INTO catalog_units (code, name, status, created_by_id, updated_by_id) "
            "VALUES ('KIEN', 'Kiện', 'ACTIVE', :adm, :adm) RETURNING id"
        ),
        {"adm": ids["ADM"]},
    ).scalar_one()
    ids["unit"] = int(unit_id)

    cust_id = s.execute(
        text(
            "INSERT INTO customers (customer_type, name, contact_person, phone_raw, phone_normalized, status, created_by_id, updated_by_id) "
            "VALUES ('BUSINESS', 'Cong ty ABC', 'Nguyen A', '0901234567', '0901234567', 'ACTIVE', :sal, :sal) RETURNING id"
        ),
        {"sal": ids["SAL"]},
    ).scalar_one()
    ids["customer"] = int(cust_id)

    s.commit()
    return ids


def create_confirmed_order(
    s: Session,
    ids: dict[str, int],
    *,
    service_type: str = "TRANSPORT",
    amount: int = 2_000_000,
    pickup_is_warehouse: bool = False,
    due_date: date | None = None,
) -> dict[str, Any]:
    """Create a complete request -> sent/accepted quote -> confirmed order + ops record."""
    t_start = datetime(2026, 12, 1, 8, 0, tzinfo=UTC)
    t_end = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
    d_due = due_date or date(2026, 12, 15)

    req_id = int(
        s.execute(
            text(
                "INSERT INTO service_requests "
                "(service_type, source, status, customer_id, assignee_id, "
                "initial_customer_name, initial_contact_person, initial_phone_raw, initial_phone_normalized, "
                "privacy_acknowledged, privacy_notice_version, actor_type_created) "
                "VALUES (:st, 'WEBSITE', 'QUOTING', :cid, :sal, 'Cong ty ABC', 'Nguyen A', '0901234567', '0901234567', TRUE, 'v1', 'PUBLIC') "
                "RETURNING id"
            ),
            {"st": service_type, "cid": ids["customer"], "sal": ids["SAL"]},
        ).scalar_one()
    )

    if service_type == "TRANSPORT":
        s.execute(
            text(
                "INSERT INTO request_transport_details "
                "(request_id, source, pickup_location, delivery_location, cargo_description, pickup_is_warehouse, estimated_weight_kg, expected_pickup_at, initial_payload) "
                "VALUES (:rid, 'WEBSITE', 'Kho A', 'Kho B', 'Hang hoa', :piw, 1200, :ts, '{}'::jsonb)"
            ),
            {"rid": req_id, "piw": pickup_is_warehouse, "ts": t_start},
        )
    elif service_type == "RENTAL":
        s.execute(
            text(
                "INSERT INTO request_rental_details "
                "(request_id, source, desired_vehicle_type_id, desired_capacity_kg, expected_start_at, expected_end_at, usage_purpose, initial_payload) "
                "VALUES (:rid, 'WEBSITE', :vt, 2000, :ts, :te, 'Cho hang', '{}'::jsonb)"
            ),
            {"rid": req_id, "vt": ids["vehicle_type"], "ts": t_start, "te": t_end},
        )
    else:
        s.execute(
            text(
                "INSERT INTO request_warehouse_details "
                "(request_id, source, cargo_summary, expected_inbound_at, initial_payload) "
                "VALUES (:rid, 'WEBSITE', '100 kien hang', :ts, '{}'::jsonb)"
            ),
            {"rid": req_id, "ts": t_start},
        )
        s.execute(
            text(
                "INSERT INTO request_warehouse_lines (request_id, item_code, item_name, unit_id, expected_qty) "
                "VALUES (:rid, 'SKU-1', 'Hang 1', :uid, 100)"
            ),
            {"rid": req_id, "uid": ids["unit"]},
        )

    q_id = int(
        s.execute(
            text(
                "INSERT INTO quotes (request_id, customer_id, version_no, service_type, status, planned_start_at, planned_end_at, valid_until, total_amount, created_by_id) "
                "VALUES (:rid, :cid, 1, :st, 'DRAFT', :ts, :te, :vu, :amt, :sal) RETURNING id"
            ),
            {
                "rid": req_id,
                "cid": ids["customer"],
                "st": service_type,
                "ts": t_start,
                "te": t_end,
                "vu": date.today() + timedelta(days=7),
                "amt": amount,
                "sal": ids["SAL"],
            },
        ).scalar_one()
    )
    s.execute(
        text(
            "INSERT INTO quote_lines (quote_id, line_no, description, unit_label, quantity, unit_price) "
            "VALUES (:qid, 1, 'Phi dich vu', 'chuyen', 1, :amt)"
        ),
        {"qid": q_id, "amt": amount},
    )
    s.execute(text("UPDATE quotes SET status = 'SENT' WHERE id = :qid"), {"qid": q_id})
    s.execute(
        text(
            "INSERT INTO quote_responses (quote_id, outcome, channel, responded_at, summary, recorded_by_id) "
            "VALUES (:qid, 'ACCEPTED', 'EMAIL', now(), 'Dong y', :sal)"
        ),
        {"qid": q_id, "sal": ids["SAL"]},
    )
    s.execute(text("UPDATE quotes SET status = 'ACCEPTED' WHERE id = :qid"), {"qid": q_id})
    s.execute(
        text("UPDATE service_requests SET status = 'CONFIRMED' WHERE id = :rid"), {"rid": req_id}
    )

    ord_id = int(
        s.execute(
            text(
                "INSERT INTO service_orders "
                "(service_request_id, quote_id, customer_id, service_type, status, quoted_amount, order_snapshot, "
                "committed_start_at, committed_end_at, original_due_date, due_date, confirmed_by_id) "
                "VALUES (:rid, :qid, :cid, :st, 'CONFIRMED', :amt, '{}'::jsonb, :ts, :te, :due, :due, :sal) RETURNING id"
            ),
            {
                "rid": req_id,
                "qid": q_id,
                "cid": ids["customer"],
                "st": service_type,
                "amt": amount,
                "ts": t_start,
                "te": t_end,
                "due": d_due,
                "sal": ids["SAL"],
            },
        ).scalar_one()
    )

    ops_id: int
    lot_line_id: int | None = None
    if service_type == "TRANSPORT":
        ops_id = int(
            s.execute(
                text(
                    "INSERT INTO transport_trips "
                    "(order_id, status, pickup_location, delivery_location, pickup_is_warehouse, cargo_description, planned_weight_kg, planned_start_at, planned_end_at) "
                    "VALUES (:oid, 'UNASSIGNED', 'Kho A', 'Kho B', :piw, 'Hang hoa', 1200, :ts, :te) RETURNING id"
                ),
                {"oid": ord_id, "piw": pickup_is_warehouse, "ts": t_start, "te": t_end},
            ).scalar_one()
        )
    elif service_type == "RENTAL":
        ops_id = int(
            s.execute(
                text(
                    "INSERT INTO rental_records "
                    "(order_id, status, desired_vehicle_type_id, desired_capacity_kg, rental_start_at, rental_end_at) "
                    "VALUES (:oid, 'UNASSIGNED', :vt, 2000, :ts, :te) RETURNING id"
                ),
                {"oid": ord_id, "vt": ids["vehicle_type"], "ts": t_start, "te": t_end},
            ).scalar_one()
        )
    else:
        ops_id = int(
            s.execute(
                text(
                    "INSERT INTO warehouse_lots (order_id, customer_id, status) "
                    "VALUES (:oid, :cid, 'WAITING_RECEIPT') RETURNING id"
                ),
                {"oid": ord_id, "cid": ids["customer"]},
            ).scalar_one()
        )
        lot_line_id = int(
            s.execute(
                text(
                    "INSERT INTO lot_lines (lot_id, item_code, item_name, unit_id, planned_qty) "
                    "VALUES (:lid, 'SKU-1', 'Hang 1', :uid, 100) RETURNING id"
                ),
                {"lid": ops_id, "uid": ids["unit"]},
            ).scalar_one()
        )

    s.commit()
    return {
        "request_id": req_id,
        "quote_id": q_id,
        "order_id": ord_id,
        "ops_id": ops_id,
        "lot_line_id": lot_line_id,
    }
