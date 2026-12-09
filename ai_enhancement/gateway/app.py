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
    gateway_error_handler,
    verify_slot_feature_key,
)
from ai_enhancement.gateway.routes_agent import build_agent_router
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
    require_adm = require_roles("ADM")
    require_adm_or_mgr = require_roles("ADM", "MGR")
    app.include_router(
        build_agent_router(
            get_session_dep=_get_session,
            require_roles_fn=require_roles,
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
                waa = run_waa01_request_completion(
                    request_detail=req,
                    completeness=comp,
                    candidate_requests=reqs_list.get("items", []),
                    roles=caller_roles,
                    user_id=delegation.user_id,
                    session=db,
                    run_id=run_id,
                )
                clar_q = waa["data"]["clarification_plan"]["questions"]
                q_html = "".join(f"<li>{html.escape(str(q['question']))}</li>" for q in clar_q)
                pa_id = html.escape(str(waa.get("pending_action_id") or ""))
                trace_detail = get_agent_run_detail(
                    db,
                    run_id=run_id,
                    requester_user_id=delegation.user_id,
                    requester_roles=caller_roles,
                )
                cls_score = float(waa["data"]["classification"].get("score") or 0.0)
                body_html = (
                    f'<p class="ai-badge ai-badge-live"><strong>{html.escape(LIVE_DATA_BADGE)}</strong></p>'
                    + render_confidence_banner_html(cls_score)
                    + f"<p><strong>Phân loại (SRI-03):</strong> {html.escape(str(waa['data']['classification']['service_type']))} "
                    f"({html.escape(str(waa['data']['classification']['priority']))})</p>"
                    f"<p><strong>Trùng lặp tiềm năng (SRI-02):</strong> {len(waa['data']['duplicates']['candidates'])}</p>"
                    f"<ul>{q_html}</ul>"
                    f"<p><small>Bản nháp A1 pending_action: <code>{pa_id}</code> (Chờ SAL xác nhận)</small></p>"
                    + render_agent_trace_html(trace_detail)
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
                waa2 = run_waa02_incident_assistant(
                    trip_detail=trip,
                    roles=caller_roles,
                    user_id=delegation.user_id,
                    session=db,
                    run_id=run_id,
                )
                chk = check_document_consistency(
                    entity_type="TRIP",
                    record=trip,
                    attachments=trip_attachments,
                    session=db,
                    run_id=run_id,
                )
                trace_detail = get_agent_run_detail(
                    db,
                    run_id=run_id,
                    requester_user_id=delegation.user_id,
                    requester_roles=caller_roles,
                )
                att_names = [
                    str(a.get("original_filename") or f"ATT-{a.get('id')}")
                    for a in trip_attachments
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
                body_html = (
                    f'<p class="ai-badge ai-badge-live"><strong>{html.escape(LIVE_DATA_BADGE)}</strong></p>'
                    f"<p><strong>Kiểm tra chứng từ (IDP-02):</strong> {html.escape(idp_status)}</p>"
                    + issues_html
                    + f"<p><strong>Trợ lý sự cố (WAA-02):</strong> pending_action=<code>{html.escape(str(waa2.get('pending_action_id') or ''))}</code></p>"
                    + render_agent_trace_html(trace_detail)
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
                    f"<p><strong>Cảnh báo liên module (PAD-05):</strong> {pad5['anomaly_count']} | "
                    f"<strong>Đối soát I-1..I-6 (WAA-05):</strong> {'Đạt' if waa5['data']['invariants_passed'] else 'Lệch'}</p>"
                    + pad5_list_html
                    + scope_note
                    + render_agent_trace_html(trace_detail)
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
            f'<div class="ai-actions">'
            f'<button type="button" data-ai-action="ACCEPTED">Áp dụng</button>'
            f'<button type="button" data-ai-action="EDITED">Chỉnh sửa</button>'
            f'<button type="button" data-ai-action="DISMISSED">Bỏ qua</button>'
            f"</div></div>"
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
