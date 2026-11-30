"""Safe file storage outside web root for PDF quotes and uploaded attachments (NFR-07, D-13)."""

import hashlib
import uuid
from pathlib import Path

from sqlalchemy.orm import Session

from app.core.audit import emit_outbox
from app.core.clock import now
from app.core.config import get_settings
from app.core.errors import NotFoundError
from app.core.models import Attachment
from app.core.permissions import Actor
from app.core.security import validate_upload_bytes

_MIME_EXT = {
    "application/pdf": ".pdf",
    "image/jpeg": ".jpg",
    "image/png": ".png",
}


def store_generated_pdf(data: bytes, prefix: str = "quotes") -> tuple[str, str]:
    """Persist generated PDF bytes outside web root; return (storage_key, sha256)."""
    root = get_settings().upload_dir.resolve()
    subdir = root / prefix
    subdir.mkdir(parents=True, exist_ok=True)
    key = f"{prefix}/{uuid.uuid4().hex}.pdf"
    target = (root / key).resolve()
    if not str(target).startswith(str(root)):
        raise ValueError("Invalid storage key path.")
    target.write_bytes(data)
    digest = hashlib.sha256(data).hexdigest()
    return key, digest


def read_stored_file(storage_key: str) -> bytes:
    """Read stored binary file safely within configured upload_dir."""
    root = get_settings().upload_dir.resolve()
    target = (root / storage_key).resolve()
    if not str(target).startswith(str(root)) or not target.is_file():
        raise NotFoundError("Stored file not found.")
    return target.read_bytes()


def create_attachment(
    session: Session,
    *,
    actor: Actor,
    data: bytes,
    original_filename: str,
    quote_response_id: int | None = None,
    surcharge_id: int | None = None,
    trip_milestone_id: int | None = None,
    incident_id: int | None = None,
    handover_report_id: int | None = None,
    warehouse_document_id: int | None = None,
    adjustment_request_id: int | None = None,
) -> Attachment:
    """Validate magic bytes & <=5MB limit, write outside web root, and add Attachment row."""
    settings = get_settings()
    mime_type = validate_upload_bytes(data, max_bytes=settings.max_upload_bytes)
    ext = _MIME_EXT[mime_type]

    root = settings.upload_dir.resolve()
    subdir = root / "attachments"
    subdir.mkdir(parents=True, exist_ok=True)
    storage_key = f"attachments/{uuid.uuid4().hex}{ext}"
    target = (root / storage_key).resolve()
    if not str(target).startswith(str(root)):
        raise ValueError("Invalid storage path.")
    target.write_bytes(data)

    safe_name = Path(original_filename or "upload").name[:255] or f"upload{ext}"
    digest = hashlib.sha256(data).hexdigest()
    current = now()
    att = Attachment(
        quote_response_id=quote_response_id,
        surcharge_id=surcharge_id,
        trip_milestone_id=trip_milestone_id,
        incident_id=incident_id,
        handover_report_id=handover_report_id,
        warehouse_document_id=warehouse_document_id,
        adjustment_request_id=adjustment_request_id,
        original_filename=safe_name,
        storage_key=storage_key,
        mime_type=mime_type,
        size_bytes=len(data),
        sha256=digest,
        uploaded_by_id=actor.user_id or 0,
        uploaded_at=current,
    )
    session.add(att)
    session.flush()
    owner_pairs = (
        ("quote_response", quote_response_id),
        ("surcharge", surcharge_id),
        ("trip_milestone", trip_milestone_id),
        ("incident", incident_id),
        ("handover_report", handover_report_id),
        ("warehouse_document", warehouse_document_id),
        ("adjustment_request", adjustment_request_id),
    )
    owner_type, owner_id = next(
        ((t, oid) for t, oid in owner_pairs if oid is not None),
        ("unknown", 0),
    )
    emit_outbox(
        session,
        event_type="attachment.added",
        aggregate_type="attachment",
        aggregate_id=att.id,
        actor=actor,
        payload={
            "owner_type": owner_type,
            "owner_id": owner_id,
            "mime_type": att.mime_type,
            "size_bytes": att.size_bytes,
        },
        occurred_at=current,
    )
    return att
