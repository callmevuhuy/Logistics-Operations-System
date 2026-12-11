"""FastAPI AI Gateway (Stage 2 S1+S8) implementing docs/12 slots, feedback, MAA-05 & LLM probe."""

from __future__ import annotations

import html
import logging
import threading
import uuid
from contextlib import asynccontextmanager
from typing import Any

from fastapi import Depends, FastAPI, Query
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from ai_enhancement.agents.pending_actions import resolve_pending_action
from ai_enhancement.agents.trace_store import get_agent_run_detail, render_agent_trace_html
from ai_enhancement.agents.waa_extended import (
    run_waa01_message_intake,
)
from ai_enhancement.agents.workflows import (
    run_waa01_request_completion,
    run_waa02_incident_assistant,
    run_waa05_eod_reconciliation,
)
from ai_enhancement.analytics.service import answer_nl_analytics, generate_morning_briefing
from ai_enhancement.anomaly.service import (
    detect_cross_module_anomalies,
    detect_warehouse_anomalies,
)
from ai_enhancement.config import (
    SUPPORTED_GEMINI_MODELS,
    get_ai_backend,
    get_ai_settings,
    normalize_gemini_model,
    save_runtime_llm_override,
)
from ai_enhancement.db import AiBase, build_ai_engine, init_ai_db
from ai_enhancement.demo.scenarios import (
    LIVE_DATA_BADGE,
    render_confidence_banner_html,
    render_demo_scenario,
)
from ai_enhancement.documents.service import (
    check_document_consistency,
    extract_text_from_attachment_bytes,
    summarize_document_or_incident,
)
from ai_enhancement.eval.handwritten_runner import evaluate_handwritten_holdout
from ai_enhancement.gateway.auth import (
    GatewayError,
    SlidingWindowRateLimiter,
    build_auth_dependencies,
    build_guest_policy_dependency,
    gateway_error_handler,
    verify_slot_feature_key,
)
from ai_enhancement.gateway.routes_agent import build_agent_router
from ai_enhancement.gateway.routes_hub import build_hub_router
from ai_enhancement.intake.service import (
    classify_request_intent_priority,
    detect_duplicate_requests,
    extract_business_fields,
    generate_clarification_plan,
    normalize_vietnamese_request,
)
from ai_enhancement.llm_client import list_available_gemini_models, probe_gemini_connection
from ai_enhancement.phase1_client import DelegationContext, Phase1ApiClient, Phase1ClientError
from ai_enhancement.pii_masker import redact_secrets
from ai_enhancement.rag.service import (
    answer_knowledge_question,
    explain_record_context,
    find_sop_and_templates,
)
from ai_enhancement.telemetry import get_maa05_summary, record_ai_feedback, register_artifact

logger = logging.getLogger(__name__)


class FeedbackIn(BaseModel):
    ai_run_id: str = Field(min_length=1, max_length=64)
    slot: str = Field(min_length=1, max_length=64)
    action: str = Field(min_length=1, max_length=24)
    note: str | None = Field(default=None, max_length=500)


class PendingActionResolveIn(BaseModel):
    decision: str = Field(pattern="^(CONFIRMED|REJECTED)$")


class LlmConfigUpdateIn(BaseModel):
    backend: str = Field(pattern="^(rule|gemini)$")
    model: str = Field(min_length=3, max_length=64)


