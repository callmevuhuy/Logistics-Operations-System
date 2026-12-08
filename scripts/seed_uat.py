"""Idempotent UAT dataset seeder per docs/05_TEST_PLAN.md §5 & 08_Acceptance §2 (DB-WP5)."""

from __future__ import annotations

import argparse
from datetime import timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.clock import frozen_clock, now
from app.core.db import get_engine
from app.core.permissions import Actor, ActorType, RoleCode
from app.modules.admin.service import create_bootstrap_admin, create_user, update_feature_flag
from app.modules.auth.models import User
from app.modules.catalogs.schemas import UnitCreate, VehicleTypeCreate
from app.modules.catalogs.service import create_unit, create_vehicle_type
from app.modules.customers.models import Customer
from app.modules.customers.schemas import CustomerCreate
from app.modules.customers.service import create_customer
from app.modules.orders.models import ServiceOrder
from app.modules.orders.service import decide_cancel_order, propose_cancel_order
from app.modules.payments.schemas import PaymentRecordCreate
from app.modules.payments.service import record_payment, reverse_payment
from app.modules.public_site.models import CmsPage
from app.modules.public_site.schemas import CmsPageCreate
from app.modules.public_site.service import create_cms_page
from app.modules.quotes.schemas import QuoteCreate, QuoteLineInput, QuoteRespondPayload
from app.modules.quotes.service import create_quote_draft, respond_to_quote, send_quote
from app.modules.rental.models import RentalRecord
from app.modules.rental.schemas import RentalHoldPayload
from app.modules.rental.service import hold_rental_vehicle
from app.modules.requests.models import ServiceRequest
from app.modules.requests.schemas import (
    InternalRequestCreate,
    RentalDetailInput,
    TransportDetailInput,
    WarehouseDetailInput,
    WarehouseLineInput,
)
from app.modules.requests.service import create_internal_request, transition_request_status
from app.modules.resources.models import Driver, ResourceBooking, Vehicle
from app.modules.resources.schemas import (
    DriverCreate,
    DriverUpdate,
    VehicleCreate,
    VehicleUpdate,
)
from app.modules.resources.service import (
    create_driver,
    create_vehicle,
    update_driver,
    update_vehicle,
)
from app.modules.surcharges.service import decide_surcharge, propose_surcharge
from app.modules.transport.models import TransportTrip
from app.modules.transport.schemas import TripAssignPayload, TripMilestonePayload
from app.modules.transport.service import assign_trip, record_milestone
from app.modules.warehouse.models import LotLine, WarehouseDocument, WarehouseLot
from app.modules.warehouse.schemas import (
    AdjustmentCreatePayload,
    AdjustmentDecidePayload,
    WarehouseDocCreatePayload,
    WarehouseDocLineInput,
    WarehouseDocPostPayload,
)
from app.modules.warehouse.service import (
    create_adjustment_request,
    create_warehouse_doc_draft,
    decide_adjustment_request,
    post_warehouse_doc,
)


