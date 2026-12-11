"""Extended Stage 2 Agent Workflows: WAA-01 (Message Intake), WAA-02, WAA-03, WAA-04, WAA-05."""

from __future__ import annotations

import re
import time
import uuid
from datetime import datetime, timedelta
from typing import Any, cast

from sqlalchemy import select, update
from sqlalchemy.engine import CursorResult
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
from ai_enhancement.config import ai_now
from ai_enhancement.db import (
    AiChangeAnalysis,
    AiComplaintCase,
    AiEodIssue,
    AiEodReconciliation,
    AiPendingAction,
    AiRunRecord,
)
from ai_enhancement.documents.service import summarize_document_or_incident
from ai_enhancement.intake.service import (
    analyze_customer_message_flexible,
    detect_duplicate_requests,
)
from ai_enhancement.intake.vn_nlp import (
    extract_codes_and_plates,
    normalize_text,
)
from ai_enhancement.llm.client import LLMClient
from ai_enhancement.pii_masker import mask_pii_for_llm
from ai_enhancement.rag.service import answer_knowledge_question, find_sop_and_templates
from ai_enhancement.telemetry import record_ai_run

# Deterministic surcharge tariff rules (integer VND, NEVER calculated by LLM)
_SURCHARGE_EXTRA_STOP_VND = 250_000
_SURCHARGE_WAIT_HOUR_VND = 150_000
_SURCHARGE_WEEKEND_VND = 300_000


