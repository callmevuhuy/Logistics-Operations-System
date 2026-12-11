"""Persisted Agent Execution Trace store & CSP-safe HTML renderer (P3 Direction 1)."""

from __future__ import annotations

import html
import json
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ai_enhancement.agents.trace import AgentRunState
from ai_enhancement.config import ai_now
from ai_enhancement.db import AiAgentRun, AiAgentStep
from ai_enhancement.pii_masker import mask_pii_for_llm, redact_secrets


def _sanitize_summary(text: str, *, max_len: int = 450) -> str:
    cleaned = redact_secrets(mask_pii_for_llm(text or "").masked_text)
    return cleaned[:max_len]


def save_agent_run_and_steps(
    session: Session,
    state: AgentRunState,
    *,
    planner: str = "bounded_workflow",
    goal: str = "",
    final_answer: str | None = None,
    token_used: int = 0,
    meta: dict[str, Any] | None = None,
) -> AiAgentRun:
    """Persist redacted AgentRunState and its ordered steps into ai_agent_runs / ai_agent_steps."""
    now_dt = ai_now()
    existing = session.get(AiAgentRun, state.run_id)
    safe_goal = _sanitize_summary(goal, max_len=400)
    safe_answer = _sanitize_summary(final_answer, max_len=1500) if final_answer else None
    status = "COMPLETED" if state.outcome is not None else "IDLE"

    if existing is None:
        run_row = AiAgentRun(
            run_id=state.run_id,
            workflow=state.workflow,
            user_id=state.user_id,
            roles_json=sorted(set(state.roles)),
            status=status,
            outcome=state.outcome,
            planner=planner,
            goal=safe_goal,
            final_answer=safe_answer,
            pending_action_id=state.pending_action_id,
            step_count=state.step_count,
            max_steps=state.max_steps,
            token_used=token_used,
            meta_json=dict(meta or {}),
            started_at=now_dt,
            finished_at=now_dt if state.outcome is not None else None,
        )
        session.add(run_row)
    else:
        run_row = existing
        run_row.status = status
        run_row.outcome = state.outcome
        run_row.planner = planner
        if safe_answer is not None:
            run_row.final_answer = safe_answer
        run_row.pending_action_id = state.pending_action_id
        run_row.step_count = state.step_count
        run_row.token_used = token_used
        if meta:
            run_row.meta_json = {**(run_row.meta_json or {}), **meta}
        if state.outcome is not None:
            run_row.finished_at = now_dt

    existing_steps = {
        row.step_no
        for row in session.scalars(
            select(AiAgentStep).where(AiAgentStep.run_id == state.run_id)
        ).all()
    }
    for idx, ev in enumerate(state.trace, start=1):
        if idx in existing_steps:
            continue
        summ = ev.get("summary") or {}
        ok = bool(summ.get("ok"))
        err_code = str(summ.get("error_code")) if summ.get("error_code") else None
        transition = str(ev.get("transition") or ("tool_succeeded" if ok else "tool_failed"))
        # Normalize explicit guard statuses so UI chips match runbook P3.3
        if err_code in {"tool_role_denied", "workflow_not_allowed"}:
            transition = err_code
        source = str(summ.get("source") or "ai")
        obs_text = str(ev.get("observation_summary") or "")
        if not obs_text:
            obs_text = f"source={source}" if ok else f"error={err_code or transition}"
        rationale = str(ev.get("rationale"))[:220] if ev.get("rationale") else None
        step_row = AiAgentStep(
            run_id=state.run_id,
            step_no=idx,
            tool=str(ev.get("tool") or "unknown")[:64],
            safe_args_json=dict(ev.get("safe_args") or {}),
            transition=transition[:32],
            ok=ok,
            error_code=err_code[:64] if err_code else None,
            source=source[:32],
            observation_summary=_sanitize_summary(obs_text, max_len=450),
            rationale=_sanitize_summary(rationale, max_len=220) if rationale else None,
            safety_event=str(ev.get("safety_event"))[:64] if ev.get("safety_event") else None,
            created_at=now_dt,
        )
        session.add(step_row)

    session.flush()
    return run_row


