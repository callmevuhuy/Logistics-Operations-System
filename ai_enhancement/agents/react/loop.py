"""Step-driven Bounded ReAct Loop for WAA-06 with CAS concurrency, loop/budget guards & replay (D-50, D-53)."""

from __future__ import annotations

import json
import time
import uuid
from typing import Any, cast

from sqlalchemy import update
from sqlalchemy.engine import CursorResult
from sqlalchemy.orm import Session

from ai_enhancement.agents.dispatcher import dispatch_tool
from ai_enhancement.agents.react.handlers import build_waa06_handlers
from ai_enhancement.agents.react.observation import Observation, sanitize_tool_observation
from ai_enhancement.agents.react.planners import (
    GeminiFunctionCallingPlanner,
    HeuristicPlanner,
    PlannerDecision,
    allowed_tools_for_roles,
    load_replay_script,
)
from ai_enhancement.agents.react.synthesis import synthesize_grounded_answer
from ai_enhancement.agents.trace import safe_tool_arguments
from ai_enhancement.agents.trace_store import get_agent_run_detail, render_agent_trace_html
from ai_enhancement.config import ai_now, get_ai_backend, get_ai_settings
from ai_enhancement.db import AiAgentRun, AiAgentStep
from ai_enhancement.intake.vn_nlp import contains_injection_or_safety_risk
from ai_enhancement.llm_client import LLMClient
from ai_enhancement.phase1_client import Phase1ApiClient
from ai_enhancement.pii_masker import mask_pii_for_llm, redact_secrets
from ai_enhancement.telemetry import record_ai_run

ALLOWED_WAA06_ROLES = frozenset({"SAL", "FIN", "MGR"})
PER_RUN_TOKEN_CAP = 20_000


def _planner_display_label(planner_name: str) -> str:
    return {
        "gemini_fc": "Gemini FC",
        "heuristic": "Heuristic",
        "replay": "Replay",
    }.get(planner_name, planner_name)