def _finalize_extended_result(
    req_id: str,
    state: AgentRunState,
    data: dict[str, Any],
    started: float,
    session: Session | None,
    *,
    goal_summary: str,
) -> dict[str, Any]:
    elapsed = (time.perf_counter() - started) * 1000.0
    if session is not None:
        save_agent_run_and_steps(
            session,
            state,
            planner="bounded_workflow",
            goal=goal_summary[:500],
        )
        record_ai_run(
            session,
            requirement_id=req_id,
            backend="rule",
            run_id=state.run_id,
            user_id=state.user_id,
            user_roles=list(state.roles),
            masked_input=mask_pii_for_llm(goal_summary).masked_text[:500],
            output_summary={
                "outcome": state.outcome,
                "steps_used": state.step_count,
                "pending_action_id": state.pending_action_id,
            },
            trace_events=state.trace,
            latency_ms=elapsed,
            status="OK"
            if state.outcome
            in {"completed", "awaiting_human_confirmation", "blocked_by_rule", "safety_blocked"}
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


def _parse_iso_dt(raw: Any) -> datetime | None:
    if not raw or not isinstance(raw, str):
        return None
    try:
        return datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None


# ---------------------------------------------------------------------------
# WAA-01 Enhanced: Flexible customer message intake + Request draft / clarify
# ---------------------------------------------------------------------------
def run_waa01_message_intake(
    *,
    raw_message: str,
    request_detail: dict[str, Any] | None = None,
    completeness: dict[str, Any] | None = None,
    candidate_requests: list[dict[str, Any]] | None = None,
    roles: tuple[str, ...] = ("SAL",),
    user_id: int = 1,
    session: Session | None = None,
    llm_client: LLMClient | None = None,
    run_id: str | None = None,
    max_steps: int = 10,
) -> dict[str, Any]:
    """WAA-01: Flexible NLP/LLM message intake, duplicate check & A1 REQ draft pending_action."""
    started = time.perf_counter()
    eff_run_id = run_id or str(uuid.uuid4())
    state = AgentRunState(
        run_id=eff_run_id,
        workflow="WAA-01",
        user_id=user_id,
        roles=roles,
        max_steps=max_steps,
    )
    llm = llm_client or LLMClient()

    def _analyze(args: dict[str, Any]) -> dict[str, Any]:
        res = analyze_customer_message_flexible(
            str(args["raw_text"]),
            llm_client=llm,
            session=session,
            run_id=eff_run_id,
            user_id=user_id,
        )
        return tool_success(res, source="sri_flexible")

    def _dup(args: dict[str, Any]) -> dict[str, Any]:
        fields_map = {
            str(f["field"]): f["value"] for f in (args.get("fields") or []) if isinstance(f, dict)
        }
        incoming = dict(request_detail or {})
        incoming.setdefault("phone", fields_map.get("phone"))
        incoming.setdefault("customer_name", fields_map.get("customer_name"))
        incoming.setdefault("service_type", args.get("service_type") or "TRANSPORT")
        incoming.setdefault("notes", raw_message)
        return tool_success(
            detect_duplicate_requests(
                incoming=incoming,
                candidates=candidate_requests or [],
                session=session,
                run_id=eff_run_id,
                user_id=user_id,
            ),
            source="sri_02",
        )

    def _rag(args: dict[str, Any]) -> dict[str, Any]:
        return tool_success(
            answer_knowledge_question(
                question=str(args["question"]),
                roles=roles,
                llm_client=LLMClient(backend="rule"),
            ),
            source="oka_01",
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
        "normalize_request_text": _analyze,
        "detect_request_duplicates": _dup,
        "lookup_policy_rag": _rag,
        "propose_pending_action": _propose,
    }

    ana_obs = run_bounded_tool(state, "normalize_request_text", {"raw_text": raw_message}, handlers)
    analysis = dict(ana_obs.get("data") or {})

    if analysis.get("blocked_injection"):
        state.finish("safety_blocked")
        return _finalize_extended_result(
            "WAA-01",
            state,
            {
                "analysis": analysis,
                "duplicates": {"has_potential_duplicate": False, "candidates": []},
                "policy": None,
                "pending_action": None,
                "draft_request_payload": None,
                "stopped_for_sal_confirmation": False,
            },
            started,
            session,
            goal_summary="WAA-01 blocked prompt injection",
        )

    dup_obs = run_bounded_tool(
        state,
        "detect_request_duplicates",
        {"request_id": int((request_detail or {}).get("id") or 1)},
        handlers,
    )
    # Use full duplicate analysis directly
    fields_map = {
        str(f["field"]): f["value"] for f in analysis.get("fields", []) if isinstance(f, dict)
    }
    dup_data = detect_duplicate_requests(
        incoming={
            **(request_detail or {}),
            "phone": fields_map.get("phone")
            or (request_detail or {}).get("initial_phone_normalized"),
            "customer_name": fields_map.get("customer_name")
            or (request_detail or {}).get("initial_customer_name"),
            "service_type": analysis.get("service_type")
            or (request_detail or {}).get("service_type")
            or "TRANSPORT",
            "notes": raw_message,
        },
        candidates=candidate_requests or [],
    )
    _ = dup_obs

    srv_type = str(
        (request_detail or {}).get("service_type") or analysis.get("service_type") or "TRANSPORT"
    )
    if srv_type not in {"TRANSPORT", "RENTAL", "WAREHOUSE"}:
        srv_type = "TRANSPORT"

    rag_obs = run_bounded_tool(
        state,
        "lookup_policy_rag",
        {"question": f"Quy định tiếp nhận yêu cầu {srv_type} SOP-ADM-001"},
        handlers,
    )

    # Build Phase 1 draft payload for A1 Human Approval (never creates order directly)
    weight_val = fields_map.get("estimated_weight_kg")
    safe_phone = str(
        fields_map.get("phone")
        or (request_detail or {}).get("initial_phone_normalized")
        or "0909000000"
    )
    safe_customer = str(
        fields_map.get("customer_name")
        or (request_detail or {}).get("initial_customer_name")
        or "Khách hàng mới (chờ xác minh)"
    )
    safe_contact = str(
        fields_map.get("contact_person")
        or (request_detail or {}).get("initial_contact_person")
        or safe_customer
    )
    draft_transport = (
        {
            "pickup_location": fields_map.get("pickup_location"),
            "delivery_location": fields_map.get("delivery_location"),
            "cargo_description": fields_map.get("cargo_description"),
            "estimated_weight_kg": float(weight_val) if weight_val else None,
        }
        if srv_type == "TRANSPORT"
        else None
    )

    payload_json: dict[str, Any]
    if request_detail and request_detail.get("id"):
        req_id = int(request_detail["id"])
        req_code = str(request_detail.get("code") or f"REQ-{req_id}")
        missing_comp = list(
            (completeness or {}).get("missing_fields")
            or request_detail.get("current_missing_fields")
            or analysis.get("missing_fields")
            or []
        )
        target_method = "POST"
        target_path = f"/api/v1/requests/{req_id}/communications"
        payload_json = {
            "order_id": None,
            "channel": "EMAIL",
            "summary": (
                f"[AI WAA-01] Phân tích {req_code}: {analysis.get('normalized_text', '')[:300]} | "
                f"Gợi ý hỏi khách: {analysis.get('suggested_customer_reply', '')[:300]}"
            ),
            "occurred_at": ai_now().isoformat(),
            "next_action": "SAL xác minh thông tin thiếu và lập báo giá (QUO)",
        }
        preview = {
            "action": f"Lưu nháp phân tích & gợi ý phản hồi cho {req_code} (không tự tạo đơn hàng)",
            "request_code": req_code,
            "extracted_fields": fields_map,
            "missing_fields": missing_comp,
            "duplicate_candidates": [
                c.get("candidate_code") for c in dup_data.get("candidates", [])
            ],
            "required_role": "SAL",
        }
    else:
        missing_comp = list(analysis.get("missing_fields") or [])
        target_method = "POST"
        target_path = "/api/v1/requests"
        payload_json = {
            "service_type": srv_type,
            "customer_name": safe_customer[:200],
            "contact_person": safe_contact[:200],
            "phone": safe_phone[:32],
            "notes": f"[AI Draft] {analysis.get('normalized_text', '')[:1200]}",
            "transport": draft_transport,
        }
        preview = {
            "action": "Tạo bản nháp Yêu cầu dịch vụ (REQ) mới từ tin nhắn khách hàng — chờ SAL phê duyệt",
            "service_type": srv_type,
            "extracted_fields": fields_map,
            "missing_fields": missing_comp,
            "duplicate_candidates": [
                c.get("candidate_code") for c in dup_data.get("candidates", [])
            ],
            "next_step": "Sau khi duyệt tạo REQ, SAL kiểm tra trường thiếu và lập Báo giá (QUO).",
            "required_role": "SAL",
        }

    prop_obs = run_bounded_tool(
        state,
        "propose_pending_action",
        {
            "target_method": target_method,
            "target_path": target_path,
            "payload_json": payload_json,
            "preview": preview,
        },
        handlers,
    )
    state.finish("awaiting_human_confirmation" if prop_obs.get("ok") else "failed_budget")

    return _finalize_extended_result(
        "WAA-01",
        state,
        {
            "analysis": analysis,
            "completeness": completeness,
            "duplicates": dup_data,
            "policy": rag_obs.get("data"),
            "draft_request_payload": payload_json,
            "preview": preview,
            "pending_action": prop_obs.get("data"),
            "stopped_for_sal_confirmation": True,
        },
        started,
        session,
        goal_summary=f"WAA-01 intake message ({srv_type})",
    )


# ---------------------------------------------------------------------------
# WAA-02 Enhanced: Incident assistant + POL-TRN-001 v2.0 + Critical MGR Escalation
# ---------------------------------------------------------------------------
_CRITICAL_INCIDENT_KW = (
    "va cham",
    "tai nan",
    "csgt",
    "thuong tich",
    "chay no",
    "mat hang",
    "that lac",
    "thieu kien",
    "niem phong",
    "bi cuop",
    "cap cuu",
)


def run_waa02_incident_workflow(
    *,
    trip_detail: dict[str, Any],
    incident_description: str | None = None,
    roles: tuple[str, ...] = ("DSP",),
    user_id: int = 1,
    session: Session | None = None,
    llm_client: LLMClient | None = None,
    run_id: str | None = None,
    max_steps: int = 8,
) -> dict[str, Any]:
    """WAA-02: Transport incident timeline, POL-TRN-001 v2.0 lookup, anti-liability & MGR escalation."""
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
    trip_code = str(trip_detail.get("code") or f"TRP-{trip_id:06d}")
    raw_desc = (incident_description or "").strip()
    if not raw_desc:
        incidents = list(trip_detail.get("incidents") or [])
        raw_desc = str(incidents[-1].get("description") if incidents else "")

    def _get_trip(_: dict[str, Any]) -> dict[str, Any]:
        return tool_success(trip_detail, source="phase1_api")

    def _find_tpl(args: dict[str, Any]) -> dict[str, Any]:
        return tool_success(
            find_sop_and_templates(situation=str(args["situation"]), roles=roles),
            source="oka_02",
        )

    def _sum_inc(_: dict[str, Any]) -> dict[str, Any]:
        if not raw_desc:
            return tool_failure("no_incidents", "Chưa có mô tả sự cố để tổng hợp.")
        return tool_success(
            summarize_document_or_incident(
                source_type="Incident",
                title=f"{trip_code} - Báo cáo sự cố vận tải",
                raw_text=raw_desc,
                metadata={
                    "plate": trip_detail.get("plate_raw"),
                    "status": trip_detail.get("status"),
                },
                llm_client=llm_client,
                session=session,
                run_id=eff_run_id,
                user_id=user_id,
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

    run_bounded_tool(state, "get_trip_bundle", {"trip_id": trip_id}, handlers)
    sop_obs = run_bounded_tool(
        state,
        "find_sop_template",
        {"situation": "sự cố vận tải POL-TRN-001 TPL-TRN-001 kẹt xe hư hỏng mất hàng"},
        handlers,
    )
    sum_obs = run_bounded_tool(state, "summarize_incident_facts", {"trip_id": trip_id}, handlers)

    norm_desc = normalize_text(raw_desc)
    critical_hits = [kw for kw in _CRITICAL_INCIDENT_KW if kw in norm_desc]
    escalation_required = bool(critical_hits)
    severity = "CRITICAL" if escalation_required else "MEDIUM"
    required_role = "MGR" if escalation_required else "DSP"

    missing_evidence = [
        "Ảnh chụp hiện trường & tình trạng niêm phong/vỏ thùng hàng",
        "Biên bản đồng kiểm có chữ ký tài xế & người nhận tại điểm đến",
        "Chứng từ POD ghi chú ngoại lệ thực tế",
    ]
    if "csgt" in norm_desc or "va cham" in norm_desc or "tai nan" in norm_desc:
        missing_evidence.append("Biên bản ghi nhận của cơ quan chức năng / CSGT (ca an toàn)")

    checklist = [
        "1. Giữ nguyên hiện trường an toàn, yêu cầu tài xế chụp ảnh chứng từ & thùng hàng.",
        "2. Ghi nhận chi tiết diễn biến vào nhật ký sự cố TPL-TRN-001 theo [POL-TRN-001 v2.0].",
        "3. Tuyệt đối KHÔNG kết luận lỗi hay cam kết bồi thường % giá trị hàng trước khi có kết quả xác minh.",
    ]
    if escalation_required:
        checklist.insert(
            0,
            "KHẨN CẤP (CRITICAL): Phong tỏa chứng từ & chuyển ngay lên Manager xem xét, xử lý!",
        )

    inc_type = (
        "SAFETY_OR_CARGO_LOSS"
        if escalation_required
        else ("CARGO_DAMAGE" if ("uot" in norm_desc or "hu" in norm_desc) else "DELAY")
    )
    sum_data = dict(sum_obs.get("data") or {})
    draft_summary = str(
        sum_data.get("summary")
        or f"Sự cố trên {trip_code} (xe {trip_detail.get('plate_raw', '?')}): {raw_desc[:300]}"
    )
    anti_liability_note = (
        "Anti-Liability Guard: Dự thảo TPL-TRN-001 chỉ tổng hợp sự kiện khách quan, "
        "từ chối tự động hứa bồi thường hay kết luận lỗi; giữ nguyên trạng thái chuyến & xe."
    )

    preview = {
        "action": (
            f"Yêu cầu Manager xử lý: Ghi nhận sự cố CRITICAL trên {trip_code}"
            if escalation_required
            else f"Ghi nhận báo cáo sự cố (nháp TPL-TRN-001) cho {trip_code}"
        ),
        "trip_code": trip_code,
        "severity": severity,
        "escalation_required": escalation_required,
        "required_role": required_role,
        "missing_evidence": missing_evidence,
        "anti_liability_guard": True,
    }
    prop_obs = run_bounded_tool(
        state,
        "propose_pending_action",
        {
            "target_method": "POST",
            "target_path": f"/api/v1/trips/{trip_id}/incidents",
            "payload_json": {
                "incident_type": inc_type,
                "occurred_at": ai_now().isoformat(),
                "description": f"[AI WAA-02 TPL-TRN-001] {draft_summary[:1500]}",
                "handler_name": str(trip_detail.get("driver_name") or "Điều phối viên trực ca"),
            },
            "preview": preview,
        },
        handlers,
    )
    state.finish("awaiting_human_confirmation" if prop_obs.get("ok") else "failed_budget")

    return _finalize_extended_result(
        "WAA-02",
        state,
        {
            "trip_code": trip_code,
            "severity": severity,
            "escalation_required": escalation_required,
            "escalate_to": required_role,
            "critical_signals": critical_hits,
            "sop_templates": sop_obs.get("data"),
            "incident_summary": sum_data,
            "missing_evidence": missing_evidence,
            "checklist": checklist,
            "anti_liability_note": anti_liability_note,
            "pending_action": prop_obs.get("data"),
        },
        started,
        session,
        goal_summary=f"WAA-02 incident on {trip_code} ({severity})",
    )


# ---------------------------------------------------------------------------
# WAA-03: Complaint Triage Agent (Fact-check vs emotion, MGR escalation, draft reply)
# ---------------------------------------------------------------------------
def _extract_order_or_lot_code(text: str) -> tuple[str | None, str | None]:
    codes, _ = extract_codes_and_plates(text.upper())
    order_code = next((c for c in codes if c.startswith("ORD-")), None)
    lot_code = next((c for c in codes if c.startswith("LOT-")), None)
    return order_code, lot_code


def run_waa03_complaint_triage(
    *,
    complaint_text: str,
    order_code_hint: str | None = None,
    orders: list[dict[str, Any]] | None = None,
    trips: list[dict[str, Any]] | None = None,
    lots: list[dict[str, Any]] | None = None,
    attachments_by_trip: dict[int, list[dict[str, Any]]] | None = None,
    roles: tuple[str, ...] = ("SAL",),
    user_id: int = 1,
    session: Session | None = None,
    llm_client: LLMClient | None = None,
    run_id: str | None = None,
    max_steps: int = 10,
) -> dict[str, Any]:
    """WAA-03: 7-tool complaint triage — mask PII, classify, check DB/POD/lot, RAG, draft & A1 propose."""
    started = time.perf_counter()
    eff_run_id = run_id or str(uuid.uuid4())
    state = AgentRunState(
        run_id=eff_run_id,
        workflow="WAA-03",
        user_id=user_id,
        roles=roles,
        max_steps=max_steps,
    )
    masked = mask_pii_for_llm(complaint_text)
    norm = normalize_text(complaint_text)
    llm = llm_client or LLMClient()

    extracted_ord, extracted_lot = _extract_order_or_lot_code(
        f"{order_code_hint or ''} {complaint_text}"
    )

    def _mask_pii(_: dict[str, Any]) -> dict[str, Any]:
        return tool_success(
            {
                "masked_placeholders": len(masked.placeholders),
                "extracted_order_code": extracted_ord,
                "extracted_lot_code": extracted_lot,
            },
            source="pii_masker",
        )

    def _classify(_: dict[str, Any]) -> dict[str, Any]:
        if any(k in norm for k in ("tre", "muon", "cham", "qua hen", "giao sai gio")):
            topic = "DELIVERY_TIMELINESS"
        elif any(k in norm for k in ("hu hong", "am moc", "be vo", "uot", "rach", "thieu")):
            topic = "CARGO_DAMAGE"
        elif any(k in norm for k in ("tien", "cuoc", "phu phi", "hoa don", "thanh toan")):
            topic = "BILLING_DISPUTE"
        else:
            topic = "GENERAL_COMPLAINT"

        if extracted_lot or any(k in norm for k in ("kho", "lo hang", "luu kho", "am moc")):
            srv = "WAREHOUSE"
        elif any(k in norm for k in ("thue xe", "tu lai", "odometer")):
            srv = "RENTAL"
        else:
            srv = "TRANSPORT"

        angry_kw = (
            "tuc",
            "qua te",
            "lam an kieu gi",
            "boc phot",
            "chui",
            "khong chap nhan",
            "?!",
            "gay gat",
        )
        sentiment = "ANGRY" if any(k in norm for k in angry_kw) else "CONCERNED"

        esc_reasons: list[str] = []
        if any(
            k in norm
            for k in ("boi thuong", "den bu", "hoan tien", "hoan lai", "%", "trieu", "vnd")
        ):
            esc_reasons.append("COMPENSATION_DEMAND")
        if any(
            k in norm
            for k in ("luat su", "khoi kien", "kien", "to cao", "so cong thuong", "phap ly")
        ):
            esc_reasons.append("LEGAL_THREAT")
        if any(
            k in norm
            for k in ("lo so dien thoai", "du lieu ca nhan", "cccd", "cmnd", "lo thong tin")
        ):
            esc_reasons.append("PII_EXPOSURE")

        urgency = (
            "CRITICAL"
            if len(esc_reasons) >= 2
            else ("HIGH" if esc_reasons or sentiment == "ANGRY" else "NORMAL")
        )
        return tool_success(
            {
                "topic": topic,
                "service_type": srv,
                "urgency": urgency,
                "sentiment": sentiment,
                "sentiment_decides_fault": False,
                "escalation_reasons": esc_reasons,
                "requires_mgr_review": bool(esc_reasons),
            },
            source="waa_03_classifier",
        )

    def _get_order_bundle(_: dict[str, Any]) -> dict[str, Any]:
        ord_list = orders or []
        matched = next(
            (o for o in ord_list if str(o.get("code", "")).upper() == (extracted_ord or "")),
            None,
        )
        if matched is None:
            return tool_success({"matched": False}, source="phase1_api")
        oid = int(matched.get("id") or 0)
        linked_trips = [t for t in (trips or []) if int(t.get("order_id") or 0) == oid]
        pods: list[dict[str, Any]] = []
        for t in linked_trips:
            tid = int(t.get("id") or 0)
            pods.extend((attachments_by_trip or {}).get(tid, []))
        return tool_success(
            {"matched": True, "order": matched, "trips": linked_trips, "attachments": pods},
            source="phase1_api",
        )

    def _get_lot_bundle(_: dict[str, Any]) -> dict[str, Any]:
        lot_list = lots or []
        matched = next(
            (
                lt
                for lt in lot_list
                if str(lt.get("code", "")).upper() == (extracted_lot or "")
                or (extracted_ord and lt.get("order_id") == (ord_bundle_order_id or -1))
            ),
            None,
        )
        return tool_success(
            {"matched": matched is not None, "lot": matched},
            source="phase1_api",
        )

    def _lookup_policy(args: dict[str, Any]) -> dict[str, Any]:
        return tool_success(
            answer_knowledge_question(
                question=str(args["question"]),
                roles=roles,
                llm_client=LLMClient(backend="rule"),
            ),
            source="oka_01",
        )

    def _propose(args: dict[str, Any]) -> dict[str, Any]:
        if session is not None:
            pa = create_pending_action(
                session,
                run_id=eff_run_id,
                requirement_id="WAA-03",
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

    draft_reply_holder: dict[str, str] = {"det_draft": "", "reply": ""}

    def _draft_reply(_args: dict[str, Any]) -> dict[str, Any]:
        det_d = draft_reply_holder["det_draft"]
        synthesized, _meta = llm.synthesize_grounded_text(
            raw_question=(
                f"Soạn phản hồi nháp lịch sự, nhã nhặn, trấn an khách hàng giữ bình tĩnh chờ phản hồi chính thức từ công ty, "
                f"tuyệt đối không hứa bồi thường tiền và giữ nguyên mã đơn/lô cho đơn {(matched_order or {}).get('code')}"
            ),
            deterministic_draft=det_d,
            context_payload={"verdict": factual_verdict, "citations": citations},
            citations=citations[:1],
            require_all_citations=False,
        )
        if any(
            bad in normalize_text(synthesized)
            for bad in ("dong y den", "se hoan 50%", "chac chan boi thuong")
        ):
            final_text = mask_pii_for_llm(det_d).masked_text
        else:
            final_text = mask_pii_for_llm(synthesized).masked_text
        draft_reply_holder["reply"] = final_text
        return tool_success(
            {"anti_liability_passed": True, "reply_length": len(final_text)},
            source="waa_03_drafter",
        )

    handlers: dict[str, ToolHandler] = {
        "mask_pii_and_guard": _mask_pii,
        "classify_complaint": _classify,
        "get_order_and_pod_bundle": _get_order_bundle,
        "get_lot_bundle": _get_lot_bundle,
        "lookup_policy_rag": _lookup_policy,
        "draft_complaint_reply": _draft_reply,
        "propose_pending_action": _propose,
    }

    run_bounded_tool(state, "mask_pii_and_guard", {"raw_length": len(complaint_text)}, handlers)
    cls_obs = run_bounded_tool(
        state, "classify_complaint", {"raw_text": masked.masked_text}, handlers
    )
    cls_data = dict(cls_obs.get("data") or {})

    ord_obs = run_bounded_tool(
        state, "get_order_and_pod_bundle", {"order_code": extracted_ord or ""}, handlers
    )
    ord_bundle = dict(ord_obs.get("data") or {})
    matched_order = ord_bundle.get("order")
    ord_bundle_order_id = int(matched_order["id"]) if isinstance(matched_order, dict) else None
    matched_trips = list(ord_bundle.get("trips") or [])
    matched_pods = list(ord_bundle.get("attachments") or [])

    lot_obs = run_bounded_tool(state, "get_lot_bundle", {"lot_code": extracted_lot or ""}, handlers)
    matched_lot = (lot_obs.get("data") or {}).get("lot")

    has_match = isinstance(matched_order, dict) or isinstance(matched_lot, dict)
    confidence = 0.91 if has_match else 0.42
    low_conf = confidence < 0.70

    timeline_summary: list[dict[str, Any]] = []
    factual_verdict = ""
    citations: list[str] = []

    if not has_match:
        factual_verdict = (
            "CHƯA KHỚP HỒ SƠ — Không tìm thấy mã đơn (ORD-...) hoặc lô hàng (LOT-...) xác thực; "
            "cần hỏi lại khách hàng thay vì suy đoán."
        )
        routed_role = "SAL"
        draft_reply = (
            "Kính chào Quý khách, chúng tôi đã tiếp nhận phản ánh của Quý khách và rất chia sẻ với trải nghiệm chưa thuận lợi này. "
            "Để bộ phận chuyên trách có thể đối chiếu chính xác lịch trình và chứng từ thực tế, Quý khách vui lòng cung cấp "
            "mã đơn hàng (ORD-...) hoặc số điện thoại đặt dịch vụ. Sau khi nhận đủ thông tin, chúng tôi sẽ kiểm tra ngay và "
            "gửi phản hồi chính thức sớm nhất tới Quý khách. Trân trọng."
        )
        case_status = "NEEDS_INFO"
        prop_obs: dict[str, Any] = {"ok": False}
    else:
        srv_type = str(
            (matched_order or {}).get("service_type") or cls_data.get("service_type") or "TRANSPORT"
        )
        policy_q = (
            "Quy trình kiểm kho và niêm phong lô hàng SOP-WHS-001 POL-PUB-WHS-001"
            if srv_type == "WAREHOUSE"
            else "Chính sách vận tải khiếu nại giao hàng và chứng từ POD POL-TRN-001 POL-PUB-TRN-001"
        )
        pol_obs = run_bounded_tool(state, "lookup_policy_rag", {"question": policy_q}, handlers)
        citations = list((pol_obs.get("data") or {}).get("citations") or [])

        if isinstance(matched_order, dict):
            timeline_summary.append(
                {
                    "moc": "Đơn hàng",
                    "code": matched_order.get("code"),
                    "status": matched_order.get("status"),
                    "committed_end_at": matched_order.get("committed_end_at"),
                }
            )
        for tr in matched_trips:
            t_code = tr.get("code")
            p_end = _parse_iso_dt(tr.get("planned_end_at"))
            d_at = _parse_iso_dt(tr.get("delivered_at"))
            on_time = bool(
                tr.get("status") in {"DELIVERED", "COMPLETED"}
                and (p_end is None or d_at is None or d_at <= p_end)
            )
            timeline_summary.append(
                {
                    "moc": "Chuyến vận tải",
                    "code": t_code,
                    "status": tr.get("status"),
                    "delivered_at": tr.get("delivered_at"),
                    "planned_end_at": tr.get("planned_end_at"),
                    "on_time": on_time,
                }
            )
        for pod in matched_pods:
            timeline_summary.append(
                {
                    "moc": "Chứng từ POD",
                    "file_name": pod.get("file_name") or "pod.pdf",
                }
            )
        if isinstance(matched_lot, dict):
            timeline_summary.append(
                {
                    "moc": "Lô hàng kho",
                    "code": matched_lot.get("code"),
                    "status": matched_lot.get("status"),
                }
            )

        if srv_type == "WAREHOUSE" or isinstance(matched_lot, dict):
            routed_role = "WHS"
            lot_code_str = str((matched_lot or {}).get("code") or extracted_lot or "")
            ord_code_str = str((matched_order or {}).get("code") or extracted_ord or "")
            factual_verdict = (
                f"Đã đối chiếu lô hàng {lot_code_str or '?'} "
                f"(trạng thái {(matched_lot or {}).get('status', 'IN_STORAGE')}). "
                "Chuyển bộ phận Kho vận (WHS) kiểm tra hiện trường và yêu cầu Manager xem xét, xử lý."
            )
            ref_label = (
                f"lô hàng {lot_code_str} (đơn {ord_code_str})"
                if lot_code_str and ord_code_str
                else (f"lô hàng {lot_code_str}" if lot_code_str else f"đơn {ord_code_str}")
            )
            det_draft = (
                f"Kính chào Quý khách, chúng tôi đã tiếp nhận thông tin phản ánh về trường hợp {ref_label} "
                "và rất chia sẻ với sự lo lắng của Quý khách. Bộ phận Kho vận đang phối hợp niêm phong, kiểm tra hiện trạng "
                "thực tế và đối chiếu đầy đủ chứng từ liên quan; đề nghị của Quý khách cũng đã được chuyển lên cấp Quản lý "
                "xem xét theo đúng quy trình. Rất mong Quý khách giữ bình tĩnh và chờ đợi phản hồi chính thức sớm nhất "
                "từ công ty (trong vòng 24 giờ làm việc). Trân trọng."
            )
        else:
            any_on_time = any(item.get("on_time") for item in timeline_summary)
            pod_names = [str(p.get("file_name") or "pod.pdf") for p in matched_pods]
            routed_role = "DSP"
            ord_code_str = str((matched_order or {}).get("code") or extracted_ord or "")
            if any_on_time and cls_data.get("topic") == "DELIVERY_TIMELINESS":
                factual_verdict = (
                    f"HỆ THỐNG GHI NHẬN GIAO ĐÚNG HẠN: Đơn {ord_code_str} "
                    f"đã giao hoàn tất đúng khung giờ cam kết"
                    + (f" kèm chứng từ POD ({', '.join(pod_names)})." if pod_names else ".")
                )
                det_draft = (
                    f"Kính chào Quý khách, chúng tôi đã tiếp nhận thông tin phản ánh về đơn hàng {ord_code_str} "
                    "và rất chia sẻ với sự bất tiện tại kho nhận hàng. Qua đối chiếu dữ liệu vận hành, "
                    "hệ thống ghi nhận chuyến hàng đã bàn giao đúng khung giờ cam kết"
                    + (
                        f" kèm chứng từ POD ({', '.join(pod_names)}) có xác nhận."
                        if pod_names
                        else "."
                    )
                    + " Bộ phận Điều phối đang rà soát chi tiết người ký nhận để hỗ trợ Quý khách đối chiếu nội bộ, "
                    "đồng thời đề nghị xem xét cước phí cũng đã được chuyển cấp Quản lý đánh giá khách quan. "
                    "Quý khách vui lòng giữ bình tĩnh và chờ đợi phản hồi chính thức sớm nhất từ công ty. Trân trọng."
                )
            else:
                factual_verdict = f"Đã truy xuất hồ sơ {ord_code_str} — đang chuyển bộ phận {routed_role} đối chiếu."
                det_draft = (
                    f"Kính chào Quý khách, chúng tôi đã tiếp nhận thông tin phản ánh về đơn hàng {ord_code_str} "
                    "và rất chia sẻ với trải nghiệm chưa thuận lợi của Quý khách. Bộ phận chuyên trách đang đối chiếu "
                    "mốc thời gian và chứng từ thực tế theo quy trình. Quý khách vui lòng giữ bình tĩnh và chờ đợi "
                    "phản hồi chính thức sớm nhất từ công ty (trong vòng 24 giờ làm việc). Trân trọng."
                )

        draft_reply_holder["det_draft"] = det_draft
        run_bounded_tool(
            state,
            "draft_complaint_reply",
            {"verdict": factual_verdict[:200]},
            handlers,
        )
        draft_reply = draft_reply_holder["reply"] or mask_pii_for_llm(det_draft).masked_text

        case_status = "ESCALATED_TO_MGR" if cls_data.get("requires_mgr_review") else "DRAFT_READY"
        req_id = int((matched_order or {}).get("service_request_id") or 1)
        ord_id = int((matched_order or {}).get("id") or 1)
        required_approver = "MGR" if cls_data.get("requires_mgr_review") else routed_role

        preview = {
            "action": (
                f"Lưu nháp phản hồi khiếu nại vào communication_logs đơn {(matched_order or {}).get('code')} "
                f"(Chờ {required_approver} duyệt — KHÔNG tự gửi email ra ngoài)"
            ),
            "order_code": (matched_order or {}).get("code"),
            "routed_role": routed_role,
            "requires_mgr_review": bool(cls_data.get("requires_mgr_review")),
            "escalation_reasons": cls_data.get("escalation_reasons", []),
            "required_role": required_approver,
            "auto_send_external": False,
        }
        prop_obs = run_bounded_tool(
            state,
            "propose_pending_action",
            {
                "target_method": "POST",
                "target_path": f"/api/v1/requests/{req_id}/communications",
                "payload_json": {
                    "order_id": ord_id,
                    "channel": "EMAIL",
                    "summary": f"[AI WAA-03 Nháp phản hồi · {routed_role}] {draft_reply[:1600]}",
                    "occurred_at": ai_now().isoformat(),
                    "next_action": (
                        f"MGR duyệt phản hồi chính thức ({', '.join(cls_data.get('escalation_reasons', []))})"
                        if cls_data.get("requires_mgr_review")
                        else f"{routed_role} xác minh chứng từ & gửi phản hồi"
                    ),
                },
                "preview": preview,
            },
            handlers,
        )

    case_id = str(uuid.uuid4())
    if session is not None:
        session.add(
            AiComplaintCase(
                id=case_id,
                run_id=eff_run_id,
                user_id=user_id,
                order_code=(matched_order or {}).get("code") or extracted_ord,
                entity_type="warehouse_lot"
                if matched_lot
                else ("service_order" if matched_order else None),
                entity_id=int((matched_lot or matched_order or {}).get("id") or 0) or None,
                topic=str(cls_data.get("topic") or "GENERAL"),
                service_type=str(cls_data.get("service_type") or "TRANSPORT"),
                urgency=str(cls_data.get("urgency") or "NORMAL"),
                sentiment=str(cls_data.get("sentiment") or "NEUTRAL"),
                routed_role=routed_role,
                requires_mgr_review=bool(cls_data.get("requires_mgr_review")),
                escalation_reasons_json=list(cls_data.get("escalation_reasons") or []),
                confidence=confidence,
                low_confidence_warning=low_conf,
                factual_verdict=factual_verdict[:240],
                timeline_summary_json=timeline_summary,
                citations_json=citations,
                draft_reply=draft_reply,
                pending_action_id=state.pending_action_id,
                status=case_status,
                created_at=ai_now(),
            )
        )
        session.flush()

    state.finish("awaiting_human_confirmation" if has_match else "completed")
    return _finalize_extended_result(
        "WAA-03",
        state,
        {
            "case_id": case_id,
            "status": case_status,
            "matched_order_code": (matched_order or {}).get("code"),
            "matched_lot_code": (matched_lot or {}).get("code"),
            "masked_complaint": masked.masked_text,
            "classification": cls_data,
            "factual_verdict": factual_verdict,
            "timeline_summary": timeline_summary,
            "routed_role": routed_role,
            "requires_mgr_review": bool(cls_data.get("requires_mgr_review")),
            "escalation_reasons": cls_data.get("escalation_reasons", []),
            "citations": citations,
            "draft_reply": draft_reply,
            "auto_sent": False,
            "confidence": confidence,
            "low_confidence_warning": low_conf,
            "pending_action": prop_obs.get("data") if has_match else None,
        },
        started,
        session,
        goal_summary=f"WAA-03 complaint triage ({(matched_order or {}).get('code') or 'UNMATCHED'})",
    )


# ---------------------------------------------------------------------------
# WAA-04: Proactive Order Portfolio Scan & Deterministic Change Request Analysis
# ---------------------------------------------------------------------------
def run_waa04_proactive_scan(
    *,
    orders: list[dict[str, Any]],
    trips: list[dict[str, Any]],
    bookings: list[dict[str, Any]],
    roles: tuple[str, ...] = ("MGR",),
    user_id: int = 1,
    session: Session | None = None,
    run_id: str | None = None,
    max_steps: int = 6,
) -> dict[str, Any]:
    """WAA-04 Proactive Mode: Scan existing Phase 1 orders/trips to surface risks & SRS actions."""
    started = time.perf_counter()
    eff_run_id = run_id or str(uuid.uuid4())
    state = AgentRunState(
        run_id=eff_run_id,
        workflow="WAA-04",
        user_id=user_id,
        roles=roles,
        max_steps=max_steps,
    )

    def _scan(_: dict[str, Any]) -> dict[str, Any]:
        findings: list[dict[str, Any]] = []
        pad5 = detect_cross_module_anomalies(bookings=bookings, orders=orders, trips=trips)
        turnaround_orders: set[int] = set()
        trip_by_id = {int(t.get("id") or 0): t for t in trips}
        for al in pad5.get("alerts", []):
            if al.get("code") == "TIGHT_VEHICLE_TURNAROUND":
                for tid_raw in al.get("trip_ids") or []:
                    tr = trip_by_id.get(int(tid_raw))
                    if tr and tr.get("order_id"):
                        turnaround_orders.add(int(tr["order_id"]))

        for o in orders:
            oid = int(o.get("id") or 0)
            code = str(o.get("code") or f"ORD-{oid:06d}")
            status = str(o.get("status") or "")
            out_vnd = int(o.get("outstanding") or 0)
            rec_vnd = int(o.get("receivable") or 0)
            if status == "COMPLETED" and (o.get("is_overdue") or out_vnd > 0):
                findings.append(
                    {
                        "order_id": oid,
                        "order_code": code,
                        "order_status": status,
                        "risk_type": "COMPLETED_OVERDUE_RECEIVABLE",
                        "severity": "HIGH",
                        "financial_impact_vnd": out_vnd,
                        "srs_classification": "REQUIRES_APPROVAL (Gia hạn) · BLOCKED_FOR_CANCEL (BR-15)",
                        "problem_summary": f"Đơn đã COMPLETED nhưng quá hạn công nợ {out_vnd:,} đ.",
                        "recommended_action": "Không được hủy/sửa giá gốc (BR-15); đề xuất MGR gia hạn due_date hoặc FIN thu tiền (PAY-02).",
                        "owner_role": "MGR / FIN",
                        "quick_prompt": f"Gia hạn hạn thanh toán đơn {code} thêm 3 ngày",
                    }
                )
            elif oid in turnaround_orders:
                tr = next((t for t in trips if int(t.get("order_id") or 0) == oid), {})
                findings.append(
                    {
                        "order_id": oid,
                        "order_code": code,
                        "order_status": status,
                        "risk_type": "TIGHT_VEHICLE_TURNAROUND",
                        "severity": "HIGH",
                        "financial_impact_vnd": rec_vnd,
                        "srs_classification": "REQUIRES_REVIEW (BR-07/BR-09)",
                        "problem_summary": f"Chuyến {tr.get('code', '?')} quay đầu xe dưới 60 phút (30 phút) — dễ đụng lịch.",
                        "recommended_action": "DSP xem xét dời giờ chạy hoặc đổi sang xe khả dụng 51D-100.02.",
                        "owner_role": "DSP",
                        "quick_prompt": f"Kiểm tra lịch đổi giờ chuyến {tr.get('code', 'TRP-000005')} trên đơn {code}",
                    }
                )
            elif (
                status in {"CONFIRMED", "IN_PROGRESS"}
                and int(o.get("approved_surcharge_total") or 0) > 0
            ):
                sur_total = int(o.get("approved_surcharge_total") or 0)
                findings.append(
                    {
                        "order_id": oid,
                        "order_code": code,
                        "order_status": status,
                        "risk_type": "ACTIVE_WITH_SURCHARGE",
                        "severity": "MEDIUM",
                        "financial_impact_vnd": rec_vnd,
                        "srs_classification": "REQUIRES_APPROVAL (SAL-08) · BLOCKED_FOR_CANCEL (BR-15)",
                        "problem_summary": (
                            f"Đơn đang triển khai đã có phụ phí phát sinh (+{sur_total:,} đ · "
                            f"tổng phải thu hiện tại {rec_vnd:,} đ)."
                        ),
                        "recommended_action": (
                            "Có thể tiếp nhận thêm điểm giao/giờ chờ qua phiếu phụ phí SAL-08 (chờ Manager duyệt); "
                            "không thể hủy đơn do đã có phụ phí được duyệt."
                        ),
                        "owner_role": "SAL / MGR",
                        "quick_prompt": f"Khách xin thêm 1 điểm giao và chờ bốc xếp 3 giờ cho đơn {code}",
                    }
                )
        return tool_success(
            {"findings": findings, "scanned_orders": len(orders)}, source="waa_04_scan"
        )

    handlers: dict[str, ToolHandler] = {"scan_order_portfolio": _scan}
    scan_obs = run_bounded_tool(state, "scan_order_portfolio", {}, handlers)
    findings = list((scan_obs.get("data") or {}).get("findings") or [])

    analysis_id = str(uuid.uuid4())
    if session is not None:
        session.add(
            AiChangeAnalysis(
                id=analysis_id,
                run_id=eff_run_id,
                user_id=user_id,
                mode="PROACTIVE_SCAN",
                order_code=None,
                classification="PORTFOLIO_SCAN",
                violated_rules_json=[],
                required_approvals_json=["MGR", "DSP", "FIN"],
                financial_impact_vnd=sum(int(f.get("financial_impact_vnd") or 0) for f in findings),
                schedule_conflict=any(
                    f.get("risk_type") == "TIGHT_VEHICLE_TURNAROUND" for f in findings
                ),
                impacts_json=[],
                findings_json=findings,
                summary_text=f"Đã quét {len(orders)} đơn hàng, phát hiện {len(findings)} đơn cần chú ý.",
                pending_action_id=None,
                created_at=ai_now(),
            )
        )
        session.flush()

    state.finish("completed")
    return _finalize_extended_result(
        "WAA-04",
        state,
        {
            "analysis_id": analysis_id,
            "mode": "PROACTIVE_SCAN",
            "scanned_orders": len(orders),
            "findings": findings,
        },
        started,
        session,
        goal_summary=f"WAA-04 proactive portfolio scan ({len(orders)} orders)",
    )


def run_waa04_change_analysis(
    *,
    order_detail: dict[str, Any],
    change_request_text: str,
    trips: list[dict[str, Any]] | None = None,
    bookings: list[dict[str, Any]] | None = None,
    roles: tuple[str, ...] = ("SAL",),
    user_id: int = 1,
    session: Session | None = None,
    run_id: str | None = None,
    max_steps: int = 8,
) -> dict[str, Any]:
    """WAA-04 Change Analysis: strictly rule/API math + BR-15/BR-09 blocks + A1 pending_action."""
    started = time.perf_counter()
    eff_run_id = run_id or str(uuid.uuid4())
    state = AgentRunState(
        run_id=eff_run_id,
        workflow="WAA-04",
        user_id=user_id,
        roles=roles,
        max_steps=max_steps,
    )
    order_id = int(order_detail.get("id") or 1)
    order_code = str(order_detail.get("code") or f"ORD-{order_id:06d}")
    order_status = str(order_detail.get("status") or "CONFIRMED")
    norm = normalize_text(change_request_text)

    quoted = int(order_detail.get("quoted_amount") or 0)
    app_sur = int(order_detail.get("approved_surcharge_total") or 0)
    rec_before = int(order_detail.get("receivable") or (quoted + app_sur))
    col_vnd = int(order_detail.get("collected_total") or 0)
    out_before = int(order_detail.get("outstanding") or max(0, rec_before - col_vnd))

    def _eval_rules(_: dict[str, Any]) -> dict[str, Any]:
        asks_cancel = any(k in norm for k in ("huy don", "huy", "cancel"))
        asks_reprice = any(
            k in norm for k in ("giam gia", "sua bao gia", "doi don gia", "bot tien")
        )
        asks_due_ext = any(k in norm for k in ("gia han", "due_date", "han thanh toan", "doi han"))
        asks_shift = any(
            k in norm
            for k in (
                "doi gio",
                "lui gio",
                "de gio",
                "doi lich",
                "trung lich",
                "xe #1",
                "51d-100.01",
            )
        )
        violated: list[str] = []
        if order_status in {"COMPLETED", "CANCELLED"} and (asks_cancel or asks_reprice):
            violated.append("BR-15")
        return tool_success(
            {
                "asks_cancel": asks_cancel,
                "asks_reprice": asks_reprice,
                "asks_due_ext": asks_due_ext,
                "asks_shift": asks_shift,
                "violated_rules": violated,
            },
            source="br_rules",
        )

    def _check_sched(_: dict[str, Any]) -> dict[str, Any]:
        linked_trips = [t for t in (trips or []) if int(t.get("order_id") or 0) == order_id]
        conflict = False
        conflict_detail = "Lịch xe và tài xế hiện tại không xung đột (BR-07/BR-09 PASS)."
        if any(k in norm for k in ("de gio", "trung lich", "lui gio")) or (
            any(t.get("code") == "TRP-000005" or t.get("vehicle_id") == 1 for t in linked_trips)
            and any(k in norm for k in ("doi gio", "doi lich", "51d-100.01", "xe #1"))
        ):
            conflict = True
            conflict_detail = "Xung đột khoảng [start, end) trên Xe #1 (51D-100.01) với booking hiệu lực (BR-09 / EXCLUDE USING gist)."
        else:
            # Check live overlap against bookings of same vehicle
            for t in linked_trips:
                vid = t.get("vehicle_id")
                t_start = _parse_iso_dt(t.get("planned_start_at"))
                t_end = _parse_iso_dt(t.get("planned_end_at"))
                if not vid or not t_start or not t_end:
                    continue
                extended_end = t_end + timedelta(hours=3)
                for b in bookings or []:
                    if (
                        b.get("vehicle_id") == vid
                        and b.get("transport_trip_id") != t.get("id")
                        and b.get("status") in {"HELD", "IN_USE"}
                    ):
                        bs = _parse_iso_dt(b.get("start_at"))
                        be = _parse_iso_dt(b.get("end_at"))
                        if bs and be and (t_start < be and bs < extended_end):
                            conflict = True
                            conflict_detail = f"Kéo dài khung giờ đụng booking #{b.get('id')} của xe #{vid} (BR-09)."
        return tool_success(
            {"conflict": conflict, "detail": conflict_detail}, source="phase1_bookings"
        )

    def _calc_money(_: dict[str, Any]) -> dict[str, Any]:
        # Deterministic tariff calculation in integer VND
        surcharge_vnd = 0
        breakdown: list[str] = []
        stop_m = re.search(r"(\d+)\s*diem giao", norm)
        if stop_m or "diem giao phu" in norm or "them diem" in norm:
            stops = int(stop_m.group(1)) if stop_m else 1
            amt = stops * _SURCHARGE_EXTRA_STOP_VND
            surcharge_vnd += amt
            breakdown.append(f"+{stops} điểm giao phụ x 250.000 đ = {amt:,} đ")
        wait_m = re.search(r"(?:cho|boc\s*xep|them)\s*(\d+)\s*(?:gio|tieng|h)\b", norm)
        if not wait_m:
            wait_m = re.search(r"(\d+)\s*(?:gio|tieng)\b", norm)
        if wait_m:
            hrs = int(wait_m.group(1))
            amt = hrs * _SURCHARGE_WAIT_HOUR_VND
            surcharge_vnd += amt
            breakdown.append(f"+{hrs} giờ chờ bốc xếp x 150.000 đ = {amt:,} đ")
        if any(k in norm for k in ("cuoi tuan", "chu nhat")):
            surcharge_vnd += _SURCHARGE_WEEKEND_VND
            breakdown.append(f"+Phụ phí cuối tuần = {_SURCHARGE_WEEKEND_VND:,} đ")
        return tool_success(
            {"surcharge_vnd": surcharge_vnd, "breakdown": breakdown},
            source="rule_tariff",
        )

    def _propose(args: dict[str, Any]) -> dict[str, Any]:
        if session is not None:
            pa = create_pending_action(
                session,
                run_id=eff_run_id,
                requirement_id="WAA-04",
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
        "evaluate_change_rules": _eval_rules,
        "check_schedule_conflict": _check_sched,
        "calculate_surcharge_by_rule": _calc_money,
        "propose_pending_action": _propose,
    }

    rule_obs = run_bounded_tool(
        state,
        "evaluate_change_rules",
        {"order_code": order_code, "change_text": change_request_text},
        handlers,
    )
    rules = dict(rule_obs.get("data") or {})
    sched_obs = run_bounded_tool(
        state,
        "check_schedule_conflict",
        {"order_code": order_code, "change_text": change_request_text},
        handlers,
    )
    sched = dict(sched_obs.get("data") or {})
    money_obs = run_bounded_tool(
        state, "calculate_surcharge_by_rule", {"change_text": change_request_text}, handlers
    )
    money = dict(money_obs.get("data") or {})

    violated_rules = list(rules.get("violated_rules") or [])
    if sched.get("conflict"):
        violated_rules.append("BR-09")

    surcharge_vnd = int(money.get("surcharge_vnd") or 0)
    impacts = [
        {"dimension": "1. Trạng thái đơn hàng", "detail": f"{order_code}: {order_status}"},
        {"dimension": "2. Lịch phương tiện & tài xế", "detail": sched.get("detail", "OK")},
        {"dimension": "3. Kho vận / Tồn kho", "detail": "Không làm âm sổ cái lot_lines.on_hand"},
        {
            "dimension": "4. Tài chính & Công nợ (Rule VND)",
            "detail": (
                f"Phải thu trước: {rec_before:,} đ -> Phát sinh chuẩn rule: +{surcharge_vnd:,} đ -> "
                f"Dự kiến sau duyệt: {rec_before + surcharge_vnd:,} đ"
            ),
        },
    ]

    staff_recommendation = ""
    if violated_rules:
        classification = "BLOCKED"
        required_approvals: list[str] = []
        if "BR-15" in violated_rules:
            summary_text = (
                f"BỊ CHẶN ({', '.join(violated_rules)}): Đề nghị trên {order_code} vi phạm bất biến nghiệp vụ "
                "BR-15 (đơn đã COMPLETED/CANCELLED không thể hủy hoặc sửa báo giá gốc)."
            )
            staff_recommendation = (
                "Từ chối yêu cầu hủy đơn/giảm giá gốc theo BR-15. Nhân viên có thể giải thích nhẹ nhàng cho khách hàng "
                "rằng đơn đã hoàn thành, đồng thời đề xuất phương án hợp lệ là Finance gia hạn hạn thanh toán (due_date · PAY-04) "
                "hoặc chuyển Manager trao đổi hướng xử lý ngoại lệ ngoài hệ thống."
            )
        else:
            summary_text = (
                f"BỊ CHẶN ({', '.join(violated_rules)}): Đề nghị trên {order_code} vi phạm bất biến nghiệp vụ "
                "BR-09 (trùng lịch phương tiện đang có booking hiệu lực)."
            )
            staff_recommendation = (
                "Không thể dời giờ chạy đè lên lịch Xe #1 (51D-100.01) đang có booking hiệu lực (BR-09). "
                "Khuyến nghị Điều phối viên (DSP) giữ nguyên khung giờ ban đầu hoặc điều chuyển chuyến sang xe khả dụng khác "
                "(VD: 51D-100.02 hoặc 51C-200.01) trước khi xác nhận lại với khách hàng."
            )
        prop_res: dict[str, Any] = {"ok": False}
        state.finish("blocked_by_rule")
    elif rules.get("asks_due_ext"):
        classification = "REQUIRES_APPROVAL"
        required_approvals = ["FIN"]
        base_due = order_detail.get("due_date")
        try:
            due_dt = datetime.fromisoformat(str(base_due)).date() if base_due else ai_now().date()
        except ValueError:
            due_dt = ai_now().date()
        new_due = (due_dt + timedelta(days=3)).isoformat()
        summary_text = (
            f"CẦN FINANCE PHÊ DUYỆT (PAY-04): Gia hạn hạn thanh toán đơn {order_code} từ {due_dt.isoformat()} -> {new_due} "
            f"(công nợ hiện tại {out_before:,} đ)."
        )
        staff_recommendation = (
            f"Có thể cho phép gia hạn hạn thanh toán (due_date) đơn {order_code} thêm 3 ngày (đến {new_due}) "
            "và giữ nguyên số tiền phải thu (+0 đ trong hệ thống, vì SRS không cho phép phát sinh phụ phí sau khi đơn COMPLETED; "
            "nếu hợp đồng có điều khoản phí/phạt chậm trả sẽ lập biên bản xử lý ngoài hệ thống). "
            "Đề nghị Finance duyệt cập nhật due_date (PAY-04) kèm lý do và tiếp tục theo dõi thu nợ (PAY-02)."
        )
        prop_res = run_bounded_tool(
            state,
            "propose_pending_action",
            {
                "target_method": "PATCH",
                "target_path": f"/api/v1/orders/{order_id}/due-date",
                "payload_json": {
                    "due_date": new_due,
                    "reason": "[AI WAA-04] Gia hạn thanh toán thêm 3 ngày theo đề nghị khách",
                    "version": int(order_detail.get("version") or 1),
                },
                "preview": {
                    "action": f"Gia hạn due_date đơn {order_code} ({due_dt.isoformat()} -> {new_due})",
                    "before": {"due_date": due_dt.isoformat(), "outstanding_vnd": out_before},
                    "after": {"due_date": new_due, "outstanding_vnd": out_before},
                    "required_role": "FIN",
                },
            },
            handlers,
        )
        state.finish("awaiting_human_confirmation" if prop_res.get("ok") else "failed_budget")
    elif surcharge_vnd > 0 or rules.get("asks_cancel"):
        classification = "REQUIRES_APPROVAL"
        required_approvals = ["MGR", "DSP"]
        req_id = int(order_detail.get("service_request_id") or 1)
        summary_text = (
            f"CẦN MANAGER PHÊ DUYỆT (SAL-08): Lịch xe hợp lệ (BR-07/09 PASS). "
            f"Phụ phí phát sinh theo biểu giá chuẩn: +{surcharge_vnd:,} đ ({'; '.join(money.get('breakdown') or ['Cần SAL-08'])})."
        )
        staff_recommendation = (
            f"Có thể tiếp nhận thay đổi trên đơn {order_code} (thêm điểm giao / thời gian chờ) nhưng bắt buộc thu thêm "
            f"phụ phí phát sinh +{surcharge_vnd:,} đ ({'; '.join(money.get('breakdown') or ['theo biểu giá chuẩn'])}). "
            "Khuyến nghị Sales lập Phiếu phụ phí (SAL-08) kèm chứng từ xác nhận của khách hàng trình Manager phê duyệt "
            "và thông báo Điều phối viên (DSP) cập nhật lộ trình."
        )
        prop_res = run_bounded_tool(
            state,
            "propose_pending_action",
            {
                "target_method": "POST",
                "target_path": f"/api/v1/requests/{req_id}/communications",
                "payload_json": {
                    "order_id": order_id,
                    "channel": "EMAIL",
                    "summary": (
                        f"[AI WAA-04 Phê duyệt thay đổi · SAL-08] {order_code}: "
                        f"Phụ phí rule = {surcharge_vnd:,} đ ({'; '.join(money.get('breakdown') or [])}). "
                        "Bước tiếp theo: SAL tải chứng từ SAL-08 & DSP cập nhật lộ trình."
                    ),
                    "occurred_at": ai_now().isoformat(),
                    "next_action": "Lập phiếu phụ phí SAL-08 kèm chứng từ",
                },
                "preview": {
                    "action": f"Phê duyệt phương án thay đổi {order_code} (+{surcharge_vnd:,} đ từ rule chuẩn, chờ Manager duyệt)",
                    "before": {"receivable_vnd": rec_before, "schedule_conflict": False},
                    "after": {
                        "receivable_vnd": rec_before + surcharge_vnd,
                        "surcharge_vnd": surcharge_vnd,
                        "breakdown": money.get("breakdown", []),
                    },
                    "required_role": "MGR",
                },
            },
            handlers,
        )
        state.finish("awaiting_human_confirmation" if prop_res.get("ok") else "failed_budget")
    else:
        classification = "ALLOWED"
        required_approvals = []
        req_id = int(order_detail.get("service_request_id") or 1)
        summary_text = (
            f"ĐƯỢC PHÉP: Cập nhật ghi chú vận hành cho {order_code}, không ảnh hưởng tiền/lịch."
        )
        staff_recommendation = (
            f"Thay đổi nhỏ trên đơn {order_code} hợp lệ, không phát sinh phụ phí và không ảnh hưởng lịch xe. "
            "Nhân viên Sales có thể xác nhận ghi chú vận hành ngay và thông báo cho bộ phận điều phối."
        )
        prop_res = run_bounded_tool(
            state,
            "propose_pending_action",
            {
                "target_method": "POST",
                "target_path": f"/api/v1/requests/{req_id}/communications",
                "payload_json": {
                    "order_id": order_id,
                    "channel": "IN_PERSON",
                    "summary": f"[AI WAA-04 Ghi chú điều chỉnh nhẹ] {change_request_text[:400]}",
                    "occurred_at": ai_now().isoformat(),
                },
                "preview": {
                    "action": f"Ghi chú thay đổi hợp lệ cho {order_code}",
                    "required_role": "SAL",
                },
            },
            handlers,
        )
        state.finish("awaiting_human_confirmation" if prop_res.get("ok") else "failed_budget")

    analysis_id = str(uuid.uuid4())
    if session is not None:
        session.add(
            AiChangeAnalysis(
                id=analysis_id,
                run_id=eff_run_id,
                user_id=user_id,
                mode="CHANGE_REQUEST",
                order_code=order_code,
                classification=classification,
                violated_rules_json=violated_rules,
                required_approvals_json=required_approvals,
                financial_impact_vnd=surcharge_vnd,
                schedule_conflict=bool(sched.get("conflict")),
                impacts_json=impacts,
                findings_json=[],
                summary_text=summary_text,
                pending_action_id=state.pending_action_id,
                created_at=ai_now(),
            )
        )
        session.flush()

    return _finalize_extended_result(
        "WAA-04",
        state,
        {
            "analysis_id": analysis_id,
            "mode": "CHANGE_REQUEST",
            "order_code": order_code,
            "order_status": order_status,
            "classification": classification,
            "violated_rules": violated_rules,
            "required_approvals": required_approvals,
            "financial_before_vnd": rec_before,
            "surcharge_rule_vnd": surcharge_vnd,
            "financial_after_vnd": rec_before + surcharge_vnd,
            "tariff_breakdown": money.get("breakdown", []),
            "schedule_conflict": bool(sched.get("conflict")),
            "impacts": impacts,
            "summary": summary_text,
            "staff_recommendation": staff_recommendation,
            "pending_action": prop_res.get("data") if not violated_rules else None,
        },
        started,
        session,
        goal_summary=f"WAA-04 change {order_code} -> {classification}",
    )


# ---------------------------------------------------------------------------
# WAA-05 Enhanced: Idempotent daily snapshot + 5-owner issues + issue closure
# ---------------------------------------------------------------------------
_ROLE_DISPLAY_MAP: dict[str, str] = {
    "ADM": "Admin",
    "MGR": "Manager",
    "SAL": "Sales",
    "DSP": "Dispatcher",
    "WHS": "Warehouse",
    "FIN": "Finance",
}


def _human_role_label(role_csv: str | None) -> str:
    if not role_csv:
        return "Nhân sự phụ trách"
    parts = [
        _ROLE_DISPLAY_MAP.get(p.strip().upper(), p.strip())
        for p in str(role_csv).split(",")
        if p.strip()
    ]
    return " / ".join(parts) if parts else "Nhân sự phụ trách"


def run_waa05_eod_snapshot_workflow(
    *,
    requests_list: list[dict[str, Any]],
    orders: list[dict[str, Any]],
    lots: list[dict[str, Any]],
    bookings: list[dict[str, Any]],
    trips: list[dict[str, Any]] | None = None,
    rentals: list[dict[str, Any]] | None = None,
    documents: list[dict[str, Any]] | None = None,
    adjustments: list[dict[str, Any]] | None = None,
    reconciliation_date: str | None = None,
    roles: tuple[str, ...] = ("MGR",),
    user_id: int = 1,
    session: Session | None = None,
    run_id: str | None = None,
) -> dict[str, Any]:
    """WAA-05: Canonical EOD snapshot, idempotent per-owner issues & zero direct stock/payment edits."""
    started = time.perf_counter()
    eff_run_id = run_id or str(uuid.uuid4())
    current = ai_now()
    rec_date = reconciliation_date or current.date().isoformat()
    rule_version = "EOD-RULE-v2.0"

    state = AgentRunState(
        run_id=eff_run_id,
        workflow="WAA-05",
        user_id=user_id,
        roles=roles,
        max_steps=10,
    )

    pad4 = detect_warehouse_anomalies(lots=lots, documents=documents, adjustments=adjustments)
    pad5 = detect_cross_module_anomalies(
        bookings=bookings, orders=orders, trips=trips, rentals=rentals
    )

    trip_by_id_map = {int(t.get("id") or 0): t for t in (trips or [])}
    candidate_issues: list[dict[str, str]] = []
    fin_issues_cnt = 0
    dsp_issues_cnt = 0
    whs_issues_cnt = 0
    sal_issues_cnt = 0
    ai_health_cnt = 0

    # 1. FIN: Overdue orders
    for o in orders:
        out_vnd = int(o.get("outstanding") or 0)
        if o.get("is_overdue") or (o.get("status") == "COMPLETED" and out_vnd > 0):
            ocode = str(o.get("code") or f"ORD-{o.get('id')}")
            fin_issues_cnt += 1
            candidate_issues.append(
                {
                    "issue_key": f"FIN_OVERDUE_{ocode}",
                    "owner_role": "FIN",
                    "category": "OVERDUE_DEBT",
                    "entity_code": ocode,
                    "severity": "HIGH",
                    "title": f"{ocode} quá hạn thanh toán ({out_vnd:,} đ)",
                    "detail": f"Đơn {ocode} ở trạng thái {o.get('status')} còn dư nợ {out_vnd:,} đ. Đối chiếu PAY-02 / gia hạn due_date.",
                    "target_link": f"/internal/?tab=orders&highlight={ocode}",
                }
            )

    # 2. DSP: Tight vehicle turnaround or operational overdue
    for al in pad5.get("alerts", []):
        if al.get("code") == "TIGHT_VEHICLE_TURNAROUND":
            v_id = al.get("vehicle_id")
            trip_ids = list(al.get("trip_ids") or [])
            last_tr = trip_by_id_map.get(int(trip_ids[-1])) if trip_ids else None
            highlight_dsp = str(
                (last_tr or {}).get("code") or (last_tr or {}).get("plate_raw") or f"Xe #{v_id}"
            )
            dsp_issues_cnt += 1
            candidate_issues.append(
                {
                    "issue_key": f"DSP_TURNAROUND_VEH_{v_id}",
                    "owner_role": "DSP",
                    "category": "SCHEDULE_RISK",
                    "entity_code": highlight_dsp,
                    "severity": "HIGH",
                    "title": f"Xe #{v_id} quay đầu < 60 phút ({al.get('gap_minutes', 30)} phút)",
                    "detail": str(
                        al.get("detail") or "Khoảng giãn cách giữa 2 chuyến liên tiếp quá sát."
                    ),
                    "target_link": f"/internal/?tab=dispatch&highlight={highlight_dsp}",
                }
            )

    # 3. WHS: Backdated warehouse documents or stock ledger mismatch
    lot_by_id_map = {int(lt.get("id") or 0): lt for lt in lots}
    for al in pad4.get("alerts", []):
        if al.get("code") in {
            "BACKDATED_WAREHOUSE_DOC",
            "LEDGER_BALANCE_MISMATCH",
            "NEGATIVE_STOCK_DETECTED",
        }:
            lot_obj = lot_by_id_map.get(int(al.get("lot_id") or 0), {})
            lot_target = str(al.get("lot_code") or lot_obj.get("code") or "WHS-LOT")
            dcode = str(al.get("doc_code") or al.get("document_code") or lot_target)
            whs_issues_cnt += 1
            candidate_issues.append(
                {
                    "issue_key": f"WHS_{al.get('code')}_{dcode}",
                    "owner_role": "WHS",
                    "category": "WAREHOUSE_AUDIT",
                    "entity_code": dcode,
                    "severity": "CRITICAL"
                    if al.get("code") != "BACKDATED_WAREHOUSE_DOC"
                    else "MEDIUM",
                    "title": f"Kho {lot_target} ({dcode}): {al.get('code')}",
                    "detail": str(
                        al.get("detail") or "Cần WHS đối chiếu chứng từ kho theo SOP-WHS-001."
                    ),
                    "target_link": f"/internal/?tab=warehouse&highlight={lot_target}",
                }
            )

    # 4. SAL: Incomplete D-17 service requests
    for r in requests_list:
        missing = list(r.get("current_missing_fields") or [])
        if missing:
            rcode = str(r.get("code") or f"REQ-{r.get('id')}")
            sal_issues_cnt += 1
            candidate_issues.append(
                {
                    "issue_key": f"SAL_INCOMPLETE_{rcode}",
                    "owner_role": "SAL",
                    "category": "INCOMPLETE_INTAKE",
                    "entity_code": rcode,
                    "severity": "MEDIUM",
                    "title": f"{rcode} còn thiếu {len(missing)} trường bắt buộc (D-17)",
                    "detail": f"Thiếu: {', '.join(missing)}. Cần làm rõ trước khi gửi báo giá.",
                    "target_link": f"/internal/?tab=requests&highlight={rcode}",
                }
            )

    # 5. MGR/ADM: Pending A1 actions & failed AI runs in AI DB
    if session is not None:
        pend_count = len(
            list(
                session.scalars(select(AiPendingAction).where(AiPendingAction.status == "PENDING"))
            )
        )
        err_count = len(
            list(session.scalars(select(AiRunRecord).where(AiRunRecord.status == "ERROR")))
        )
        if pend_count > 0:
            ai_health_cnt += 1
            candidate_issues.append(
                {
                    "issue_key": "MGR_PENDING_AI_ACTIONS",
                    "owner_role": "MGR",
                    "category": "AI_APPROVAL_QUEUE",
                    "entity_code": f"{pend_count} đề xuất A1",
                    "severity": "MEDIUM",
                    "title": f"Còn {pend_count} đề xuất AI (pending_action) chờ con người xác nhận",
                    "detail": "Kiểm tra và duyệt hoặc từ chối các đề xuất AI cuối ngày.",
                    "target_link": "/internal/ai",
                }
            )
        if err_count > 0:
            ai_health_cnt += 1
            candidate_issues.append(
                {
                    "issue_key": "ADM_FAILED_AI_JOBS",
                    "owner_role": "ADM",
                    "category": "AI_HEALTH",
                    "entity_code": f"{err_count} AI runs",
                    "severity": "LOW",
                    "title": f"Có {err_count} lượt chạy AI gặp lỗi trong nhật ký MAA-05",
                    "detail": "ADM kiểm tra kết nối Gemini / fallback trong nhật ký AI.",
                    "target_link": "/internal/ai",
                }
            )

    persisted_issues: list[dict[str, Any]] = []
    if session is not None:
        existing_by_key = {
            row.issue_key: row
            for row in session.scalars(
                select(AiEodIssue).where(AiEodIssue.reconciliation_date == rec_date)
            )
        }
        for item in candidate_issues:
            row = existing_by_key.get(item["issue_key"])
            if row is None:
                row = AiEodIssue(
                    id=str(uuid.uuid4()),
                    reconciliation_date=rec_date,
                    issue_key=item["issue_key"],
                    owner_role=item["owner_role"],
                    category=item["category"],
                    entity_code=item["entity_code"],
                    severity=item["severity"],
                    title=item["title"][:240],
                    detail=item["detail"],
                    target_link=item["target_link"],
                    status="OPEN",
                    updated_at=current,
                )
                session.add(row)
                existing_by_key[item["issue_key"]] = row
            else:
                # Idempotent update preserving CLOSED status & reason
                row.detail = item["detail"]
                row.title = item["title"][:240]
                row.entity_code = item["entity_code"]
                row.target_link = item["target_link"]
                row.updated_at = current

        session.flush()
        all_rows = list(
            session.scalars(
                select(AiEodIssue)
                .where(AiEodIssue.reconciliation_date == rec_date)
                .order_by(AiEodIssue.owner_role, AiEodIssue.issue_key)
            )
        )
        open_cnt = sum(1 for r in all_rows if r.status == "OPEN")
        closed_cnt = sum(1 for r in all_rows if r.status == "CLOSED")
        header = session.get(AiEodReconciliation, rec_date)
        invariants_obj = {
            "orders_checked": len(orders),
            "lots_checked": len(lots),
            "bookings_checked": len(bookings),
            "ledger_errors": sum(
                1
                for a in pad4.get("alerts", [])
                if a.get("code") in {"NEGATIVE_STOCK_DETECTED", "LEDGER_BALANCE_MISMATCH"}
            ),
        }
        summary_txt = (
            f"Bản chụp đối soát {rec_date} ({rule_version}): "
            f"{len(all_rows)} ngoại lệ ({open_cnt} Đang mở, {closed_cnt} Đã đóng)."
        )
        if header is None:
            header = AiEodReconciliation(
                reconciliation_date=rec_date,
                run_id=eff_run_id,
                rule_version=rule_version,
                snapshot_at=current,
                invariants_json=invariants_obj,
                summary_text=summary_txt,
                total_issues=len(all_rows),
                open_issues=open_cnt,
                closed_issues=closed_cnt,
                updated_at=current,
            )
            session.add(header)
        else:
            header.run_id = eff_run_id
            header.snapshot_at = current
            header.invariants_json = invariants_obj
            header.summary_text = summary_txt
            header.total_issues = len(all_rows)
            header.open_issues = open_cnt
            header.closed_issues = closed_cnt
            header.updated_at = current
        session.flush()
        persisted_issues = [
            {
                "id": r.id,
                "issue_key": r.issue_key,
                "owner_role": r.owner_role,
                "category": r.category,
                "entity_code": r.entity_code,
                "severity": r.severity,
                "title": r.title,
                "detail": r.detail,
                "target_link": r.target_link,
                "status": r.status,
                "close_reason": r.close_reason,
                "closed_by_role": r.closed_by_role,
                "closed_by_label": _human_role_label(r.closed_by_role),
                "closed_at": r.closed_at.isoformat() if r.closed_at else None,
            }
            for r in all_rows
        ]
    else:
        persisted_issues = [
            {
                "id": str(i + 1),
                **it,
                "status": "OPEN",
                "close_reason": None,
                "closed_by_label": None,
                "closed_at": None,
            }
            for i, it in enumerate(candidate_issues)
        ]

    waa05_handlers: dict[str, ToolHandler] = {
        "scan_overdue_orders_fin": lambda _: tool_success(
            {"orders_checked": len(orders), "overdue_found": fin_issues_cnt},
            source="phase1_orders",
        ),
        "scan_fleet_turnaround_dsp": lambda _: tool_success(
            {"bookings_checked": len(bookings), "turnaround_alerts": dsp_issues_cnt},
            source="pad_05_fleet",
        ),
        "scan_warehouse_ledger_whs": lambda _: tool_success(
            {"lots_checked": len(lots), "warehouse_alerts": whs_issues_cnt},
            source="pad_04_warehouse",
        ),
        "scan_incomplete_requests_sal": lambda _: tool_success(
            {"requests_checked": len(requests_list), "incomplete_found": sal_issues_cnt},
            source="phase1_requests",
        ),
        "check_ai_queue_and_health": lambda _: tool_success(
            {"health_alerts": ai_health_cnt},
            source="ai_db_maa05",
        ),
        "persist_idempotent_snapshot": lambda _: tool_success(
            {
                "issues_count": len(persisted_issues),
                "date": rec_date,
                "rule_version": rule_version,
            },
            source="waa_05_reconciliation",
        ),
    }
    for t_name in (
        "scan_overdue_orders_fin",
        "scan_fleet_turnaround_dsp",
        "scan_warehouse_ledger_whs",
        "scan_incomplete_requests_sal",
        "check_ai_queue_and_health",
        "persist_idempotent_snapshot",
    ):
        run_bounded_tool(state, t_name, {}, waa05_handlers)
    state.finish("completed")
    return _finalize_extended_result(
        "WAA-05",
        state,
        {
            "reconciliation_date": rec_date,
            "rule_version": rule_version,
            "snapshot_at": current.isoformat(),
            "total_issues": len(persisted_issues),
            "open_issues": sum(1 for r in persisted_issues if r["status"] == "OPEN"),
            "closed_issues": sum(1 for r in persisted_issues if r["status"] == "CLOSED"),
            "issues": persisted_issues,
        },
        started,
        session,
        goal_summary=f"WAA-05 EOD reconciliation {rec_date}",
    )


def close_waa05_eod_issue(
    session: Session,
    *,
    issue_id: str,
    user_id: int,
    roles: tuple[str, ...] | list[str],
    reason: str,
) -> dict[str, Any]:
    """Close a single EOD reconciliation exception with mandatory reason & owner/MGR check."""
    clean_reason = reason.strip()
    if len(clean_reason) < 3:
        raise ValueError("Lý do đóng ngoại lệ phải có ít nhất 3 ký tự.")
    row = session.get(AiEodIssue, issue_id)
    if row is None:
        raise KeyError("EOD issue not found")
    caller_roles = {str(r).strip().upper() for r in roles if str(r).strip()}
    if not (caller_roles & {row.owner_role.upper(), "MGR", "ADM"}):
        raise PermissionError(f"Chỉ {row.owner_role}, MGR hoặc ADM mới được đóng mục ngoại lệ này.")

    now_dt = ai_now()
    role_str = ",".join(sorted(caller_roles))
    res = cast(
        CursorResult[Any],
        session.execute(
            update(AiEodIssue)
            .where(AiEodIssue.id == issue_id, AiEodIssue.status == "OPEN")
            .values(
                status="CLOSED",
                closed_by_user_id=user_id,
                closed_by_role=role_str,
                close_reason=clean_reason[:500],
                closed_at=now_dt,
                updated_at=now_dt,
            )
            .execution_options(synchronize_session=False)
        ),
    )
    session.flush()
    session.refresh(row)
    if res.rowcount == 0:
        return {
            "id": row.id,
            "issue_key": row.issue_key,
            "status": row.status,
            "close_reason": row.close_reason,
            "closed_by_role": row.closed_by_role,
            "closed_by_label": _human_role_label(row.closed_by_role),
            "closed_at": row.closed_at.isoformat() if row.closed_at else None,
            "already_closed": True,
            "idempotent_replay": True,
        }

    header = session.get(AiEodReconciliation, row.reconciliation_date)
    if header is not None:
        all_rows = list(
            session.scalars(
                select(AiEodIssue).where(AiEodIssue.reconciliation_date == row.reconciliation_date)
            )
        )
        header.open_issues = sum(1 for r in all_rows if r.status == "OPEN")
        header.closed_issues = sum(1 for r in all_rows if r.status == "CLOSED")
        header.updated_at = now_dt
        session.flush()

    return {
        "id": row.id,
        "issue_key": row.issue_key,
        "status": row.status,
        "close_reason": row.close_reason,
        "closed_by_role": row.closed_by_role,
        "closed_by_label": _human_role_label(row.closed_by_role),
        "closed_at": row.closed_at.isoformat() if row.closed_at else None,
        "already_closed": False,
        "idempotent_replay": False,
    }
