"""Concurrency barrier test: two concurrent quote acceptances create strictly one order."""

from datetime import UTC, date, datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.errors import AppError
from app.core.permissions import Actor, ActorType, RoleCode
from app.modules.admin.service import create_bootstrap_admin, create_user
from app.modules.customers.schemas import CustomerCreate
from app.modules.customers.service import create_customer
from app.modules.orders.models import ServiceOrder
from app.modules.quotes.schemas import QuoteCreate, QuoteLineInput, QuoteRespondPayload
from app.modules.quotes.service import create_quote_draft, respond_to_quote, send_quote
from app.modules.requests.schemas import InternalRequestCreate, TransportDetailInput
from app.modules.requests.service import create_internal_request
from tests.conftest import run_with_barrier


def test_concurrent_quote_accept_single_order(
    clean_db: Session, db_session_factory: sessionmaker[Session]
) -> None:
    adm = create_bootstrap_admin(
        clean_db, username="adm_cq", display_name="ADM", password="Password123!"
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
        username="sal_cq",
        display_name="SAL CQ",
        password="Password123!",
        role_codes=["SAL"],
        must_change_password=False,
    )
    sal_actor = Actor(
        user_id=sal.id,
        username=sal.username,
        actor_type=ActorType.HUMAN,
        roles=frozenset({RoleCode.SAL}),
    )

    cus = create_customer(
        clean_db,
        actor=sal_actor,
        payload=CustomerCreate(
            customer_type="BUSINESS",
            name="Concurrent Co",
            contact_person="Anh A",
            phone="0909444555",
        ),
    )
    req = create_internal_request(
        clean_db,
        actor=sal_actor,
        payload=InternalRequestCreate(
            service_type="TRANSPORT",
            customer_id=cus.id,
            customer_name="Concurrent Co",
            contact_person="Anh A",
            phone="0909444555",
            transport=TransportDetailInput(
                pickup_location="A",
                delivery_location="B",
                cargo_description="Boxes",
                estimated_weight_kg=Decimal("500.000"),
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
                    unit_price=1500000,
                )
            ],
        ),
    )
    send_quote(clean_db, actor=sal_actor, quote_id=q.id)

    def _accept(key: str) -> str:
        with db_session_factory() as s:
            try:
                res = respond_to_quote(
                    s,
                    actor=sal_actor,
                    quote_id=q.id,
                    idempotency_key=key,
                    payload=QuoteRespondPayload(
                        outcome="ACCEPTED",
                        channel="PHONE",
                        responded_at=datetime(2026, 6, 1, 10, 0, tzinfo=UTC),
                        summary="OK",
                    ),
                )
                return f"OK:{res['order_code']}"
            except AppError as exc:
                return f"ERR:{exc.code}"

    outcomes = run_with_barrier([lambda: _accept("c-key-1"), lambda: _accept("c-key-2")])
    ok_list = [o for o in outcomes if o.startswith("OK:")]
    err_list = [o for o in outcomes if o.startswith("ERR:")]
    assert len(ok_list) == 1
    assert len(err_list) == 1
    assert len(clean_db.scalars(select(ServiceOrder)).all()) == 1