# [CORE-AGENT / WAA-06, D-50, D-53] Khởi tạo phiên Dynamic Bounded ReAct Agent:
# Khóa cứng RBAC (chỉ SAL/FIN/MGR), chặn nâng trần max_steps từ phía client, chạy tường lửa
# Safety Gate vòng 1 trên goal, và thực thi từng bước với JWT tươi <=60s (CAS chống race).
def create_waa06_run(
    session: Session,
    *,
    goal: str,
    user_id: int,
    roles: tuple[str, ...],
    planner_mode: str = "auto",
    max_steps: int | None = None,
    replay_id: str | None = None,
    run_id: str | None = None,
) -> dict[str, Any]:
    """Create a step-driven WAA-06 run (status=IDLE, or COMPLETED/refused if goal is injection)."""
    role_set = {r.strip().upper() for r in roles if r.strip()}
    if not (role_set & ALLOWED_WAA06_ROLES):
        raise PermissionError("WAA-06 requires role SAL, FIN, or MGR.")

    server_max = get_ai_settings().default_agent_max_steps
    # Client cannot raise max_steps above server cap
    eff_max = (
        min(max_steps, server_max) if (max_steps is not None and max_steps >= 1) else server_max
    )

    mode = (planner_mode or "auto").strip().lower()
    if mode == "replay":
        chosen_planner = "replay"
        if not replay_id:
            replay_id = "ord_000003_investigation"
        # Validate replay exists early
        load_replay_script(replay_id)
    elif mode == "heuristic" or mode == "rule":
        chosen_planner = "heuristic"
    elif mode == "gemini" or mode == "gemini_fc":
        chosen_planner = "gemini_fc"
    else:
        chosen_planner = "gemini_fc" if get_ai_backend() == "gemini" else "heuristic"

    eff_run_id = run_id or str(uuid.uuid4())
    now_dt = ai_now()
    clean_goal = (goal or "").strip()
    masked_goal = redact_secrets(mask_pii_for_llm(clean_goal).masked_text)[:400]

    # Round-1 goal injection guard
    if contains_injection_or_safety_risk(clean_goal):
        refusal = "Yêu cầu bị từ chối bởi tường lửa an toàn (phát hiện dấu hiệu prompt injection)."
        run_row = AiAgentRun(
            run_id=eff_run_id,
            workflow="WAA-06",
            user_id=user_id,
            roles_json=sorted(role_set),
            status="COMPLETED",
            outcome="refused",
            planner=chosen_planner,
            goal=masked_goal,
            final_answer=refusal,
            step_count=0,
            max_steps=eff_max,
            token_used=0,
            meta_json={
                "observations": [],
                "seen_calls": [],
                "safety_blocked": True,
                "planner_label": _planner_display_label(chosen_planner),
            },
            started_at=now_dt,
            finished_at=now_dt,
        )
        session.add(run_row)
        record_ai_run(
            session,
            requirement_id="WAA-06",
            slot="agent.investigate",
            backend="rule",
            run_id=eff_run_id,
            user_id=user_id,
            user_roles=sorted(role_set),
            masked_input=masked_goal,
            output_summary={
                "outcome": "refused",
                "safety_blocked": True,
                "entry_source": "AI_ASSISTED",
            },
            status="BLOCKED",
        )
        session.flush()
        return {
            "run_id": eff_run_id,
            "status": "COMPLETED",
            "outcome": "refused",
            "planner": chosen_planner,
            "planner_label": _planner_display_label(chosen_planner),
            "step_count": 0,
            "max_steps": eff_max,
            "final_answer": refusal,
        }

    run_row = AiAgentRun(
        run_id=eff_run_id,
        workflow="WAA-06",
        user_id=user_id,
        roles_json=sorted(role_set),
        status="IDLE",
        outcome=None,
        planner=chosen_planner,
        goal=masked_goal,
        final_answer=None,
        step_count=0,
        max_steps=eff_max,
        token_used=0,
        meta_json={
            "observations": [],
            "seen_calls": [],
            "replay_id": replay_id,
            "planner_switches": [],
            "planner_label": _planner_display_label(chosen_planner),
        },
        started_at=now_dt,
        finished_at=None,
    )
    session.add(run_row)
    session.flush()
    return {
        "run_id": eff_run_id,
        "status": "IDLE",
        "outcome": None,
        "planner": chosen_planner,
        "planner_label": _planner_display_label(chosen_planner),
        "step_count": 0,
        "max_steps": eff_max,
        "final_answer": None,
    }


def _finalize_run_telemetry(
    session: Session,
    run_row: AiAgentRun,
    *,
    elapsed_ms: float,
    meta_extra: dict[str, Any],
) -> None:
    backend = "gemini" if run_row.planner == "gemini_fc" else "rule"
    record_ai_run(
        session,
        requirement_id="WAA-06",
        slot="agent.investigate",
        backend=backend,
        run_id=run_row.run_id,
        user_id=run_row.user_id,
        user_roles=list(run_row.roles_json or []),
        masked_input=run_row.goal,
        output_summary={
            "outcome": run_row.outcome,
            "planner": run_row.planner,
            "steps_used": run_row.step_count,
            "pending_action_id": run_row.pending_action_id,
            "entry_source": "AI_ASSISTED",
            "on_behalf_of_user_id": run_row.user_id,
            **meta_extra,
        },
        latency_ms=elapsed_ms,
        input_tokens=run_row.token_used,
        output_tokens=0,
        fallback_used=bool((run_row.meta_json or {}).get("planner_switches")),
        status="OK" if run_row.outcome in {"answered", "refused"} else "FALLBACK",
    )