def get_agent_run_detail(
    session: Session,
    *,
    run_id: str,
    requester_user_id: int,
    requester_roles: tuple[str, ...],
) -> dict[str, Any]:
    """Read an agent run and its ordered steps with owner-or-MGR/ADM RBAC enforcement (P3.2)."""
    run_row = session.get(AiAgentRun, run_id)
    if run_row is None:
        raise KeyError("agent_run not found")
    role_set = {r.strip().upper() for r in requester_roles}
    if run_row.user_id != requester_user_id and not (role_set & {"MGR", "ADM"}):
        raise PermissionError("Not authorized to view this agent run.")

    steps = list(
        session.scalars(
            select(AiAgentStep)
            .where(AiAgentStep.run_id == run_id)
            .order_by(AiAgentStep.step_no.asc())
        ).all()
    )
    return {
        "run_id": run_row.run_id,
        "workflow": run_row.workflow,
        "user_id": run_row.user_id,
        "roles": list(run_row.roles_json or []),
        "status": run_row.status,
        "outcome": run_row.outcome,
        "planner": run_row.planner,
        "goal": run_row.goal,
        "final_answer": run_row.final_answer,
        "pending_action_id": run_row.pending_action_id,
        "step_count": run_row.step_count,
        "max_steps": run_row.max_steps,
        "token_used": run_row.token_used,
        "meta": dict(run_row.meta_json or {}),
        "steps": [
            {
                "step_no": s.step_no,
                "tool": s.tool,
                "safe_args": dict(s.safe_args_json or {}),
                "transition": s.transition,
                "ok": s.ok,
                "error_code": s.error_code,
                "source": s.source,
                "observation_summary": s.observation_summary,
                "rationale": s.rationale,
                "safety_event": s.safety_event,
            }
            for s in steps
        ],
    }


def render_agent_trace_html(
    run_detail: dict[str, Any], *, include_pending_buttons: bool = True
) -> str:
    """Render CSP-safe HTML Agent Execution Trace listing invoked tools without X/N denominator."""
    planner = str(run_detail.get("planner") or "bounded_workflow")
    workflow = str(run_detail.get("workflow") or "")
    outcome = str(run_detail.get("outcome") or run_detail.get("status") or "RUNNING")
    steps = list(run_detail.get("steps") or [])

    rows_html: list[str] = []
    for st in steps:
        trans = str(st.get("transition") or "")
        chip_cls = (
            "trace-ok"
            if trans == "tool_succeeded"
            else (
                "trace-warn" if trans in {"retry_scheduled", "budget_exhausted"} else "trace-deny"
            )
        )
        detail_parts: list[str] = []
        if st.get("rationale"):
            detail_parts.append(str(st["rationale"]))
        if st.get("observation_summary"):
            detail_parts.append(str(st["observation_summary"]))
        safe_args = st.get("safe_args")
        if safe_args:
            detail_parts.append(json.dumps(safe_args, ensure_ascii=False))
        detail_str = " · ".join(detail_parts)[:240]
        rows_html.append(
            "<tr>"
            f"<td><code>#{int(st['step_no'])}</code></td>"
            f"<td><code>{html.escape(str(st.get('tool') or ''))}</code></td>"
            f"<td>{html.escape(str(st.get('source') or 'ai'))}</td>"
            f'<td><span class="trace-chip {chip_cls}">{html.escape(trans)}</span></td>'
            f"<td><small>{html.escape(detail_str)}</small></td>"
            "</tr>"
        )

    table_html = (
        '<table class="ai-trace-table">'
        "<thead><tr><th>STT</th><th>Tool</th><th>Nguồn</th><th>Trạng thái</th><th>Chi tiết</th></tr></thead>"
        f"<tbody>{''.join(rows_html) or '<tr><td colspan="5">Chưa có công cụ nào được gọi.</td></tr>'}</tbody>"
        "</table>"
    )

    pa_html = ""
    pa_id = run_detail.get("pending_action_id")
    if pa_id:
        safe_pa = html.escape(str(pa_id), quote=True)
        if include_pending_buttons:
            pa_html = (
                f'<div class="ai-pending-box" data-pending-action-box="{safe_pa}">'
                f"<p><strong>Đề xuất A1 chờ xác nhận:</strong> <code>{safe_pa}</code></p>"
                f'<button type="button" class="btn-confirm" data-pending-action-id="{safe_pa}" '
                f'data-pending-decision="CONFIRMED">Xác nhận (CONFIRMED)</button> '
                f'<button type="button" class="btn-reject" data-pending-action-id="{safe_pa}" '
                f'data-pending-decision="REJECTED">Từ chối (REJECTED)</button>'
                "</div>"
            )
        else:
            pa_html = (
                '<div class="ai-pending-box">'
                f"<p><strong>Đề xuất A1 đang chờ người dùng phê duyệt:</strong> <code>{safe_pa}</code></p>"
                "</div>"
            )

    return (
        '<div class="ai-trace-panel">'
        f"<p><strong>Agent Execution Trace</strong> · Workflow: <code>{html.escape(workflow)}</code> · "
        f"Planner: <code>{html.escape(planner)}</code> · "
        f"Công cụ đã thực thi: <code>{len(steps)}</code> · "
        f"Kết quả: <code>{html.escape(outcome)}</code></p>"
        f"{table_html}"
        f"{pa_html}"
        "</div>"
    )
