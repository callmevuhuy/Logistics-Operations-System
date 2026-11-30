"""Request intake completeness checks aligned with fn_request_missing_fields (D-17, D-41, D-42)."""

from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.requests.schemas import (
    RentalDetailInput,
    TransportDetailInput,
    WarehouseDetailInput,
)


def compute_intake_missing_fields(
    *,
    service_type: str,
    customer_id: int | None,
    transport: TransportDetailInput | None = None,
    rental: RentalDetailInput | None = None,
    warehouse: WarehouseDetailInput | None = None,
) -> list[str]:
    """Compute exact missing fields at request creation, matching fn_request_missing_fields."""
    missing: list[str] = []
    if customer_id is None:
        missing.append("customer_id")

    if service_type == "TRANSPORT":
        if transport is None:
            missing.extend(
                [
                    "pickup_location",
                    "delivery_location",
                    "cargo_description",
                    "estimated_weight_kg",
                    "expected_pickup_at",
                ]
            )
        else:
            if not (transport.pickup_location and transport.pickup_location.strip()):
                missing.append("pickup_location")
            if not (transport.delivery_location and transport.delivery_location.strip()):
                missing.append("delivery_location")
            if not (transport.cargo_description and transport.cargo_description.strip()):
                missing.append("cargo_description")
            if transport.estimated_weight_kg is None:
                missing.append("estimated_weight_kg")
            if transport.expected_pickup_at is None:
                missing.append("expected_pickup_at")

    elif service_type == "RENTAL":
        if rental is None:
            missing.extend(
                [
                    "vehicle_type_or_capacity",
                    "expected_start_at",
                    "expected_end_at",
                    "usage_purpose",
                ]
            )
        else:
            if rental.desired_vehicle_type_id is None and rental.desired_capacity_kg is None:
                missing.append("vehicle_type_or_capacity")
            if rental.expected_start_at is None:
                missing.append("expected_start_at")
            if rental.expected_end_at is None:
                missing.append("expected_end_at")
            if not (rental.usage_purpose and rental.usage_purpose.strip()):
                missing.append("usage_purpose")

    elif service_type == "WAREHOUSE":
        if warehouse is None:
            missing.extend(["cargo_summary", "expected_inbound_at", "warehouse_lines"])
        else:
            if not (warehouse.cargo_summary and warehouse.cargo_summary.strip()):
                missing.append("cargo_summary")
            if warehouse.expected_inbound_at is None:
                missing.append("expected_inbound_at")
            if not warehouse.lines:
                missing.append("warehouse_lines")

    return missing


def serialize_initial_payload(detail: Any | None) -> dict[str, Any]:
    """Serialize initial intake detail payload cleanly for JSONB storage."""
    if detail is None:
        return {}
    return dict(detail.model_dump(mode="json"))


def get_request_missing_fields(session: Session, request_id: int) -> list[str]:
    """Query PostgreSQL fn_request_missing_fields(request_id) as authoritative completeness."""
    raw = session.scalar(
        text("SELECT fn_request_missing_fields(:rid)"),
        {"rid": request_id},
    )
    if raw is None:
        return []
    return list(raw)