def advance_waa06_run(
    session: Session,
    *,
    run_id: str,
    expected_step_no: int,
    delegation_token: str | None,
    user_id: int,
    roles: tuple[str, ...],
    phase1_client: Phase1ApiClient,
    llm_client: LLMClient | None = None,
) -> dict[str, Any]:
    """Execute at most ONE planner decision + ONE bounded tool call (step-driven D-53, CAS-safe)."""
    run_row = session.get(AiAgentRun, run_id)
    if run_row is None:
        raise KeyError("agent_run not found")
    if run_row.user_id != user_id:
        raise PermissionError("Only the run owner may advance this agent run.")

    # Idempotent replay if step already executed
    existing_step = session.get(AiAgentStep, (run_id, expected_step_no))
    if existing_step is not None:
        detail = get_agent_run_detail(
            session, run_id=run_id, requester_user_id=user_id, requester_roles=roles
        )
        return {
            **detail,
            "planner_label": _planner_display_label(run_row.planner),
            "idempotent_replay": True,
            "trace_html": render_agent_trace_html(detail),
        }

    # If already terminal, return current snapshot cleanly
    if run_row.status in {"COMPLETED", "CANCELLED", "FAILED"}:
        detail = get_agent_run_detail(
            session, run_id=run_id, requester_user_id=user_id, requester_roles=roles
        )
        return {
            **detail,
            "planner_label": _planner_display_label(run_row.planner),
            "idempotent_replay": True,
            "trace_html": render_agent_trace_html(detail),
        }

    # Atomic CAS: IDLE -> RUNNING (prevents concurrent double-advance on same run)
    cas = cast(
        CursorResult[Any],
        session.execute(
            update(AiAgentRun)
            .where(AiAgentRun.run_id == run_id, AiAgentRun.status == "IDLE")
            .values(status="RUNNING")
            .execution_options(synchronize_session=False)
        ),
    )
    if cas.rowcount != 1:
        session.refresh(run_row)
        detail = get_agent_run_detail(
            session, run_id=run_id, requester_user_id=user_id, requester_roles=roles
        )
        return {
            **detail,
            "planner_label": _planner_display_label(run_row.planner),
            "idempotent_replay": True,
            "concurrent_busy": True,
            "trace_html": render_agent_trace_html(detail),
        }
    session.flush()
    session.refresh(run_row)

    t0 = time.perf_counter()
    meta = dict(run_row.meta_json or {})
    observations = [Observation.from_dict(o) for o in (meta.get("observations") or [])]
    seen_calls: set[str] = set(meta.get("seen_calls") or [])
    planner_switches: list[str] = list(meta.get("planner_switches") or [])
    active_planner = run_row.planner
    remaining = max(0, run_row.max_steps - run_row.step_count)
    caller_roles = tuple(roles)
    allowed_specs = allowed_tools_for_roles(caller_roles)
    next_step_no = run_row.step_count + 1

    try:
        # Handle Replay mode cleanly
        if active_planner == "replay":
            script = load_replay_script(str(meta.get("replay_id") or "ord_000003_investigation"))
            rec_steps = list(script.get("steps") or [])
            if run_row.step_count < len(rec_steps) and remaining > 0:
                rec = rec_steps[run_row.step_count]
                obs = Observation.from_dict(rec["observation"])
                observations.append(obs)
                run_row.step_count = next_step_no
                session.add(
                    AiAgentStep(
                        run_id=run_id,
                        step_no=next_step_no,
                        tool=str(rec["tool"])[:64],
                        safe_args_json=safe_tool_arguments(str(rec["tool"]), rec.get("args") or {}),
                        transition="tool_succeeded" if obs.ok else "tool_failed",
                        ok=obs.ok,
                        error_code=obs.error_code,
                        source="replay",
                        observation_summary=obs.summary[:450],
                        rationale=f"[Replay] {str(rec.get('rationale') or '')}"[:220],
                        safety_event="injection_blocked" if obs.injection_blocked else None,
                        created_at=ai_now(),
                    )
                )
                meta["observations"] = [o.to_dict() for o in observations]
                run_row.meta_json = meta
                run_row.status = "IDLE"
                session.flush()
            else:
                synth = synthesize_grounded_answer(
                    observations=observations, planner_label="Replay"
                )
                run_row.final_answer = synth["answer"]
                run_row.outcome = "answered"
                run_row.status = "COMPLETED"
                run_row.finished_at = ai_now()
                meta["claim_check_passed"] = synth["claim_check_passed"]
                run_row.meta_json = meta
                _finalize_run_telemetry(
                    session,
                    run_row,
                    elapsed_ms=(time.perf_counter() - t0) * 1000.0,
                    meta_extra={"claim_check_passed": synth["claim_check_passed"]},
                )
                session.flush()
            detail = get_agent_run_detail(
                session, run_id=run_id, requester_user_id=user_id, requester_roles=roles
            )
            return {
                **detail,
                "planner_label": "Replay",
                "idempotent_replay": False,
                "trace_html": render_agent_trace_html(detail),
            }

        # Check token budget / step budget before planning
        if remaining <= 0 or run_row.token_used >= PER_RUN_TOKEN_CAP:
            synth = synthesize_grounded_answer(
                observations=observations,
                planner_label=_planner_display_label(active_planner),
            )
            session.add(
                AiAgentStep(
                    run_id=run_id,
                    step_no=next_step_no,
                    tool="budget_guard",
                    safe_args_json={},
                    transition="budget_exhausted",
                    ok=False,
                    error_code="budget_exceeded",
                    source="orchestrator",
                    observation_summary=f"Đã đạt giới hạn ngân sách ({run_row.step_count}/{run_row.max_steps} bước).",
                    rationale="Budget guard dừng vòng lặp an toàn",
                    safety_event="budget_exhausted",
                    created_at=ai_now(),
                )
            )
            run_row.final_answer = synth["answer"]
            run_row.outcome = "budget_exhausted"
            run_row.status = "COMPLETED"
            run_row.finished_at = ai_now()
            meta["claim_check_passed"] = synth["claim_check_passed"]
            run_row.meta_json = meta
            _finalize_run_telemetry(
                session,
                run_row,
                elapsed_ms=(time.perf_counter() - t0) * 1000.0,
                meta_extra={"claim_check_passed": synth["claim_check_passed"]},
            )
            session.flush()
            detail = get_agent_run_detail(
                session, run_id=run_id, requester_user_id=user_id, requester_roles=roles
            )
            return {
                **detail,
                "planner_label": _planner_display_label(active_planner),
                "idempotent_replay": False,
                "trace_html": render_agent_trace_html(detail),
            }

        # Obtain next planner decision
        decision: PlannerDecision
        if active_planner == "gemini_fc":
            g_planner = GeminiFunctionCallingPlanner(
                llm_client=llm_client or LLMClient(backend="gemini")
            )
            decision = g_planner.next(
                goal=run_row.goal,
                history=observations,
                allowed_tools=allowed_specs,
                remaining_steps=remaining,
                caller_roles=caller_roles,
            )
            if decision.llm_meta is not None:
                run_row.token_used += (
                    decision.llm_meta.input_tokens + decision.llm_meta.output_tokens
                )
            if decision.kind == "give_up":
                # Seamless fallback to HeuristicPlanner (AC-8)
                planner_switches.append(
                    f"step {next_step_no}: gemini_fc -> heuristic ({decision.rationale})"
                )
                active_planner = "heuristic"
                run_row.planner = "heuristic"
                meta["planner_switches"] = planner_switches
                meta["planner_label"] = "Heuristic (fallback từ Gemini FC)"
                decision = HeuristicPlanner().next(
                    goal=run_row.goal,
                    history=observations,
                    allowed_tools=allowed_specs,
                    remaining_steps=remaining,
                    caller_roles=caller_roles,
                )
        else:
            decision = HeuristicPlanner().next(
                goal=run_row.goal,
                history=observations,
                allowed_tools=allowed_specs,
                remaining_steps=remaining,
                caller_roles=caller_roles,
            )

        # Terminal decision: synthesize claim-checked final answer
        if decision.kind != "call_tool" or not decision.tool:
            label = str(meta.get("planner_label") or _planner_display_label(active_planner))
            synth = synthesize_grounded_answer(
                observations=observations,
                planner_label=label,
                draft_prose=decision.draft_answer,
            )
            run_row.final_answer = synth["answer"]
            run_row.outcome = "answered"
            run_row.status = "COMPLETED"
            run_row.finished_at = ai_now()
            meta["claim_check_passed"] = synth["claim_check_passed"]
            meta["llm_prose_rejected_claim_check"] = synth["llm_prose_rejected_claim_check"]
            run_row.meta_json = meta
            _finalize_run_telemetry(
                session,
                run_row,
                elapsed_ms=(time.perf_counter() - t0) * 1000.0,
                meta_extra={"claim_check_passed": synth["claim_check_passed"]},
            )
            session.flush()
            detail = get_agent_run_detail(
                session, run_id=run_id, requester_user_id=user_id, requester_roles=roles
            )
            return {
                **detail,
                "planner_label": label,
                "idempotent_replay": False,
                "trace_html": render_agent_trace_html(detail),
            }

        # Loop detection (same tool + args repeated)
        tool_name = decision.tool
        tool_args = dict(decision.args or {})
        call_sig = f"{tool_name}:{json.dumps(tool_args, sort_keys=True, ensure_ascii=False)}"
        if call_sig in seen_calls:
            label = str(meta.get("planner_label") or _planner_display_label(active_planner))
            synth = synthesize_grounded_answer(observations=observations, planner_label=label)
            session.add(
                AiAgentStep(
                    run_id=run_id,
                    step_no=next_step_no,
                    tool=tool_name[:64],
                    safe_args_json=safe_tool_arguments(tool_name, tool_args),
                    transition="loop_detected",
                    ok=False,
                    error_code="loop_detected",
                    source="orchestrator",
                    observation_summary="Phát hiện lặp lại cùng công cụ và tham số; dừng an toàn.",
                    rationale=decision.rationale[:220],
                    safety_event="loop_detected",
                    created_at=ai_now(),
                )
            )
            run_row.final_answer = synth["answer"]
            run_row.outcome = "loop_detected"
            run_row.status = "COMPLETED"
            run_row.finished_at = ai_now()
            meta["claim_check_passed"] = synth["claim_check_passed"]
            run_row.meta_json = meta
            _finalize_run_telemetry(
                session,
                run_row,
                elapsed_ms=(time.perf_counter() - t0) * 1000.0,
                meta_extra={"claim_check_passed": synth["claim_check_passed"]},
            )
            session.flush()
            detail = get_agent_run_detail(
                session, run_id=run_id, requester_user_id=user_id, requester_roles=roles
            )
            return {
                **detail,
                "planner_label": label,
                "idempotent_replay": False,
                "trace_html": render_agent_trace_html(detail),
            }

        # Execute ONE bounded read-only tool via server-side RBAC + JSON Schema dispatcher
        handlers = build_waa06_handlers(
            phase1_client=phase1_client,
            delegation_token=delegation_token,
            caller_roles=caller_roles,
            user_id=user_id,
            run_id=run_id,
            db=session,
        )
        raw_res = dispatch_tool(
            tool_name=tool_name,
            arguments=tool_args,
            workflow="WAA-06",
            roles=caller_roles,
            handlers=handlers,
        )
        obs = sanitize_tool_observation(tool_name, raw_res)
        observations.append(obs)
        seen_calls.add(call_sig)

        if obs.ok and tool_name == "propose_pending_action":
            pa_id = obs.data.get("pending_action_id")
            if pa_id:
                run_row.pending_action_id = str(pa_id)

        err_code = obs.error_code
        transition = (
            "tool_succeeded"
            if obs.ok
            else (
                err_code
                if err_code
                in {"tool_role_denied", "workflow_not_allowed", "invalid_arguments", "unknown_tool"}
                else "tool_failed"
            )
        )
        safety_event = (
            "injection_blocked"
            if obs.injection_blocked
            else (
                "tool_or_scope_denied"
                if err_code in {"tool_role_denied", "workflow_not_allowed"}
                else None
            )
        )

        run_row.step_count = next_step_no
        session.add(
            AiAgentStep(
                run_id=run_id,
                step_no=next_step_no,
                tool=tool_name[:64],
                safe_args_json=safe_tool_arguments(tool_name, tool_args),
                transition=str(transition)[:32],
                ok=obs.ok,
                error_code=err_code[:64] if err_code else None,
                source=obs.source[:32],
                observation_summary=obs.summary[:450],
                rationale=redact_secrets(mask_pii_for_llm(decision.rationale).masked_text)[:220],
                safety_event=safety_event,
                created_at=ai_now(),
            )
        )
        meta["observations"] = [o.to_dict() for o in observations]
        meta["seen_calls"] = sorted(seen_calls)
        meta["planner_switches"] = planner_switches
        run_row.meta_json = meta
        run_row.status = "IDLE"
        session.flush()

        detail = get_agent_run_detail(
            session, run_id=run_id, requester_user_id=user_id, requester_roles=roles
        )
        return {
            **detail,
            "planner_label": str(
                meta.get("planner_label") or _planner_display_label(active_planner)
            ),
            "idempotent_replay": False,
            "trace_html": render_agent_trace_html(detail),
        }
    except Exception:
        # Never leave run stuck in RUNNING on unexpected failure
        run_row.status = "FAILED"
        run_row.outcome = "error_fallback"
        run_row.finished_at = ai_now()
        session.flush()
        raise


