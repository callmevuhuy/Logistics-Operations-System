"""Concurrency barrier test: simultaneous payments never exceed receivable (BR-13, NFR-05)."""

from datetime import UTC, date, datetime
from decimal import Decimal

from sqlalchemy.orm import Session, sessionmaker

from app.core.errors import AppError
from app.core.permissions import Actor, ActorType, RoleCode
from app.modules.admin.service import create_bootstrap_admin, create_user
from app.modules.customers.schemas import CustomerCreate
from app.modules.customers.service import create_customer
from app.modules.orders.models import ServiceOrder
from app.modules.orders.service import get_order_balance_row
from app.modules.payments.schemas import PaymentRecordCreate
from app.modules.payments.service import record_payment
from app.modules.quotes.schemas import QuoteCreate, QuoteLineInput, QuoteRespondPayload
from app.modules.quotes.service import create_quote_draft, respond_to_quote, send_quote
from app.modules.requests.schemas import InternalRequestCreate, TransportDetailInput
from app.modules.requests.service import create_internal_request
from tests.conftest import run_with_barrier


def test_concurrent_payments_block_over_collection(
    clean_db: Session, db_session_factory: sessionmaker[Session]
) -> None:
    adm = create_bootstrap_admin(
        clean_db, username="adm_cp", display_name="ADM", password="Password123!"
    )
    adm_actor = Actor(
        user_id=adm.id,
        username=adm.username,
        actor_type=ActorType.HUMAN,
        roles=frozenset({RoleCode.ADM}),
    )
    sal = create_user(
        clean_db,
        actor=adm_actor,
        username="sal_cp",
        display_name="SAL",
        password="Password123!",
        role_codes=["SAL"],
        must_change_password=False,
    )
    fin = create_user(
        clean_db,
        actor=adm_actor,
        username="fin_cp",
        display_name="FIN",
        password="Password123!",
        role_codes=["FIN"],
        must_change_password=False,
    )
    sal_actor = Actor(
        user_id=sal.id,
        username=sal.username,
        actor_type=ActorType.HUMAN,
        roles=frozenset({RoleCode.SAL}),
    )
    fin_actor = Actor(
        user_id=fin.id,
        username=fin.username,
        actor_type=ActorType.HUMAN,
        roles=frozenset({RoleCode.FIN}),
    )

    cus = create_customer(
        clean_db,
        actor=sal_actor,
        payload=CustomerCreate(
            customer_type="BUSINESS",
            name="Pay Conc Co",
            contact_person="Binh",
            phone="0909666777",
        ),
    )
    req = create_internal_request(
        clean_db,
        actor=sal_actor,
        payload=InternalRequestCreate(
            service_type="TRANSPORT",
            customer_id=cus.id,
            customer_name="Pay Conc Co",
            contact_person="Binh",
            phone="0909666777",
            transport=TransportDetailInput(
                pickup_location="A",
                delivery_location="B",
                cargo_description="Goods",
                estimated_weight_kg=Decimal("100.000"),
                expected_pickup_at=datetime(2026, 9, 1, 8, 0, tzinfo=UTC),
            ),
        ),
    )
    q = create_quote_draft(
        clean_db,
        actor=sal_actor,
        payload=QuoteCreate(
            request_id=req.id,
            planned_start_at=datetime(2026, 9, 1, 8, 0, tzinfo=UTC),
            planned_end_at=datetime(2026, 9, 1, 16, 0, tzinfo=UTC),
            valid_until=date(2026, 12, 31),
            lines=[
                QuoteLineInput(
                    description="Freight",
                    unit_label="Trip",
                    quantity=Decimal("1.000"),
                    unit_price=1000000,
                )
            ],
        ),
    )
    send_quote(clean_db, actor=sal_actor, quote_id=q.id)
    acc = respond_to_quote(
        clean_db,
        actor=sal_actor,
        quote_id=q.id,
        payload=QuoteRespondPayload(
            outcome="ACCEPTED",
            channel="PHONE",
            responded_at=datetime(2026, 6, 1, 9, 0, tzinfo=UTC),
            summary="OK",
        ),
    )
    order_id = int(acc["order_id"])

    def _pay(key: str) -> str:
        with db_session_factory() as s:
            try:
                p = record_payment(
                    s,
                    actor=fin_actor,
                    order_id=order_id,
                    idempotency_key=key,
                    payload=PaymentRecordCreate(
                        amount=700000,
                        payment_method="CASH",
                        occurred_at=datetime(2026, 6, 1, 10, 0, tzinfo=UTC),
                    ),
                )
                return f"OK:{p.code}"
            except AppError as exc:
                return f"ERR:{exc.code}"

    outcomes = run_with_barrier([lambda: _pay("cp-1"), lambda: _pay("cp-2")])
    assert len([o for o in outcomes if o.startswith("OK:")]) == 1
    assert len([o for o in outcomes if o == "ERR:OVER_COLLECTION"]) == 1

    clean_db.expire_all()
    order = clean_db.get(ServiceOrder, order_id)
    assert order is not None and order.collected_total == 700000
    assert get_order_balance_row(clean_db, order_id)["outstanding"] == 300000
