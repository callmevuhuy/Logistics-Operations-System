"""Stage 2 Agent Workflows: WAA-01, WAA-02, and WAA-05 (S5, A0/A1 bounded execution)."""

from __future__ import annotations

import time
import uuid
from typing import Any

from sqlalchemy.orm import Session

from ai_enhancement.agents.dispatcher import ToolHandler, tool_failure, tool_success
from ai_enhancement.agents.orchestrator import run_bounded_tool
from ai_enhancement.agents.pending_actions import create_pending_action
from ai_enhancement.agents.trace import AgentRunState
from ai_enhancement.agents.trace_store import save_agent_run_and_steps
from ai_enhancement.anomaly.service import (
    detect_cross_module_anomalies,
    detect_warehouse_anomalies,
)
from ai_enhancement.documents.service import summarize_document_or_incident
from ai_enhancement.intake.service import (
    classify_request_intent_priority,
    detect_duplicate_requests,
    extract_business_fields,
    generate_clarification_plan,
    normalize_vietnamese_request,
)
from ai_enhancement.llm.client import LLMClient
from ai_enhancement.rag.service import answer_knowledge_question, find_sop_and_templates
from ai_enhancement.telemetry import record_ai_run


def run_waa01_request_completion(
    *,
    request_detail: dict[str, Any],
    completeness: dict[str, Any],
    candidate_requests: list[dict[str, Any]] | None = None,
    roles: tuple[str, ...] = ("SAL",),
    user_id: int = 1,
    session: Session | None = None,
    run_id: str | None = None,
    max_steps: int = 10,
) -> dict[str, Any]:
    """WAA-01: Request completion workflow stopping strictly at SAL A1 pending_action."""
    started = time.perf_counter()
    eff_run_id = run_id or str(uuid.uuid4())
    state = AgentRunState(
        run_id=eff_run_id,
        workflow="WAA-01",
        user_id=user_id,
        roles=roles,
        max_steps=max_steps,
    )
    req_id = int(request_detail.get("id") or 1)
    missing_fields = list(
        completeness.get("missing_fields") or request_detail.get("current_missing_fields") or []
    )

    def _get_req(_: dict[str, Any]) -> dict[str, Any]:
        return tool_success({"request": request_detail, "missing_fields": missing_fields})

    def _norm(args: dict[str, Any]) -> dict[str, Any]:
        return tool_success(normalize_vietnamese_request(str(args["raw_text"])), source="sri_01")

    def _dup(_: dict[str, Any]) -> dict[str, Any]:
        return tool_success(
            detect_duplicate_requests(
                incoming=request_detail,
                candidates=candidate_requests or [],
            ),
            source="sri_02",
        )

    def _cls(args: dict[str, Any]) -> dict[str, Any]:
        return tool_success(
            classify_request_intent_priority(str(args["raw_text"])), source="sri_03"
        )

    def _ext(args: dict[str, Any]) -> dict[str, Any]:
        return tool_success(extract_business_fields(str(args["raw_text"])), source="sri_04")

    def _rag(args: dict[str, Any]) -> dict[str, Any]:
        # Internal citation lookup inside WAA-01 uses fast offline rule retrieval to avoid stacked LLM latency.
        return tool_success(
            answer_knowledge_question(
                question=str(args["question"]),
                roles=roles,
                llm_client=LLMClient(backend="rule"),
            ),
            source="oka_01",
        )

    def _clar(_: dict[str, Any]) -> dict[str, Any]:
        return tool_success(
            generate_clarification_plan(
                request_detail=request_detail, missing_fields=missing_fields
            ),
            source="sri_05",
        )

    def _propose(args: dict[str, Any]) -> dict[str, Any]:
        if session is not None:
            pa = create_pending_action(
                session,
                run_id=eff_run_id,
                requirement_id="WAA-01",
                user_id=user_id,
                target_method=str(args["target_method"]),
                target_path=str(args["target_path"]),
                payload_json=dict(args["payload_json"]),
                preview=dict(args["preview"]),
            )
            state.pending_action_id = pa.id
            return tool_success({"pending_action_id": pa.id, "status": pa.status}, source="ai_db")
        pa_id = str(uuid.uuid4())
        state.pending_action_id = pa_id
        return tool_success({"pending_action_id": pa_id, "status": "PENDING"}, source="ai_memory")

    handlers: dict[str, ToolHandler] = {
        "get_request_bundle": _get_req,
        "normalize_request_text": _norm,
        "detect_request_duplicates": _dup,
        "classify_request_intake": _cls,
        "extract_request_fields": _ext,
        "lookup_policy_rag": _rag,
        "build_clarification_plan": _clar,
        "propose_pending_action": _propose,
    }

    req_obs = run_bounded_tool(state, "get_request_bundle", {"request_id": req_id}, handlers)
    if not req_obs.get("ok"):
        state.finish("denied")
        return _finalize_agent_result(
            "WAA-01", state, {"error": req_obs.get("error")}, started, session
        )

    raw_notes = str(request_detail.get("initial_notes") or request_detail.get("service_type") or "")
    norm_obs = run_bounded_tool(
        state, "normalize_request_text", {"raw_text": raw_notes or "N/A"}, handlers
    )
    dup_obs = run_bounded_tool(state, "detect_request_duplicates", {"request_id": req_id}, handlers)
    cls_obs = run_bounded_tool(
        state,
        "classify_request_intake",
        {"raw_text": raw_notes or str(request_detail.get("service_type", ""))},
        handlers,
    )
    ext_obs = run_bounded_tool(
        state, "extract_request_fields", {"raw_text": raw_notes or "N/A"}, handlers
    )
    rag_obs = run_bounded_tool(
        state,
        "lookup_policy_rag",
        {
            "question": f"Quy định tiếp nhận và báo giá dịch vụ {request_detail.get('service_type', 'TRANSPORT')} SOP-ADM-001"
        },
        handlers,
    )
    clar_obs = run_bounded_tool(state, "build_clarification_plan", {"request_id": req_id}, handlers)

    summary_text = str(
        clar_obs.get("data", {}).get("handoff_summary") or "Đề xuất rà soát tiếp nhận."
    )
    prop_obs = run_bounded_tool(
        state,
        "propose_pending_action",
        {
            "target_method": "POST",
            "target_path": f"/api/v1/requests/{req_id}/comm-logs",
            "payload_json": {
                "channel": "INTERNAL_AI_REVIEW",
                "summary": summary_text[:1000],
            },
            "preview": {
                "action": "Ghi nhận tóm tắt & câu hỏi làm rõ do SAL xác nhận",
                "missing_fields": missing_fields,
                "duplicate_count": len(dup_obs.get("data", {}).get("candidates", [])),
            },
        },
        handlers,
    )
    state.finish("awaiting_human_confirmation" if prop_obs.get("ok") else "failed_budget")

    payload = {
        "normalized": norm_obs.get("data"),
        "duplicates": dup_obs.get("data"),
        "classification": cls_obs.get("data"),
        "extracted_fields": ext_obs.get("data"),
        "policy": rag_obs.get("data"),
        "clarification_plan": clar_obs.get("data"),
        "pending_action": prop_obs.get("data"),
        "stopped_for_sal_confirmation": True,
    }
    return _finalize_agent_result("WAA-01", state, payload, started, session)


