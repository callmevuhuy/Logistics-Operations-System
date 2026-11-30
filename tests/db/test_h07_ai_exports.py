"""H-07 tests: verify ai_export_* anonymized views expose zero PII columns and enforce privacy filter."""

from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.modules.public_site.schemas import PublicSubmitRequest
from app.modules.public_site.service import submit_public_request
from app.modules.requests.schemas import TransportDetailInput

_PII_COLUMNS = {
    "name",
    "initial_customer_name",
    "initial_contact_person",
    "initial_phone_raw",
    "initial_phone_normalized",
    "initial_email",
    "initial_notes",
    "phone",
    "email",
    "customer_id",
    "token_hash",
}


def test_h07_ai_export_views_anonymized_and_readable_by_analytics_role(clean_db: Session) -> None:
    submit_public_request(
        clean_db,
        payload=PublicSubmitRequest(
            service_type="TRANSPORT",
            customer_name="Cong Ty An Ninh",
            contact_person="Nguyen Van An",
            phone="0901999888",
            email="secret@example.com",
            notes="Ghi chu noi bo khach hang",
            privacy_acknowledged=True,
            privacy_notice_version="v1.0",
            transport=TransportDetailInput(
                pickup_location="Kho Thu Duc",
                delivery_location="Cang Cat Lai",
                cargo_description="Hang mau",
                estimated_weight_kg=Decimal("500.000"),
                expected_pickup_at=datetime(2026, 6, 20, 3, 0, tzinfo=UTC),
            ),
        ),
        client_ip="127.0.0.10",
        idempotency_key="h07-test-1",
    )

    analytics_url = get_settings().test_analytics_database_url
    engine = create_engine(analytics_url, future=True)
    try:
        with engine.connect() as conn:
            cols = conn.execute(
                text(
                    "SELECT table_name, column_name FROM information_schema.columns "
                    "WHERE table_schema = 'public' AND table_name LIKE 'ai_export_%'"
                )
            ).all()
            assert len(cols) > 0
            col_names = {c[1] for c in cols}
            assert col_names.isdisjoint(_PII_COLUMNS)

            rows = conn.execute(
                text(
                    "SELECT request_ref, service_type, source, privacy_notice_version FROM ai_export_requests"
                )
            ).all()
            assert len(rows) == 1
            assert len(rows[0][0]) == 64  # SHA-256 hex pseudonym
            assert rows[0][1] == "TRANSPORT"
            assert rows[0][3] == "v1.0"
    finally:
        engine.dispose()
