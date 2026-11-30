"""Concurrency barrier test: transport dispatch vs rental hold on same vehicle -> 1 wins."""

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
from app.modules.rental.models import RentalRecord
from app.modules.rental.schemas import RentalHoldPayload
from app.modules.rental.service import hold_rental_vehicle
from app.modules.requests.schemas import (
    InternalRequestCreate,
    RentalDetailInput,
    TransportDetailInput,
)
from app.modules.requests.service import create_internal_request
from app.modules.resources.models import ResourceBooking
from app.modules.resources.schemas import DriverCreate, VehicleCreate
from app.modules.resources.service import create_driver, create_vehicle
from app.modules.transport.models import TransportTrip
from app.modules.transport.schemas import TripAssignPayload
from app.modules.transport.service import assign_trip
from tests.conftest import run_with_barrier


def test_concurrent_transport_and_rental_shared_calendar(
    clean_db: Session, db_session_factory: sessionmaker[Session]
) -> None:
    adm = create_bootstrap_admin(
        clean_db, username="adm_rcb", display_name="ADM", password="Password123!"
    )
    aa = Actor(adm.id, adm.username, ActorType.HUMAN, frozenset({RoleCode.ADM}))
    vt = create_vehicle_type(clean_db, actor=aa, payload=VehicleTypeCreate(code="RCVT", name="VT"))
    sal = create_user(
        clean_db,
        actor=aa,
        username="sal_rcb",
        display_name="SAL",
        password="Password123!",
        role_codes=["SAL"],
        must_change_password=False,
    )
    dsp = create_user(
        clean_db,
        actor=aa,
        username="dsp_rcb",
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
            plate="51D-777.77", vehicle_type_id=vt.id, capacity_kg=Decimal("5000")
        ),
    )
    drv = create_driver(clean_db, actor=da, payload=DriverCreate(name="Drv", phone="0901112299"))
    cus = create_customer(
        clean_db,
        actor=sa,
        payload=CustomerCreate(
            customer_type="BUSINESS", name="SharedCal Co", contact_person="C", phone="0901000222"
        ),
    )

    # Create 1 TRANSPORT order and 1 RENTAL order overlapping the exact same window.
    start_at = datetime(2026, 7, 1, 8, 0, tzinfo=UTC)
    end_at = datetime(2026, 7, 2, 17, 0, tzinfo=UTC)
    t_req = create_internal_request(
        clean_db,
        actor=sa,
        payload=InternalRequestCreate(
            service_type="TRANSPORT",
            customer_id=cus.id,
            customer_name="SharedCal Co",
            contact_person="C",
            phone="0901000222",
            transport=TransportDetailInput(
                pickup_location="A",
                delivery_location="B",
                cargo_description="Goods",
                estimated_weight_kg=Decimal("1000"),
                expected_pickup_at=start_at,
            ),
        ),
    )
    t_q = create_quote_draft(
        clean_db,
        actor=sa,
        payload=QuoteCreate(
            request_id=t_req.id,
            planned_start_at=start_at,
            planned_end_at=end_at,
            valid_until=date(2026, 12, 31),
            lines=[
                QuoteLineInput(
                    description="T",
                    unit_label="Chuyen",
                    quantity=Decimal("1"),
                    unit_price=1000000,
                )
            ],
        ),
    )
    send_quote(clean_db, actor=sa, quote_id=t_q.id)
    t_acc = respond_to_quote(
        clean_db,
        actor=sa,
        quote_id=t_q.id,
        payload=QuoteRespondPayload(
            outcome="ACCEPTED",
            channel="PHONE",
            responded_at=datetime(2026, 6, 1, 9, 0, tzinfo=UTC),
            summary="OK",
        ),
    )
    t_ord_id = t_acc["order_id"]
    assert t_ord_id is not None
    trip = clean_db.scalar(select(TransportTrip).where(TransportTrip.order_id == int(t_ord_id)))
    assert trip is not None

    r_req = create_internal_request(
        clean_db,
        actor=sa,
        payload=InternalRequestCreate(
            service_type="RENTAL",
            customer_id=cus.id,
            customer_name="SharedCal Co",
            contact_person="C",
            phone="0901000222",
            rental=RentalDetailInput(
                desired_vehicle_type_id=vt.id,
                expected_start_at=start_at,
                expected_end_at=end_at,
                usage_purpose="Shared cal test",
            ),
        ),
    )
    r_q = create_quote_draft(
        clean_db,
        actor=sa,
        payload=QuoteCreate(
            request_id=r_req.id,
            planned_start_at=start_at,
            planned_end_at=end_at,
            valid_until=date(2026, 12, 31),
            lines=[
                QuoteLineInput(
                    description="R",
                    unit_label="Ngay",
                    quantity=Decimal("2"),
                    unit_price=1000000,
                )
            ],
        ),
    )
    send_quote(clean_db, actor=sa, quote_id=r_q.id)
    r_acc = respond_to_quote(
        clean_db,
        actor=sa,
        quote_id=r_q.id,
        payload=QuoteRespondPayload(
            outcome="ACCEPTED",
            channel="PHONE",
            responded_at=datetime(2026, 6, 1, 9, 5, tzinfo=UTC),
            summary="OK",
        ),
    )
    r_ord_id = r_acc["order_id"]
    assert r_ord_id is not None
    rental = clean_db.scalar(select(RentalRecord).where(RentalRecord.order_id == int(r_ord_id)))
    assert rental is not None

    trip_id, trip_ver = trip.id, trip.version
    rental_id, rental_ver = rental.id, rental.version
    veh_id, drv_id = veh.id, drv.id

    def _run_trip() -> str:
        with db_session_factory() as s:
            try:
                assign_trip(
                    s,
                    actor=da,
                    trip_id=trip_id,
                    payload=TripAssignPayload(
                        vehicle_id=veh_id, driver_id=drv_id, version=trip_ver
                    ),
                )
                return "OK"
            except AppError as exc:
                s.rollback()
                return exc.code

    def _run_rental() -> str:
        with db_session_factory() as s:
            try:
                hold_rental_vehicle(
                    s,
                    actor=da,
                    rental_id=rental_id,
                    payload=RentalHoldPayload(vehicle_id=veh_id, version=rental_ver),
                )
                return "OK"
            except AppError as exc:
                s.rollback()
                return exc.code

    results = sorted(run_with_barrier([_run_trip, _run_rental]))
    assert results == ["BOOKING_CONFLICT", "OK"]
    active = list(
        clean_db.scalars(
            select(ResourceBooking).where(
                ResourceBooking.vehicle_id == veh_id,
                ResourceBooking.status.in_(["HELD", "IN_USE"]),
            )
        )
    )
    assert len(active) == 1