def seed_uat_data(session: Session, *, default_password: str = "UatPass@2026!") -> dict[str, int]:
    """Seed an anonymized realistic UAT dataset covering all roles, services, and states."""
    existing_adm = session.scalar(select(User).where(User.username == "uat_adm"))
    if existing_adm is not None:
        return {
            "users": int(session.scalar(select(func.count(User.id))) or 0),
            "requests": int(session.scalar(select(func.count(ServiceRequest.id))) or 0),
            "orders": int(session.scalar(select(func.count(ServiceOrder.id))) or 0),
            "lots": int(session.scalar(select(func.count(WarehouseLot.id))) or 0),
        }

    base_now = now()
    adm = create_bootstrap_admin(
        session,
        username="uat_adm",
        display_name="UAT Admin",
        password=default_password,
    )
    adm.must_change_password = False
    session.commit()
    aa = Actor(adm.id, adm.username, ActorType.HUMAN, frozenset({RoleCode.ADM}))

    users: dict[str, User] = {"ADM": adm}
    for role in ("SAL", "DSP", "WHS", "FIN", "MGR"):
        users[role] = create_user(
            session,
            actor=aa,
            username=f"uat_{role.lower()}",
            display_name=f"UAT {role}",
            password=default_password,
            role_codes=[role],
            must_change_password=False,
        )
    create_user(
        session,
        actor=aa,
        username="uat_dual",
        display_name="UAT Dual SAL+DSP",
        password=default_password,
        role_codes=["SAL", "DSP"],
        must_change_password=False,
    )
    locked_u = create_user(
        session,
        actor=aa,
        username="uat_locked",
        display_name="UAT Locked Account",
        password=default_password,
        role_codes=["SAL"],
        must_change_password=False,
    )
    locked_u.status = "LOCKED"
    session.commit()

    actors = {
        role: Actor(u.id, u.username, ActorType.HUMAN, frozenset({RoleCode(role)}))
        for role, u in users.items()
    }

    # Feature flags baseline (disabled by default per Phase 1)
    update_feature_flag(
        session,
        actor=aa,
        key="ai.enabled",
        enabled=False,
        description="Stage 2 global switch (off in Phase 1)",
        allowed_roles=["SAL", "DSP", "WHS", "FIN", "MGR"],
        reason="UAT baseline",
    )

    # Catalogs
    vt_2t = create_vehicle_type(
        session,
        actor=aa,
        payload=VehicleTypeCreate(
            code="VT2T", name="Xe tai 2 tan", default_capacity_kg=Decimal("2000")
        ),
    )
    vt_5t = create_vehicle_type(
        session,
        actor=aa,
        payload=VehicleTypeCreate(
            code="VT5T", name="Xe tai 5 tan", default_capacity_kg=Decimal("5000")
        ),
    )
    u_kien = create_unit(session, actor=aa, payload=UnitCreate(code="KIEN", name="Kien"))
    u_pallet = create_unit(session, actor=aa, payload=UnitCreate(code="PALLET", name="Pallet"))

    # Fleet & drivers (>=6 vehicles, >=4 drivers)
    vehicles = []
    for _idx, (plate, vt_id, cap) in enumerate(
        [
            ("51D-100.01", vt_2t.id, Decimal("2000")),
            ("51D-100.02", vt_2t.id, Decimal("2000")),
            ("51C-200.01", vt_5t.id, Decimal("5000")),
            ("51C-200.02", vt_5t.id, Decimal("5000")),
            ("51C-200.03", vt_5t.id, Decimal("5000")),
            ("51C-200.04", vt_5t.id, Decimal("5000")),
        ],
        start=1,
    ):
        v = create_vehicle(
            session,
            actor=actors["DSP"],
            payload=VehicleCreate(plate=plate, vehicle_type_id=vt_id, capacity_kg=cap),
        )
        vehicles.append(v)
    update_vehicle(
        session,
        actor=actors["DSP"],
        vehicle_id=vehicles[4].id,
        payload=VehicleUpdate(status="MAINTENANCE", version=vehicles[4].version),
    )
    update_vehicle(
        session,
        actor=actors["DSP"],
        vehicle_id=vehicles[5].id,
        payload=VehicleUpdate(status="INACTIVE", version=vehicles[5].version),
    )

    drivers = []
    for idx in range(1, 5):
        d = create_driver(
            session,
            actor=actors["DSP"],
            payload=DriverCreate(name=f"Tai xe UAT {idx}", phone=f"090800010{idx}"),
        )
        drivers.append(d)
    update_driver(
        session,
        actor=actors["DSP"],
        driver_id=drivers[3].id,
        payload=DriverUpdate(status="INACTIVE", version=drivers[3].version),
    )

    # Customers (>=5, incl. individual, business, inactive/retired, duplicate contact)
    customers = []
    for name, ctype, phone, dup_reason in [
        ("Cong ty Minh Phat", "BUSINESS", "0909100001", None),
        ("Cong ty An Khang", "BUSINESS", "0909100002", None),
        ("Nguyen Van Minh", "INDIVIDUAL", "0909100003", None),
        ("Chi nhanh Minh Phat", "BUSINESS", "0909100001", "Chi nhanh rieng UAT"),
        ("Cong ty Tam Ngung", "BUSINESS", "0909100005", None),
    ]:
        customers.append(
            create_customer(
                session,
                actor=actors["SAL"],
                payload=CustomerCreate(
                    customer_type=ctype,
                    name=name,
                    contact_person="Dai dien",
                    phone=phone,
                    duplicate_override_reason=dup_reason,
                ),
            )
        )

    # CMS pages (3 services + FAQ + hidden draft)
    for slug, ptype, stype, title, st_val in [
        ("transport", "SERVICE_TRANSPORT", "TRANSPORT", "Dich vu van tai hang hoa", "PUBLISHED"),
        ("rental", "SERVICE_RENTAL", "RENTAL", "Dich vu cho thue xe tai", "PUBLISHED"),
        ("warehouse", "SERVICE_WAREHOUSE", "WAREHOUSE", "Dich vu kho trung chuyen", "PUBLISHED"),
        ("faq-uat", "FAQ", None, "Cau hoi thuong gap", "PUBLISHED"),
        ("promo-hidden", "FAQ", None, "Khuyen mai nhap", "DRAFT"),
    ]:
        page = create_cms_page(
            session,
            actor=aa,
            payload=CmsPageCreate(
                slug=slug,
                page_type=ptype,
                service_type=stype,
                title=title,
                body_html=f"<p>{title}</p>",
                status=st_val,
            ),
        )
        db_page = session.get(CmsPage, page.id)
        assert db_page is not None

    # Helper for creating confirmed orders across all 3 services
    def _create_order(
        stype: str,
        cust_idx: int,
        start_offset_days: int,
        unit_price: int,
        *,
        pickup_whs: bool = False,
        due_days_offset: int = 10,
    ) -> dict[str, Any]:
        st = base_now + timedelta(days=start_offset_days)
        en = st + timedelta(hours=8)
        payload = InternalRequestCreate(
            service_type=stype,
            customer_id=customers[cust_idx].id,
            customer_name=customers[cust_idx].name,
            contact_person="Dai dien",
            phone=customers[cust_idx].phone_raw,
            transport=(
                TransportDetailInput(
                    pickup_location="Kho Tan Binh" if pickup_whs else "Q1 TP.HCM",
                    delivery_location="KCN Song Than",
                    pickup_is_warehouse=pickup_whs,
                    cargo_description="Hang UAT",
                    estimated_weight_kg=Decimal("1200"),
                    expected_pickup_at=st,
                )
                if stype == "TRANSPORT"
                else None
            ),
            rental=(
                RentalDetailInput(
                    desired_vehicle_type_id=vt_2t.id,
                    expected_start_at=st,
                    expected_end_at=st + timedelta(days=2),
                    usage_purpose="Van chuyen noi bo",
                )
                if stype == "RENTAL"
                else None
            ),
            warehouse=(
                WarehouseDetailInput(
                    cargo_summary="Lo hang UAT 100 kien",
                    expected_inbound_at=st,
                    expected_outbound_at=st + timedelta(days=5),
                    lines=[
                        WarehouseLineInput(
                            item_code="UAT-A1",
                            item_name="Thiet bi A",
                            unit_id=u_kien.id,
                            expected_qty=100,
                        ),
                        WarehouseLineInput(
                            item_code="UAT-B1",
                            item_name="Pallet B",
                            unit_id=u_pallet.id,
                            expected_qty=5,
                        ),
                    ],
                )
                if stype == "WAREHOUSE"
                else None
            ),
        )
        req = create_internal_request(session, actor=actors["SAL"], payload=payload)
        q = create_quote_draft(
            session,
            actor=actors["SAL"],
            payload=QuoteCreate(
                request_id=req.id,
                planned_start_at=st,
                planned_end_at=(st + timedelta(days=2)) if stype == "RENTAL" else en,
                valid_until=(base_now + timedelta(days=30)).date(),
                payment_due_date=(base_now + timedelta(days=due_days_offset)).date(),
                lines=[
                    QuoteLineInput(
                        description=f"Dich vu {stype}",
                        unit_label="Goi",
                        quantity=Decimal("1"),
                        unit_price=unit_price,
                    )
                ],
            ),
        )
        send_quote(session, actor=actors["SAL"], quote_id=q.id)
        acc = respond_to_quote(
            session,
            actor=actors["SAL"],
            quote_id=q.id,
            payload=QuoteRespondPayload(
                outcome="ACCEPTED",
                channel="EMAIL",
                responded_at=base_now,
                summary="Dong y bao gia",
            ),
        )
        return {"request_id": req.id, "order_id": int(acc["order_id"])}

    # 3 incomplete / closed-lost / rejected extra requests -> >=12 total requests
    create_internal_request(
        session,
        actor=actors["SAL"],
        payload=InternalRequestCreate(
            service_type="TRANSPORT",
            customer_name="Khach thieu thong tin",
            contact_person="Anh Huy",
            phone="0909555666",
        ),
    )
    lost_req = create_internal_request(
        session,
        actor=actors["SAL"],
        payload=InternalRequestCreate(
            service_type="RENTAL",
            customer_id=customers[1].id,
            customer_name=customers[1].name,
            contact_person="Chi Ha",
            phone="0909100002",
        ),
    )
    transition_request_status(
        session,
        actor=actors["SAL"],
        request_id=lost_req.id,
        to_status="CLOSED_LOST",
        expected_version=lost_req.version,
        closed_lost_reason="Khach doi ke hoach",
    )
    rej_req = create_internal_request(
        session,
        actor=actors["SAL"],
        payload=InternalRequestCreate(
            service_type="TRANSPORT",
            customer_id=customers[2].id,
            customer_name=customers[2].name,
            contact_person="Van Minh",
            phone="0909100003",
            transport=TransportDetailInput(
                pickup_location="Q3",
                delivery_location="Q9",
                cargo_description="Hang mau",
                estimated_weight_kg=Decimal("500"),
                expected_pickup_at=base_now + timedelta(days=20),
            ),
        ),
    )
    q_rej = create_quote_draft(
        session,
        actor=actors["SAL"],
        payload=QuoteCreate(
            request_id=rej_req.id,
            planned_start_at=base_now + timedelta(days=20),
            planned_end_at=base_now + timedelta(days=20, hours=6),
            valid_until=(base_now + timedelta(days=30)).date(),
            lines=[
                QuoteLineInput(
                    description="VC mau",
                    unit_label="Chuyen",
                    quantity=Decimal("1"),
                    unit_price=900000,
                )
            ],
        ),
    )
    send_quote(session, actor=actors["SAL"], quote_id=q_rej.id)
    respond_to_quote(
        session,
        actor=actors["SAL"],
        quote_id=q_rej.id,
        payload=QuoteRespondPayload(
            outcome="REJECTED",
            channel="PHONE",
            responded_at=base_now,
            summary="Gia cao",
        ),
    )

    # 9 orders (3 TRANSPORT, 3 RENTAL, 3 WAREHOUSE) across varied lifecycle & payment states
    t1 = _create_order("TRANSPORT", 0, 2, 2000000, pickup_whs=True)
    t2 = _create_order("TRANSPORT", 1, 4, 3000000)
    t3 = _create_order("TRANSPORT", 2, 6, 1500000)

    r1 = _create_order("RENTAL", 0, 10, 3000000)
    r2 = _create_order("RENTAL", 1, 15, 2500000)
    _ = _create_order("RENTAL", 2, 22, 1800000)

    w1 = _create_order("WAREHOUSE", 0, 1, 4000000)
    w2 = _create_order("WAREHOUSE", 1, 3, 2500000)
    _ = _create_order("WAREHOUSE", 3, 5, 1200000)

    # Transport 1 assigned -> PICKED_UP -> DELIVERED -> COMPLETED (completed-with-balance!)
    trip1 = session.scalar(select(TransportTrip).where(TransportTrip.order_id == t1["order_id"]))
    assert trip1 is not None
    trip1 = assign_trip(
        session,
        actor=actors["DSP"],
        trip_id=trip1.id,
        payload=TripAssignPayload(
            vehicle_id=vehicles[0].id, driver_id=drivers[0].id, version=trip1.version
        ),
    )
    t1_start = base_now + timedelta(days=2)
    with frozen_clock(t1_start + timedelta(hours=6)):
        for m_type, hrs in [
            ("PICKED_UP", 1),
            ("IN_TRANSIT", 2),
            ("DELIVERED", 4),
            ("COMPLETED", 5),
        ]:
            ts = t1_start + timedelta(hours=hrs)
            trip1 = record_milestone(
                session,
                actor=actors["DSP"],
                trip_id=trip1.id,
                payload=TripMilestonePayload(
                    milestone_type=m_type,
                    occurred_at=ts,
                    actual_released_at=ts if m_type == "COMPLETED" else None,
                    party_name="Cang Cat Lai" if m_type == "DELIVERED" else None,
                    delivery_result="SUCCESS" if m_type == "DELIVERED" else None,
                    version=trip1.version,
                ),
                evidence_bytes=b"%PDF-1.4\n%" if m_type == "DELIVERED" else None,
                evidence_filename="pod.pdf" if m_type == "DELIVERED" else None,
            )

    # Transport 2 cancelled before execution
    cr = propose_cancel_order(
        session,
        actor=actors["SAL"],
        order_id=t2["order_id"],
        reason="Khach huy chuyen",
    )
    decide_cancel_order(
        session,
        actor=actors["MGR"],
        cancel_request_id=cr.id,
        decision="CONFIRMED",
        decision_reason="Dong y huy",
        expected_version=cr.version,
    )

    # Transport 3 assigned + approved surcharge + partial payment + reversed payment
    trip3 = session.scalar(select(TransportTrip).where(TransportTrip.order_id == t3["order_id"]))
    assert trip3 is not None
    assign_trip(
        session,
        actor=actors["DSP"],
        trip_id=trip3.id,
        payload=TripAssignPayload(
            vehicle_id=vehicles[1].id, driver_id=drivers[1].id, version=trip3.version
        ),
    )
    sur = propose_surcharge(
        session,
        actor=actors["SAL"],
        order_id=t3["order_id"],
        amount=300000,
        reason="Phi cho hang",
        evidence_bytes=b"%PDF-1.4\n%",
        evidence_filename="sur.pdf",
    )
    decide_surcharge(
        session,
        actor=actors["MGR"],
        surcharge_id=sur.id,
        decision="APPROVED",
        decision_note="OK",
        expected_version=sur.version,
    )
    pay_rev = record_payment(
        session,
        actor=actors["FIN"],
        order_id=t3["order_id"],
        payload=PaymentRecordCreate(
            amount=500000,
            payment_method="CASH",
            occurred_at=base_now - timedelta(minutes=10),
        ),
    )
    reverse_payment(
        session,
        actor=actors["FIN"],
        payment_id=pay_rev.id,
        reason="Nhap nham so tien",
    )

    # Payments: r1 PARTIAL, r2 PAID
    rnt1 = session.scalar(select(RentalRecord).where(RentalRecord.order_id == r1["order_id"]))
    assert rnt1 is not None
    hold_rental_vehicle(
        session,
        actor=actors["DSP"],
        rental_id=rnt1.id,
        payload=RentalHoldPayload(vehicle_id=vehicles[0].id, version=rnt1.version),
    )
    record_payment(
        session,
        actor=actors["FIN"],
        order_id=r1["order_id"],
        payload=PaymentRecordCreate(
            amount=1000000,
            payment_method="BANK_TRANSFER",
            reference_no="UAT-DEP-R1",
            occurred_at=base_now - timedelta(minutes=5),
        ),
    )
    record_payment(
        session,
        actor=actors["FIN"],
        order_id=r2["order_id"],
        payload=PaymentRecordCreate(
            amount=2500000,
            payment_method="BANK_TRANSFER",
            reference_no="UAT-FULL-R2",
            occurred_at=base_now - timedelta(minutes=5),
        ),
    )

    # Warehouse lot 1: multi inbound + partial outbound + adjustment
    lot1 = session.scalar(select(WarehouseLot).where(WarehouseLot.order_id == w1["order_id"]))
    assert lot1 is not None
    lines1 = list(
        session.scalars(select(LotLine).where(LotLine.lot_id == lot1.id).order_by(LotLine.id))
    )
    d_in1, d_in1_lines = create_warehouse_doc_draft(
        session,
        actor=actors["WHS"],
        lot_id=lot1.id,
        payload=WarehouseDocCreatePayload(
            doc_type="INBOUND",
            occurred_at=base_now - timedelta(minutes=30),
            counterparty_name="Kho nguon UAT",
            lines=[
                WarehouseDocLineInput(lot_line_id=lines1[0].id, quantity=60),
                WarehouseDocLineInput(lot_line_id=lines1[1].id, quantity=5),
            ],
        ),
    )
    post_warehouse_doc(
        session,
        actor=actors["WHS"],
        doc_id=d_in1.id,
        payload=WarehouseDocPostPayload(version=d_in1.version),
    )
    d_in2, _ = create_warehouse_doc_draft(
        session,
        actor=actors["WHS"],
        lot_id=lot1.id,
        payload=WarehouseDocCreatePayload(
            doc_type="INBOUND",
            occurred_at=base_now - timedelta(minutes=20),
            counterparty_name="Kho nguon UAT dot 2",
            lines=[WarehouseDocLineInput(lot_line_id=lines1[0].id, quantity=40)],
        ),
    )
    post_warehouse_doc(
        session,
        actor=actors["WHS"],
        doc_id=d_in2.id,
        payload=WarehouseDocPostPayload(version=d_in2.version),
    )
    d_out, _ = create_warehouse_doc_draft(
        session,
        actor=actors["WHS"],
        lot_id=lot1.id,
        payload=WarehouseDocCreatePayload(
            doc_type="OUTBOUND",
            occurred_at=base_now - timedelta(minutes=10),
            counterparty_name="Xuat mot phan UAT",
            lines=[WarehouseDocLineInput(lot_line_id=lines1[0].id, quantity=30)],
        ),
    )
    post_warehouse_doc(
        session,
        actor=actors["WHS"],
        doc_id=d_out.id,
        payload=WarehouseDocPostPayload(version=d_out.version),
    )
    adj = create_adjustment_request(
        session,
        actor=actors["WHS"],
        lot_id=lot1.id,
        payload=AdjustmentCreatePayload(
            source_document_id=d_in1.id,
            source_doc_line_id=d_in1_lines[0].id,
            adjustment_type="REDUCE_INBOUND",
            quantity=2,
            reason="Dieu chinh kiem dem UAT",
        ),
    )
    decide_adjustment_request(
        session,
        actor=actors["MGR"],
        adj_id=adj.id,
        payload=AdjustmentDecidePayload(
            decision="APPROVED", decision_note="Duyet UAT", version=adj.version
        ),
    )

    # Warehouse lot 2: full inbound + full outbound -> zero stock waiting close
    lot2 = session.scalar(select(WarehouseLot).where(WarehouseLot.order_id == w2["order_id"]))
    assert lot2 is not None
    lines2 = list(
        session.scalars(select(LotLine).where(LotLine.lot_id == lot2.id).order_by(LotLine.id))
    )
    d2_in, _ = create_warehouse_doc_draft(
        session,
        actor=actors["WHS"],
        lot_id=lot2.id,
        payload=WarehouseDocCreatePayload(
            doc_type="INBOUND",
            occurred_at=base_now - timedelta(minutes=25),
            counterparty_name="Nhap lot 2",
            lines=[WarehouseDocLineInput(lot_line_id=lines2[0].id, quantity=50)],
        ),
    )
    post_warehouse_doc(
        session,
        actor=actors["WHS"],
        doc_id=d2_in.id,
        payload=WarehouseDocPostPayload(version=d2_in.version),
    )
    d2_out, _ = create_warehouse_doc_draft(
        session,
        actor=actors["WHS"],
        lot_id=lot2.id,
        payload=WarehouseDocCreatePayload(
            doc_type="OUTBOUND",
            occurred_at=base_now - timedelta(minutes=15),
            counterparty_name="Xuat het lot 2",
            lines=[WarehouseDocLineInput(lot_line_id=lines2[0].id, quantity=50)],
        ),
    )
    post_warehouse_doc(
        session,
        actor=actors["WHS"],
        doc_id=d2_out.id,
        payload=WarehouseDocPostPayload(version=d2_out.version),
    )

    seed_stage2_risk_demo_cases(session)

    return {
        "users": int(session.scalar(select(func.count(User.id))) or 0),
        "requests": int(session.scalar(select(func.count(ServiceRequest.id))) or 0),
        "orders": int(session.scalar(select(func.count(ServiceOrder.id))) or 0),
        "lots": int(session.scalar(select(func.count(WarehouseLot.id))) or 0),
    }


