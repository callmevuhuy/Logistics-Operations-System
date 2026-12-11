"""Modular FastAPI router for Guest Policy Q&A and WAA-01..05 Agent Hub APIs."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ai_enhancement.agents.pending_actions import list_pending_actions
from ai_enhancement.agents.trace_store import get_agent_run_detail, render_agent_trace_html
from ai_enhancement.agents.waa_extended import (
    close_waa05_eod_issue,
    run_waa01_message_intake,
    run_waa02_incident_workflow,
    run_waa03_complaint_triage,
    run_waa04_change_analysis,
    run_waa04_proactive_scan,
    run_waa05_eod_snapshot_workflow,
)
from ai_enhancement.analytics.service import answer_nl_analytics
from ai_enhancement.documents.service import (
    check_document_consistency,
    summarize_document_or_incident,
)
from ai_enhancement.gateway.auth import GatewayError, SlidingWindowRateLimiter
from ai_enhancement.phase1_client import DelegationContext, Phase1ApiClient, Phase1ClientError
from ai_enhancement.rag.service import answer_knowledge_question


class PublicPolicyQaIn(BaseModel):
    question: str = Field(min_length=3, max_length=400)


class Waa01IntakeIn(BaseModel):
    raw_message: str = Field(min_length=3, max_length=2500)
    request_id: int | None = Field(default=None, ge=1)


class Waa02IncidentIn(BaseModel):
    trip_id: int = Field(ge=1)
    incident_description: str | None = Field(default=None, max_length=2500)


class Waa03ComplaintIn(BaseModel):
    complaint_text: str = Field(min_length=3, max_length=3000)
    order_code_hint: str | None = Field(default=None, max_length=32)


class Waa04AnalyzeIn(BaseModel):
    order_code: str = Field(min_length=3, max_length=32)
    change_request_text: str = Field(min_length=3, max_length=2500)


class Waa05CloseIssueIn(BaseModel):
    reason: str = Field(min_length=3, max_length=500)


class IdpCheckIn(BaseModel):
    trip_id: int = Field(ge=1)


class Maa01AskIn(BaseModel):
    question: str = Field(min_length=3, max_length=400)


def _safe_list_orders(
    p1: Phase1ApiClient, token: str | None, *, page_size: int = 30
) -> list[dict[str, Any]]:
    try:
        res = p1.list_orders(params={"page_size": page_size}, delegation_token=token)
        return list(res.get("items") or [])
    except Phase1ClientError:
        return []


def _safe_list_trips(
    p1: Phase1ApiClient, token: str | None, *, page_size: int = 30
) -> list[dict[str, Any]]:
    try:
        res = p1.list_trips(params={"page_size": page_size}, delegation_token=token)
        return list(res.get("items") or [])
    except Phase1ClientError:
        return []


def _safe_list_bookings(
    p1: Phase1ApiClient, token: str | None, *, page_size: int = 40
) -> list[dict[str, Any]]:
    try:
        res = p1.list_bookings(params={"page_size": page_size}, delegation_token=token)
        return list(res.get("items") or [])
    except Phase1ClientError:
        return []


def _safe_list_lots(
    p1: Phase1ApiClient, token: str | None, *, page_size: int = 30
) -> list[dict[str, Any]]:
    try:
        res = p1.list_lots(params={"page_size": page_size}, delegation_token=token)
        return list(res.get("items") or [])
    except Phase1ClientError:
        return []


def _safe_list_requests(
    p1: Phase1ApiClient, token: str | None, *, page_size: int = 30
) -> list[dict[str, Any]]:
    try:
        res = p1.list_requests(params={"page_size": page_size}, delegation_token=token)
        return list(res.get("items") or [])
    except Phase1ClientError:
        return []


def build_hub_router(
    *,
    get_session_dep: Callable[..., Any],
    require_roles_fn: Callable[..., Callable[..., DelegationContext]],
    require_guest_policy_dep: Callable[..., DelegationContext],
    phase1_client: Phase1ApiClient,
) -> APIRouter:
    """Create Gateway router for Guest OKA-01 and WAA-01..05 Agent Hub."""
    router = APIRouter(tags=["agent-hub"])
    guest_limiter = SlidingWindowRateLimiter(max_calls=20, window_seconds=60.0)

    require_sal_mgr = require_roles_fn("SAL", "MGR")
    require_incident_roles = require_roles_fn("DSP", "MGR", "SAL")
    require_ops_roles = require_roles_fn("SAL", "DSP", "WHS", "FIN", "MGR")
    require_all_internal = require_roles_fn("SAL", "DSP", "WHS", "FIN", "MGR", "ADM")

    def _with_trace(
        db: Session, res: dict[str, Any], user_id: int, roles: tuple[str, ...]
    ) -> dict[str, Any]:
        run_id = str(res.get("run_id") or "")
        trace_html = ""
        if run_id:
            try:
                detail = get_agent_run_detail(
                    db,
                    run_id=run_id,
                    requester_user_id=user_id,
                    requester_roles=roles,
                )
                trace_html = render_agent_trace_html(detail, include_pending_buttons=False)
            except (KeyError, PermissionError):
                trace_html = ""
        return {**res, "trace_html": trace_html}

    @router.post("/api/v1/public/policy-qa")
    def api_public_policy_qa(
        payload: PublicPolicyQaIn,
        delegation: DelegationContext = Depends(require_guest_policy_dep),
        db: Session = Depends(get_session_dep),
    ) -> dict[str, Any]:
        guest_limiter.check_or_raise(f"guest:{delegation.entity_id or delegation.run_id}")
        qa = answer_knowledge_question(
            question=payload.question,
            roles=["GST"],
            session=db,
            run_id=delegation.run_id,
            user_id=0,
            slot="public.policy_qa",
        )
        conf = float(qa.get("confidence") or 0.0)
        return {
            "answer": qa["answer"],
            "sufficient_evidence": bool(qa.get("sufficient_evidence")),
            "confidence": conf,
            "low_confidence_warning": bool(qa.get("sufficient_evidence") and conf < 0.70),
            "safety_blocked": bool(qa.get("safety_blocked")),
            "blocked_internal_access": bool(qa.get("blocked_internal_access")),
            "citations": list(qa.get("citations") or []),
            "citation_details": list(qa.get("citation_details") or []),
            "superseded_warnings": list(qa.get("superseded_warnings") or []),
            "run_id": delegation.run_id,
        }

    @router.post("/api/v1/agents/waa-01")
    def api_hub_waa01(
        payload: Waa01IntakeIn,
        delegation: DelegationContext = Depends(require_sal_mgr),
        db: Session = Depends(get_session_dep),
    ) -> dict[str, Any]:
        req_detail: dict[str, Any] | None = None
        comp: dict[str, Any] | None = None
        if payload.request_id is not None:
            try:
                req_detail = phase1_client.get_request(
                    payload.request_id, delegation_token=delegation.raw_token
                )
                comp = phase1_client.get_request_completeness(
                    payload.request_id, delegation_token=delegation.raw_token
                )
            except Phase1ClientError as exc:
                raise GatewayError(exc.status_code, "phase1_read_error", exc.detail) from exc
        cands = _safe_list_requests(phase1_client, delegation.raw_token, page_size=25)
        res = run_waa01_message_intake(
            raw_message=payload.raw_message,
            request_detail=req_detail,
            completeness=comp,
            candidate_requests=cands,
            roles=delegation.roles,
            user_id=delegation.user_id,
            session=db,
            run_id=delegation.run_id,
        )
        return _with_trace(db, res, delegation.user_id, delegation.roles)

    @router.post("/api/v1/agents/waa-02")
    def api_hub_waa02(
        payload: Waa02IncidentIn,
        delegation: DelegationContext = Depends(require_incident_roles),
        db: Session = Depends(get_session_dep),
    ) -> dict[str, Any]:
        try:
            trip = phase1_client.get_trip(payload.trip_id, delegation_token=delegation.raw_token)
        except Phase1ClientError as exc:
            raise GatewayError(exc.status_code, "phase1_read_error", exc.detail) from exc
        res = run_waa02_incident_workflow(
            trip_detail=trip,
            incident_description=payload.incident_description,
            roles=delegation.roles,
            user_id=delegation.user_id,
            session=db,
            run_id=delegation.run_id,
        )
        return _with_trace(db, res, delegation.user_id, delegation.roles)

    @router.post("/api/v1/agents/waa-03")
    def api_hub_waa03(
        payload: Waa03ComplaintIn,
        delegation: DelegationContext = Depends(require_ops_roles),
        db: Session = Depends(get_session_dep),
    ) -> dict[str, Any]:
        orders = _safe_list_orders(phase1_client, delegation.raw_token, page_size=30)
        trips = _safe_list_trips(phase1_client, delegation.raw_token, page_size=30)
        lots = _safe_list_lots(phase1_client, delegation.raw_token, page_size=30)

        att_by_trip: dict[int, list[dict[str, Any]]] = {}
        target_code = (payload.order_code_hint or "").strip().upper()
        for o in orders:
            ocode = str(o.get("code") or "").upper()
            if ocode and (ocode == target_code or ocode in payload.complaint_text.upper()):
                oid = int(o.get("id") or 0)
                for tr in trips:
                    if int(tr.get("order_id") or 0) == oid and tr.get("id"):
                        tid = int(tr["id"])
                        try:
                            full_tr = phase1_client.get_trip(
                                tid, delegation_token=delegation.raw_token
                            )
                            tr["milestones"] = full_tr.get("milestones") or []
                            for ms in tr["milestones"]:
                                if ms.get("id"):
                                    atts = phase1_client.list_attachments(
                                        owner_type="trip_milestone",
                                        owner_id=int(ms["id"]),
                                        delegation_token=delegation.raw_token,
                                    )
                                    att_by_trip.setdefault(tid, []).extend(atts)
                        except Phase1ClientError:
                            continue

        res = run_waa03_complaint_triage(
            complaint_text=payload.complaint_text,
            order_code_hint=payload.order_code_hint,
            orders=orders,
            trips=trips,
            lots=lots,
            attachments_by_trip=att_by_trip,
            roles=delegation.roles,
            user_id=delegation.user_id,
            session=db,
            run_id=delegation.run_id,
        )
        return _with_trace(db, res, delegation.user_id, delegation.roles)

    @router.post("/api/v1/agents/waa-04/scan")
    def api_hub_waa04_scan(
        delegation: DelegationContext = Depends(require_ops_roles),
        db: Session = Depends(get_session_dep),
    ) -> dict[str, Any]:
        orders = _safe_list_orders(phase1_client, delegation.raw_token, page_size=40)
        trips = _safe_list_trips(phase1_client, delegation.raw_token, page_size=40)
        bookings = _safe_list_bookings(phase1_client, delegation.raw_token, page_size=50)
        res = run_waa04_proactive_scan(
            orders=orders,
            trips=trips,
            bookings=bookings,
            roles=delegation.roles,
            user_id=delegation.user_id,
            session=db,
            run_id=delegation.run_id,
        )
        return _with_trace(db, res, delegation.user_id, delegation.roles)

    @router.post("/api/v1/agents/waa-04/analyze")
    def api_hub_waa04_analyze(
        payload: Waa04AnalyzeIn,
        delegation: DelegationContext = Depends(require_ops_roles),
        db: Session = Depends(get_session_dep),
    ) -> dict[str, Any]:
        orders = _safe_list_orders(phase1_client, delegation.raw_token, page_size=50)
        target = next(
            (
                o
                for o in orders
                if str(o.get("code") or "").upper() == payload.order_code.strip().upper()
            ),
            None,
        )
        if target is None:
            raise GatewayError(404, "order_not_found", f"Không tìm thấy đơn {payload.order_code}.")
        try:
            order_detail = phase1_client.get_order(
                int(target["id"]), delegation_token=delegation.raw_token
            )
        except Phase1ClientError:
            order_detail = target
        trips = _safe_list_trips(phase1_client, delegation.raw_token, page_size=40)
        bookings = _safe_list_bookings(phase1_client, delegation.raw_token, page_size=50)
        res = run_waa04_change_analysis(
            order_detail=order_detail,
            change_request_text=payload.change_request_text,
            trips=trips,
            bookings=bookings,
            roles=delegation.roles,
            user_id=delegation.user_id,
            session=db,
            run_id=delegation.run_id,
        )
        return _with_trace(db, res, delegation.user_id, delegation.roles)

    @router.post("/api/v1/agents/waa-05/run")
    def api_hub_waa05_run(
        delegation: DelegationContext = Depends(require_all_internal),
        db: Session = Depends(get_session_dep),
    ) -> dict[str, Any]:
        reqs = _safe_list_requests(phase1_client, delegation.raw_token, page_size=40)
        orders = _safe_list_orders(phase1_client, delegation.raw_token, page_size=40)
        lots = _safe_list_lots(phase1_client, delegation.raw_token, page_size=40)
        all_docs: list[dict[str, Any]] = []
        all_adjs: list[dict[str, Any]] = []
        enriched_lots: list[dict[str, Any]] = []
        for lt in lots[:20]:
            lid = lt.get("id")
            if lid:
                try:
                    detail = phase1_client.get_lot(int(lid), delegation_token=delegation.raw_token)
                    enriched_lots.append(detail)
                    all_docs.extend(detail.get("documents") or [])
                    all_adjs.extend(detail.get("adjustment_requests") or [])
                except Phase1ClientError:
                    enriched_lots.append(lt)
        bookings = _safe_list_bookings(phase1_client, delegation.raw_token, page_size=50)
        trips = _safe_list_trips(phase1_client, delegation.raw_token, page_size=40)
        res = run_waa05_eod_snapshot_workflow(
            requests_list=reqs,
            orders=orders,
            lots=enriched_lots or lots,
            documents=all_docs,
            adjustments=all_adjs,
            bookings=bookings,
            trips=trips,
            roles=delegation.roles,
            user_id=delegation.user_id,
            session=db,
            run_id=delegation.run_id,
        )
        return _with_trace(db, res, delegation.user_id, delegation.roles)

    @router.post("/api/v1/agents/waa-05/issues/{issue_id}/close")
    def api_hub_waa05_close_issue(
        issue_id: str,
        payload: Waa05CloseIssueIn,
        delegation: DelegationContext = Depends(require_all_internal),
        db: Session = Depends(get_session_dep),
    ) -> dict[str, Any]:
        try:
            return close_waa05_eod_issue(
                db,
                issue_id=issue_id,
                user_id=delegation.user_id,
                roles=delegation.roles,
                reason=payload.reason,
            )
        except KeyError as exc:
            raise GatewayError(404, "eod_issue_not_found", "EOD issue not found.") from exc
        except PermissionError as exc:
            raise GatewayError(403, "eod_issue_forbidden", str(exc)) from exc
        except ValueError as exc:
            raise GatewayError(400, "invalid_close_reason", str(exc)) from exc

    @router.post("/api/v1/idp/check")
    def api_hub_idp_check(
        payload: IdpCheckIn,
        delegation: DelegationContext = Depends(require_ops_roles),
        db: Session = Depends(get_session_dep),
    ) -> dict[str, Any]:
        try:
            trip = phase1_client.get_trip(payload.trip_id, delegation_token=delegation.raw_token)
        except Phase1ClientError as exc:
            raise GatewayError(exc.status_code, "phase1_read_error", exc.detail) from exc
        trip_atts: list[dict[str, Any]] = []
        for ms in trip.get("milestones") or []:
            if isinstance(ms, dict) and ms.get("id"):
                try:
                    trip_atts.extend(
                        phase1_client.list_attachments(
                            owner_type="trip_milestone",
                            owner_id=int(ms["id"]),
                            delegation_token=delegation.raw_token,
                        )
                    )
                except Phase1ClientError:
                    continue
        chk = check_document_consistency(
            entity_type="TRIP",
            record=trip,
            attachments=trip_atts,
            session=db,
            run_id=delegation.run_id,
        )
        inc_summ = summarize_document_or_incident(
            source_type="Trip",
            title=str(trip.get("code") or f"TRP-{payload.trip_id}"),
            raw_text=(
                f"Chuyến {trip.get('code')} trạng thái {trip.get('status')}, "
                f"xe {trip.get('plate_raw')}, tuyến {trip.get('pickup_location')} -> {trip.get('delivery_location')}."
            ),
            session=db,
            run_id=delegation.run_id,
            user_id=delegation.user_id,
        )
        return {
            "trip_code": trip.get("code"),
            "trip_status": trip.get("status"),
            "attachments": [a.get("file_name") for a in trip_atts],
            "consistency": chk,
            "summary": inc_summ,
            "run_id": delegation.run_id,
        }

    @router.post("/api/v1/maa-01/ask")
    def api_hub_maa01_ask(
        payload: Maa01AskIn,
        delegation: DelegationContext = Depends(require_all_internal),
        db: Session = Depends(get_session_dep),
    ) -> dict[str, Any]:
        ans = answer_nl_analytics(
            question=payload.question,
            phase1_client=phase1_client,
            delegation_token=delegation.raw_token,
            roles=delegation.roles,
            session=db,
            run_id=delegation.run_id,
            user_id=delegation.user_id,
        )
        return {**ans, "run_id": delegation.run_id}

    @router.get("/api/v1/hub/pending-actions")
    def api_hub_list_pending_actions(
        delegation: DelegationContext = Depends(require_all_internal),
        db: Session = Depends(get_session_dep),
    ) -> dict[str, Any]:
        items = list_pending_actions(
            db,
            requester_user_id=delegation.user_id,
            requester_roles=delegation.roles,
        )
        return {"items": items, "count": len(items)}

    return router
