"""Customer service layer: phone/email normalization, duplicate warning, CRUD, history."""

import re

from sqlalchemy import func, select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.core.audit import emit_outbox, record_audit
from app.core.clock import local_today, now
from app.core.db import check_expected_version, set_db_session_context, translate_db_error
from app.core.errors import ConflictError, FieldError, NotFoundError, ValidationAppError
from app.core.pagination import PageParams, PageResult
from app.core.permissions import Actor
from app.core.sequences import next_code
from app.modules.customers.models import Customer
from app.modules.customers.policy import require_customer_reader, require_customer_writer
from app.modules.customers.schemas import CustomerCreate, CustomerUpdate

_PHONE_STRIP_RE = re.compile(r"[\s\-().]+")
_PHONE_VALID_RE = re.compile(r"^\+?[0-9]{8,15}$")
_EMAIL_VALID_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def normalize_phone(raw_phone: str) -> str:
    """Normalize Vietnamese/international phone numbers for duplicate detection (SAL-01)."""
    cleaned = _PHONE_STRIP_RE.sub("", raw_phone.strip())
    if not _PHONE_VALID_RE.match(cleaned):
        raise ValidationAppError(
            "Invalid phone number format.",
            fields=[
                FieldError(
                    field="phone",
                    message="Phone must contain 8-15 digits (optional leading +).",
                )
            ],
        )
    return cleaned


def normalize_email(raw_email: str | None) -> str | None:
    """Normalize optional email address and validate format."""
    if raw_email is None:
        return None
    cleaned = raw_email.strip().lower()
    if not cleaned:
        return None
    if not _EMAIL_VALID_RE.match(cleaned):
        raise ValidationAppError(
            "Invalid email address format.",
            fields=[FieldError(field="email", message="Invalid email address.")],
        )
    return cleaned


def find_duplicate_customers(
    session: Session,
    *,
    phone_normalized: str,
    email: str | None,
    exclude_id: int | None = None,
) -> list[Customer]:
    """Find potential duplicate customers by normalized phone or case-insensitive email (NEG-03)."""
    cond = Customer.phone_normalized == phone_normalized
    if email:
        cond = cond | (func.lower(Customer.email) == email.lower())
    stmt = select(Customer).where(cond)
    if exclude_id is not None:
        stmt = stmt.where(Customer.id != exclude_id)
    return list(session.scalars(stmt.order_by(Customer.id.asc())).all())


def list_customers(
    session: Session,
    *,
    actor: Actor,
    page_params: PageParams,
    search: str | None = None,
    status: str | None = None,
) -> PageResult[Customer]:
    require_customer_reader(actor)
    stmt = select(Customer)
    if search:
        term = f"%{search.strip().lower()}%"
        stmt = stmt.where(
            func.lower(Customer.code).like(term)
            | func.lower(Customer.name).like(term)
            | func.lower(Customer.contact_person).like(term)
            | Customer.phone_normalized.like(term)
            | func.lower(func.coalesce(Customer.email, "")).like(term)
        )
    if status:
        stmt = stmt.where(Customer.status == status.strip().upper())

    total = session.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    items = list(
        session.scalars(
            stmt.order_by(Customer.id.desc())
            .offset(page_params.offset)
            .limit(page_params.page_size)
        ).all()
    )
    return PageResult.build(items=items, total=total, params=page_params)


def get_customer(session: Session, *, actor: Actor, customer_id: int) -> Customer:
    require_customer_reader(actor)
    customer = session.get(Customer, customer_id)
    if customer is None:
        raise NotFoundError("Customer not found.")
    return customer


