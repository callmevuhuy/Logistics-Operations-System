"""A1 pending_action protocol manager per docs/12 §8 (never writes Phase 1 DB)."""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any, cast

from sqlalchemy import update
from sqlalchemy.engine import CursorResult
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


# [CORE-AGENT / A1 HITL, P0.1b] Chốt đề xuất nháp nguyên tử (Atomic SQL UPDATE):
# Điều kiện WHERE status='PENDING' bảo đảm khi nhiều tab/luồng bấm Xác nhận cùng lúc
# (đã test đua 8 luồng), chỉ đúng 1 luồng thắng và sinh commit_instruction có Idempotency-Key.
def resolve_pending_action(
    session: Session,
    *,
    action_id: str,
    decision: str,
    acting_user_id: int,
    acting_roles: list[str] | tuple[str, ...] | None = None,
) -> dict[str, Any]:
    """Atomically resolve pending_action -> CONFIRMED / REJECTED / EXPIRED (D-51, P0.1b)."""
    action = session.get(AiPendingAction, action_id)
    if action is None:
        raise KeyError("pending_action not found")

    required_role_raw = (action.preview or {}).get("required_role")
    required_role = str(required_role_raw).strip().upper() if required_role_raw else ""
    caller_roles = {str(r).strip().upper() for r in (acting_roles or []) if str(r).strip()}
    if required_role:
        if not (caller_roles & {required_role}):
            raise PermissionError(
                f"Role '{required_role}' is required to resolve this pending_action."
            )
    elif action.user_id != acting_user_id:
        raise PermissionError("Only the proposing user session may resolve this pending_action.")

    norm_dec = decision.strip().upper()
    if norm_dec not in {"CONFIRMED", "REJECTED"}:
        raise ValueError("Decision must be CONFIRMED or REJECTED.")

    current = ai_now()
    where_clauses = [
        AiPendingAction.id == action_id,
        AiPendingAction.status == "PENDING",
        AiPendingAction.expires_at >= current,
    ]
    if not required_role:
        where_clauses.append(AiPendingAction.user_id == acting_user_id)
    res = cast(
        CursorResult[Any],
        session.execute(
            update(AiPendingAction)
            .where(*where_clauses)
            .values(status=norm_dec, resolved_at=current)
            .execution_options(synchronize_session=False)
        ),
    )
    if res.rowcount == 1:
        session.flush()
        session.refresh(action)
        if norm_dec == "REJECTED":
            return {
                "id": action.id,
                "status": "REJECTED",
                "phase1_untouched": True,
                "commit_instruction": None,
            }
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

    # Not transitioned: check atomic expiry transition before returning terminal replay status
    exp_clauses = [
        AiPendingAction.id == action_id,
        AiPendingAction.status == "PENDING",
        AiPendingAction.expires_at < current,
    ]
    if not required_role:
        exp_clauses.append(AiPendingAction.user_id == acting_user_id)
    exp_res = cast(
        CursorResult[Any],
        session.execute(
            update(AiPendingAction)
            .where(*exp_clauses)
            .values(status="EXPIRED", resolved_at=current)
            .execution_options(synchronize_session=False)
        ),
    )
    session.flush()
    session.refresh(action)
    if exp_res.rowcount == 1 or action.status == "EXPIRED":
        return {
            "id": action.id,
            "status": "EXPIRED",
            "commit_instruction": None,
        }

    return {
        "id": action.id,
        "status": action.status,
        "idempotent_replay": True,
        "commit_instruction": None,
    }