def run_waa02_incident_assistant(
    *,
    trip_detail: dict[str, Any],
    roles: tuple[str, ...] = ("DSP",),
    user_id: int = 1,
    session: Session | None = None,
    run_id: str | None = None,
    max_steps: int = 8,
) -> dict[str, Any]:
    """WAA-02: Incident SOP lookup + factual summary + zero-liability SLA draft pending_action."""
    started = time.perf_counter()
    eff_run_id = run_id or str(uuid.uuid4())
    state = AgentRunState(
        run_id=eff_run_id,
        workflow="WAA-02",
        user_id=user_id,
        roles=roles,
        max_steps=max_steps,
    )
    trip_id = int(trip_detail.get("id") or 1)
    incidents = list(trip_detail.get("incidents") or [])

    def _get_trip(_: dict[str, Any]) -> dict[str, Any]:
        return tool_success(trip_detail)

    def _find_tpl(args: dict[str, Any]) -> dict[str, Any]:
        return tool_success(
            find_sop_and_templates(situation=str(args["situation"]), roles=roles), source="oka_02"
        )

    def _sum_inc(_: dict[str, Any]) -> dict[str, Any]:
        if not incidents:
            return tool_failure("no_incidents", "Chuyến hiện không có sự cố để tóm tắt.")
        latest = incidents[-1]
        return tool_success(
            summarize_document_or_incident(
                source_type="Incident",
                title=f"{trip_detail.get('code', trip_id)} - {latest.get('incident_type', 'INCIDENT')}",
                raw_text=str(latest.get("description") or ""),
                metadata={"occurred_at": latest.get("occurred_at"), "status": latest.get("status")},
            ),
            source="idp_04",
        )

    def _propose(args: dict[str, Any]) -> dict[str, Any]:
        if session is not None:
            pa = create_pending_action(
                session,
                run_id=eff_run_id,
                requirement_id="WAA-02",
                user_id=user_id,
                target_method=str(args["target_method"]),
                target_path=str(args["target_path"]),
                payload_json=dict(args["payload_json"]),
                preview=dict(args["preview"]),
            )
            state.pending_action_id = pa.id
            return tool_success({"pending_action_id": pa.id, "status": pa.status}, source="ai_db")
        pa_id = str(uuid.uuid4())
        state.pending_action_id = pa_id
        return tool_success({"pending_action_id": pa_id, "status": "PENDING"}, source="ai_memory")

    handlers: dict[str, ToolHandler] = {
        "get_trip_bundle": _get_trip,
        "find_sop_template": _find_tpl,
        "summarize_incident_facts": _sum_inc,
        "propose_pending_action": _propose,
    }

    trip_obs = run_bounded_tool(state, "get_trip_bundle", {"trip_id": trip_id}, handlers)
    if not trip_obs.get("ok"):
        state.finish("denied")
        return _finalize_agent_result(
            "WAA-02", state, {"error": trip_obs.get("error")}, started, session
        )

    sop_obs = run_bounded_tool(
        state, "find_sop_template", {"situation": "xử lý sự cố vận tải TPL-TRN-001"}, handlers
    )
    sum_obs = run_bounded_tool(state, "summarize_incident_facts", {"trip_id": trip_id}, handlers)
    draft_msg = (
        str(sum_obs.get("data", {}).get("summary"))
        if sum_obs.get("ok")
        else f"Chuyến {trip_detail.get('code', trip_id)} chưa có sự cố mở."
    )
    order_id = int(trip_detail.get("order_id") or 1)
    prop_obs = run_bounded_tool(
        state,
        "propose_pending_action",
        {
            "target_method": "POST",
            "target_path": f"/api/v1/orders/{order_id}/comm-logs",
            "payload_json": {"summary": draft_msg[:1000], "channel": "SLA_INCIDENT_DRAFT"},
            "preview": {
                "action": "Nháp cập nhật sự cố cho DSP/SAL xác nhận (không nhận lỗi pháp lý)",
                "liability_disclaimer": True,
            },
        },
        handlers,
    )
    state.finish("awaiting_human_confirmation" if prop_obs.get("ok") else "failed_budget")

    payload = {
        "sop_templates": sop_obs.get("data"),
        "incident_summary": sum_obs.get("data") if sum_obs.get("ok") else None,
        "pending_action": prop_obs.get("data"),
        "stopped_for_human_confirmation": True,
    }
    return _finalize_agent_result("WAA-02", state, payload, started, session)


