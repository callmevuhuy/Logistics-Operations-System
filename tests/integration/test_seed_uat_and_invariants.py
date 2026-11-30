"""Integration check for UAT seed dataset counts (08_Acceptance §2) and DB invariants I-1..I-6."""

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.modules.auth.models import User
from app.modules.customers.models import Customer
from app.modules.orders.models import ServiceOrder
from app.modules.requests.models import ServiceRequest
from app.modules.resources.models import Driver, Vehicle
from app.modules.warehouse.models import WarehouseLot
from scripts.restore_check import verify_db_invariants
from scripts.seed_uat import seed_uat_data


def test_seed_uat_idempotent_and_invariants_clean(clean_db: Session) -> None:
    """Seed UAT twice (idempotent), assert minimum UAT counts and zero DB invariant errors."""
    seed_uat_data(clean_db)
    seed_uat_data(clean_db)

    assert (clean_db.scalar(select(func.count(User.id))) or 0) >= 8
    assert (clean_db.scalar(select(func.count(Customer.id))) or 0) >= 5
    assert (clean_db.scalar(select(func.count(Vehicle.id))) or 0) >= 6
    assert (clean_db.scalar(select(func.count(Driver.id))) or 0) >= 4
    assert (clean_db.scalar(select(func.count(ServiceRequest.id))) or 0) >= 12
    assert (clean_db.scalar(select(func.count(ServiceOrder.id))) or 0) >= 9
    assert (clean_db.scalar(select(func.count(WarehouseLot.id))) or 0) >= 3

    failures = verify_db_invariants(get_settings().test_database_url)
    assert failures == {}
