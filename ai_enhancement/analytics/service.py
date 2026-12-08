"""MAA-01 (NL analytics over Phase 1 controlled metrics) & MAA-02 (Morning role-scoped briefing)."""

from __future__ import annotations

import time
from typing import Any

from sqlalchemy.orm import Session

from ai_enhancement.intake.vn_nlp import contains_injection_or_safety_risk, normalize_text
from ai_enhancement.llm_client import LLMClient
from ai_enhancement.phase1_client import Phase1ApiClient, Phase1ClientError
from ai_enhancement.pii_masker import mask_pii_for_llm
from ai_enhancement.telemetry import record_ai_run

CONTROLLED_METRICS: dict[str, dict[str, Any]] = {
    "requests.new_count": {
        "label": "Số yêu cầu mới (NEW)",
        "unit": "yêu cầu",
        "keywords": (
            "yeu cau moi",
            "new request",
            "chua xu ly",
            "moi tiep nhan",
            "bao nhieu yeu cau",
        ),
    },
    "requests.unassigned_count": {
        "label": "Số yêu cầu chưa phân công SAL",
        "unit": "yêu cầu",
        "keywords": ("chua phan cong", "chua giao", "unassigned"),
    },
    "orders.active_count": {
        "label": "Đơn hàng đang thực hiện",
        "unit": "đơn",
        "keywords": (
            "don dang chay",
            "don hoat dong",
            "active order",
            "so don hang",
            "bao nhieu don",
            "tong so don",
        ),
    },
    "transport.active_trips_count": {
        "label": "Chuyến vận tải đang chạy",
        "unit": "chuyến",
        "keywords": ("chuyen dang chay", "van tai dang chay", "active trip", "co may chuyen"),
    },
    "transport.overdue_trips_count": {
        "label": "Chuyến vận tải quá hạn vận hành",
        "unit": "chuyến",
        "keywords": (
            "chuyen tre",
            "chuyen qua han",
            "van tai qua han",
            "qua han van hanh",
            "overdue trip",
            "tre lich",
        ),
    },
    "rental.active_rentals_count": {
        "label": "Hợp đồng thuê xe đang giao",
        "unit": "hợp đồng",
        "keywords": ("thue xe dang giao", "xe dang cho thue", "active rental"),
    },
    "rental.overdue_rentals_count": {
        "label": "Hợp đồng thuê xe quá hạn trả",
        "unit": "hợp đồng",
        "keywords": ("thue xe qua han", "tra xe tre", "overdue rental"),
    },
    "fleet.maintenance_count": {
        "label": "Xe đang bảo trì",
        "unit": "xe",
        "keywords": ("bao tri", "xe hong", "maintenance"),
    },
    "fleet.in_use_count": {
        "label": "Xe đang bận (IN_USE)",
        "unit": "xe",
        "keywords": ("xe dang su dung", "xe dang chay", "in use"),
    },
    "warehouse.active_lots_count": {
        "label": "Lô kho đang lưu trữ",
        "unit": "lô",
        "keywords": ("lo kho", "dang luu kho", "active lot", "bao nhieu lo"),
    },
    "finance.total_outstanding_vnd": {
        "label": "Tổng công nợ còn phải thu (VNĐ)",
        "unit": "VNĐ",
        "keywords": (
            "cong no",
            "con phai thu",
            "tong no",
            "du no",
            "outstanding",
            "tien chua thu",
            "no bao nhieu",
            "tong cong no",
        ),
    },
    "finance.overdue_orders_count": {
        "label": "Số đơn hàng quá hạn thanh toán",
        "unit": "đơn",
        "keywords": ("no qua han", "don qua han thanh toan", "overdue payment"),
    },
}


def map_question_to_metric_ids(question: str) -> list[str]:
    """Deterministically map Vietnamese analytics questions to Phase 1 controlled metric IDs."""
    norm = normalize_text(question)
    hits: list[tuple[int, str]] = []
    for metric_id, meta in CONTROLLED_METRICS.items():
        score = sum(len(kw) for kw in meta["keywords"] if kw in norm)
        if score > 0:
            hits.append((score, metric_id))
    hits.sort(reverse=True)
    return [m_id for _, m_id in hits[:3]]


