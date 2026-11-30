"""DB tests DB-14..DB-18, DB-24, DB-25 (bookings, transport, rental, evidence)."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from tests.db.conftest import create_confirmed_order, seed_users_and_catalogs

pytestmark = pytest.mark.db


def _seed_fleet(s: Session, ids: dict[str, int]) -> tuple[int, int, int]:
    veh_ok = int(
        s.execute(
            text(
                "INSERT INTO vehicles (plate_raw, plate_normalized, vehicle_type_id, capacity_kg, status, created_by_id, updated_by_id) "
                "VALUES ('51C-123.45', '51C12345', :vt, 2000, 'ACTIVE', :dsp, :dsp) RETURNING id"
            ),
            {"vt": ids["vehicle_type"], "dsp": ids["DSP"]},
        ).scalar_one()
    )
    veh_small = int(
        s.execute(
            text(
                "INSERT INTO vehicles (plate_raw, plate_normalized, vehicle_type_id, capacity_kg, status, created_by_id, updated_by_id) "
                "VALUES ('51C-999.99', '51C99999', :vt, 500, 'MAINTENANCE', :dsp, :dsp) RETURNING id"
            ),
            {"vt": ids["vehicle_type"], "dsp": ids["DSP"]},
        ).scalar_one()
    )
    drv_ok = int(
        s.execute(
            text(
                "INSERT INTO drivers (name, phone_raw, phone_normalized, status, created_by_id, updated_by_id) "
                "VALUES ('Tai xe A', '0902223333', '0902223333', 'ACTIVE', :dsp, :dsp) RETURNING id"
            ),
            {"dsp": ids["DSP"]},
        ).scalar_one()
    )
    s.commit()
    return veh_ok, veh_small, drv_ok


def test_db14_db15_db16_db17_db18_bookings(rw_session: Session) -> None:
    ids = seed_users_and_catalogs(rw_session)
    veh_ok, veh_small, drv_ok = _seed_fleet(rw_session, ids)
    trn = create_confirmed_order(rw_session, ids, service_type="TRANSPORT")
    rnt = create_confirmed_order(rw_session, ids, service_type="RENTAL")

    t0 = datetime(2026, 12, 1, 8, 0, tzinfo=UTC)
    t1 = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)
    t2 = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)

    # DB-16: MAINTENANCE/under-capacity vehicle rejected
    with pytest.raises(DBAPIError, match="VEHICLE_NOT_ACTIVE"):
        rw_session.execute(
            text(
                "INSERT INTO resource_bookings (vehicle_id, driver_id, transport_trip_id, start_at, end_at, status, created_by_id) "
                "VALUES (:v, :d, :tid, :s, :e, 'HELD', :dsp)"
            ),
            {
                "v": veh_small,
                "d": drv_ok,
                "tid": trn["ops_id"],
                "s": t0,
                "e": t1,
                "dsp": ids["DSP"],
            },
        )
    rw_session.rollback()

    # DB-17: exclusive-arc & driver check
    with pytest.raises(DBAPIError):
        rw_session.execute(
            text(
                "INSERT INTO resource_bookings (vehicle_id, driver_id, transport_trip_id, rental_record_id, start_at, end_at, status, created_by_id) "
                "VALUES (:v, :d, :tid, :rid, :s, :e, 'HELD', :dsp)"
            ),
            {
                "v": veh_ok,
                "d": drv_ok,
                "tid": trn["ops_id"],
                "rid": rnt["ops_id"],
                "s": t0,
                "e": t1,
                "dsp": ids["DSP"],
            },
        )
    rw_session.rollback()

    # Hold trip [08:00, 10:00)
    b1 = rw_session.execute(
        text(
            "INSERT INTO resource_bookings (vehicle_id, driver_id, transport_trip_id, start_at, end_at, status, created_by_id) "
            "VALUES (:v, :d, :tid, :s, :e, 'HELD', :dsp) RETURNING id"
        ),
        {"v": veh_ok, "d": drv_ok, "tid": trn["ops_id"], "s": t0, "e": t1, "dsp": ids["DSP"]},
    ).scalar_one()
    rw_session.execute(
        text("UPDATE transport_trips SET status = 'ASSIGNED' WHERE id = :tid"),
        {"tid": trn["ops_id"]},
    )
    rw_session.commit()

    # DB-14: overlapping rental [09:00, 11:00) rejected by exclusion constraint
    with pytest.raises(DBAPIError):
        rw_session.execute(
            text(
                "INSERT INTO resource_bookings (vehicle_id, rental_record_id, start_at, end_at, status, created_by_id) "
                "VALUES (:v, :rid, :s, :e, 'HELD', :dsp)"
            ),
            {
                "v": veh_ok,
                "rid": rnt["ops_id"],
                "s": t0 + timedelta(hours=1),
                "e": t1 + timedelta(hours=1),
                "dsp": ids["DSP"],
            },
        )
    rw_session.rollback()

    # DB-14: adjacent [10:00, 12:00) succeeds
    b2 = rw_session.execute(
        text(
            "INSERT INTO resource_bookings (vehicle_id, rental_record_id, start_at, end_at, status, created_by_id) "
            "VALUES (:v, :rid, :s, :e, 'HELD', :dsp) RETURNING id"
        ),
        {"v": veh_ok, "rid": rnt["ops_id"], "s": t1, "e": t2, "dsp": ids["DSP"]},
    ).scalar_one()
    rw_session.execute(
        text("UPDATE rental_records SET status = 'RESERVED' WHERE id = :rid"),
        {"rid": rnt["ops_id"]},
    )
    rw_session.commit()

    # DB-18: proposed_end_at stored without changing end_at
    rw_session.execute(
        text("UPDATE resource_bookings SET proposed_end_at = :pe WHERE id = :bid"),
        {"pe": t1 + timedelta(minutes=30), "bid": b1},
    )
    rw_session.commit()
    assert (
        rw_session.execute(
            text("SELECT end_at FROM resource_bookings WHERE id = :bid"), {"bid": b1}
        ).scalar_one()
        == t1
    )

    # DB-15: transition b1 to IN_USE; b2 cannot transition to IN_USE while b1 not released
    rw_session.execute(
        text("UPDATE transport_trips SET status = 'PICKED_UP' WHERE id = :tid"),
        {"tid": trn["ops_id"]},
    )
    rw_session.execute(
        text("UPDATE service_orders SET status = 'IN_PROGRESS' WHERE id = :oid"),
        {"oid": trn["order_id"]},
    )
    rw_session.execute(
        text("UPDATE resource_bookings SET status = 'IN_USE' WHERE id = :bid"), {"bid": b1}
    )
    rw_session.commit()

    rw_session.execute(
        text("UPDATE rental_records SET status = 'HANDED_OVER' WHERE id = :rid"),
        {"rid": rnt["ops_id"]},
    )
    rw_session.execute(
        text("UPDATE service_orders SET status = 'IN_PROGRESS' WHERE id = :oid"),
        {"oid": rnt["order_id"]},
    )
    with pytest.raises(DBAPIError):
        rw_session.execute(
            text("UPDATE resource_bookings SET status = 'IN_USE' WHERE id = :bid"), {"bid": b2}
        )
    rw_session.rollback()


def test_db24_db25_rental_reports_and_deferred_evidence(rw_session: Session) -> None:
    ids = seed_users_and_catalogs(rw_session)
    veh_ok, _, _ = _seed_fleet(rw_session, ids)
    rnt = create_confirmed_order(rw_session, ids, service_type="RENTAL")
    t0 = datetime(2026, 12, 1, 8, 0, tzinfo=UTC)
    t1 = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)

    rw_session.execute(
        text(
            "INSERT INTO resource_bookings (vehicle_id, rental_record_id, start_at, end_at, status, created_by_id) "
            "VALUES (:v, :rid, :s, :e, 'HELD', :dsp)"
        ),
        {"v": veh_ok, "rid": rnt["ops_id"], "s": t0, "e": t1, "dsp": ids["DSP"]},
    )
    rw_session.execute(
        text("UPDATE rental_records SET status = 'RESERVED' WHERE id = :rid"),
        {"rid": rnt["ops_id"]},
    )
    rw_session.commit()

    # DB-25: handover report without attachment fails at commit
    rw_session.execute(
        text(
            "INSERT INTO handover_reports "
            "(rental_record_id, report_type, occurred_at, counterparty_name, odometer_km, body_condition, fuel_description, accessories_checklist, recorded_by_id) "
            "VALUES (:rid, 'HANDOVER', :t, 'Khach A', 10000, 'Tot', 'Day binh', 'Du', :dsp)"
        ),
        {"rid": rnt["ops_id"], "t": t0, "dsp": ids["DSP"]},
    )
    with pytest.raises(DBAPIError, match="EVIDENCE_REQUIRED"):
        rw_session.commit()
    rw_session.rollback()

    # Valid handover with attachment
    hr_id = rw_session.execute(
        text(
            "INSERT INTO handover_reports "
            "(rental_record_id, report_type, occurred_at, counterparty_name, odometer_km, body_condition, fuel_description, accessories_checklist, recorded_by_id) "
            "VALUES (:rid, 'HANDOVER', :t, 'Khach A', 10000, 'Tot', 'Day binh', 'Du', :dsp) RETURNING id"
        ),
        {"rid": rnt["ops_id"], "t": t0, "dsp": ids["DSP"]},
    ).scalar_one()
    rw_session.execute(
        text(
            "INSERT INTO attachments (handover_report_id, original_filename, storage_key, mime_type, size_bytes, sha256, uploaded_by_id) "
            "VALUES (:hr, 'h.jpg', 'hr-k1', 'image/jpeg', 500, repeat('c',64), :dsp)"
        ),
        {"hr": hr_id, "dsp": ids["DSP"]},
    )
    rw_session.execute(
        text("UPDATE rental_records SET status = 'HANDED_OVER' WHERE id = :rid"),
        {"rid": rnt["ops_id"]},
    )
    rw_session.execute(
        text("UPDATE service_orders SET status = 'IN_PROGRESS' WHERE id = :oid"),
        {"oid": rnt["order_id"]},
    )
    rw_session.commit()

    # DB-24: return odometer lower than handover rejected
    with pytest.raises(DBAPIError, match="RETURN_ODOMETER_LOWER"):
        rw_session.execute(
            text(
                "INSERT INTO handover_reports "
                "(rental_record_id, report_type, occurred_at, counterparty_name, odometer_km, body_condition, fuel_description, accessories_checklist, recorded_by_id) "
                "VALUES (:rid, 'RETURN', :t, 'Khach A', 9999, 'Tot', 'Day', 'Du', :dsp)"
            ),
            {"rid": rnt["ops_id"], "t": t1, "dsp": ids["DSP"]},
        )
    rw_session.rollback()