def create_customer(
    session: Session,
    *,
    actor: Actor,
    payload: CustomerCreate,
) -> Customer:
    """Create a customer with duplicate warning unless override reason given (SAL-01, NEG-03)."""
    require_customer_writer(actor)
    phone_norm = normalize_phone(payload.phone)
    email_norm = normalize_email(payload.email)
    override_reason = (
        payload.duplicate_override_reason.strip() if payload.duplicate_override_reason else None
    )

    dupes = find_duplicate_customers(session, phone_normalized=phone_norm, email=email_norm)
    if dupes and not override_reason:
        codes = ", ".join(d.code for d in dupes[:5])
        raise ConflictError(
            f"Potential duplicate customer(s) found ({codes}). "
            "Provide duplicate_override_reason to confirm creating a separate customer.",
            code="DUPLICATE_CUSTOMER",
        )

    current = now()
    set_db_session_context(session, actor=actor, today_override=local_today(current))
    cus_code = next_code(session, "CUS")
    customer = Customer(
        code=cus_code,
        customer_type=payload.customer_type,
        name=payload.name.strip(),
        contact_person=payload.contact_person.strip(),
        phone_raw=payload.phone.strip(),
        phone_normalized=phone_norm,
        email=email_norm,
        address=payload.address.strip() if payload.address else None,
        status="ACTIVE",
        duplicate_override_reason=override_reason,
        created_by_id=actor.user_id or 0,
        updated_by_id=actor.user_id or 0,
        created_at=current,
        updated_at=current,
        version=1,
    )
    session.add(customer)
    session.flush()
    record_audit(
        session,
        actor=actor,
        object_type="customer",
        object_id=customer.id,
        object_code=customer.code,
        action="CREATE",
        after_data={
            "code": customer.code,
            "customer_type": customer.customer_type,
            "name": customer.name,
            "status": customer.status,
        },
        reason=override_reason,
    )
    emit_outbox(
        session,
        event_type="customer.created",
        aggregate_type="customer",
        aggregate_id=customer.id,
        aggregate_code=customer.code,
        actor=actor,
        payload={"source": "INTERNAL"},
        occurred_at=current,
    )
    try:
        session.commit()
    except DBAPIError as exc:
        session.rollback()
        raise translate_db_error(exc) from exc
    session.refresh(customer)
    return customer


def update_customer(
    session: Session,
    *,
    actor: Actor,
    customer_id: int,
    payload: CustomerUpdate,
) -> Customer:
    """Update customer details or deactivate (BR-16) with optimistic locking."""
    require_customer_writer(actor)
    customer = session.get(Customer, customer_id)
    if customer is None:
        raise NotFoundError("Customer not found.")
    check_expected_version(customer.version, payload.version)

    before = {
        "customer_type": customer.customer_type,
        "name": customer.name,
        "contact_person": customer.contact_person,
        "phone_normalized": customer.phone_normalized,
        "email": customer.email,
        "status": customer.status,
    }
    if payload.customer_type is not None:
        customer.customer_type = payload.customer_type
    if payload.name is not None:
        customer.name = payload.name.strip()
    if payload.contact_person is not None:
        customer.contact_person = payload.contact_person.strip()
    if payload.phone is not None:
        customer.phone_raw = payload.phone.strip()
        customer.phone_normalized = normalize_phone(payload.phone)
    if payload.email is not None:
        customer.email = normalize_email(payload.email)
    if payload.address is not None:
        customer.address = payload.address.strip() or None
    if payload.status is not None:
        customer.status = payload.status

    current = now()
    customer.updated_by_id = actor.user_id or 0
    customer.updated_at = current
    customer.version += 1
    set_db_session_context(session, actor=actor, today_override=local_today(current))
    record_audit(
        session,
        actor=actor,
        object_type="customer",
        object_id=customer.id,
        object_code=customer.code,
        action="UPDATE",
        before_data=before,
        after_data={
            "customer_type": customer.customer_type,
            "name": customer.name,
            "contact_person": customer.contact_person,
            "phone_normalized": customer.phone_normalized,
            "email": customer.email,
            "status": customer.status,
        },
    )
    try:
        session.commit()
    except DBAPIError as exc:
        session.rollback()
        raise translate_db_error(exc) from exc
    session.refresh(customer)
    return customer
