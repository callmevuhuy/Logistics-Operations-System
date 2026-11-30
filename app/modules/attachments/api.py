"""REST API routes for listing and downloading attachments with owner RBAC (docs/12 §4)."""

import re

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.models import Attachment
from app.core.permissions import Actor
from app.modules.attachments import service as attachment_service
from app.modules.attachments.schemas import AttachmentOut
from app.modules.auth.deps import get_current_actor

router = APIRouter(prefix="/attachments", tags=["attachments"])
_SAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._-]+")


def _to_out(att: Attachment) -> AttachmentOut:
    owner_type, owner_id = attachment_service.resolve_attachment_owner(att)
    return AttachmentOut(
        id=att.id,
        owner_type=owner_type,
        owner_id=owner_id,
        original_filename=att.original_filename,
        mime_type=att.mime_type,
        size_bytes=att.size_bytes,
        sha256=att.sha256,
        uploaded_by_id=att.uploaded_by_id,
        uploaded_at=att.uploaded_at,
    )


@router.get("", response_model=list[AttachmentOut])
def api_list_attachments(
    owner_type: str = Query(...),
    owner_id: int = Query(..., ge=1),
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> list[AttachmentOut]:
    rows = attachment_service.list_attachments_for_owner(
        db,
        actor=actor,
        owner_type=owner_type,
        owner_id=owner_id,
    )
    return [_to_out(att) for att in rows]


@router.get("/{attachment_id}/download")
def api_download_attachment(
    attachment_id: int,
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> Response:
    att, data = attachment_service.download_attachment(
        db,
        actor=actor,
        attachment_id=attachment_id,
    )
    safe_name = _SAFE_FILENAME_RE.sub("_", att.original_filename)[:120] or f"attachment_{att.id}"
    return Response(
        content=data,
        media_type=att.mime_type,
        headers={
            "Content-Disposition": f'attachment; filename="{safe_name}"',
            "X-Content-Type-Options": "nosniff",
        },
    )
