"""Code-composed final synthesis & deterministic claim-check backstop for WAA-06 (AC-2, D-50)."""

from __future__ import annotations

import re
from typing import Any

from ai_enhancement.agents.react.observation import Observation

_CODE_RE = re.compile(
    r"\b(?:REQ|QTE|QUO|ORD|TRP|RNT|LOT|WDOC|ADJ|SUR|PAY|CUS|VEH|DRV)-(?:\d{4}-\d{3,6}|\d{5,8})\b"
)
_NUMBER_RE = re.compile(r"\b\d{1,3}(?:[.,]\d{3})+\b|\b\d{4,}\b")


def _extract_allowed_facts(observations: list[Observation]) -> tuple[set[str], set[int]]:
    """Collect every verified business code and integer figure present in tool observations."""
    codes: set[str] = set()
    nums: set[int] = set()

    def _walk(val: Any) -> None:
        if isinstance(val, bool):
            return
        if isinstance(val, int):
            nums.add(val)
        elif isinstance(val, float):
            nums.add(int(round(val)))
        elif isinstance(val, str):
            for c in _CODE_RE.findall(val):
                codes.add(c)
            for m in _NUMBER_RE.findall(val):
                digits = re.sub(r"[.,]", "", m)
                if digits.isdigit():
                    nums.add(int(digits))
        elif isinstance(val, dict):
            for v in val.values():
                _walk(v)
        elif isinstance(val, list):
            for item in val:
                _walk(item)

    for obs in observations:
        if obs.ok:
            _walk(obs.data)
    return codes, nums


def verify_answer_claims(text: str, observations: list[Observation]) -> tuple[bool, list[str]]:
    """Verify every business code and multi-digit numeric amount in `text` exists in observations."""
    allowed_codes, allowed_nums = _extract_allowed_facts(observations)
    mismatches: list[str] = []

    for code in _CODE_RE.findall(text or ""):
        if code not in allowed_codes:
            mismatches.append(f"ungrounded_code:{code}")

    for raw_num in _NUMBER_RE.findall(text or ""):
        digits = re.sub(r"[.,]", "", raw_num)
        if not digits.isdigit():
            continue
        val = int(digits)
        # Skip common years (2020-2035) that may appear in dates/policy versions
        if 2020 <= val <= 2035:
            continue
        if val not in allowed_nums:
            mismatches.append(f"ungrounded_number:{raw_num}")

    return len(mismatches) == 0, mismatches


def _fmt_vnd(value: Any) -> str:
    try:
        return f"{int(value):,} VND"
    except (TypeError, ValueError):
        return "0 VND"


def compose_code_answer(observations: list[Observation], *, planner_label: str) -> str:
    """Deterministically compose a Vietnamese investigation summary strictly from observation data."""
    if not observations:
        return f"[{planner_label}] Không có dữ kiện từ hệ thống để kết luận."

    lines: list[str] = [f"Tổng hợp điều tra ({planner_label} · dữ kiện xác thực bởi code):"]
    any_fact = False

    for obs in observations:
        if not obs.ok:
            if obs.error_code == "tool_role_denied":
                lines.append(
                    f"- Công cụ `{obs.tool}` bị chặn theo phân quyền vai trò (`tool_role_denied`)."
                )
            continue
        d = obs.data
        if obs.tool == "find_order_by_code":
            if not d.get("found"):
                lines.append(f"- Không tìm thấy đơn hàng `{d.get('code')}` trong hệ thống Phase 1.")
                any_fact = True
            else:
                lines.append(f"- Đơn hàng `{d.get('code')}` (trạng thái `{d.get('status')}`).")
                any_fact = True
        elif obs.tool == "get_order_balance":
            overdue_txt = "QUÁ HẠN" if d.get("is_overdue") else "trong hạn"
            due_txt = f", hạn thanh toán `{d.get('due_date')}`" if d.get("due_date") else ""
            lines.append(
                f"- Công nợ `{d.get('code')}`: Phải thu {_fmt_vnd(d.get('receivable'))}, "
                f"Đã thu {_fmt_vnd(d.get('collected_total'))}, "
                f"Còn phải thu {_fmt_vnd(d.get('outstanding'))} ({overdue_txt}{due_txt})."
            )
            any_fact = True
        elif obs.tool == "list_order_surcharges":
            items = d.get("surcharges") or []
            if not items:
                lines.append("- Phụ phí: Đơn hàng hiện không có khoản phụ phí nào.")
            else:
                parts = [
                    f"`{it.get('code')}` ({it.get('status')}: {_fmt_vnd(it.get('amount'))})"
                    for it in items[:10]
                ]
                lines.append(
                    f"- Phụ phí ({len(items)} khoản, tổng đã duyệt {_fmt_vnd(d.get('approved_total', 0))}): "
                    + ", ".join(parts)
                    + "."
                )
            any_fact = True
        elif obs.tool == "lookup_policy_rag":
            cites = d.get("citations") or []
            if cites:
                lines.append(
                    f"- Quy định liên quan (OKA-01): trích dẫn {', '.join(str(c) for c in cites[:4])}."
                )
            else:
                lines.append(
                    "- Quy định liên quan: không tìm thấy tài liệu ACTIVE phù hợp cho vai trò hiện tại."
                )
            any_fact = True
        elif obs.tool == "list_bookings":
            items = d.get("bookings") or []
            lines.append(
                f"- Lịch đặt xe/tài xế (Phase 1): ghi nhận {len(items)} lịch trong danh sách."
            )
            any_fact = True
        elif obs.tool == "get_dashboard_snapshot":
            metrics = d.get("metrics") or {}
            if metrics:
                m_parts = [
                    f"`{k}`={_fmt_vnd(v) if 'vnd' in k else v}"
                    for k, v in sorted(metrics.items())[:6]
                ]
                lines.append("- Chỉ số tổng quan Dashboard: " + "; ".join(m_parts) + ".")
                any_fact = True
        elif obs.tool == "propose_pending_action":
            lines.append(
                f"- Đề xuất hành động A1 đã tạo (`pending_action_id={d.get('pending_action_id')}`), chờ nhân sự xác nhận."
            )
            any_fact = True

    if any(obs.injection_blocked for obs in observations):
        lines.append(
            "- Cảnh báo bảo mật: Phát hiện và loại bỏ nội dung có dấu hiệu prompt injection trong dữ liệu quan sát."
        )

    if not any_fact:
        lines.append("- Không đủ dữ kiện được phép truy cập để trả lời đầy đủ yêu cầu.")
    return "\n".join(lines)


def synthesize_grounded_answer(
    *,
    observations: list[Observation],
    planner_label: str,
    draft_prose: str | None = None,
) -> dict[str, Any]:
    """Produce final answer verified by code claim-check (AC-2: 100% numeric & code exactness)."""
    code_answer = compose_code_answer(observations, planner_label=planner_label)
    llm_prose_rejected = False
    mismatches: list[str] = []

    if draft_prose and draft_prose.strip():
        ok, mismatches = verify_answer_claims(draft_prose, observations)
        if ok:
            final_text = f"{draft_prose.strip()}\n\n{code_answer}"
        else:
            llm_prose_rejected = True
            final_text = code_answer
    else:
        final_text = code_answer

    final_ok, final_mismatches = verify_answer_claims(final_text, observations)
    return {
        "answer": final_text,
        "claim_check_passed": final_ok,
        "claim_mismatches": final_mismatches,
        "llm_prose_rejected_claim_check": llm_prose_rejected,
        "draft_mismatches": mismatches,
    }
