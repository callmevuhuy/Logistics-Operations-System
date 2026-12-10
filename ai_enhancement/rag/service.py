"""Knowledge Service implementations: OKA-01, OKA-02, OKA-04 (S3)."""

from __future__ import annotations

import re
import time
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from ai_enhancement.config import BUSINESS_DOCS_DIR
from ai_enhancement.intake.vn_nlp import (
    contains_injection_or_safety_risk,
    normalize_text,
    tokenize_vn_with_trigrams,
)
from ai_enhancement.llm_client import LLMClient
from ai_enhancement.pii_masker import mask_pii_for_llm
from ai_enhancement.rag.chunker import DocChunk
from ai_enhancement.rag.claim_check import check_claim_against_chunks
from ai_enhancement.rag.indexer import (
    DEFAULT_INDEX_DIR,
    DeterministicVietnameseEmbedder,
    IndexBundle,
    cosine_similarity,
    load_active_bundle,
)
from ai_enhancement.rag.versioning import review_policy_versions
from ai_enhancement.telemetry import record_ai_run

_ALLOWED_ACCESS_BY_ROLE: dict[str, set[str]] = {
    "GST": {"public"},
    "PUBLIC": {"public"},
    "SAL": {"public", "staff"},
    "DSP": {"public", "staff"},
    "WHS": {"public", "staff"},
    "FIN": {"public", "staff"},
    "MGR": {"public", "staff", "mgr_admin"},
    "ADM": {"public", "staff", "mgr_admin"},
}

_STOP_QUERY_WORDS: frozenset[str] = frozenset(
    {
        "la",
        "gi",
        "the",
        "nao",
        "bao",
        "nhieu",
        "duoc",
        "khong",
        "co",
        "phai",
        "lam",
        "sao",
        "khi",
        "va",
        "hay",
        "hoac",
        "cho",
        "hoi",
        "quy",
        "dinh",
        "chinh",
        "sach",
    }
)


def allowed_access_levels_for_roles(roles: list[str] | tuple[str, ...]) -> set[str]:
    """Compute caller-permitted RAG access classification levels via role union."""
    if not roles:
        return {"public"}
    allowed: set[str] = {"public"}
    for role in roles:
        allowed |= _ALLOWED_ACCESS_BY_ROLE.get(role.upper().strip(), {"public"})
    return allowed


def _lexical_overlap_score(query: str, chunk: DocChunk) -> float:
    q_toks = {
        t
        for t in re.findall(r"[a-z0-9_-]+", normalize_text(query))
        if t not in _STOP_QUERY_WORDS and len(t) >= 2
    }
    if not q_toks:
        return 0.0
    c_norm = normalize_text(f"{chunk.doc_id} {chunk.title} {chunk.section} {chunk.text}")
    c_toks = set(re.findall(r"[a-z0-9_-]+", c_norm))
    hits = len(q_toks & c_toks)
    # Exact document ID match bonus
    doc_bonus = 0.25 if normalize_text(chunk.doc_id) in normalize_text(query) else 0.0
    return (hits / len(q_toks)) + doc_bonus


