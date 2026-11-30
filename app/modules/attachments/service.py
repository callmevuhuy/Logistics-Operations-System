"""Attachment service layer enforcing owning-object RBAC and read:attachments scope (docs/12 §4)."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import FieldError, ForbiddenError, NotFoundError, ValidationAppError
from app.core.files import read_stored_file
from app.core.models import Attachment
from app.core.permissions import Actor, ActorType, RoleCode, require_any_role
from app.modules.transport.models import Incident, TransportTrip, TripMilestone
from app.modules.transport.policy import enforce_trip_read_scope

OWNER_COLUMNS: dict[str, str] = {
    "quote_response": "quote_response_id",
    "surcharge": "surcharge_id",
    "trip_milestone": "trip_milestone_id",
    "incident": "incident_id",
    "handover_report": "handover_report_id",
    "warehouse_document": "warehouse_document_id",
    "adjustment_request": "adjustment_request_id",
}


def resolve_attachment_owner(att: Attachment) -> tuple[str, int]:
    """Return (owner_type, owner_id) for an exclusive-arc Attachment row."""
    for owner_type, col_name in OWNER_COLUMNS.items():
        val = getattr(att, col_name)
        if val is not None:
            return owner_type, int(val)
    raise NotFoundError("Attachment owner not found.")


def _require_attachment_owner_permission(
    session: Session,
    *,
    actor: Actor,
    owner_type: str,
    owner_id: int,
) -> None:
    """Enforce owner-object role rules and SERVICE read:attachments scope (NFR-01, docs/12 §4)."""
    req_scope = "read:attachments" if actor.actor_type == ActorType.SERVICE else None

    if owner_type == "quote_response":
        require_any_role(actor, RoleCode.SAL, RoleCode.MGR, required_scope=req_scope)
        return
    if owner_type == "surcharge":
        require_any_role(actor, RoleCode.SAL, RoleCode.MGR, RoleCode.FIN, required_scope=req_scope)
        return
    if owner_type in {"trip_milestone", "incident"}:
        require_any_role(
            actor,
            RoleCode.DSP,
            RoleCode.MGR,
            RoleCode.SAL,
            RoleCode.WHS,
            required_scope=req_scope,
        )
        trip_id: int | None = None
        if owner_type == "trip_milestone":
            ms = session.get(TripMilestone, owner_id)
            trip_id = ms.trip_id if ms is not None else None
        else:
            inc = session.get(Incident, owner_id)
            trip_id = inc.trip_id if inc is not None else None
        trip = session.get(TransportTrip, trip_id) if trip_id is not None else None
        if trip is None:
            raise NotFoundError("Owning transport trip not found.")
        enforce_trip_read_scope(actor, pickup_is_warehouse=trip.pickup_is_warehouse)
        return
    if owner_type == "handover_report":
        require_any_role(actor, RoleCode.DSP, RoleCode.MGR, RoleCode.SAL, required_scope=req_scope)
        return
    if owner_type in {"warehouse_document", "adjustment_request"}:
        require_any_role(
            actor,
            RoleCode.WHS,
            RoleCode.MGR,
            RoleCode.SAL,
            RoleCode.DSP,
            required_scope=req_scope,
        )
        return
    raise ForbiddenError("Unsupported attachment owner type.")


def list_attachments_for_owner(
    session: Session,
    *,
    actor: Actor,
    owner_type: str,
    owner_id: int,
) -> list[Attachment]:
    """List attachment metadata for a single owning business entity after RBAC check."""
    clean_type = owner_type.strip().lower()
    if clean_type not in OWNER_COLUMNS:
        raise ValidationAppError(
            "Invalid owner_type filter.",
            fields=[
                FieldError(
                    field="owner_type",
                    message=f"Must be one of: {', '.join(sorted(OWNER_COLUMNS))}.",
                )
            ],
        )
    _require_attachment_owner_permission(
        session,
        actor=actor,
        owner_type=clean_type,
        owner_id=owner_id,
    )
    col = getattr(Attachment, OWNER_COLUMNS[clean_type])
    return list(
        session.scalars(
            select(Attachment)
            .where(col == owner_id)
            .order_by(Attachment.uploaded_at.asc(), Attachment.id.asc())
        ).all()
    )


def download_attachment(
    session: Session,
    *,
    actor: Actor,
    attachment_id: int,
) -> tuple[Attachment, bytes]:
    """Verify owning-object permission and return (Attachment, raw_bytes) (docs/12 §4)."""
    att = session.get(Attachment, attachment_id)
    if att is None:
        raise NotFoundError("Attachment not found.")
    owner_type, owner_id = resolve_attachment_owner(att)
    _require_attachment_owner_permission(
        session,
        actor=actor,
        owner_type=owner_type,
        owner_id=owner_id,
    )
    data = read_stored_file(att.storage_key)
    return att, data
