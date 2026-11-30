"""FastAPI AI Gateway (Stage 2 S1+S8) implementing docs/12 slots, feedback, MAA-05 & LLM probe."""

from __future__ import annotations

import html
import uuid
from contextlib import asynccontextmanager
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from ai_enhancement.agents.pending_actions import resolve_pending_action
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
from ai_enhancement.config import SUPPORTED_GEMINI_MODELS, get_ai_settings, normalize_gemini_model
from ai_enhancement.db import AiBase, build_ai_engine, init_ai_db
from ai_enhancement.documents.service import (
    check_document_consistency,
    extract_text_from_attachment_bytes,
    summarize_document_or_incident,
)
from ai_enhancement.intake.service import (
    classify_request_intent_priority,
    detect_duplicate_requests,
    extract_business_fields,
    generate_clarification_plan,
    normalize_vietnamese_request,
)
from ai_enhancement.llm_client import list_available_gemini_models, probe_gemini_connection
from ai_enhancement.phase1_client import DelegationContext, Phase1ApiClient, decode_delegation_token
from ai_enhancement.rag.service import (
    answer_knowledge_question,
    explain_record_context,
    find_sop_and_templates,
)
from ai_enhancement.telemetry import get_maa05_summary, record_ai_feedback, register_artifact


class FeedbackIn(BaseModel):
    ai_run_id: str = Field(min_length=1, max_length=64)
    slot: str = Field(min_length=1, max_length=64)
    action: str = Field(min_length=1, max_length=24)
    note: str | None = Field(default=None, max_length=500)


class PendingActionResolveIn(BaseModel):
    decision: str = Field(pattern="^(CONFIRMED|REJECTED)$")
    acting_user_id: int = Field(ge=1)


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
    app.state.ai_engine = engine
    app.state.phase1_client = p1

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

    def _require_delegation(
        x_delegation: str | None = Header(default=None, alias="X-Delegation"),
    ) -> DelegationContext:
        if not x_delegation:
            raise HTTPException(status_code=401, detail="Missing X-Delegation JWT.")
        try:
            return decode_delegation_token(x_delegation)
        except Exception as exc:
            raise HTTPException(status_code=401, detail=str(exc)) from exc

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok", "service": "ai_enhancement"}

    @app.get("/api/llm/models")
    def api_llm_models() -> dict[str, Any]:
        return {
            "default_backend": get_ai_settings().llm_backend,
            "default_model": normalize_gemini_model(),
            "supported_models": list(SUPPORTED_GEMINI_MODELS),
            "discovered_models": list_available_gemini_models(),
        }

    @app.get("/api/llm/check")
    def api_llm_check(model: str | None = Query(default=None, max_length=64)) -> dict[str, Any]:
        if model and (".." in model or "/" in model):
            raise HTTPException(status_code=400, detail="Invalid model identifier.")
        return probe_gemini_connection(model=model)

    @app.get("/slots/{slot}", response_class=HTMLResponse)
    def render_slot(
        slot: str,
        entity_id: str | None = Query(default=None, max_length=64),
        feature_key: str | None = Query(default=None, max_length=64),
        question: str | None = Query(default=None, max_length=400),
        roles: str | None = Query(default="SAL,DSP,WHS,FIN,MGR"),
        delegation: DelegationContext = Depends(_require_delegation),
        db: Session = Depends(_get_session),
    ) -> HTMLResponse:
        run_id = delegation.run_id or str(uuid.uuid4())
        caller_roles = tuple(r.strip().upper() for r in (roles or "SAL").split(",") if r.strip())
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
                body_html = (
                    f"<p><strong>Phân loại (SRI-03):</strong> {html.escape(str(waa['data']['classification']['service_type']))} "
                    f"({html.escape(str(waa['data']['classification']['priority']))})</p>"
                    f"<p><strong>Trùng lặp tiềm năng (SRI-02):</strong> {len(waa['data']['duplicates']['candidates'])}</p>"
                    f"<ul>{q_html}</ul>"
                    f"<p><small>Bản nháp A1 pending_action: <code>{pa_id}</code> (Chờ SAL xác nhận)</small></p>"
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
                    body_html = f"<p>{html.escape(qa['answer'])}</p>"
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
                body_html = f"<p>{html.escape(ans['answer'])}</p>"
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
                waa2 = run_waa02_incident_assistant(
                    trip_detail=trip,
                    roles=caller_roles,
                    user_id=delegation.user_id,
                    session=db,
                    run_id=run_id,
                )
                chk = check_document_consistency(
                    entity_type="TRIP", record=trip, session=db, run_id=run_id
                )
                body_html = (
                    f"<p><strong>Kiểm tra chứng từ (IDP-02):</strong> {'Đạt' if chk['consistent'] else 'Có cảnh báo'}</p>"
                    f"<p><strong>Trợ lý sự cố (WAA-02):</strong> pending_action=<code>{html.escape(str(waa2.get('pending_action_id') or ''))}</code></p>"
                )
            elif slot == "payments.list.risk":
                ords = app.state.phase1_client.list_orders(
                    params={"page_size": 50}, delegation_token=delegation.raw_token
                ).get("items", [])
                bks = app.state.phase1_client.list_bookings(
                    params={"page_size": 50}, delegation_token=delegation.raw_token
                ).get("items", [])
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
                body_html = f"<p>Cảnh báo liên module (PAD-05): {pad5['anomaly_count']} | Đối soát I-1..I-6 (WAA-05): {'Đạt' if waa5['data']['invariants_passed'] else 'Lệch'}</p>"
            elif slot == "lot.detail.alerts" and entity_id and entity_id.isdigit():
                lot = app.state.phase1_client.get_lot(
                    int(entity_id), delegation_token=delegation.raw_token
                )
                pad4 = detect_warehouse_anomalies(
                    lots=[lot], session=db, run_id=run_id, user_id=delegation.user_id
                )
                body_html = (
                    f"<p>Cảnh báo kho (PAD-04): {pad4['anomaly_count']} điểm bất thường.</p>"
                )
            else:
                body_html = f"<p>Slot <code>{safe_slot}</code> đã sẵn sàng (chưa truyền ngữ cảnh bản ghi cụ thể).</p>"
        except Exception as exc:
            body_html = f"<p>Không thể lấy dữ liệu ngữ cảnh: {html.escape(str(exc)[:140])}</p>"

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
        delegation: DelegationContext = Depends(_require_delegation),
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

    @app.post("/api/v1/pending-actions/{action_id}/resolve")
    def api_resolve_pending_action(
        action_id: str,
        payload: PendingActionResolveIn,
        db: Session = Depends(_get_session),
    ) -> dict[str, Any]:
        try:
            return resolve_pending_action(
                db,
                action_id=action_id,
                decision=payload.decision,
                acting_user_id=payload.acting_user_id,
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/v1/maa-05/summary")
    def api_maa05_summary(db: Session = Depends(_get_session)) -> dict[str, Any]:
        return get_maa05_summary(db)

    @app.post("/api/v1/registry/bootstrap")
    def api_bootstrap_registry(db: Session = Depends(_get_session)) -> dict[str, Any]:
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

    return app


__all__ = [
    "create_ai_gateway_app",
    "normalize_vietnamese_request",
    "extract_business_fields",
    "generate_clarification_plan",
]
