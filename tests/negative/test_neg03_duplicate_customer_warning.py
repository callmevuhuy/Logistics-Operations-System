"""NEG-03: Customer duplicate phone/email detection, no auto-merge, override reason."""

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.permissions import Actor, ActorType, RoleCode
from app.modules.admin.service import create_bootstrap_admin, create_user
from app.modules.customers.models import Customer


def test_neg03_duplicate_customer_warning_and_explicit_override(
    client: TestClient, clean_db: Session
) -> None:
    adm = create_bootstrap_admin(
        clean_db, username="adm_cus", display_name="ADM", password="Password123!"
    )
    adm.must_change_password = False
    clean_db.commit()
    adm_actor = Actor(
        user_id=adm.id,
        username=adm.username,
        actor_type=ActorType.HUMAN,
        roles=frozenset({RoleCode.ADM}),
    )
    create_user(
        clean_db,
        actor=adm_actor,
        username="sal_cus",
        display_name="SAL",
        password="Password123!",
        role_codes=["SAL"],
        must_change_password=False,
    )

    login = client.post(
        "/api/v1/auth/login", json={"username": "sal_cus", "password": "Password123!"}
    )
    csrf = str(login.json()["csrf_token"])

    c1 = client.post(
        "/api/v1/customers",
        headers={"X-CSRF-Token": csrf},
        json={
            "customer_type": "BUSINESS",
            "name": "Minh Phat Logistics",
            "contact_person": "Lan",
            "phone": "0908 111 222",
            "email": "Sales@MinhPhat.vn",
        },
    )
    assert c1.status_code == 201

    # Duplicate normalized phone rejected with 409 warning if no override reason.
    dup_phone = client.post(
        "/api/v1/customers",
        headers={"X-CSRF-Token": csrf},
        json={
            "customer_type": "INDIVIDUAL",
            "name": "Nguyen Thi Lan",
            "contact_person": "Lan",
            "phone": "0908-111-222",
        },
    )
    assert dup_phone.status_code == 409
    assert dup_phone.json()["code"] == "DUPLICATE_CUSTOMER"

    # Duplicate email (case-insensitive) also warns.
    dup_email = client.post(
        "/api/v1/customers",
        headers={"X-CSRF-Token": csrf},
        json={
            "customer_type": "BUSINESS",
            "name": "Chi nhanh 2",
            "contact_person": "Nam",
            "phone": "0912000999",
            "email": "sales@minhphat.vn",
        },
    )
    assert dup_email.status_code == 409

    # Explicit override creates a SEPARATE customer record (never auto-merges).
    override = client.post(
        "/api/v1/customers",
        headers={"X-CSRF-Token": csrf},
        json={
            "customer_type": "BUSINESS",
            "name": "Minh Phat Chi Nhanh Ha Noi",
            "contact_person": "Nam",
            "phone": "0908-111-222",
            "duplicate_override_reason": "Separate branch billing entity",
        },
    )
    assert override.status_code == 201
    assert override.json()["code"] != c1.json()["code"]
    assert clean_db.query(Customer).count() == 2
    rows = clean_db.scalars(select(Customer).order_by(Customer.id.asc())).all()
    assert rows[1].duplicate_override_reason == "Separate branch billing entity"