def create_ai_gateway_app(
    *,
    ai_engine: Engine | None = None,
    phase1_client: Phase1ApiClient | None = None,
) -> FastAPI:
    """Create the isolated Stage 2 AI Gateway FastAPI application."""
    engine = ai_engine or build_ai_engine()
    init_ai_db(engine)
    p1 = phase1_client or Phase1ApiClient()

    @asynccontextmanager
    async def _lifespan(_: FastAPI):  # type: ignore[no-untyped-def]
        AiBase.metadata.create_all(engine)
        yield

    app = FastAPI(
        title="Logistics AI Enhancement Gateway (Stage 2)", version="0.2.0", lifespan=_lifespan
    )
    app.add_exception_handler(GatewayError, gateway_error_handler)
    app.state.ai_engine = engine
    app.state.phase1_client = p1
    llm_rate_limiter = SlidingWindowRateLimiter(max_calls=5, window_seconds=60.0)
    eval_job_lock = threading.Lock()
    eval_job_state: dict[str, Any] = {"status": "idle", "last_result": None}

    def _get_session():  # type: ignore[no-untyped-def]
        from sqlalchemy.orm import sessionmaker

        factory = sessionmaker(bind=app.state.ai_engine, autoflush=False, expire_on_commit=False)
        session = factory()
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    require_delegation, require_roles = build_auth_dependencies(_get_session)
    require_guest_policy_delegation = build_guest_policy_dependency(_get_session)
    require_adm = require_roles("ADM")
    require_adm_or_mgr = require_roles("ADM", "MGR")
    app.include_router(
        build_agent_router(
            get_session_dep=_get_session,
            require_roles_fn=require_roles,
            phase1_client=p1,
        )
    )
    app.include_router(
        build_hub_router(
            get_session_dep=_get_session,
            require_roles_fn=require_roles,
            require_guest_policy_dep=require_guest_policy_delegation,
            phase1_client=p1,
        )
    )

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/api/llm/models")
    def api_llm_models(
        delegation: DelegationContext = Depends(require_adm),
    ) -> dict[str, Any]:
        llm_rate_limiter.check_or_raise(f"llm_models:{delegation.user_id}")
        return {
            "default_backend": get_ai_settings().llm_backend,
            "active_backend": get_ai_backend(),
            "default_model": normalize_gemini_model(),
            "active_model": normalize_gemini_model(),
            "supported_models": list(SUPPORTED_GEMINI_MODELS),
            "discovered_models": list_available_gemini_models(),
        }

    @app.post("/api/llm/config")
    def api_llm_config_update(
        payload: LlmConfigUpdateIn,
        delegation: DelegationContext = Depends(require_adm),
    ) -> dict[str, Any]:
        llm_rate_limiter.check_or_raise(f"llm_config:{delegation.user_id}")
        try:
            saved = save_runtime_llm_override(backend=payload.backend, model=payload.model)
        except ValueError as exc:
            raise GatewayError(400, "invalid_llm_config", str(exc)) from exc
        return {
            "ok": True,
            "active_backend": saved["backend"],
            "active_model": saved["model"],
            "supported_models": list(SUPPORTED_GEMINI_MODELS),
            "discovered_models": list_available_gemini_models(),
        }

    @app.get("/api/llm/check")
    def api_llm_check(
        model: str | None = Query(default=None, max_length=64),
        delegation: DelegationContext = Depends(require_adm),
    ) -> dict[str, Any]:
        llm_rate_limiter.check_or_raise(f"llm_check:{delegation.user_id}")
        if model and (".." in model or "/" in model):
            raise GatewayError(400, "invalid_model", "Invalid model identifier.")
        res = probe_gemini_connection(model=model)
        return {
            "ok": bool(res.get("ok")),
            "backend": str(res.get("backend") or get_ai_settings().llm_backend),
            "model": str(res.get("model") or normalize_gemini_model(model)),
            "status": "reachable" if res.get("ok") else "unavailable",
        }

    @app.get("/slots/{slot}", response_class=HTMLResponse)
    def render_slot(
        slot: str,
        entity_id: str | None = Query(default=None, max_length=64),
        feature_key: str | None = Query(default=None, max_length=64),
        question: str | None = Query(default=None, max_length=400),
        scenario: str | None = Query(default=None, max_length=64),
        delegation: DelegationContext = Depends(require_delegation),
        db: Session = Depends(_get_session),
    ) -> HTMLResponse:
        verify_slot_feature_key(slot, delegation)
        run_id = delegation.run_id or str(uuid.uuid4())
        caller_roles = delegation.roles
        safe_slot = html.escape(slot, quote=True)
        safe_run = html.escape(run_id, quote=True)
        title = f"AI Trợ lý ({slot})"
        body_html = ""

        try:
            if slot == "request.detail.assist" and entity_id and entity_id.isdigit():
                req_id = int(entity_id)
                req = app.state.phase1_client.get_request(
                    req_id, delegation_token=delegation.raw_token
                )
                comp = app.state.phase1_client.get_request_completeness(
                    req_id, delegation_token=delegation.raw_token
                )
                reqs_list = app.state.phase1_client.list_requests(
                    params={"page_size": 20}, delegation_token=delegation.raw_token
                )
                cands = reqs_list.get("items", [])
                raw_msg = (
                    str(req.get("initial_notes") or "").strip()
                    or f"Yêu cầu dịch vụ {req.get('service_type', 'TRANSPORT')} của {req.get('initial_customer_name', '')}"
                )
                # Keep core run_waa01 trace + combine flexible intake insights matching SC-03
                waa_core = run_waa01_request_completion(
                    request_detail=req,
                    completeness=comp,
                    candidate_requests=cands,
                    roles=caller_roles,
                    user_id=delegation.user_id,
                    session=db,
                    run_id=run_id,
                )
                waa = run_waa01_message_intake(
                    raw_message=raw_msg,
                    request_detail=req,
                    completeness=comp,
                    candidate_requests=cands,
                    roles=caller_roles,
                    user_id=delegation.user_id,
                    session=db,
                    run_id=f"{run_id}-flex",
                )
                ana = waa["data"].get("analysis") or {}
                missing_fields = list(comp.get("missing_fields") or [])
                clar_q = waa_core["data"]["clarification_plan"]["questions"]
                q_html = "".join(f"<li>{html.escape(str(q['question']))}</li>" for q in clar_q)
                dup_cands = waa["data"].get("duplicates", {}).get("candidates", [])
                dup_html = "".join(
                    f"<li><strong>{html.escape(str(c.get('candidate_code')))}</strong> "
                    f"(điểm {html.escape(str(c.get('score')))})</li>"
                    for c in dup_cands
                )
                pa_id = html.escape(
                    str(waa.get("pending_action_id") or waa_core.get("pending_action_id") or "")
                )
                pa_preview = waa["data"].get("preview") or {}
                is_mgr_or_adm = bool({"MGR", "ADM"} & set(caller_roles))
                trace_html = ""
                if is_mgr_or_adm:
                    trace_detail = get_agent_run_detail(
                        db,
                        run_id=run_id,
                        requester_user_id=delegation.user_id,
                        requester_roles=caller_roles,
                    )
                    trace_html = (
                        '<details class="trace-collapsible"><summary>🔍 Xem nhật ký thực thi Agent (Manager / Admin)</summary>'
                        + render_agent_trace_html(trace_detail, include_pending_buttons=False)
                        + "</details>"
                    )
                conf_val = float(
                    ana.get("confidence") or waa_core["data"]["classification"].get("score") or 0.0
                )
                masked_preview = str(ana.get("masked_input") or "")
                suggested_reply = str(ana.get("suggested_customer_reply") or "")
                next_steps = [str(s) for s in (ana.get("next_steps") or [])]
                steps_html = "".join(f"<li>{html.escape(s)}</li>" for s in next_steps)
                draft_box = (
                    f'<div class="ai-pending-box" data-pending-action-box="{pa_id}">'
                    f"<p><strong>Đề xuất bản nháp A1 (chờ nhân viên xác nhận):</strong> "
                    f"{html.escape(str(pa_preview.get('action') or 'Lưu tóm tắt & câu hỏi làm rõ'))}</p>"
                    f"<p><small>Mã đề xuất: <code>{pa_id}</code> (Chờ SAL xác nhận) · Gắn vào hệ thống với dấu <code>AI_ASSISTED</code></small></p>"
                    f'<div style="display:flex;gap:8px;margin-top:6px;">'
                    f'<button type="button" class="btn btn-sm" data-pending-action-id="{pa_id}" data-pending-decision="CONFIRMED">✅ Phê duyệt bản nháp</button>'
                    f'<button type="button" class="btn btn-secondary btn-sm" data-pending-action-id="{pa_id}" data-pending-decision="REJECTED">✖ Từ chối</button>'
                    f"</div></div>"
                )
                tech_bar = (
                    '<div class="ai-tech-bar"><span class="ai-tech-label">Kỹ thuật AI áp dụng:</span> '
                    '<span class="ai-tech-tag">Vietnamese NLP</span> '
                    '<span class="ai-tech-tag">PII Masking</span> '
                    '<span class="ai-tech-tag">Hybrid RAG</span> '
                    '<span class="ai-tech-tag">Gemini LLM</span> '
                    '<span class="ai-tech-tag">Workflow Agent</span></div>'
                )
                body_html = (
                    f'<p class="ai-badge ai-badge-live"><strong>{html.escape(LIVE_DATA_BADGE)}</strong></p>'
                    + tech_bar
                    + render_confidence_banner_html(conf_val)
                    + f"<p><strong>Hồ sơ:</strong> <code>{html.escape(str(req.get('code')))}</code> · "
                    f"<strong>Phân loại:</strong> {html.escape(str(req.get('service_type')))} "
                    f"({html.escape(str(ana.get('priority') or 'NORMAL'))})</p>"
                    + (
                        f"<p><strong>Dữ liệu đã ẩn thông tin cá nhân trước khi gửi AI:</strong> <code>{html.escape(masked_preview)}</code></p>"
                        if masked_preview
                        else ""
                    )
                    + (
                        f"<p><strong>Trường bắt buộc còn thiếu (D-17):</strong> <code>{html.escape(', '.join(missing_fields))}</code></p>"
                        if missing_fields
                        else "<p><strong>Độ đầy đủ hồ sơ (D-17):</strong> Đã đủ thông tin để lập báo giá.</p>"
                    )
                    + (f"<ul>{q_html}</ul>" if q_html else "")
                    + (
                        f"<p><strong>Cảnh báo hồ sơ trùng tiềm năng:</strong></p><ul>{dup_html}</ul>"
                        if dup_html
                        else ""
                    )
                    + (
                        f"<p><strong>Gợi ý trả lời khách hàng:</strong> <em>{html.escape(suggested_reply)}</em></p>"
                        if suggested_reply
                        else ""
                    )
                    + (
                        f"<p><strong>Bước tiếp theo theo quy trình:</strong></p><ul>{steps_html}</ul>"
                        if steps_html
                        else ""
                    )
                    + draft_box
                    + trace_html
                )
            elif slot == "request.list.badges":
                reqs_list = app.state.phase1_client.list_requests(
                    params={"page_size": 10}, delegation_token=delegation.raw_token
                )
                items = reqs_list.get("items", [])
                badges: list[str] = []
                for item in items[:5]:
                    cls_res = classify_request_intent_priority(
                        str(
                            item.get("service_type", "")
                            + " "
                            + (item.get("initial_customer_name") or "")
                        ),
                        session=db,
                        run_id=run_id,
                        user_id=delegation.user_id,
                    )
                    dup_res = detect_duplicate_requests(
                        incoming=item, candidates=items, session=db, run_id=run_id
                    )
                    badges.append(
                        f"<li><strong>{html.escape(str(item.get('code')))}</strong>: "
                        f"{html.escape(cls_res['priority'])} | Trùng: {len(dup_res['candidates'])}</li>"
                    )
                body_html = f"<ul>{''.join(badges)}</ul>"
            elif slot in {"request.detail.knowledge", "order.detail.assistant"}:
                if question:
                    qa = answer_knowledge_question(
                        question=question,
                        roles=caller_roles,
                        session=db,
                        run_id=run_id,
                        user_id=delegation.user_id,
                        slot=slot,
                    )
                    sup_html = (
                        f"<p><small>Đã loại bản hết hiệu lực: <code>{html.escape(', '.join(qa['superseded_warnings']))}</code></small></p>"
                        if qa.get("superseded_warnings")
                        else ""
                    )
                    body_html = (
                        render_confidence_banner_html(
                            qa.get("confidence"),
                            safety_blocked=bool(qa.get("safety_blocked")),
                            note="chưa đủ căn cứ tài liệu"
                            if not qa.get("sufficient_evidence")
                            else None,
                        )
                        + f"<p>{html.escape(qa['answer'])}</p>"
                        + sup_html
                    )
                elif entity_id and entity_id.isdigit():
                    eid = int(entity_id)
                    etype = "request" if slot == "request.detail.knowledge" else "order"
                    rec = (
                        app.state.phase1_client.get_request(
                            eid, delegation_token=delegation.raw_token
                        )
                        if etype == "request"
                        else app.state.phase1_client.get_order(
                            eid, delegation_token=delegation.raw_token
                        )
                    )
                    ctx = explain_record_context(
                        entity_type=etype,
                        record=rec,
                        roles=caller_roles,
                        session=db,
                        run_id=run_id,
                        user_id=delegation.user_id,
                    )
                    if etype == "order":
                        try:
                            surcharges = app.state.phase1_client.list_order_surcharges(
                                eid, delegation_token=delegation.raw_token
                            )
                        except Phase1ClientError:
                            surcharges = []
                        try:
                            payments = app.state.phase1_client.list_order_payments(
                                eid, delegation_token=delegation.raw_token
                            )
                        except Phase1ClientError:
                            payments = []

                        ocode = html.escape(str(rec.get("code") or f"ORD-{eid:06d}"))
                        ostatus = html.escape(str(rec.get("status") or "?"))
                        osrv = html.escape(str(rec.get("service_type") or "?"))
                        quoted = int(rec.get("quoted_amount") or 0)
                        app_sur = int(rec.get("approved_surcharge_total") or 0)
                        pend_sur = sum(1 for s in surcharges if s.get("status") == "PENDING")
                        rec_vnd = int(rec.get("receivable") or (quoted + app_sur))
                        col_vnd = int(rec.get("collected_total") or 0)
                        out_vnd = int(rec.get("outstanding") or max(0, rec_vnd - col_vnd))
                        due_d = html.escape(str(rec.get("due_date") or "—"))
                        overdue_flag = bool(rec.get("is_overdue"))
                        op_code = html.escape(str(rec.get("operational_record_code") or "—"))
                        op_stat = html.escape(str(rec.get("operational_status") or "—"))
                        allowed_acts = [str(a) for a in (rec.get("allowed_actions") or [])]

                        if ostatus == "COMPLETED" and overdue_flag:
                            risk_note = (
                                "⚠️ Đơn đã COMPLETED nhưng quá hạn thu tiền. "
                                "Luật BR-15 khóa sửa báo giá/hủy đơn; ưu tiên FIN thu tiền (PAY-02) hoặc MGR gia hạn due_date."
                            )
                        elif ostatus == "COMPLETED" and out_vnd == 0:
                            risk_note = "✅ Đơn đã hoàn thành dịch vụ và thanh toán đủ công nợ. Không phát hiện rủi ro."
                        elif ostatus == "CANCELLED":
                            risk_note = (
                                "ℹ️ Đơn đã hủy theo quy trình; phải thu bằng 0 VND (BR-15/I-6)."
                            )
                        else:
                            risk_note = (
                                f"🕒 Đơn đang ở trạng thái {ostatus} ({op_code}: {op_stat}). "
                                "Theo dõi phụ phí phát sinh (SAL-08) và tiến độ thu cước trước hạn."
                            )

                        body_html = (
                            f'<p class="ai-badge ai-badge-live"><strong>{html.escape(LIVE_DATA_BADGE)}</strong></p>'
                            f"<p><strong>1. Thông tin &amp; Tài chính đơn <code>{ocode}</code> ({osrv} · {ostatus}):</strong></p>"
                            f"<ul>"
                            f"<li><strong>Báo giá gốc:</strong> {quoted:,} đ · <strong>Phụ phí đã duyệt:</strong> {app_sur:,} đ"
                            + (f" ({pend_sur} chờ duyệt)" if pend_sur else "")
                            + "</li>"
                            f"<li><strong>Tổng phải thu:</strong> {rec_vnd:,} đ · <strong>Đã thu:</strong> {col_vnd:,} đ ({len(payments)} giao dịch) · "
                            f"<strong>Còn nợ:</strong> {out_vnd:,} đ</li>"
                            f"<li><strong>Hạn thanh toán:</strong> {due_d}"
                            + (
                                ' <span class="trace-chip trace-deny">QUÁ HẠN</span>'
                                if overdue_flag
                                else ""
                            )
                            + "</li>"
                            f"</ul>"
                            f"<p><strong>2. Tiến độ vận hành thực tế:</strong> Hồ sơ <code>{op_code}</code> · Trạng thái <code>{op_stat}</code></p>"
                            f"<p><strong>3. Phân tích rủi ro &amp; Luật áp dụng:</strong> {html.escape(risk_note)}</p>"
                            f"<p><strong>4. Thao tác hợp lệ tiếp theo:</strong> <code>{html.escape(', '.join(allowed_acts) if allowed_acts else 'Chỉ xem (Completed/Cancelled)')}</code></p>"
                            f"<p><strong>5. Đối chiếu chính sách:</strong> {html.escape(ctx['explanation'])}</p>"
                            '<div class="ai-tech-bar"><span class="ai-tech-label">Kỹ thuật AI áp dụng:</span> '
                            '<span class="ai-tech-tag">Live DB Context</span> '
                            '<span class="ai-tech-tag">Rule Engine</span> '
                            '<span class="ai-tech-tag">Hybrid RAG</span></div>'
                        )
                    else:
                        body_html = f"<p>{html.escape(ctx['explanation'])}</p>"
                else:
                    sop = find_sop_and_templates(
                        situation="quy trình tiếp nhận báo giá và xử lý đơn",
                        roles=caller_roles,
                        session=db,
                        run_id=run_id,
                    )
                    body_html = (
                        f"<p>Tài liệu gợi ý ({len(sop['matches'])}): "
                        + ", ".join(html.escape(m["citation"]) for m in sop["matches"])
                        + "</p>"
                    )
            elif slot == "dashboard.brief":
                dash = app.state.phase1_client.get_dashboard(delegation_token=delegation.raw_token)
                brief = generate_morning_briefing(
                    dashboard_data=dash,
                    roles=caller_roles,
                    session=db,
                    run_id=run_id,
                    user_id=delegation.user_id,
                )
                body_html = f"<pre>{html.escape(brief['briefing'])}</pre>"
            elif slot == "dashboard.ask":
                ans = answer_nl_analytics(
                    question=question or "Hiện có bao nhiêu yêu cầu mới và công nợ còn phải thu?",
                    phase1_client=app.state.phase1_client,
                    delegation_token=delegation.raw_token,
                    roles=caller_roles,
                    session=db,
                    run_id=run_id,
                    user_id=delegation.user_id,
                )
                body_html = (
                    render_confidence_banner_html(
                        ans.get("confidence"),
                        safety_blocked=bool(ans.get("safety_blocked")),
                        note="không khớp chỉ số SQL chuẩn" if not ans.get("answered") else None,
                    )
                    + f"<p>{html.escape(ans['answer'])}</p>"
                )
            elif slot == "doc.upload.extract" and entity_id and entity_id.isdigit():
                att_bytes, mime = app.state.phase1_client.download_attachment(
                    int(entity_id), delegation_token=delegation.raw_token
                )
                txt = extract_text_from_attachment_bytes(att_bytes, mime)
                summ = summarize_document_or_incident(
                    source_type="Attachment",
                    title=f"ATT-{entity_id}",
                    raw_text=txt or f"Tệp nhị phân {mime}, kích thước {len(att_bytes)} bytes.",
                    session=db,
                    run_id=run_id,
                    user_id=delegation.user_id,
                )
                body_html = f"<p>{html.escape(summ['summary'])}</p>"
            elif slot == "trip.detail.risk" and entity_id and entity_id.isdigit():
                trip = app.state.phase1_client.get_trip(
                    int(entity_id), delegation_token=delegation.raw_token
                )
                trip_attachments: list[dict[str, Any]] = []
                for ms in trip.get("milestones") or []:
                    if not isinstance(ms, dict) or not ms.get("id"):
                        continue
                    if str(ms.get("milestone_type") or "") in {
                        "DELIVERED",
                        "COMPLETED",
                        "PICKED_UP",
                    }:
                        try:
                            ms_atts = app.state.phase1_client.list_attachments(
                                owner_type="trip_milestone",
                                owner_id=int(ms["id"]),
                                delegation_token=delegation.raw_token,
                            )
                            trip_attachments.extend(ms_atts)
                        except Phase1ClientError:
                            continue
                chk = check_document_consistency(
                    entity_type="TRIP",
                    record=trip,
                    attachments=trip_attachments,
                    session=db,
                    run_id=run_id,
                )
                att_names = [
                    str(a.get("original_filename") or a.get("file_name") or f"ATT-{a.get('id')}")
                    for a in trip_attachments
                ]
                t_code = str(trip.get("code") or f"TRP-{entity_id}")
                t_status = str(trip.get("status") or "").upper()
                open_incs = [
                    inc for inc in (trip.get("incidents") or []) if inc.get("status") == "OPEN"
                ]

                if chk["consistent"]:
                    idp_status = (
                        f"Đạt (đủ chứng từ: {', '.join(att_names)})"
                        if att_names
                        else "Đạt (chưa phát hiện bất thường chứng từ)"
                    )
                    issues_html = ""
                else:
                    idp_status = f"Có cảnh báo ({len(chk.get('issues', []))})"
                    issue_items = "".join(
                        f"<li><strong>[{html.escape(str(iss.get('severity')))}] {html.escape(str(iss.get('code')))}</strong>: "
                        f"{html.escape(str(iss.get('detail')))}</li>"
                        for iss in chk.get("issues", [])
                    )
                    issues_html = f"<ul>{issue_items}</ul>"

                needs_incident_assist = bool(open_incs) or (not chk["consistent"])
                waa2_html = ""
                trace_html = ""
                if needs_incident_assist:
                    waa2 = run_waa02_incident_assistant(
                        trip_detail=trip,
                        roles=caller_roles,
                        user_id=delegation.user_id,
                        session=db,
                        run_id=run_id,
                    )
                    waa2_html = f"<p><strong>Trợ lý sự cố (WAA-02):</strong> đề xuất <code>{html.escape(str(waa2.get('pending_action_id') or ''))}</code> đang chờ xác nhận.</p>"
                    if {"MGR", "ADM"} & set(caller_roles):
                        trace_detail = get_agent_run_detail(
                            db,
                            run_id=run_id,
                            requester_user_id=delegation.user_id,
                            requester_roles=caller_roles,
                        )
                        trace_html = (
                            '<details class="trace-collapsible"><summary>🔍 Xem nhật ký thực thi Agent (Manager / Admin)</summary>'
                            + render_agent_trace_html(trace_detail, include_pending_buttons=False)
                            + "</details>"
                        )

                if needs_incident_assist:
                    conclusion = (
                        f"⚠️ Kết luận nhanh: Chuyến xe {t_code} ({t_status}) đang có cảnh báo chứng từ "
                        f"hoặc {len(open_incs)} sự cố mở. Đề nghị điều phối viên rà soát và xác nhận xử lý."
                    )
                elif t_status == "COMPLETED":
                    conclusion = (
                        f"✅ Kết luận nhanh: Chuyến xe {t_code} đã hoàn thành đúng quy trình"
                        + (
                            f" và có đủ chứng từ giao nhận ({', '.join(att_names)})."
                            if att_names
                            else "."
                        )
                        + " Không phát hiện vấn đề."
                    )
                elif t_status == "CANCELLED":
                    conclusion = f"ℹ️ Kết luận nhanh: Chuyến xe {t_code} đã được hủy đúng quy trình. Không phát hiện bất thường."
                elif t_status == "DELIVERED":
                    conclusion = f"✅ Kết luận nhanh: Chuyến xe {t_code} đã giao hàng tại điểm nhận đúng tiến độ. Không phát hiện sự cố; chờ xác nhận hoàn tất."
                else:
                    conclusion = (
                        f"🕒 Kết luận nhanh: Chuyến xe {t_code} đang ở trạng thái {t_status}, vận hành bình thường, "
                        "không phát hiện vấn đề. Trạng thái hiện tại: chờ điều phối viên cập nhật mốc tiếp theo."
                    )

                trip_tech_bar = (
                    '<div class="ai-tech-bar"><span class="ai-tech-label">Kỹ thuật AI áp dụng:</span> '
                    '<span class="ai-tech-tag">PDF Document Check</span> '
                    '<span class="ai-tech-tag">Anti-Liability Guard</span> '
                    '<span class="ai-tech-tag">Rule Engine</span>'
                    + (
                        ' <span class="ai-tech-tag">Workflow Agent</span>'
                        if needs_incident_assist
                        else ""
                    )
                    + "</div>"
                )
                body_html = (
                    f'<p class="ai-badge ai-badge-live"><strong>{html.escape(LIVE_DATA_BADGE)}</strong></p>'
                    + trip_tech_bar
                    + f'<p style="padding:8px 12px;background:#f8fafc;border-left:4px solid #ff5a1f;border-radius:6px;"><strong>{html.escape(conclusion)}</strong></p>'
                    f"<p><strong>Kiểm tra chứng từ (IDP-02):</strong> {html.escape(idp_status)}</p>"
                    + issues_html
                    + waa2_html
                    + trace_html
                )
            elif slot == "payments.list.risk":
                ords = app.state.phase1_client.list_orders(
                    params={"page_size": 50}, delegation_token=delegation.raw_token
                ).get("items", [])
                bookings_restricted = False
                try:
                    bks = app.state.phase1_client.list_bookings(
                        params={"page_size": 50}, delegation_token=delegation.raw_token
                    ).get("items", [])
                except Phase1ClientError as exc:
                    if exc.status_code in {401, 403}:
                        bks = []
                        bookings_restricted = True
                    else:
                        raise
                pad5 = detect_cross_module_anomalies(
                    bookings=bks, orders=ords, session=db, run_id=run_id, user_id=delegation.user_id
                )
                waa5 = run_waa05_eod_reconciliation(
                    orders=ords,
                    lots=[],
                    bookings=bks,
                    roles=caller_roles,
                    user_id=delegation.user_id,
                    session=db,
                    run_id=run_id,
                )
                trace_detail = get_agent_run_detail(
                    db,
                    run_id=run_id,
                    requester_user_id=delegation.user_id,
                    requester_roles=caller_roles,
                )
                pad5_items = "".join(
                    f"<li><strong>[{html.escape(str(a.get('severity')))}] {html.escape(str(a.get('code')))}</strong>: "
                    f"{html.escape(str(a.get('detail')))}</li>"
                    for a in pad5.get("alerts", [])
                )
                pad5_list_html = (
                    f"<ul>{pad5_items}</ul>"
                    if pad5_items
                    else "<p><small>Không phát hiện cảnh báo bất thường liên module.</small></p>"
                )
                scope_note = (
                    "<p><small><em>Phạm vi vai trò hiện tại chỉ quét công nợ đơn hàng (lịch điều phối xe hiển thị cho Manager/Dispatcher).</em></small></p>"
                    if bookings_restricted
                    else ""
                )
                body_html = (
                    f'<p class="ai-badge ai-badge-live"><strong>{html.escape(LIVE_DATA_BADGE)}</strong></p>'
                    '<div class="ai-tech-bar"><span class="ai-tech-label">Kỹ thuật AI áp dụng:</span> '
                    '<span class="ai-tech-tag">Cross-Module Anomaly Scan</span> '
                    '<span class="ai-tech-tag">Rule Engine (VNĐ)</span> '
                    '<span class="ai-tech-tag">Workflow Agent</span></div>'
                    f"<p><strong>Cảnh báo liên module (PAD-05):</strong> {pad5['anomaly_count']} | "
                    f"<strong>Đối soát I-1..I-6 (WAA-05):</strong> {'Đạt' if waa5['data']['invariants_passed'] else 'Lệch'}</p>"
                    + pad5_list_html
                    + scope_note
                    + render_agent_trace_html(trace_detail, include_pending_buttons=False)
                )
            elif slot == "lot.detail.alerts" and entity_id and entity_id.isdigit():
                lot = app.state.phase1_client.get_lot(
                    int(entity_id), delegation_token=delegation.raw_token
                )
                pad4 = detect_warehouse_anomalies(
                    lots=[lot],
                    documents=list(lot.get("documents") or []),
                    adjustments=list(lot.get("adjustment_requests") or []),
                    session=db,
                    run_id=run_id,
                    user_id=delegation.user_id,
                )
                pad4_items = "".join(
                    f"<li><strong>[{html.escape(str(a.get('severity')))}] {html.escape(str(a.get('code')))}</strong>: "
                    f"{html.escape(str(a.get('detail')))}</li>"
                    for a in pad4.get("alerts", [])
                )
                pad4_list_html = (
                    f"<ul>{pad4_items}</ul>"
                    if pad4_items
                    else "<p><small>Lô kho sạch, chưa phát hiện bất thường sổ cái hay chứng từ nhập trễ.</small></p>"
                )
                body_html = (
                    f'<p class="ai-badge ai-badge-live"><strong>{html.escape(LIVE_DATA_BADGE)}</strong></p>'
                    f"<p><strong>Cảnh báo kho (PAD-04):</strong> {pad4['anomaly_count']} điểm bất thường.</p>"
                    + pad4_list_html
                )
            elif slot == "demo.workbench":
                title, body_html, _ = render_demo_scenario(
                    scenario=scenario,
                    question=question,
                    caller_roles=caller_roles,
                    user_id=delegation.user_id,
                    run_id=run_id,
                    db=db,
                )
            else:
                body_html = f"<p>Slot <code>{safe_slot}</code> đã sẵn sàng (chưa truyền ngữ cảnh bản ghi cụ thể).</p>"
        except Exception as exc:
            cid = str(uuid.uuid4())
            logger.warning(
                "Slot '%s' execution failed correlation_id=%s (%s): %s",
                slot,
                cid,
                type(exc).__name__,
                redact_secrets(str(exc))[:200],
            )
            body_html = f"<p>Không thể lấy dữ liệu ngữ cảnh (mã tra cứu: <code>{html.escape(cid)}</code>).</p>"

        fragment = (
            f'<div class="ai-card" data-ai-slot="{safe_slot}" data-ai-run-id="{safe_run}">'
            f"<h4>{html.escape(title)}</h4>"
            f"{body_html}"
            f"</div>"
        )
        return HTMLResponse(content=fragment, status_code=200)

    @app.post("/feedback")
    def receive_feedback(
        payload: FeedbackIn,
        delegation: DelegationContext = Depends(require_delegation),
        db: Session = Depends(_get_session),
    ) -> dict[str, Any]:
        fb = record_ai_feedback(
            db,
            run_id=payload.ai_run_id,
            slot=payload.slot,
            action=payload.action,
            note=payload.note,
            user_id=delegation.user_id,
        )
        return {"ok": True, "feedback_id": fb.id, "ai_run_id": fb.run_id}

    @app.get("/api/v1/agent-runs/{run_id}")
    def api_get_agent_run(
        run_id: str,
        delegation: DelegationContext = Depends(require_delegation),
        db: Session = Depends(_get_session),
    ) -> dict[str, Any]:
        try:
            detail = get_agent_run_detail(
                db,
                run_id=run_id,
                requester_user_id=delegation.user_id,
                requester_roles=delegation.roles,
            )
        except KeyError as exc:
            raise GatewayError(404, "agent_run_not_found", "Agent run not found.") from exc
        except PermissionError as exc:
            raise GatewayError(
                403, "agent_run_forbidden", "Not authorized to view this agent run."
            ) from exc
        return {**detail, "trace_html": render_agent_trace_html(detail)}

    @app.post("/api/v1/pending-actions/{action_id}/resolve")
    def api_resolve_pending_action(
        action_id: str,
        payload: PendingActionResolveIn,
        delegation: DelegationContext = Depends(require_delegation),
        db: Session = Depends(_get_session),
    ) -> dict[str, Any]:
        try:
            return resolve_pending_action(
                db,
                action_id=action_id,
                decision=payload.decision,
                acting_user_id=delegation.user_id,
                acting_roles=delegation.roles,
            )
        except KeyError as exc:
            raise GatewayError(
                404, "pending_action_not_found", "Pending action not found."
            ) from exc
        except PermissionError as exc:
            raise GatewayError(
                403, "pending_action_forbidden", "Not permitted to resolve this pending action."
            ) from exc
        except ValueError as exc:
            raise GatewayError(400, "invalid_decision", "Invalid resolution decision.") from exc

    @app.get("/api/v1/maa-05/summary")
    def api_maa05_summary(
        delegation: DelegationContext = Depends(require_adm_or_mgr),
        db: Session = Depends(_get_session),
    ) -> dict[str, Any]:
        _ = delegation
        return get_maa05_summary(db)

    @app.post("/api/v1/registry/bootstrap")
    def api_bootstrap_registry(
        delegation: DelegationContext = Depends(require_adm),
        db: Session = Depends(_get_session),
    ) -> dict[str, Any]:
        _ = delegation
        approved_ids = (
            "SRI-01",
            "SRI-02",
            "SRI-03",
            "SRI-04",
            "SRI-05",
            "OKA-01",
            "OKA-02",
            "OKA-04",
            "IDP-02",
            "IDP-04",
            "PAD-04",
            "PAD-05",
            "WAA-01",
            "WAA-02",
            "WAA-05",
            "MAA-01",
            "MAA-02",
            "MAA-05",
        )
        for rid in approved_ids:
            register_artifact(
                db,
                requirement_id=rid,
                artifact_type="pipeline",
                version="v1.0",
                status="APPROVED",
                evaluated=False,
            )
        return {"registered": len(approved_ids)}

    @app.post("/api/v1/eval/trigger")
    def api_trigger_background_eval(
        backend: str = Query(default="rule", pattern="^(rule|gemini)$"),
        delegation: DelegationContext = Depends(require_adm),
    ) -> dict[str, Any]:
        _ = delegation
        with eval_job_lock:
            if eval_job_state["status"] == "running":
                return {"status": "running", "already_running": True}
            eval_job_state["status"] = "running"

        def _bg() -> None:
            try:
                res = evaluate_handwritten_holdout(backend=backend)
                with eval_job_lock:
                    eval_job_state["status"] = "done"
                    eval_job_state["last_result"] = {
                        "backend": backend,
                        "passed_count": res["passed_count"],
                        "total_count": res["total_count"],
                        "lock_intact": res["lock_intact"],
                    }
            except Exception as exc:
                logger.warning("Background eval failed: %s", type(exc).__name__)
                with eval_job_lock:
                    eval_job_state["status"] = "failed"

        threading.Thread(target=_bg, daemon=True).start()
        return {"status": "running", "backend": backend}

    @app.get("/api/v1/eval/status")
    def api_eval_status(
        delegation: DelegationContext = Depends(require_adm_or_mgr),
    ) -> dict[str, Any]:
        _ = delegation
        with eval_job_lock:
            return dict(eval_job_state)

    return app


__all__ = [
    "create_ai_gateway_app",
    "normalize_vietnamese_request",
    "extract_business_fields",
    "generate_clarification_plan",
]