def seed_stage2_risk_demo_cases(session: Session) -> dict[str, bool]:
    """Idempotently seed 3 real SRS-valid risky records for Stage 2 PAD-04/PAD-05 live demos.

    Preserves 100% of PostgreSQL constraints and I-1..I-6 invariants:
      1. PAD-05 COMPLETED_UNPAID_OVERDUE: completed order with past due_date and unpaid balance.
      2. PAD-05 TIGHT_VEHICLE_TURNAROUND: HELD booking 30 min after another HELD booking.
      3. PAD-04 BACKDATED_WAREHOUSE_DOC: POSTED inbound receipt with occurred_at = entered_at - 72h.
    """
    created = {
        "completed_overdue_order": False,
        "tight_turnaround_booking": False,
        "backdated_warehouse_doc": False,
    }
    sal_u = session.scalar(select(User).where(User.username == "uat_sal"))
    dsp_u = session.scalar(select(User).where(User.username == "uat_dsp"))
    whs_u = session.scalar(select(User).where(User.username == "uat_whs"))
    fin_u = session.scalar(select(User).where(User.username == "uat_fin"))
    if not all((sal_u, dsp_u, whs_u, fin_u)):
        return created
    assert sal_u and dsp_u and whs_u and fin_u

    sal_actor = Actor(sal_u.id, sal_u.username, ActorType.HUMAN, frozenset({RoleCode.SAL}))
    dsp_actor = Actor(dsp_u.id, dsp_u.username, ActorType.HUMAN, frozenset({RoleCode.DSP}))
    whs_actor = Actor(whs_u.id, whs_u.username, ActorType.HUMAN, frozenset({RoleCode.WHS}))
    fin_actor = Actor(fin_u.id, fin_u.username, ActorType.HUMAN, frozenset({RoleCode.FIN}))

    cust = session.scalar(select(Customer).order_by(Customer.id.asc()))
    veh1 = session.scalar(
        select(Vehicle).where(Vehicle.status == "ACTIVE").order_by(Vehicle.id.asc())
    )
    drv_list = list(
        session.scalars(
            select(Driver).where(Driver.status == "ACTIVE").order_by(Driver.id.asc())
        ).all()
    )
    if not cust or not veh1 or len(drv_list) < 2:
        return created

    base_now = now()

    # 1. Completed order with overdue unpaid balance (PAD-05 COMPLETED_UNPAID_OVERDUE)
    existing_overdue = session.scalar(
        select(ServiceOrder).where(
            ServiceOrder.status == "COMPLETED",
            ServiceOrder.due_date < base_now.date(),
            ServiceOrder.collected_total < ServiceOrder.quoted_amount,
        )
    )
    if existing_overdue is None:
        past_t = base_now - timedelta(days=14)
        with frozen_clock(past_t):
            req = create_internal_request(
                session,
                actor=sal_actor,
                payload=InternalRequestCreate(
                    service_type="TRANSPORT",
                    customer_id=cust.id,
                    customer_name=cust.name,
                    contact_person="Dai dien",
                    phone=cust.phone_raw,
                    transport=TransportDetailInput(
                        pickup_location="KCN Tan Binh",
                        delivery_location="Cang Cat Lai",
                        pickup_is_warehouse=False,
                        cargo_description="Thiet bi cong nghiep (case rui ro qua han PAD-05)",
                        estimated_weight_kg=Decimal("1500"),
                        expected_pickup_at=past_t + timedelta(hours=2),
                    ),
                ),
            )
            q = create_quote_draft(
                session,
                actor=sal_actor,
                payload=QuoteCreate(
                    request_id=req.id,
                    planned_start_at=past_t + timedelta(hours=2),
                    planned_end_at=past_t + timedelta(hours=10),
                    valid_until=(past_t + timedelta(days=3)).date(),
                    payment_due_date=(base_now - timedelta(days=5)).date(),
                    lines=[
                        QuoteLineInput(
                            description="Cuoc van tai PAD-05",
                            unit_label="Chuyen",
                            quantity=Decimal("1"),
                            unit_price=3_500_000,
                        )
                    ],
                ),
            )
            send_quote(session, actor=sal_actor, quote_id=q.id)
            acc = respond_to_quote(
                session,
                actor=sal_actor,
                quote_id=q.id,
                payload=QuoteRespondPayload(
                    outcome="ACCEPTED",
                    channel="EMAIL",
                    responded_at=past_t,
                    summary="Dong y bao gia (case rui ro PAD-05)",
                ),
            )
            order_id = int(acc["order_id"])
            trip = session.scalar(select(TransportTrip).where(TransportTrip.order_id == order_id))
            assert trip is not None
            trip = assign_trip(
                session,
                actor=dsp_actor,
                trip_id=trip.id,
                payload=TripAssignPayload(
                    vehicle_id=veh1.id,
                    driver_id=drv_list[0].id,
                    version=trip.version,
                ),
            )
        with frozen_clock(past_t + timedelta(hours=9)):
            for m_type, offset_h in (
                ("PICKED_UP", 3),
                ("IN_TRANSIT", 4),
                ("DELIVERED", 7),
                ("COMPLETED", 8),
            ):
                ts = past_t + timedelta(hours=offset_h)
                trip = record_milestone(
                    session,
                    actor=dsp_actor,
                    trip_id=trip.id,
                    payload=TripMilestonePayload(
                        milestone_type=m_type,
                        occurred_at=ts,
                        actual_released_at=ts if m_type == "COMPLETED" else None,
                        party_name="Cang Cat Lai" if m_type == "DELIVERED" else None,
                        delivery_result="SUCCESS" if m_type == "DELIVERED" else None,
                        version=trip.version,
                    ),
                    evidence_bytes=b"%PDF-1.4\n%" if m_type == "DELIVERED" else None,
                    evidence_filename="pod_risk.pdf" if m_type == "DELIVERED" else None,
                )
            record_payment(
                session,
                actor=fin_actor,
                order_id=order_id,
                payload=PaymentRecordCreate(
                    amount=1_000_000,
                    payment_method="BANK_TRANSFER",
                    reference_no="VCB-PAD05-DEMO",
                    occurred_at=past_t + timedelta(hours=8, minutes=30),
                    note="Thu 1 phan (con no qua han 2.500.000 d cho PAD-05)",
                ),
            )
        created["completed_overdue_order"] = True

    # 2. Tight vehicle turnaround < 60 min on veh1 (PAD-05 TIGHT_VEHICLE_TURNAROUND / BR-09)
    veh1_held = list(
        session.scalars(
            select(ResourceBooking)
            .where(ResourceBooking.vehicle_id == veh1.id, ResourceBooking.status == "HELD")
            .order_by(ResourceBooking.start_at.asc())
        ).all()
    )
    has_tight = any(
        0.0 <= (veh1_held[i + 1].start_at - veh1_held[i].end_at).total_seconds() / 60.0 < 60.0
        for i in range(len(veh1_held) - 1)
    )
    if not has_tight and veh1_held:
        anchor_end = veh1_held[-1].end_at
        tight_start = anchor_end + timedelta(minutes=30)
        tight_end = tight_start + timedelta(hours=6)
        req_t = create_internal_request(
            session,
            actor=sal_actor,
            payload=InternalRequestCreate(
                service_type="TRANSPORT",
                customer_id=cust.id,
                customer_name=cust.name,
                contact_person="Dai dien",
                phone=cust.phone_raw,
                transport=TransportDetailInput(
                    pickup_location="Kho Song Than",
                    delivery_location="Cang Hiep Phuoc",
                    pickup_is_warehouse=False,
                    cargo_description="Hang quay dau xe sat gio 30 phut (PAD-05 BR-09)",
                    estimated_weight_kg=Decimal("1200"),
                    expected_pickup_at=tight_start,
                ),
            ),
        )
        q_t = create_quote_draft(
            session,
            actor=sal_actor,
            payload=QuoteCreate(
                request_id=req_t.id,
                planned_start_at=tight_start,
                planned_end_at=tight_end,
                valid_until=(base_now + timedelta(days=7)).date(),
                payment_due_date=(base_now + timedelta(days=14)).date(),
                lines=[
                    QuoteLineInput(
                        description="Cuoc van tai sat gio",
                        unit_label="Chuyen",
                        quantity=Decimal("1"),
                        unit_price=2_200_000,
                    )
                ],
            ),
        )
        send_quote(session, actor=sal_actor, quote_id=q_t.id)
        acc_t = respond_to_quote(
            session,
            actor=sal_actor,
            quote_id=q_t.id,
            payload=QuoteRespondPayload(
                outcome="ACCEPTED",
                channel="EMAIL",
                responded_at=base_now,
                summary="Dong y bao gia chuyen sat gio",
            ),
        )
        ord_t_id = int(acc_t["order_id"])
        trp_t = session.scalar(select(TransportTrip).where(TransportTrip.order_id == ord_t_id))
        assert trp_t is not None
        assign_trip(
            session,
            actor=dsp_actor,
            trip_id=trp_t.id,
            payload=TripAssignPayload(
                vehicle_id=veh1.id,
                driver_id=drv_list[1].id,
                version=trp_t.version,
            ),
        )
        created["tight_turnaround_booking"] = True

    # 3. Backdated warehouse receipt > 48h lag (PAD-04 BACKDATED_WAREHOUSE_DOC)
    all_docs = list(session.scalars(select(WarehouseDocument)).all())
    has_backdated = any(
        d.occurred_at is not None
        and d.entered_at is not None
        and (d.entered_at - d.occurred_at).total_seconds() / 3600.0 > 48.0
        for d in all_docs
    )
    if not has_backdated:
        target_lot = session.scalar(
            select(WarehouseLot)
            .where(WarehouseLot.closed_no_more_receipts.is_(False))
            .order_by(WarehouseLot.id.desc())
        )
        if target_lot is not None:
            t_line = session.scalar(
                select(LotLine).where(LotLine.lot_id == target_lot.id).order_by(LotLine.id.asc())
            )
            if t_line is not None:
                doc_draft, _ = create_warehouse_doc_draft(
                    session,
                    actor=whs_actor,
                    lot_id=target_lot.id,
                    payload=WarehouseDocCreatePayload(
                        doc_type="INBOUND",
                        occurred_at=base_now - timedelta(hours=72),
                        counterparty_name="Phieu nhap ghi lui 72 gio (PAD-04 demo)",
                        condition_note="Nhap bo sung chung tu tre 72h de kiem chung PAD-04",
                        lines=[WarehouseDocLineInput(lot_line_id=t_line.id, quantity=20)],
                    ),
                )
                post_warehouse_doc(
                    session,
                    actor=whs_actor,
                    doc_id=doc_draft.id,
                    payload=WarehouseDocPostPayload(version=doc_draft.version),
                )
                created["backdated_warehouse_doc"] = True

    return created


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed UAT dataset (08_Acceptance §2)")
    parser.add_argument(
        "--with-risk-cases",
        action="store_true",
        help="Ensure live Stage 2 PAD-04/PAD-05 risky demo cases exist on an already-seeded DB",
    )
    args = parser.parse_args()
    engine = get_engine()
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    with factory() as session:
        summary = seed_uat_data(session)
        risks = seed_stage2_risk_demo_cases(session) if args.with_risk_cases else {}
        print(f"UAT seed complete: {summary} | risk_cases={risks}")


if __name__ == "__main__":
    main()