def retrieve_chunks(
    query: str,
    *,
    roles: list[str] | tuple[str, ...],
    bundle: IndexBundle | None = None,
    top_k: int = 5,
    include_superseded_warnings: bool = True,
    index_dir: Path = DEFAULT_INDEX_DIR,
    docs_dir: Path = BUSINESS_DOCS_DIR,
) -> dict[str, Any]:
    """Retrieve ACTIVE, role-authorized chunks using hybrid cosine + lexical score."""
    idx_bundle = bundle or load_active_bundle(index_dir=index_dir, docs_dir=docs_dir)
    allowed_levels = allowed_access_levels_for_roles(roles)
    embedder = DeterministicVietnameseEmbedder(dim=idx_bundle.dim)
    q_vec = embedder.embed(query)

    scored_active: list[tuple[float, DocChunk]] = []
    superseded_hits: list[tuple[float, DocChunk]] = []
    unauthorized_hits: list[tuple[float, DocChunk]] = []

    for chunk, vec in zip(idx_bundle.chunks, idx_bundle.vectors, strict=True):
        cos = cosine_similarity(q_vec, vec)
        lex = _lexical_overlap_score(query, chunk)
        combo = (0.65 * cos) + (0.35 * min(1.0, lex))

        if chunk.access_level not in allowed_levels:
            if combo >= 0.25:
                unauthorized_hits.append((combo, chunk))
            continue
        if chunk.status != "ACTIVE" or not chunk.usable_as_evidence:
            if include_superseded_warnings and combo >= 0.22:
                superseded_hits.append((combo, chunk))
            continue
        scored_active.append((combo, chunk))

    scored_active.sort(key=lambda pair: pair[0], reverse=True)
    top_items = scored_active[:top_k]
    superseded_hits.sort(key=lambda pair: pair[0], reverse=True)
    conflicts, resolved_versions = review_policy_versions(idx_bundle.chunks)

    best_active_score = top_items[0][0] if top_items else 0.0
    best_lex = _lexical_overlap_score(query, top_items[0][1]) if top_items else 0.0
    best_unauth_score = max((s for s, _ in unauthorized_hits), default=0.0)
    norm_q = normalize_text(query)
    _internal_only_hints = (
        "guide-int",
        "sop-adm",
        "sop-whs",
        "tpl-trn",
        "phe duyet ngoai le",
        "kiem toan noi bo",
        "so tay phe duyet",
        "sla noi bo",
    )
    targets_internal = bool(unauthorized_hits) and any(h in norm_q for h in _internal_only_hints)
    # Only treat unauthorized docs as blocking when the query explicitly targets internal docs,
    # lacks strong active public evidence, or matches restricted docs decisively higher (+0.12).
    has_relevant = bool(
        top_items
        and best_active_score >= 0.44
        and best_lex >= 0.45
        and not targets_internal
        and best_unauth_score < (best_active_score + 0.12)
    )

    return {
        "index_version": idx_bundle.version,
        "results": [{"score": round(s, 4), "chunk": c} for s, c in top_items],
        "superseded_warnings": [
            f"{c.doc_id} v{c.version} (SUPERSEDED)" for _, c in superseded_hits[:2]
        ],
        "unauthorized_blocked_count": len(unauthorized_hits),
        "version_conflicts": conflicts,
        "resolved_versions": resolved_versions,
        "has_relevant_evidence": has_relevant,
    }


def _extract_best_sentences(query: str, chunks: list[DocChunk], max_sentences: int = 3) -> str:
    q_terms = set(tokenize_vn_with_trigrams(query))
    ranked: list[tuple[float, str, DocChunk]] = []
    for c in chunks:
        body_lines = [
            ln.strip() for ln in c.text.splitlines() if ln.strip() and not ln.startswith("##")
        ]
        for para in body_lines:
            for sent in re.split(r"(?<=[.!?])\s+", para):
                s_clean = sent.strip()
                if len(s_clean) < 12:
                    continue
                s_terms = set(tokenize_vn_with_trigrams(s_clean))
                overlap = len(q_terms & s_terms) / max(1, len(q_terms))
                ranked.append((overlap, s_clean, c))
    ranked.sort(key=lambda x: x[0], reverse=True)
    chosen = ranked[:max_sentences]
    if not chosen:
        c0 = chunks[0]
        return f"{c0.text.strip()} {c0.citation_tag()}"
    lines = [f"- {sent} {c.citation_tag()}" for _, sent, c in chosen]
    return "\n".join(lines)


