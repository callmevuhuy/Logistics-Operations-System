"""REST API routes for customers (SAL-01, NEG-03)."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.pagination import PageParams, PageResult
from app.core.permissions import Actor
from app.modules.auth.deps import get_current_actor
from app.modules.customers import service as customer_service
from app.modules.customers.models import Customer
from app.modules.customers.policy import require_customer_reader
from app.modules.customers.schemas import (
    CustomerCreate,
    CustomerDuplicateOut,
    CustomerOut,
    CustomerUpdate,
)

router = APIRouter(prefix="/customers", tags=["customers"])


def _to_out(c: Customer) -> CustomerOut:
    return CustomerOut(
        id=c.id,
        code=c.code,
        customer_type=c.customer_type,
        name=c.name,
        contact_person=c.contact_person,
        phone_raw=c.phone_raw,
        phone_normalized=c.phone_normalized,
        email=c.email,
        address=c.address,
        status=c.status,
        duplicate_override_reason=c.duplicate_override_reason,
        created_at=c.created_at,
        updated_at=c.updated_at,
        version=c.version,
    )


@router.get("", response_model=PageResult[CustomerOut])
def api_list_customers(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    search: str | None = Query(default=None),
    status: str | None = Query(default=None),
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> PageResult[CustomerOut]:
    res = customer_service.list_customers(
        db,
        actor=actor,
        page_params=PageParams(page=page, page_size=page_size),
        search=search,
        status=status,
    )
    return PageResult(
        items=[_to_out(c) for c in res.items],
        total=res.total,
        page=res.page,
        page_size=res.page_size,
        total_pages=res.total_pages,
    )


@router.get("/duplicates", response_model=list[CustomerDuplicateOut])
def api_check_duplicates(
    phone: str = Query(min_length=8, max_length=32),
    email: str | None = Query(default=None),
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> list[CustomerDuplicateOut]:
    require_customer_reader(actor)
    phone_norm = customer_service.normalize_phone(phone)
    email_norm = customer_service.normalize_email(email)
    dupes = customer_service.find_duplicate_customers(
        db, phone_normalized=phone_norm, email=email_norm
    )
    return [
        CustomerDuplicateOut(
            id=d.id,
            code=d.code,
            name=d.name,
            contact_person=d.contact_person,
            phone_normalized=d.phone_normalized,
            email=d.email,
            status=d.status,
        )
        for d in dupes
    ]


@router.get("/{customer_id}", response_model=CustomerOut)
def api_get_customer(
    customer_id: int,
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> CustomerOut:
    return _to_out(customer_service.get_customer(db, actor=actor, customer_id=customer_id))


@router.post("", response_model=CustomerOut, status_code=201)
def api_create_customer(
    payload: CustomerCreate,
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> CustomerOut:
    return _to_out(customer_service.create_customer(db, actor=actor, payload=payload))


@router.patch("/{customer_id}", response_model=CustomerOut)
def api_update_customer(
    customer_id: int,
    payload: CustomerUpdate,
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> CustomerOut:
    return _to_out(
        customer_service.update_customer(db, actor=actor, customer_id=customer_id, payload=payload)
    )