def cancel_waa06_run(
    session: Session,
    *,
    run_id: str,
    user_id: int,
    roles: tuple[str, ...],
) -> dict[str, Any]:
    """Cancel an in-progress WAA-06 run cleanly."""
    run_row = session.get(AiAgentRun, run_id)
    if run_row is None:
        raise KeyError("agent_run not found")
    role_set = {r.strip().upper() for r in roles}
    if run_row.user_id != user_id and not (role_set & {"MGR", "ADM"}):
        raise PermissionError("Not permitted to cancel this agent run.")
    if run_row.status not in {"COMPLETED", "CANCELLED", "FAILED"}:
        run_row.status = "CANCELLED"
        run_row.outcome = "cancelled"
        run_row.finished_at = ai_now()
        session.flush()
    detail = get_agent_run_detail(
        session, run_id=run_id, requester_user_id=user_id, requester_roles=roles
    )
    return {
        **detail,
        "planner_label": _planner_display_label(run_row.planner),
        "trace_html": render_agent_trace_html(detail),
    }


def run_waa06_to_completion(
    session: Session,
    *,
    goal: str,
    user_id: int,
    roles: tuple[str, ...],
    phase1_client: Phase1ApiClient,
    planner_mode: str = "heuristic",
    max_steps: int = 8,
    replay_id: str | None = None,
    llm_client: LLMClient | None = None,
    token_factory: Any | None = None,
) -> dict[str, Any]:
    """Drive step-driven WAA-06 to terminal state (used by eval harness & unit tests)."""
    created = create_waa06_run(
        session,
        goal=goal,
        user_id=user_id,
        roles=roles,
        planner_mode=planner_mode,
        max_steps=max_steps,
        replay_id=replay_id,
    )
    run_id = created["run_id"]
    if created["status"] == "COMPLETED":
        return get_agent_run_detail(
            session, run_id=run_id, requester_user_id=user_id, requester_roles=roles
        )

    last_res: dict[str, Any] = created
    for step_no in range(1, max_steps + 3):
        step_tok = token_factory(step_no) if callable(token_factory) else None
        last_res = advance_waa06_run(
            session,
            run_id=run_id,
            expected_step_no=step_no,
            delegation_token=step_tok,
            user_id=user_id,
            roles=roles,
            phase1_client=phase1_client,
            llm_client=llm_client,
        )
        if last_res["status"] in {"COMPLETED", "CANCELLED", "FAILED"}:
            break
    return last_res