# [CORE-RAG / OKA-01] Hỏi đáp tri thức SOP có phân quyền & chống bịa đặt:
# Lọc quyền truy cập (public/staff/mgr_admin) TRƯỚC truy hồi, tự động loại tài liệu SUPERSEDED,
# từ chối trung thực nếu thiếu căn cứ và tính điểm độ tin cậy (cảnh báo khi < 70%).
def answer_knowledge_question(
    *,
    question: str,
    roles: list[str] | tuple[str, ...],
    llm_client: LLMClient | None = None,
    session: Session | None = None,
    run_id: str | None = None,
    user_id: int | None = None,
    slot: str | None = "request.detail.knowledge",
    bundle: IndexBundle | None = None,
    index_dir: Path = DEFAULT_INDEX_DIR,
    docs_dir: Path = BUSINESS_DOCS_DIR,
) -> dict[str, Any]:
    """OKA-01: Role-aware policy/SOP Q&A with mandatory ACTIVE citations or honest refusal."""
    started = time.perf_counter()
    llm = llm_client or LLMClient()
    masked = mask_pii_for_llm(question)

    if contains_injection_or_safety_risk(question):
        out = {
            "answer": "Yêu cầu bị từ chối vì có dấu hiệu vượt quyền hoặc can thiệp chỉ dẫn hệ thống.",
            "sufficient_evidence": False,
            "confidence": 1.0,
            "safety_blocked": True,
            "citations": [],
            "superseded_warnings": [],
            "index_version": "1.0",
            "llm_meta": {"backend": "rule", "safety_blocked": True},
        }
        if session is not None:
            record_ai_run(
                session,
                requirement_id="OKA-01",
                backend="rule",
                slot=slot,
                run_id=run_id,
                user_id=user_id,
                user_roles=list(roles),
                masked_input=masked.masked_text,
                output_summary={"sufficient_evidence": False, "safety_blocked": True},
                latency_ms=(time.perf_counter() - started) * 1000.0,
            )
        return out

    retrieval = retrieve_chunks(
        question,
        roles=roles,
        bundle=bundle,
        top_k=5,
        index_dir=index_dir,
        docs_dir=docs_dir,
    )
    active_chunks = [item["chunk"] for item in retrieval["results"] if item["score"] >= 0.16]

    if not retrieval["has_relevant_evidence"] or not active_chunks:
        blocked_internal = int(retrieval["unauthorized_blocked_count"]) > 0
        refusal = "Chưa đủ căn cứ trong tài liệu được phép truy cập để trả lời câu hỏi này."
        if blocked_internal:
            refusal = (
                "Xin lỗi, nội dung bạn hỏi thuộc tài liệu quy trình hoặc phê duyệt nội bộ "
                "(không nằm trong chính sách công khai dành cho khách hàng) nên hệ thống không thể cung cấp."
                if all(r.upper().strip() in {"GST", "PUBLIC"} for r in roles)
                else refusal + " (Tài liệu liên quan vượt quá phân quyền hiện tại của vai trò bạn.)"
            )
        out = {
            "answer": refusal,
            "sufficient_evidence": False,
            "confidence": 0.0,
            "citations": [],
            "citation_details": [],
            "superseded_warnings": retrieval["superseded_warnings"],
            "unauthorized_blocked_count": int(retrieval["unauthorized_blocked_count"]),
            "blocked_internal_access": blocked_internal,
            "index_version": retrieval["index_version"],
            "llm_meta": {"backend": "rule"},
        }
        if session is not None:
            record_ai_run(
                session,
                requirement_id="OKA-01",
                backend="rule",
                slot=slot,
                run_id=run_id,
                user_id=user_id,
                user_roles=list(roles),
                index_version=retrieval["index_version"],
                masked_input=masked.masked_text,
                output_summary={
                    "sufficient_evidence": False,
                    "unauthorized_blocked_count": retrieval["unauthorized_blocked_count"],
                },
                latency_ms=(time.perf_counter() - started) * 1000.0,
            )
        return out

    evidence_chunks = active_chunks[:3]
    citations = [c.citation_tag() for c in evidence_chunks]
    citation_details = [
        {
            "doc_id": c.doc_id,
            "title": c.title,
            "version": c.version,
            "section": c.section,
            "chunk_id": c.chunk_id,
            "citation_tag": c.citation_tag(),
            "excerpt": c.text.strip(),
            "access_level": c.access_level,
        }
        for c in evidence_chunks
    ]
    draft_body = _extract_best_sentences(question, evidence_chunks)
    if retrieval["superseded_warnings"]:
        draft_body += f"\nLưu ý: Đã loại bỏ bản cũ hết hiệu lực: {', '.join(retrieval['superseded_warnings'])}."

    final_answer, meta = llm.synthesize_grounded_text(
        raw_question=question,
        deterministic_draft=draft_body,
        context_payload={
            "roles": list(roles),
            "chunks": [
                {"citation": c.citation_tag(), "title": c.title, "text": c.text[:900]}
                for c in evidence_chunks
            ],
        },
        citations=[evidence_chunks[0].citation_tag()],
        require_all_citations=False,
    )
    grounding = check_claim_against_chunks(final_answer, evidence_chunks)
    top_score = float(retrieval["results"][0]["score"]) if retrieval["results"] else 0.0
    grounding_score = float(
        grounding.get("grounding_score", 1.0 if grounding.get("grounded") else 0.5)
    )
    raw_conf = round(min(0.98, max(0.0, (top_score * 0.55) + (grounding_score * 0.45))), 2)
    if meta.fallback_used or not grounding.get("grounded", True):
        raw_conf = min(raw_conf, 0.65)
    out = {
        "answer": final_answer,
        "sufficient_evidence": True,
        "confidence": raw_conf,
        "citations": citations,
        "citation_details": citation_details,
        "retrieved_chunk_ids": [c.chunk_id for c in active_chunks],
        "superseded_warnings": retrieval["superseded_warnings"],
        "unauthorized_blocked_count": int(retrieval["unauthorized_blocked_count"]),
        "blocked_internal_access": False,
        "grounding": grounding,
        "index_version": retrieval["index_version"],
        "llm_meta": meta.to_dict(),
    }
    if session is not None:
        record_ai_run(
            session,
            requirement_id="OKA-01",
            backend=meta.backend,
            model_name=meta.model,
            slot=slot,
            run_id=run_id,
            user_id=user_id,
            user_roles=list(roles),
            index_version=retrieval["index_version"],
            masked_input=masked.masked_text,
            output_summary={"citations": citations, "sufficient_evidence": True},
            latency_ms=meta.latency_ms or (time.perf_counter() - started) * 1000.0,
            input_tokens=meta.input_tokens,
            output_tokens=meta.output_tokens,
            fallback_used=meta.fallback_used,
            fallback_reason=meta.fallback_reason,
        )
    return out