def run_waa05_eod_reconciliation(
    *,
    orders: list[dict[str, Any]],
    lots: list[dict[str, Any]],
    bookings: list[dict[str, Any]],
    trips: list[dict[str, Any]] | None = None,
    rentals: list[dict[str, Any]] | None = None,
    documents: list[dict[str, Any]] | None = None,
    adjustments: list[dict[str, Any]] | None = None,
    roles: tuple[str, ...] = ("MGR",),
    user_id: int = 1,
    session: Session | None = None,
    run_id: str | None = None,
    max_steps: int = 6,
) -> dict[str, Any]:
    """WAA-05: End-of-day reconciliation verifying I-1..I-6 invariants + PAD-04/05 anomalies."""
    started = time.perf_counter()
    eff_run_id = run_id or str(uuid.uuid4())
    state = AgentRunState(
        run_id=eff_run_id,
        workflow="WAA-05",
        user_id=user_id,
        roles=roles,
        max_steps=max_steps,
    )

    def _list_records(_: dict[str, Any]) -> dict[str, Any]:
        return tool_success(
            {
                "orders_count": len(orders),
                "lots_count": len(lots),
                "bookings_count": len(bookings),
            }
        )

    def _check_invariants(_: dict[str, Any]) -> dict[str, Any]:
        discrepancies: list[dict[str, Any]] = []
        # I-2 / I-3 / I-6 Financial invariants
        for o in orders:
            quoted = int(o.get("quoted_amount") or 0)
            app_sur = int(o.get("approved_surcharge_total") or 0)
            col = int(o.get("collected_total") or 0)
            rec = int(o.get("receivable") or 0)
            out = int(o.get("outstanding") or 0)
            if o.get("status") == "CANCELLED":
                if rec != 0 or o.get("payment_status") != "NOT_APPLICABLE":
                    discrepancies.append(
                        {
                            "invariant": "I-6",
                            "order_code": o.get("code"),
                            "detail": "Cancelled order must have 0 receivable & NOT_APPLICABLE.",
                        }
                    )
            else:
                expected_rec = quoted + app_sur
                if rec != expected_rec or out != (expected_rec - col) or col > expected_rec:
                    discrepancies.append(
                        {
                            "invariant": "I-2/I-3",
                            "order_code": o.get("code"),
                            "detail": f"Money math mismatch rec={rec}, col={col}, out={out}.",
                        }
                    )
        # I-5 Completed/returned bookings should not remain IN_USE
        completed_order_ids = {
            int(o.get("id") or 0) for o in orders if o.get("status") in {"COMPLETED", "CANCELLED"}
        }
        trip_by_id = {int(t.get("id") or 0): t for t in (trips or [])}
        for b in bookings:
            if b.get("status") in {"HELD", "IN_USE"} and b.get("transport_trip_id"):
                t = trip_by_id.get(int(b["transport_trip_id"]))
                if t and int(t.get("order_id") or 0) in completed_order_ids:
                    discrepancies.append(
                        {
                            "invariant": "I-5",
                            "booking_id": b.get("id"),
                            "detail": "Unreleased resource booking on COMPLETED/CANCELLED order.",
                        }
                    )

        pad4 = detect_warehouse_anomalies(lots=lots, documents=documents, adjustments=adjustments)
        pad5 = detect_cross_module_anomalies(
            bookings=bookings, orders=orders, trips=trips, rentals=rentals
        )
        # Elevate critical PAD-04 ledger mismatches (I-1)
        for al in pad4["alerts"]:
            if al["code"] in {"NEGATIVE_STOCK_DETECTED", "LEDGER_BALANCE_MISMATCH"}:
                discrepancies.append({"invariant": "I-1", **al})

        return tool_success(
            {
                "invariants_passed": len(discrepancies) == 0,
                "discrepancies": discrepancies,
                "warehouse_anomalies": pad4["alerts"],
                "cross_module_anomalies": pad5["alerts"],
            },
            source="waa_05_reconciliation",
        )

    handlers: dict[str, ToolHandler] = {
        "list_reconciliation_records": _list_records,
        "run_invariant_checks": _check_invariants,
    }
    rec_obs = run_bounded_tool(state, "list_reconciliation_records", {}, handlers)
    if not rec_obs.get("ok"):
        state.finish("denied")
        return _finalize_agent_result(
            "WAA-05", state, {"error": rec_obs.get("error")}, started, session
        )
    chk_obs = run_bounded_tool(state, "run_invariant_checks", {}, handlers)
    state.finish("completed" if chk_obs.get("ok") else "failed")

    return _finalize_agent_result(
        "WAA-05",
        state,
        chk_obs.get("data") or {"error": chk_obs.get("error")},
        started,
        session,
    )


def _finalize_agent_result(
    req_id: str,
    state: AgentRunState,
    data: dict[str, Any],
    started: float,
    session: Session | None,
) -> dict[str, Any]:
    elapsed = (time.perf_counter() - started) * 1000.0
    if session is not None:
        save_agent_run_and_steps(
            session,
            state,
            planner="bounded_workflow",
            goal=f"workflow={state.workflow}",
        )
        record_ai_run(
            session,
            requirement_id=req_id,
            backend="rule",
            run_id=state.run_id,
            user_id=state.user_id,
            user_roles=list(state.roles),
            masked_input=f"workflow={state.workflow} steps={state.step_count}",
            output_summary={
                "outcome": state.outcome,
                "steps_used": state.step_count,
                "pending_action_id": state.pending_action_id,
            },
            trace_events=state.trace,
            latency_ms=elapsed,
            status="OK"
            if state.outcome in {"completed", "awaiting_human_confirmation"}
            else "ERROR",
        )
    return {
        "run_id": state.run_id,
        "workflow": state.workflow,
        "outcome": state.outcome,
        "steps_used": state.step_count,
        "max_steps": state.max_steps,
        "pending_action_id": state.pending_action_id,
        "trace": state.trace,
        "data": data,
    }
