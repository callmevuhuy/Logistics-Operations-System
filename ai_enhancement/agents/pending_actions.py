"""A1 pending_action protocol manager per docs/12 §8 (never writes Phase 1 DB)."""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy.orm import Session

from ai_enhancement.config import ai_now, get_ai_settings
from ai_enhancement.db import AiPendingAction


def create_pending_action(
    session: Session,
    *,
    run_id: str,
    requirement_id: str,
    user_id: int,
    target_method: str,
    target_path: str,
    payload_json: dict[str, Any],
    preview: dict[str, Any],
    ttl_seconds: int | None = None,
) -> AiPendingAction:
    """Create an A1 draft proposal waiting for explicit human confirmation/rejection."""
    eff_ttl = ttl_seconds or get_ai_settings().pending_action_ttl_seconds
    current = ai_now()
    action = AiPendingAction(
        id=str(uuid.uuid4()),
        run_id=run_id,
        requirement_id=requirement_id,
        user_id=user_id,
        target_method=target_method.upper(),
        target_path=target_path,
        payload_json=dict(payload_json),
        preview=dict(preview),
        status="PENDING",
        expires_at=current + timedelta(seconds=eff_ttl),
        created_at=current,
    )
    session.add(action)
    session.flush()
    return action


def resolve_pending_action(
    session: Session,
    *,
    action_id: str,
    decision: str,
    acting_user_id: int,
) -> dict[str, Any]:
    """Resolve pending_action -> CONFIRMED (returns Phase 1 commit metadata) or REJECTED/EXPIRED."""
    action = session.get(AiPendingAction, action_id)
    if action is None:
        raise KeyError("pending_action not found")
    if action.user_id != acting_user_id:
        raise PermissionError("Only the proposing user session may resolve this pending_action.")

    current = ai_now()
    if action.status != "PENDING":
        return {
            "id": action.id,
            "status": action.status,
            "idempotent_replay": True,
            "commit_instruction": None,
        }

    exp = action.expires_at
    exp_aware = exp if exp.tzinfo is not None else exp.replace(tzinfo=current.tzinfo)
    if current > exp_aware:
        action.status = "EXPIRED"
        action.resolved_at = current
        session.flush()
        return {
            "id": action.id,
            "status": "EXPIRED",
            "commit_instruction": None,
        }

    norm_dec = decision.strip().upper()
    if norm_dec not in {"CONFIRMED", "REJECTED"}:
        raise ValueError("Decision must be CONFIRMED or REJECTED.")

    action.status = norm_dec
    action.resolved_at = current
    session.flush()

    if norm_dec == "REJECTED":
        return {
            "id": action.id,
            "status": "REJECTED",
            "phase1_untouched": True,
            "commit_instruction": None,
        }

    # Browser/UI commits via standard Phase 1 endpoint with Idempotency-Key & AI provenance headers/body
    return {
        "id": action.id,
        "status": "CONFIRMED",
        "commit_instruction": {
            "method": action.target_method,
            "path": action.target_path,
            "headers": {"Idempotency-Key": action.id},
            "body": {
                **action.payload_json,
                "entry_source": "AI_ASSISTED",
                "ai_run_id": action.run_id,
            },
        },
    }