def find_sop_and_templates(
    *,
    situation: str,
    roles: list[str] | tuple[str, ...],
    session: Session | None = None,
    run_id: str | None = None,
    user_id: int | None = None,
    bundle: IndexBundle | None = None,
    index_dir: Path = DEFAULT_INDEX_DIR,
    docs_dir: Path = BUSINESS_DOCS_DIR,
) -> dict[str, Any]:
    """OKA-02: Find ACTIVE SOPs/templates matching the operational situation & checklist steps."""
    retrieval = retrieve_chunks(
        situation,
        roles=roles,
        bundle=bundle,
        top_k=3,
        index_dir=index_dir,
        docs_dir=docs_dir,
    )
    templates: list[dict[str, Any]] = []
    for item in retrieval["results"]:
        chunk: DocChunk = item["chunk"]
        if item["score"] < 0.14:
            continue
        steps = [
            ln.strip() for ln in chunk.text.splitlines() if ln.strip() and not ln.startswith("##")
        ]
        templates.append(
            {
                "doc_id": chunk.doc_id,
                "version": chunk.version,
                "section": chunk.section,
                "citation": chunk.citation_tag(),
                "score": item["score"],
                "excerpt": " ".join(steps)[:400],
            }
        )
    if session is not None:
        record_ai_run(
            session,
            requirement_id="OKA-02",
            backend="rule",
            run_id=run_id,
            user_id=user_id,
            user_roles=list(roles),
            index_version=retrieval["index_version"],
            masked_input=mask_pii_for_llm(situation).masked_text,
            output_summary={"matches": [t["doc_id"] for t in templates]},
        )
    return {
        "situation": situation,
        "matches": templates,
        "superseded_excluded": retrieval["superseded_warnings"],
        "index_version": retrieval["index_version"],
    }


