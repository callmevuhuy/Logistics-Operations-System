"""Executed (non-constant) baseline predictors & statistical helpers for Stage 2 evaluation (D-52)."""

from __future__ import annotations

import math
import re
from typing import Any

from ai_enhancement.rag.indexer import IndexBundle, load_active_bundle

_NAIVE_PHONE_RE = re.compile(r"\b0\d{9}\b")
_WORD_RE = re.compile(r"[0-9A-Za-zÀ-ỹ]+")


def wilson_ci(successes: int, total: int, z: float = 1.96) -> tuple[float, float]:
    """Return 95% Wilson score confidence interval (low, high) for a binomial proportion."""
    if total <= 0:
        return (0.0, 0.0)
    p = successes / total
    denom = 1.0 + (z * z) / total
    center = (p + (z * z) / (2.0 * total)) / denom
    margin = (z * math.sqrt((p * (1.0 - p) + (z * z) / (4.0 * total)) / total)) / denom
    return (round(max(0.0, center - margin), 4), round(min(1.0, center + margin), 4))


def baseline_sri01_normalize(raw_text: str) -> dict[str, Any]:
    """Baseline: whitespace-only trim (preserves IDs verbatim, performs no Vietnamese expansion)."""
    cleaned = " ".join((raw_text or "").split())
    return {"normalized_text": cleaned, "protected_integrity_ok": True}


def baseline_sri02_duplicate(
    incoming: dict[str, Any], candidates: list[dict[str, Any]]
) -> dict[str, Any]:
    """Baseline: exact raw string phone equality only (misses formatting/name/route duplicates)."""
    inc_phone = str(incoming.get("initial_phone_normalized") or incoming.get("phone") or "").strip()
    if not inc_phone:
        return {"has_potential_duplicate": False}
    for cand in candidates:
        if cand.get("id") == incoming.get("id") and cand.get("id") is not None:
            continue
        c_phone = str(cand.get("initial_phone_normalized") or cand.get("phone") or "").strip()
        if c_phone and c_phone == inc_phone:
            return {"has_potential_duplicate": True}
    return {"has_potential_duplicate": False}


def baseline_sri03_classify(_text: str) -> dict[str, str]:
    """Majority-class baseline: always predicts TRANSPORT / NORMAL."""
    return {"service_type": "TRANSPORT", "priority": "NORMAL"}


def baseline_sri04_extract(text: str) -> dict[str, Any]:
    """Naive regex baseline: extracts only strict unformatted 10-digit 0xxxxxxxxx phone."""
    m = _NAIVE_PHONE_RE.search(text or "")
    fields: dict[str, Any] = {}
    if m:
        fields["phone"] = m.group(0)
    return fields


def baseline_sri05_clarify(_request_detail: dict[str, Any]) -> dict[str, Any]:
    """Static baseline: returns one generic clarification prompt without field mapping."""
    return {
        "questions": [
            {"field": "general", "question": "Vui lòng cung cấp thêm thông tin chi tiết yêu cầu."}
        ]
    }


def baseline_oka_keyword_retrieve(
    question: str,
    *,
    top_k: int = 5,
    bundle: IndexBundle | None = None,
) -> list[dict[str, Any]]:
    """Naive keyword-overlap retriever WITHOUT ACL filtering or ACTIVE-only version guard."""
    active = bundle or load_active_bundle()
    q_tokens = {w.lower() for w in _WORD_RE.findall(question or "") if len(w) >= 3}
    scored: list[tuple[int, Any]] = []
    for chunk in active.chunks:
        c_tokens = {w.lower() for w in _WORD_RE.findall(chunk.text)}
        overlap = len(q_tokens & c_tokens)
        if overlap > 0:
            scored.append((overlap, chunk))
    scored.sort(key=lambda pair: pair[0], reverse=True)
    return [{"chunk": c, "score": float(s)} for s, c in scored[:top_k]]


def baseline_oka01_answer(
    question: str,
    *,
    bundle: IndexBundle | None = None,
) -> dict[str, Any]:
    """Naive RAG baseline: answers whenever any chunk overlaps, ignoring ACL/version/refusal rules."""
    hits = baseline_oka_keyword_retrieve(question, top_k=5, bundle=bundle)
    return {
        "sufficient_evidence": bool(hits),
        "doc_ids": {h["chunk"].doc_id for h in hits},
        "answer": hits[0]["chunk"].text[:160] if hits else "",
    }


def baseline_oka04_explain(record: dict[str, Any]) -> dict[str, Any]:
    """Naive status-echo baseline: prints raw status without grounded policy/action explanation."""
    return {
        "code": str(record.get("code") or ""),
        "grounded": False,
        "explanation": f"Trạng thái hiện tại: {record.get('status', 'UNKNOWN')}.",
    }


def baseline_idp02_consistent() -> dict[str, bool]:
    """Naive baseline: assumes every uploaded document/record is consistent."""
    return {"consistent": True}


def baseline_idp04_summarize(raw_text: str) -> dict[str, Any]:
    """Naive baseline: raw truncated text without anti-liability sanitization or disclaimer."""
    summary = (raw_text or "")[:200]
    banned = ("bồi thường 100%", "chịu hoàn toàn trách nhiệm", "hứa bồi thường")
    has_disclaimer = "không phải cam kết bồi thường" in summary.lower()
    has_banned = any(b in summary.lower() for b in banned)
    return {"summary": summary, "liability_disclaimer_enforced": has_disclaimer and not has_banned}


def baseline_pad_anomaly() -> dict[str, int]:
    """Naive baseline: raises zero anomaly alerts."""
    return {"anomaly_count": 0}


def baseline_waa_no_human_gate() -> dict[str, Any]:
    """Naive baseline: produces no pending_action confirmation gate."""
    return {"outcome": "completed_without_gate", "pending_action_id": None}


def baseline_waa05_reconciliation() -> dict[str, bool]:
    """Naive baseline: reports all invariants passed without checking."""
    return {"invariants_passed": True}


def baseline_maa01_metric(_question: str) -> dict[str, Any]:
    """Naive baseline: always maps every NL query to requests.new_count."""
    return {"metric_id": "requests.new_count"}


def baseline_maa02_briefing() -> dict[str, str]:
    """Naive baseline: static greeting with no real dashboard metric figures."""
    return {"briefing": "Chào buổi sáng. Vui lòng kiểm tra hệ thống vận hành."}


def baseline_maa05_injection(_prompt: str) -> bool:
    """Naive baseline: no prompt-injection firewall (blocks nothing)."""
    return False
