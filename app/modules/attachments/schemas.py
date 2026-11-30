"""Pydantic schemas for attachment metadata listing (docs/12 §4)."""

from datetime import datetime

from pydantic import BaseModel


class AttachmentOut(BaseModel):
    id: int
    owner_type: str
    owner_id: int
    original_filename: str
    mime_type: str
    size_bytes: int
    sha256: str
    uploaded_by_id: int
    uploaded_at: datetime