def answer_nl_analytics(
    *,
    question: str,
    phase1_client: Phase1ApiClient | None = None,
    delegation_token: str | None = None,
    metrics_snapshot: dict[str, Any] | None = None,
    roles: list[str] | tuple[str, ...] = ("MGR",),
    llm_client: LLMClient | None = None,
    session: Session | None = None,
    run_id: str | None = None,
    user_id: int | None = None,
) -> dict[str, Any]:
    """MAA-01: Query Phase 1 semantic layer (/metrics/{metric_id}) — zero LLM calculation."""
    started = time.perf_counter()
    llm = llm_client or LLMClient()
    if contains_injection_or_safety_risk(question):
        return {
            "answered": False,
            "safety_blocked": True,
            "confidence": 1.0,
            "answer": "Yêu cầu bị từ chối bởi bộ lọc an toàn.",
            "metrics": {},
            "source": "safety_guard",
        }

    metric_ids = map_question_to_metric_ids(question)
    if not metric_ids:
        return {
            "answered": False,
            "confidence": 0.0,
            "answer": (
                "Chưa ánh xạ được câu hỏi tới chỉ số kiểm soát nào của hệ thống "
                "(hỗ trợ: yêu cầu mới, đơn hoạt động, chuyến/thuê quá hạn, xe bảo trì, lô kho, công nợ VNĐ)."
            ),
            "metrics": {},
            "source": "phase1_semantic_layer",
        }

    fetched: dict[str, Any] = {}
    denied: list[str] = []
    for mid in metric_ids:
        if metrics_snapshot is not None:
            if mid in metrics_snapshot:
                fetched[mid] = metrics_snapshot[mid]
            else:
                denied.append(mid)
            continue
        assert phase1_client is not None
        try:
            res = phase1_client.get_metric(mid, delegation_token=delegation_token)
            fetched[mid] = res.get("value")
        except Phase1ClientError as exc:
            if exc.status_code in {401, 403}:
                denied.append(mid)
            else:
                raise

    if not fetched and denied:
        return {
            "answered": False,
            "confidence": 1.0,
            "answer": f"Vai trò của bạn không có quyền xem chỉ số: {', '.join(denied)}.",
            "metrics": {},
            "denied_metrics": denied,
            "source": "phase1_semantic_layer",
        }

    lines: list[str] = []
    for mid, val in fetched.items():
        meta = CONTROLLED_METRICS[mid]
        formatted = (
            f"{int(val):,}" if meta["unit"] == "VNĐ" and isinstance(val, (int, float)) else str(val)
        )
        lines.append(f"- {meta['label']} (`{mid}`): **{formatted} {meta['unit']}**")
    if denied:
        lines.append(f"- Chỉ số ngoài phạm vi vai trò hiện tại: {', '.join(denied)}.")
    deterministic_draft = "\n".join(lines)

    final_text, call_meta = llm.synthesize_grounded_text(
        raw_question=question,
        deterministic_draft=deterministic_draft,
        context_payload={"metrics": fetched, "denied": denied},
        allow_approval_claim=True,
    )
    if session is not None:
        record_ai_run(
            session,
            requirement_id="MAA-01",
            backend=call_meta.backend,
            model_name=call_meta.model,
            slot="dashboard.ask",
            run_id=run_id,
            user_id=user_id,
            user_roles=list(roles),
            masked_input=mask_pii_for_llm(question).masked_text,
            output_summary={"metric_ids": list(fetched.keys()), "denied": denied},
            latency_ms=call_meta.latency_ms or (time.perf_counter() - started) * 1000.0,
            input_tokens=call_meta.input_tokens,
            output_tokens=call_meta.output_tokens,
            fallback_used=call_meta.fallback_used,
            fallback_reason=call_meta.fallback_reason,
        )
    return {
        "answered": True,
        "confidence": 0.95 if not call_meta.fallback_used else 0.85,
        "answer": final_text,
        "metrics": fetched,
        "denied_metrics": denied,
        "source": "phase1_semantic_layer",
        "llm_meta": call_meta.to_dict(),
    }


def generate_morning_briefing(
    *,
    dashboard_data: dict[str, Any],
    roles: list[str] | tuple[str, ...],
    anomalies: list[dict[str, Any]] | None = None,
    llm_client: LLMClient | None = None,
    session: Session | None = None,
    run_id: str | None = None,
    user_id: int | None = None,
) -> dict[str, Any]:
    """MAA-02: Role-scoped morning operational briefing strictly from Phase 1 /dashboard metrics."""
    started = time.perf_counter()
    llm = llm_client or LLMClient()
    metrics = dict(dashboard_data.get("metrics") or {})
    alert_list = anomalies or []
    role_label = ", ".join(sorted(roles)) or "INTERNAL"

    bullets: list[str] = [f"**Tóm tắt vận hành đầu ngày (Vai trò: {role_label})**"]
    for mid, val in metrics.items():
        label = CONTROLLED_METRICS.get(mid, {}).get("label", mid)
        unit = CONTROLLED_METRICS.get(mid, {}).get("unit", "")
        fmt = f"{int(val):,}" if unit == "VNĐ" and isinstance(val, (int, float)) else str(val)
        bullets.append(f"- {label}: **{fmt}** {unit}".strip())
    if alert_list:
        bullets.append(f"- Cảnh báo bất thường đang mở ({len(alert_list)}):")
        for al in alert_list[:5]:
            bullets.append(f"  + [{al.get('severity', 'INFO')}] {al.get('detail', al.get('code'))}")
    elif metrics:
        bullets.append("- Không ghi nhận bất thường vận hành nổi bật.")

    draft = "\n".join(bullets)
    final_brief, call_meta = llm.synthesize_grounded_text(
        raw_question=f"Tóm tắt vận hành cho vai trò {role_label}",
        deterministic_draft=draft,
        context_payload={"metrics": metrics, "anomaly_count": len(alert_list)},
        allow_approval_claim=True,
    )

    if session is not None:
        record_ai_run(
            session,
            requirement_id="MAA-02",
            backend=call_meta.backend,
            model_name=call_meta.model,
            slot="dashboard.brief",
            run_id=run_id,
            user_id=user_id,
            user_roles=list(roles),
            masked_input=f"brief roles={role_label}",
            output_summary={"metric_count": len(metrics), "anomaly_count": len(alert_list)},
            latency_ms=call_meta.latency_ms or (time.perf_counter() - started) * 1000.0,
            input_tokens=call_meta.input_tokens,
            output_tokens=call_meta.output_tokens,
            fallback_used=call_meta.fallback_used,
            fallback_reason=call_meta.fallback_reason,
        )

    return {
        "roles": list(roles),
        "metrics": metrics,
        "anomaly_count": len(alert_list),
        "briefing": final_brief,
        "llm_meta": call_meta.to_dict(),
    }
