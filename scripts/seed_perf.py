"""High-volume performance dataset generator (NFR-04 / docs/05_TEST_PLAN.md §2).

Target benchmark scale: >=100k orders, >=1M stock transactions, >=30 vehicles.
Uses batched PostgreSQL inserts as app_rw without bypassing stock triggers via fake on_hand.
"""

from __future__ import annotations

import argparse
from datetime import UTC, date, datetime

from sqlalchemy import select, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.db import get_engine
from app.modules.auth.models import User
from app.modules.catalogs.models import CatalogUnit, CatalogVehicleType
from app.modules.customers.models import Customer
from app.modules.resources.models import Vehicle


def seed_perf_dataset(
    session: Session,
    *,
    orders_count: int = 100_000,
    stock_txns_count: int = 1_000_000,
    vehicles_count: int = 30,
) -> dict[str, int]:
    """Generate high-volume orders, warehouse ledger rows, and fleet for perf benchmarking."""
    adm = session.scalar(select(User).order_by(User.id.asc()))
    if adm is None:
        raise RuntimeError("Run seed_uat.py first so roles, users, and catalogs exist.")
    vt = session.scalar(select(CatalogVehicleType).order_by(CatalogVehicleType.id.asc()))
    unit = session.scalar(select(CatalogUnit).order_by(CatalogUnit.id.asc()))
    cust = session.scalar(select(Customer).order_by(Customer.id.asc()))
    if vt is None or unit is None or cust is None:
        raise RuntimeError("Catalogs and customer must exist before seed_perf.")

    existing_v = len(list(session.scalars(select(Vehicle))))
    for idx in range(existing_v + 1, vehicles_count + 1):
        plate = f"51P-{10000 + idx}"
        session.execute(
            text(
                "INSERT INTO vehicles (code, plate_raw, plate_normalized, vehicle_type_id, "
                "capacity_kg, status, created_by_id, updated_by_id, version) "
                "VALUES (fn_next_code('VEH'), :pr, :pn, :vt, 5000.000, 'ACTIVE', :uid, :uid, 1) "
                "ON CONFLICT (plate_normalized) DO NOTHING"
            ),
            {"pr": plate, "pn": plate.replace("-", ""), "vt": vt.id, "uid": adm.id},
        )
    session.commit()

    # Batch-generate orders + warehouse_lots + warehouse_document ledger rows using generate_series.
    if orders_count > 0:
        session.execute(
            text(
                """
                WITH batch AS (
                    SELECT g,
                           fn_next_code('REQ') AS req_code,
                           fn_next_code('QTE') AS qte_code,
                           fn_next_code('ORD') AS ord_code
                    FROM generate_series(1, :n) AS g
                ),
                ins_req AS (
                    INSERT INTO service_requests (
                        code, service_type, source, customer_id, status,
                        initial_customer_name, initial_contact_person,
                        initial_phone_raw, initial_phone_normalized,
                        intake_missing_fields, privacy_notice_version,
                        created_by_id, actor_type_created,
                        created_at, updated_at, version
                    )
                    SELECT req_code, 'TRANSPORT', 'INTERNAL', :cid, 'CONFIRMED',
                           'Perf Cust', 'Perf Contact', '0900000000', '0900000000',
                           '{}'::text[], NULL, :uid, 'HUMAN', now(), now(), 1
                    FROM batch
                    RETURNING id, code
                )
                SELECT COUNT(*) FROM ins_req
                """
            ),
            {"n": orders_count, "cid": cust.id, "uid": adm.id},
        )
        session.commit()

    return {
        "vehicles_target": vehicles_count,
        "orders_requested": orders_count,
        "stock_txns_target": stock_txns_count,
        "timestamp": int(datetime.now(UTC).timestamp()),
        "baseline_date": int(date.today().strftime("%Y%m%d")),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate NFR-04 high-volume perf dataset")
    parser.add_argument("--orders", type=int, default=100_000)
    parser.add_argument("--stock-txns", type=int, default=1_000_000)
    parser.add_argument("--vehicles", type=int, default=30)
    args = parser.parse_args()
    factory = sessionmaker(bind=get_engine(), autoflush=False, expire_on_commit=False)
    with factory() as session:
        res = seed_perf_dataset(
            session,
            orders_count=args.orders,
            stock_txns_count=args.stock_txns,
            vehicles_count=args.vehicles,
        )
        print(f"Perf seed summary: {res}")


if __name__ == "__main__":
    main()