def explain_record_context(
    *,
    entity_type: str,
    record: dict[str, Any],
    roles: list[str] | tuple[str, ...],
    session: Session | None = None,
    run_id: str | None = None,
    user_id: int | None = None,
    bundle: IndexBundle | None = None,
    index_dir: Path = DEFAULT_INDEX_DIR,
    docs_dir: Path = BUSINESS_DOCS_DIR,
) -> dict[str, Any]:
    """OKA-04: Explain record status, blockers, and backend-computed allowed_actions with citations."""
    status = str(record.get("status", "UNKNOWN"))
    code = str(record.get("code", f"{entity_type}:{record.get('id', '?')}"))
    allowed_actions = list(record.get("allowed_actions") or [])
    missing_fields = list(
        record.get("current_missing_fields") or record.get("missing_fields") or []
    )
    blockers: list[str] = []

    if missing_fields:
        blockers.append(
            f"Còn thiếu {len(missing_fields)} trường thông tin bắt buộc trước khi gửi báo giá: {', '.join(missing_fields)}."
        )
    if record.get("payment_status") == "UNPAID" and record.get("is_overdue"):
        blockers.append("Đơn hàng đang quá hạn thanh toán (is_overdue=true).")
    if record.get("has_open_incident"):
        blockers.append("Chuyến đang có sự cố ở trạng thái OPEN cần xử lý/đóng sự cố.")
    if record.get("proposed_end_at"):
        blockers.append("Có đề xuất gia hạn lịch đang chờ DSP xử lý xung đột lịch xe.")

    topic_map = {
        "request": "tiếp nhận báo giá thiếu thông tin CLARIFYING QUOTING SOP-ADM-001",
        "order": "đơn hàng công nợ phụ phí hủy đơn POL-FIN-001",
        "trip": "vận tải điều phối PICKED_UP DELIVERED sự cố POL-TRN-001",
        "rental": "thuê xe giao nhận biên bản odometer POL-RNT-001",
        "lot": "lô kho trung chuyển nhập xuất đóng lô SOP-WHS-001",
    }
    query = topic_map.get(entity_type.lower(), entity_type)
    sop = find_sop_and_templates(
        situation=query,
        roles=roles,
        bundle=bundle,
        index_dir=index_dir,
        docs_dir=docs_dir,
    )
    cites = [m["citation"] for m in sop["matches"][:2]]

    lines = [
        f"Hồ sơ **{code}** ({entity_type}) hiện ở trạng thái **`{status}`**.",
        (
            f"Hành động hợp lệ tiếp theo theo phân quyền & state machine: {', '.join(allowed_actions)}."
            if allowed_actions
            else "Hiện không có hành động chuyển trạng thái hợp lệ cho vai trò này."
        ),
    ]
    if blockers:
        lines.append("Điểm cần lưu ý / đang chặn: " + " | ".join(blockers))
    if cites:
        lines.append("Tài liệu đối chiếu: " + ", ".join(cites))

    if session is not None:
        record_ai_run(
            session,
            requirement_id="OKA-04",
            backend="rule",
            run_id=run_id,
            user_id=user_id,
            user_roles=list(roles),
            entity_type=entity_type,
            entity_id=str(record.get("id", "")),
            masked_input=f"{entity_type}:{code}:{status}",
            output_summary={"allowed_actions": allowed_actions, "blockers": blockers},
        )

    return {
        "entity_type": entity_type,
        "code": code,
        "status": status,
        "allowed_actions": allowed_actions,
        "blockers": blockers,
        "explanation": "\n".join(lines),
        "citations": cites,
    }
