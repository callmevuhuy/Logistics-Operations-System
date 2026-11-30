"""Concurrency barrier test: two overlapping booking holds on same vehicle -> strictly one wins."""

from datetime import UTC, date, datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.errors import AppError
from app.core.permissions import Actor, ActorType, RoleCode
from app.modules.admin.service import create_bootstrap_admin, create_user
from app.modules.catalogs.schemas import VehicleTypeCreate
from app.modules.catalogs.service import create_vehicle_type
from app.modules.customers.schemas import CustomerCreate
from app.modules.customers.service import create_customer
from app.modules.quotes.schemas import QuoteCreate, QuoteLineInput, QuoteRespondPayload
from app.modules.quotes.service import create_quote_draft, respond_to_quote, send_quote
from app.modules.requests.schemas import InternalRequestCreate, TransportDetailInput
from app.modules.requests.service import create_internal_request
from app.modules.resources.models import ResourceBooking
from app.modules.resources.schemas import DriverCreate, VehicleCreate
from app.modules.resources.service import create_driver, create_vehicle
from app.modules.transport.models import TransportTrip
from app.modules.transport.schemas import TripAssignPayload
from app.modules.transport.service import assign_trip
from tests.conftest import run_with_barrier


def test_concurrent_vehicle_booking_hold_exclusion(
    clean_db: Session, db_session_factory: sessionmaker[Session]
) -> None:
    adm = create_bootstrap_admin(
        clean_db, username="adm_cb", display_name="ADM", password="Password123!"
    )
    aa = Actor(adm.id, adm.username, ActorType.HUMAN, frozenset({RoleCode.ADM}))
    vt = create_vehicle_type(clean_db, actor=aa, payload=VehicleTypeCreate(code="VT", name="VT"))
    sal = create_user(
        clean_db,
        actor=aa,
        username="sal_cb",
        display_name="SAL",
        password="Password123!",
        role_codes=["SAL"],
        must_change_password=False,
    )
    dsp = create_user(
        clean_db,
        actor=aa,
        username="dsp_cb",
        display_name="DSP",
        password="Password123!",
        role_codes=["DSP"],
        must_change_password=False,
    )
    sa = Actor(sal.id, sal.username, ActorType.HUMAN, frozenset({RoleCode.SAL}))
    da = Actor(dsp.id, dsp.username, ActorType.HUMAN, frozenset({RoleCode.DSP}))

    veh = create_vehicle(
        clean_db,
        actor=da,
        payload=VehicleCreate(
            plate="51C-888.88", vehicle_type_id=vt.id, capacity_kg=Decimal("5000")
        ),
    )
    d1 = create_driver(clean_db, actor=da, payload=DriverCreate(name="D1", phone="0901112221"))
    d2 = create_driver(clean_db, actor=da, payload=DriverCreate(name="D2", phone="0901112222"))
    cus = create_customer(
        clean_db,
        actor=sa,
        payload=CustomerCreate(
            customer_type="BUSINESS", name="Co", contact_person="A", phone="0909888111"
        ),
    )

    trip_ids: list[int] = []
    for _ in range(2):
        req = create_internal_request(
            clean_db,
            actor=sa,
            payload=InternalRequestCreate(
                service_type="TRANSPORT",
                customer_id=cus.id,
                customer_name="Co",
                contact_person="A",
                phone="0909888111",
                transport=TransportDetailInput(
                    pickup_location="A",
                    delivery_location="B",
                    cargo_description="X",
                    estimated_weight_kg=Decimal("1000"),
                    expected_pickup_at=datetime(2026, 9, 5, 8, 0, tzinfo=UTC),
                ),
            ),
        )
        q = create_quote_draft(
            clean_db,
            actor=sa,
            payload=QuoteCreate(
                request_id=req.id,
                planned_start_at=datetime(2026, 9, 5, 8, 0, tzinfo=UTC),
                planned_end_at=datetime(2026, 9, 5, 16, 0, tzinfo=UTC),
                valid_until=date(2026, 12, 31),
                lines=[
                    QuoteLineInput(
                        description="F", unit_label="T", quantity=Decimal("1"), unit_price=1000000
                    )
                ],
            ),
        )
        send_quote(clean_db, actor=sa, quote_id=q.id)
        acc = respond_to_quote(
            clean_db,
            actor=sa,
            quote_id=q.id,
            payload=QuoteRespondPayload(
                outcome="ACCEPTED",
                channel="PHONE",
                responded_at=datetime(2026, 6, 1, 9, 0, tzinfo=UTC),
                summary="OK",
            ),
        )
        t = clean_db.scalar(
            select(TransportTrip).where(TransportTrip.order_id == int(acc["order_id"]))
        )
        assert t is not None
        trip_ids.append(t.id)

    def _assign(tid: int, drv_id: int, key: str) -> str:
        with db_session_factory() as s:
            try:
                assign_trip(
                    s,
                    actor=da,
                    trip_id=tid,
                    idempotency_key=key,
                    payload=TripAssignPayload(vehicle_id=veh.id, driver_id=drv_id, version=1),
                )
                return "OK"
            except AppError as exc:
                return f"ERR:{exc.code}"

    outcomes = run_with_barrier(
        [
            lambda: _assign(trip_ids[0], d1.id, "cb-1"),
            lambda: _assign(trip_ids[1], d2.id, "cb-2"),
        ]
    )
    assert sorted(outcomes) == ["ERR:BOOKING_CONFLICT", "OK"]
    assert (
        len(clean_db.scalars(select(ResourceBooking).where(ResourceBooking.status == "HELD")).all())
        == 1
    )
