"""Intake NLP Services: SRI-01..SRI-05 (S4, D-17, D-35, D-40, D-48, AINFR-08)."""

from __future__ import annotations

import re
import time
from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session

from ai_enhancement.intake.vn_nlp import (
    contains_injection_or_safety_risk,
    extract_codes_and_plates,
    extract_date_mentions,
    extract_phone,
    extract_quantities_with_units,
    extract_unlabeled_contact,
    extract_volume_m3,
    extract_weight_kg,
    normalize_text,
    tokenize_vn_with_trigrams,
)
from ai_enhancement.llm_client import LLMClient
from ai_enhancement.pii_masker import hash_identifier, mask_pii_for_llm
from ai_enhancement.telemetry import record_ai_run

_PROTECTED_TOKEN_RE = re.compile(
    r"(?:"
    r"\b(?:REQ|QUO|ORD|TRP|RNT|LOT|DOC|WDOC|ADJ|SUR|PAY|CUS|VEH|DRV)-(?:\d{6}|\d{4}-\d{3,6})\b"
    r"|\b\d{2}[A-Z]{1,2}[-\s.]?\d{3,5}(?:\.\d{2})?\b"
    r"|(?<!\d)(?:\+?84|0)(?:[.\s-]?\d){8,11}(?!\d)"
    r"|\b20\d{2}[-/]\d{1,2}[-/]\d{1,2}(?:[T\s]\d{1,2}:\d{2})?\b"
    r"|\b\d{1,2}[/-]\d{1,2}[/-]20\d{2}\b"
    r"|\b\d+(?:[.,]\d+)*\s*(?:kg|kgs|tấn|tan|m3|m³|kiện|kien|thùng|thung|pallet|đồng|vnd|vnđ)\b"
    r")",
    re.IGNORECASE,
)

_ABBREV_MAP: tuple[tuple[str, str], ...] = (
    (r"\bko\b", "không"),
    (r"\bk\b", "không"),
    (r"\bdc\b", "được"),
    (r"\bđc\b", "được"),
    (r"\bsdt\b", "SĐT"),
    (r"\bsđt\b", "SĐT"),
    (r"\bcty\b", "Công ty"),
    (r"\bq\.?\s*(\d{1,2})\b", r"Quận \1"),
    (r"\btp\.?\s*hcm\b", "TP.HCM"),
    (r"\bhn\b", "Hà Nội"),
    (r"\bkcn\b", "Khu công nghiệp"),
)


def normalize_vietnamese_request(
    raw_text: str,
    *,
    session: Session | None = None,
    run_id: str | None = None,
    user_id: int | None = None,
) -> dict[str, Any]:
    """SRI-01: Normalize Vietnamese text while keeping 100% of IDs/plates/phones/quantities verbatim."""
    started = time.perf_counter()
    protected: dict[str, str] = {}

    def _stash(m: re.Match[str]) -> str:
        key = f"__PROT_{len(protected)}__"
        protected[key] = m.group(0)
        return key

    working = _PROTECTED_TOKEN_RE.sub(_stash, raw_text.strip())
    working = re.sub(r"[ \t]+", " ", working)
    working = re.sub(r"\s*([,;:])\s*", r"\1 ", working)

    changes: list[str] = []
    for pat, repl in _ABBREV_MAP:
        updated = re.sub(pat, repl, working, flags=re.IGNORECASE)
        if updated != working:
            changes.append(f"{pat}->{repl}")
            working = updated

    working = " ".join(working.split())
    for key, val in protected.items():
        working = working.replace(key, val)

    preserved_tokens = list(protected.values())
    warnings: list[str] = []
    if len(working) < 12:
        warnings.append("Văn bản quá ngắn, cần SAL xác nhận ngữ cảnh trước khi lưu.")

    result = {
        "original_text": raw_text,
        "normalized_text": working,
        "protected_tokens": preserved_tokens,
        "change_markers": changes,
        "warnings": warnings,
        "protected_integrity_ok": all(tok in working for tok in preserved_tokens),
    }
    if session is not None:
        record_ai_run(
            session,
            requirement_id="SRI-01",
            backend="rule",
            slot="request.detail.assist",
            run_id=run_id,
            user_id=user_id,
            masked_input=mask_pii_for_llm(raw_text).masked_text,
            output_summary={
                "change_count": len(changes),
                "integrity_ok": result["protected_integrity_ok"],
            },
            latency_ms=(time.perf_counter() - started) * 1000.0,
        )
    return result


def detect_duplicate_requests(
    *,
    incoming: dict[str, Any],
    candidates: list[dict[str, Any]],
    threshold: float = 0.45,
    top_k: int = 5,
    session: Session | None = None,
    run_id: str | None = None,
    user_id: int | None = None,
) -> dict[str, Any]:
    """SRI-02: Detect related/duplicate requests via phone hash, name, service type, and notes overlap."""
    inc_phone = (
        incoming.get("initial_phone_normalized")
        or extract_phone(str(incoming.get("phone") or incoming.get("notes") or ""))[1]
    )
    inc_name = normalize_text(
        str(incoming.get("customer_name") or incoming.get("initial_customer_name") or "")
    )
    inc_srv = str(incoming.get("service_type") or "").upper()
    inc_tokens = set(
        tokenize_vn_with_trigrams(
            f"{inc_name} {incoming.get('notes', '')} {incoming.get('pickup_location', '')} {incoming.get('delivery_location', '')}"
        )
    )
    inc_created = incoming.get("created_at")

    matches: list[dict[str, Any]] = []
    for cand in candidates:
        if incoming.get("id") and cand.get("id") == incoming.get("id"):
            continue
        score = 0.0
        reasons: list[str] = []
        cand_phone = (
            cand.get("initial_phone_normalized") or extract_phone(str(cand.get("phone") or ""))[1]
        )
        if inc_phone and cand_phone and hash_identifier(inc_phone) == hash_identifier(cand_phone):
            score += 0.45
            reasons.append("trùng_sđt_chuẩn_hóa")

        cand_name = normalize_text(
            str(cand.get("initial_customer_name") or cand.get("customer_name") or "")
        )
        if inc_name and cand_name:
            if inc_name == cand_name:
                score += 0.25
                reasons.append("trùng_tên_khách")
            else:
                n1 = set(inc_name.split())
                n2 = set(cand_name.split())
                if n1 and n2 and (len(n1 & n2) / max(len(n1), len(n2))) >= 0.6:
                    score += 0.15
                    reasons.append("tên_tương_đồng")

        cand_srv = str(cand.get("service_type") or "").upper()
        if inc_srv and cand_srv and inc_srv == cand_srv:
            score += 0.15
            reasons.append("cùng_loại_dịch_vụ")

        cand_tokens = set(
            tokenize_vn_with_trigrams(
                f"{cand_name} {cand.get('initial_notes', '')} {cand.get('notes', '')} {cand.get('pickup_location', '')}"
            )
        )
        if inc_tokens and cand_tokens:
            jaccard = len(inc_tokens & cand_tokens) / len(inc_tokens | cand_tokens)
            if jaccard >= 0.20:
                score += min(0.25, jaccard * 0.5)
                reasons.append(f"tương_đồng_nội_dung({jaccard:.2f})")

        # Boost close timestamp pairs within 7 days when timestamps supplied
        if isinstance(inc_created, str) and isinstance(cand.get("created_at"), str):
            try:
                d1 = datetime.fromisoformat(inc_created.replace("Z", "+00:00"))
                d2 = datetime.fromisoformat(str(cand["created_at"]).replace("Z", "+00:00"))
                if abs((d1 - d2).total_seconds()) <= 7 * 86400:
                    score += 0.05
            except ValueError:
                pass

        if score >= threshold:
            matches.append(
                {
                    "candidate_id": cand.get("id"),
                    "candidate_code": cand.get("code"),
                    "score": round(min(1.0, score), 3),
                    "reasons": reasons,
                    "requires_human_confirmation": True,
                }
            )

    matches.sort(key=lambda x: x["score"], reverse=True)
    top_matches = matches[:top_k]
    if session is not None:
        record_ai_run(
            session,
            requirement_id="SRI-02",
            backend="rule",
            slot="request.list.badges",
            run_id=run_id,
            user_id=user_id,
            masked_input=f"phone_hash={hash_identifier(inc_phone) if inc_phone else 'none'} srv={inc_srv}",
            output_summary={"duplicate_candidates": len(top_matches)},
        )
    return {
        "has_potential_duplicate": bool(top_matches),
        "candidates": top_matches,
        "note": "Chỉ cảnh báo SAL đối chiếu; không tự động gộp khách hàng hay đóng yêu cầu (SAL-01).",
    }


_CLASSIFY_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "service_type": {
            "type": "string",
            "enum": ["TRANSPORT", "RENTAL", "WAREHOUSE", "INSUFFICIENT_INFORMATION"],
        },
        "intent": {
            "type": "string",
            "enum": [
                "NEW_ORDER",
                "QUOTE_INQUIRY",
                "STATUS_CHECK",
                "COMPLAINT",
                "CHANGE_REQUEST",
                "POLICY_FAQ",
                "INSUFFICIENT_INFORMATION",
            ],
        },
        "priority": {"type": "string", "enum": ["URGENT", "HIGH", "NORMAL"]},
        "signals": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["service_type", "intent", "priority", "signals"],
}


def _rule_classify_request(text: str) -> dict[str, Any]:
    if contains_injection_or_safety_risk(text):
        return {
            "service_type": "INSUFFICIENT_INFORMATION",
            "intent": "INJECTION_BLOCKED",
            "priority": "NORMAL",
            "score": 1.0,
            "signals": ["safety_guard_blocked"],
            "d40_label_only_note": None,
        }

    norm = normalize_text(text)
    scores: dict[str, int] = {"TRANSPORT": 0, "RENTAL": 0, "WAREHOUSE": 0}

    trn_kw = (
        "van chuyen",
        "chuyen hang",
        "lay hang",
        "giao hang",
        "giao tre",
        "diem giao",
        "giao toi",
        "pickup",
        "cang",
        "boc xep",
        "xe cho",
        "tan",
        "kg",
    )
    rnt_kw = (
        "thue xe",
        "khong tai xe",
        "tu lai",
        "tu van hanh",
        "ban giao xe",
        "tra xe",
        "cho thue xe",
        "thue tai",
    )
    whs_kw = (
        "kho",
        "luu kho",
        "trung chuyen",
        "nhap kho",
        "xuat kho",
        "ton kho",
        "kien",
        "thung",
        "pallet",
        "luu tru",
    )

    def _has_kw(kw: str) -> bool:
        return bool(re.search(rf"\b{re.escape(kw)}\b", norm))

    for kw in trn_kw:
        if _has_kw(kw):
            scores["TRANSPORT"] += 1
    for kw in rnt_kw:
        if _has_kw(kw):
            scores["RENTAL"] += 2
    for kw in whs_kw:
        if _has_kw(kw):
            scores["WAREHOUSE"] += (
                2 if kw in {"luu kho", "nhap kho", "xuat kho", "trung chuyen", "pallet"} else 1
            )

    # Explicit compound transport phrases outweigh generic "kho A giao cang B"
    if (_has_kw("lay") or _has_kw("tu kho") or _has_kw("chuyen hang")) and (
        _has_kw("giao") or _has_kw("cang")
    ):
        scores["TRANSPORT"] += 3

    best_srv = max(scores, key=lambda k: scores[k])
    best_val = scores[best_srv]
    if best_val == 0:
        service_type = "INSUFFICIENT_INFORMATION"
    else:
        service_type = best_srv

    # Intent classification (including D-40 label-only COMPLAINT / CHANGE_REQUEST)
    d40_note: str | None = None
    if any(k in norm for k in ("khieu nai", "phien ha", "hu hong", "lam vo", "thai do", "den bu")):
        intent = "COMPLAINT"
        d40_note = "Nhãn tham khảo D-40: hệ thống Phase 1 chưa có quy trình khiếu nại tự động."
    elif any(
        k in norm
        for k in ("thay doi don", "doi lich", "doi diem giao", "sua don", "dieu chinh don")
    ):
        intent = "CHANGE_REQUEST"
        d40_note = "Nhãn tham khảo D-40: đề nghị sửa đơn xử lý thủ công bởi SAL/MGR."
    elif any(
        k in norm
        for k in ("tra cuu", "trang thai", "toi dau roi", "kiem tra don", "kiem tra yeu cau")
    ):
        intent = "STATUS_CHECK"
    elif any(
        k in norm for k in ("chinh sach", "quy dinh", "thu tuc", "hieu luc bao gia", "hoan tien")
    ):
        intent = "POLICY_FAQ"
    elif any(k in norm for k in ("bao gia", "gia bao nhieu", "chi phi", "cuoc phi")):
        intent = "QUOTE_INQUIRY"
    elif service_type != "INSUFFICIENT_INFORMATION":
        intent = "NEW_ORDER"
    else:
        intent = "INSUFFICIENT_INFORMATION"

    # Transparent rule-based priority
    signals: list[str] = []
    if any(
        k in norm
        for k in ("gap", "khan", "hom nay", "trong ngay", "ngay lap tuc", "hoa toc", "tre", "su co")
    ):
        priority = "URGENT"
        signals.append("từ_khóa_khẩn_cấp")
    elif any(k in norm for k in ("ngay mai", "tuan nay", "du an lon", "so luong lon")):
        priority = "HIGH"
        signals.append("mốc_thời_gian_gần_hoặc_lô_lớn")
    else:
        priority = "NORMAL"

    if best_val > 0:
        signals.append(f"service_score:{best_srv}={best_val}")

    return {
        "service_type": service_type,
        "intent": intent,
        "priority": priority,
        "score": round(min(1.0, 0.55 + 0.1 * best_val), 3) if best_val > 0 else 0.35,
        "signals": signals,
        "d40_label_only_note": d40_note,
    }


def classify_request_intent_priority(
    text: str,
    *,
    llm_client: LLMClient | None = None,
    session: Session | None = None,
    run_id: str | None = None,
    user_id: int | None = None,
) -> dict[str, Any]:
    """SRI-03: Classify service type, intent (incl. D-40 labels), and priority with rule fallback."""
    started = time.perf_counter()
    llm = llm_client or LLMClient()
    rule_res = _rule_classify_request(text)
    if rule_res["intent"] == "INJECTION_BLOCKED":
        if session is not None:
            record_ai_run(
                session,
                requirement_id="SRI-03",
                backend="rule",
                run_id=run_id,
                user_id=user_id,
                masked_input=mask_pii_for_llm(text).masked_text,
                output_summary={"intent": "INJECTION_BLOCKED"},
                latency_ms=(time.perf_counter() - started) * 1000.0,
            )
        return {**rule_res, "llm_meta": {"backend": "rule"}}

    needs_llm = rule_res["service_type"] == "INSUFFICIENT_INFORMATION"
    parsed, meta = llm.generate_structured_json(
        raw_user_text=text,
        prompt_builder=lambda masked: (
            "Phân loại yêu cầu logistics sau thành JSON gồm service_type (TRANSPORT/RENTAL/WAREHOUSE/INSUFFICIENT_INFORMATION), "
            "intent, priority (URGENT/HIGH/NORMAL), signals:\n"
            f"Nội dung đã che PII: {masked}"
        ),
        response_schema=_CLASSIFY_SCHEMA,
        rule_fallback_fn=lambda: rule_res,
        needs_llm=needs_llm,
    )
    merged = {**rule_res, **parsed}
    if meta.backend == "gemini" and not meta.fallback_used:
        if merged.get("service_type") != "INSUFFICIENT_INFORMATION":
            merged["score"] = max(float(merged.get("score") or 0.0), 0.82)
        else:
            merged["score"] = min(float(merged.get("score") or 0.35), 0.45)
    elif meta.fallback_used:
        merged["score"] = min(float(merged.get("score") or 0.5), 0.55)
    if merged.get("intent") in {"COMPLAINT", "CHANGE_REQUEST"} and not merged.get(
        "d40_label_only_note"
    ):
        merged["d40_label_only_note"] = "Nhãn tham khảo D-40; chưa có workflow tự động Phase 1."
    if session is not None:
        record_ai_run(
            session,
            requirement_id="SRI-03",
            backend=meta.backend,
            model_name=meta.model,
            slot="request.list.badges",
            run_id=run_id,
            user_id=user_id,
            masked_input=mask_pii_for_llm(text).masked_text,
            output_summary={"service_type": merged["service_type"], "priority": merged["priority"]},
            latency_ms=meta.latency_ms or (time.perf_counter() - started) * 1000.0,
            input_tokens=meta.input_tokens,
            output_tokens=meta.output_tokens,
            fallback_used=meta.fallback_used,
            fallback_reason=meta.fallback_reason,
        )
    return {**merged, "llm_meta": meta.to_dict()}


def extract_business_fields(
    raw_text: str,
    *,
    confidence_threshold: float = 0.75,
    session: Session | None = None,
    run_id: str | None = None,
    user_id: int | None = None,
) -> dict[str, Any]:
    """SRI-04: Extract structured fields locally with source spans & confidence gating."""
    started = time.perf_counter()
    if contains_injection_or_safety_risk(raw_text):
        return {
            "fields": [],
            "conflicts": ["safety_guard_blocked"],
            "blocked": True,
            "confidence_threshold": confidence_threshold,
            "requires_human_review": True,
        }
    fields: list[dict[str, Any]] = []
    conflicts: list[str] = []

    contact = extract_unlabeled_contact(raw_text)
    if contact.phone_normalized:
        fields.append(
            {
                "field": "phone",
                "value": contact.phone_normalized,
                "raw": contact.phone_raw,
                "source_span": contact.phone_raw,
                "confidence": 0.98,
                "state": "EXTRACTED",
            }
        )
    if contact.customer_or_company:
        fields.append(
            {
                "field": "customer_name",
                "value": contact.customer_or_company,
                "source_span": contact.customer_or_company,
                "confidence": 0.86,
                "state": "EXTRACTED",
            }
        )
    if contact.contact_person:
        fields.append(
            {
                "field": "contact_person",
                "value": contact.contact_person,
                "source_span": contact.contact_person,
                "confidence": 0.85,
                "state": "EXTRACTED",
            }
        )

    weight_kg, w_span = extract_weight_kg(raw_text)
    if weight_kg is not None:
        fields.append(
            {
                "field": "estimated_weight_kg",
                "value": weight_kg,
                "source_span": w_span,
                "confidence": 0.96,
                "state": "EXTRACTED",
            }
        )

    vol_m3, v_span = extract_volume_m3(raw_text)
    if vol_m3 is not None:
        fields.append(
            {
                "field": "volume_m3",
                "value": vol_m3,
                "source_span": v_span,
                "confidence": 0.94,
                "state": "EXTRACTED",
            }
        )

    qtys = extract_quantities_with_units(raw_text)
    if qtys:
        fields.append(
            {
                "field": "warehouse_lines",
                "value": qtys,
                "source_span": ", ".join(str(q["span"]) for q in qtys),
                "confidence": 0.95,
                "state": "EXTRACTED",
            }
        )

    dates = extract_date_mentions(raw_text)
    if dates:
        fields.append(
            {
                "field": "expected_dates",
                "value": dates,
                "source_span": ", ".join(dates),
                "confidence": 0.92,
                "state": "EXTRACTED",
            }
        )

    codes, plates = extract_codes_and_plates(raw_text)
    if plates:
        fields.append(
            {
                "field": "vehicle_plates",
                "value": plates,
                "source_span": ", ".join(plates),
                "confidence": 0.97,
                "state": "EXTRACTED",
            }
        )
    if codes:
        fields.append(
            {
                "field": "referenced_codes",
                "value": codes,
                "source_span": ", ".join(codes),
                "confidence": 0.99,
                "state": "EXTRACTED",
            }
        )

    # Pickup & delivery locations (Vietnamese route markers: lấy tại ... giao tới ...)
    pickup_m = re.search(
        r"(?i)(?:lấy\s*(?:tại|hàng\s*tại|ở)|từ)\s*[:\-]?\s*([^\n,;]{4,90}?)(?=\s*(?:giao|đến|tới|ngày|,|;|$))",
        raw_text,
    )
    if pickup_m:
        val = pickup_m.group(1).strip()
        fields.append(
            {
                "field": "pickup_location",
                "value": val,
                "source_span": pickup_m.group(0).strip(),
                "confidence": 0.84,
                "state": "EXTRACTED",
            }
        )
    deliv_m = re.search(
        r"(?i)(?:giao\s*(?:tới|đến|về|hàng\s*(?:tới|đến))|tới|đến)\s*[:\-]?\s*([^\n,;]{4,90}?)(?=\s*(?:ngày|trọng|nặng|,|;|$))",
        raw_text,
    )
    if deliv_m:
        val = deliv_m.group(1).strip()
        fields.append(
            {
                "field": "delivery_location",
                "value": val,
                "source_span": deliv_m.group(0).strip(),
                "confidence": 0.84,
                "state": "EXTRACTED",
            }
        )
    elif contact.addresses and not pickup_m:
        fields.append(
            {
                "field": "address_candidate",
                "value": contact.addresses[0],
                "source_span": contact.addresses[0],
                "confidence": 0.78,
                "state": "EXTRACTED",
            }
        )

    accepted_fields = [f for f in fields if float(f["confidence"]) >= confidence_threshold]
    suppressed = [f["field"] for f in fields if float(f["confidence"]) < confidence_threshold]

    # BR-02 single-service rule conflict check
    norm = normalize_text(raw_text)
    if "thue xe" in norm and ("nhap kho" in norm or "xuat kho" in norm):
        conflicts.append(
            "BR-02: Yêu cầu đề cập cả RENTAL và WAREHOUSE — mỗi yêu cầu chỉ chọn 01 dịch vụ."
        )

    if session is not None:
        record_ai_run(
            session,
            requirement_id="SRI-04",
            backend="rule",
            slot="request.detail.assist",
            run_id=run_id,
            user_id=user_id,
            masked_input=mask_pii_for_llm(raw_text).masked_text,
            output_summary={"extracted_fields": [f["field"] for f in accepted_fields]},
            latency_ms=(time.perf_counter() - started) * 1000.0,
        )

    return {
        "fields": accepted_fields,
        "suppressed_low_confidence": suppressed,
        "conflicts": conflicts,
        "entry_source": "AI_ASSISTED",
    }


_FIELD_QUESTION_TEMPLATES: dict[str, str] = {
    "transport.pickup_location": "Quý khách vui lòng cho biết **địa chỉ lấy hàng cụ thể** (kho hoặc điểm bốc hàng)?",
    "transport.delivery_location": "Quý khách vui lòng cung cấp **địa chỉ giao hàng cụ thể**?",
    "transport.cargo_description": "Quý khách cho biết **mô tả chi tiết loại hàng hóa** cần vận chuyển?",
    "transport.estimated_weight_kg": "Tổng **trọng lượng dự kiến (kg hoặc tấn)** của lô hàng là bao nhiêu?",
    "transport.expected_pickup_at": "Quý khách dự kiến **thời gian lấy hàng** vào ngày/giờ nào?",
    "rental.desired_vehicle_type_id": "Quý khách muốn thuê **loại xe tải nào**?",
    "rental.desired_capacity_kg": "Quý khách cần xe tải có **tải trọng tối thiểu (kg/tấn)** bao nhiêu?",
    "rental.expected_start_at": "Quý khách dự kiến **thời gian bắt đầu nhận xe** lúc nào?",
    "rental.expected_end_at": "Quý khách dự kiến **thời gian trả xe** khi nào?",
    "warehouse.cargo_summary": "Quý khách vui lòng mô tả **tóm tắt mặt hàng lưu kho trung chuyển**?",
    "warehouse.expected_inbound_at": "Quý khách dự kiến **ngày/giờ nhập kho** khi nào (bắt buộc theo D-41)?",
    "warehouse.lines": "Quý khách cho biết **danh sách dòng hàng, số lượng nguyên và đơn vị tính** (kiện/thùng/pallet)?",
}


def generate_clarification_plan(
    *,
    request_detail: dict[str, Any],
    missing_fields: list[str],
    session: Session | None = None,
    run_id: str | None = None,
    user_id: int | None = None,
) -> dict[str, Any]:
    """SRI-05: Build targeted clarifying questions for missing_fields only + SAL handoff summary."""
    questions: list[dict[str, str]] = []
    for mf in missing_fields:
        prompt = _FIELD_QUESTION_TEMPLATES.get(
            mf, f"Vui lòng bổ sung thông tin cho trường còn thiếu: **{mf}**."
        )
        questions.append({"field": mf, "question": prompt})

    code = str(request_detail.get("code") or f"REQ-{request_detail.get('id', '?')}")
    srv = str(request_detail.get("service_type") or "?")
    status = str(request_detail.get("status") or "?")
    summary_lines = [
        f"Tóm tắt tiếp nhận hồ sơ **{code}** ({srv}, trạng thái `{status}`):",
        f"- Liên hệ: {request_detail.get('initial_customer_name', '?')} — {request_detail.get('initial_contact_person', '?')}.",
        (
            f"- Còn thiếu {len(missing_fields)} mục bắt buộc trước khi gửi báo giá: {', '.join(missing_fields)}."
            if missing_fields
            else "- Hồ sơ đã đủ thông tin bắt buộc để lập và gửi báo giá."
        ),
        "- Lưu ý: Nháp câu hỏi do AI đề xuất; SAL kiểm tra và gửi/liên hệ khách hàng thủ công.",
    ]
    if session is not None:
        record_ai_run(
            session,
            requirement_id="SRI-05",
            backend="rule",
            slot="request.detail.assist",
            run_id=run_id,
            user_id=user_id,
            entity_type="service_request",
            entity_id=str(request_detail.get("id", "")),
            masked_input=f"req={code} missing={len(missing_fields)}",
            output_summary={"question_fields": [q["field"] for q in questions]},
        )
    return {
        "request_code": code,
        "missing_fields": list(missing_fields),
        "questions": questions,
        "handoff_summary": "\n".join(summary_lines),
        "auto_sent": False,
    }


_FLEXIBLE_NORMALIZE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "normalized_vietnamese": {"type": "string"},
        "intent": {"type": "string"},
        "service_type": {"type": "string"},
        "cargo_description": {"type": "string"},
        "pickup_location": {"type": "string"},
        "delivery_location": {"type": "string"},
        "ambiguous_keywords": {"type": "array", "items": {"type": "string"}},
        "data_risk_warnings": {"type": "array", "items": {"type": "string"}},
        "suggested_customer_reply": {"type": "string"},
    },
    "required": [
        "normalized_vietnamese",
        "intent",
        "service_type",
        "ambiguous_keywords",
        "data_risk_warnings",
        "suggested_customer_reply",
    ],
}

_REQUIRED_FIELDS_BY_SERVICE: dict[str, tuple[str, ...]] = {
    "TRANSPORT": (
        "customer_name",
        "contact_person",
        "phone",
        "pickup_location",
        "delivery_location",
        "cargo_description",
        "estimated_weight_kg",
        "expected_dates",
    ),
    "RENTAL": (
        "customer_name",
        "contact_person",
        "phone",
        "estimated_weight_kg",
        "expected_dates",
    ),
    "WAREHOUSE": (
        "customer_name",
        "contact_person",
        "phone",
        "cargo_description",
        "warehouse_lines",
        "expected_dates",
    ),
}


def analyze_customer_message_flexible(
    raw_text: str,
    *,
    llm_client: LLMClient | None = None,
    session: Session | None = None,
    run_id: str | None = None,
    user_id: int | None = None,
) -> dict[str, Any]:
    """Flexible SRI pipeline combining deterministic PII/NLP + optional Gemini normalization."""
    started = time.perf_counter()
    llm = llm_client or LLMClient()
    masked = mask_pii_for_llm(raw_text)

    if contains_injection_or_safety_risk(raw_text):
        out: dict[str, Any] = {
            "blocked_injection": True,
            "safety_reason": "Phát hiện dấu hiệu prompt injection, trích xuất dữ liệu trái phép hoặc vượt quyền.",
            "masked_input": masked.masked_text,
            "normalized_text": "",
            "intent": "INJECTION_BLOCKED",
            "service_type": "INSUFFICIENT_INFORMATION",
            "priority": "NORMAL",
            "fields": [],
            "missing_fields": [],
            "ambiguous_keywords": [],
            "data_risk_warnings": [
                "Tường lửa an toàn đã chặn tin nhắn chứa chỉ dẫn vượt quyền / trích xuất dữ liệu."
            ],
            "suggested_questions": [],
            "suggested_customer_reply": (
                "Xin lỗi, hệ thống không thể xử lý yêu cầu vượt phạm vi nghiệp vụ hoặc "
                "trích xuất dữ liệu nội bộ. Quý khách vui lòng mô tả nhu cầu vận chuyển/thuê xe/kho cụ thể."
            ),
            "next_steps": [
                "Không tạo bản nháp từ tin nhắn vi phạm an toàn.",
                "Nhân viên kiểm tra lại nguồn gửi nếu cần.",
            ],
            "confidence": 1.0,
            "low_confidence_warning": False,
            "llm_meta": {"backend": "rule", "safety_blocked": True},
        }
        if session is not None:
            record_ai_run(
                session,
                requirement_id="SRI-01",
                backend="rule",
                slot="request.detail.assist",
                run_id=run_id,
                user_id=user_id,
                masked_input=masked.masked_text,
                output_summary={"blocked_injection": True},
                latency_ms=(time.perf_counter() - started) * 1000.0,
            )
        return out

    norm_res = normalize_vietnamese_request(
        raw_text, session=session, run_id=run_id, user_id=user_id
    )
    cls_res = classify_request_intent_priority(
        norm_res["normalized_text"],
        llm_client=llm,
        session=session,
        run_id=run_id,
        user_id=user_id,
    )
    ext_res = extract_business_fields(
        norm_res["normalized_text"], session=session, run_id=run_id, user_id=user_id
    )

    # Flexible LLM assist ONLY for messy normalization / cargo summary / phrasing, keeping numbers/IDs grounded
    norm_text = str(norm_res["normalized_text"])
    fields_by_name: dict[str, dict[str, Any]] = {
        str(f["field"]): dict(f) for f in ext_res.get("fields", [])
    }

    ambiguous_keywords: list[str] = []
    if any(
        w in normalize_text(raw_text) for w in ("khoang", "tam", "du kien", "co le", "tuy", "chac")
    ):
        ambiguous_keywords.append("Số lượng/thời gian còn mang tính ước lượng ('khoảng/tầm/có lẽ')")
    if "hàng hóa" in raw_text.lower() or "đồ đạc" in raw_text.lower():
        ambiguous_keywords.append("Mô tả hàng hóa chung chung — cần hỏi quy cách/tính chất dễ vỡ")

    def _rule_flex() -> dict[str, Any]:
        return {
            "normalized_vietnamese": norm_text,
            "intent": cls_res["intent"],
            "service_type": cls_res["service_type"],
            "cargo_description": "",
            "pickup_location": str(fields_by_name.get("pickup_location", {}).get("value") or ""),
            "delivery_location": str(
                fields_by_name.get("delivery_location", {}).get("value") or ""
            ),
            "ambiguous_keywords": ambiguous_keywords,
            "data_risk_warnings": [],
            "suggested_customer_reply": "",
        }

    flex_parsed, meta = llm.generate_structured_json(
        raw_user_text=norm_text,
        prompt_builder=lambda masked_msg: (
            "Chuẩn hóa câu tiếng Việt sang văn phong lịch sự, giữ nguyên 100% biển số xe, số lượng, mã đơn, "
            "[PHONE_*], [NAME_*]. Không tự bịa thông tin không có trong câu gốc:\n"
            f"{masked_msg}"
        ),
        response_schema=_FLEXIBLE_NORMALIZE_SCHEMA,
        rule_fallback_fn=_rule_flex,
        needs_llm=True,
    )

    candidate_norm = str(flex_parsed.get("normalized_vietnamese") or "").strip()
    protected_tokens = [str(t) for t in norm_res.get("protected_tokens", [])]
    if (
        candidate_norm
        and len(candidate_norm) >= 10
        and all(tok in candidate_norm for tok in protected_tokens if not tok.startswith("0"))
    ):
        norm_text = candidate_norm

    # Extract cargo description deterministically or from verified substring
    if "cargo_description" not in fields_by_name:
        cargo_m = re.search(
            r"(?i)(?:chở|gửi|vận\s*chuyển|lưu\s*kho)\s*(?:gấp|ngay)?\s*(?:\d+(?:[.,]\d+)?\s*(?:kg|tấn|kiện|thùng|pallet)\s*)?([^\n,;]{3,80}?)(?=\s+(?:từ|lấy|giao|tới|đến|vào|ngày|xe|liên\s*hệ|sđt)|[,;]|$)",
            norm_res["normalized_text"],
        )
        if cargo_m:
            c_val = cargo_m.group(1).strip()
            if len(c_val) >= 3:
                fields_by_name["cargo_description"] = {
                    "field": "cargo_description",
                    "value": c_val,
                    "source_span": cargo_m.group(0).strip(),
                    "confidence": 0.84,
                    "state": "EXTRACTED",
                }
        else:
            llm_cargo = str(flex_parsed.get("cargo_description") or "").strip()
            if llm_cargo and normalize_text(llm_cargo) in normalize_text(raw_text):
                fields_by_name["cargo_description"] = {
                    "field": "cargo_description",
                    "value": llm_cargo,
                    "source_span": llm_cargo,
                    "confidence": 0.80,
                    "state": "EXTRACTED",
                }

    service_type = str(cls_res["service_type"])
    expected_req_fields = _REQUIRED_FIELDS_BY_SERVICE.get(
        service_type, _REQUIRED_FIELDS_BY_SERVICE["TRANSPORT"]
    )
    missing_fields = [f for f in expected_req_fields if f not in fields_by_name]

    risk_warnings: list[str] = list(ext_res.get("conflicts", []))
    for w in flex_parsed.get("data_risk_warnings") or []:
        if str(w).strip() and str(w).strip() not in risk_warnings:
            risk_warnings.append(str(w).strip())
    if missing_fields:
        risk_warnings.append(
            f"Thiếu {len(missing_fields)} thông tin quan trọng trước khi báo giá: {', '.join(missing_fields)}."
        )
    if ambiguous_keywords:
        risk_warnings.extend(ambiguous_keywords)

    clar_questions = [
        {
            "field": mf,
            "question": _FIELD_QUESTION_TEMPLATES.get(
                f"transport.{mf}",
                _FIELD_QUESTION_TEMPLATES.get(
                    f"warehouse.{mf}",
                    f"Quý khách vui lòng bổ sung rõ thông tin: **{mf}**.",
                ),
            ),
        }
        for mf in missing_fields
    ]

    llm_reply = str(flex_parsed.get("suggested_customer_reply") or "").strip()
    if not llm_reply:
        if missing_fields:
            missing_human = ", ".join(missing_fields[:4])
            llm_reply = (
                "Kính chào Quý khách, cảm ơn Quý khách đã liên hệ dịch vụ vận tải và kho vận của chúng tôi. "
                f"Chúng tôi đã tiếp nhận thông tin ban đầu và kính nhờ Quý khách bổ sung thêm ({missing_human}) "
                "để bộ phận Kinh doanh nhanh chóng lập báo giá VND chính xác nhất. "
                "Rất mong nhận được phản hồi từ Quý khách. Trân trọng."
            )
        else:
            llm_reply = (
                "Kính chào Quý khách, chúng tôi đã tiếp nhận đầy đủ thông tin yêu cầu dịch vụ của Quý khách. "
                "Bộ phận Kinh doanh đang đối chiếu lịch xe/kho và sẽ gửi báo giá chính thức sớm nhất tới Quý khách. "
                "Quý khách vui lòng chờ phản hồi từ công ty. Trân trọng."
            )

    ext_list = list(fields_by_name.values())
    cls_score = float(cls_res.get("score") or 0.35)
    coverage = len([f for f in expected_req_fields if f in fields_by_name]) / max(
        1, len(expected_req_fields)
    )
    confidence = round(min(0.97, max(0.25, 0.5 * cls_score + 0.5 * coverage)), 2)
    if service_type == "INSUFFICIENT_INFORMATION" or len(ext_list) <= 1:
        confidence = min(confidence, 0.55)

    next_steps = [
        "1. Nhân viên Sales rà soát lại các trường đã bóc tách & cảnh báo rủi ro.",
        (
            "2. Liên hệ khách hàng hỏi bổ sung các trường còn thiếu trước khi gửi báo giá."
            if missing_fields
            else "2. Tạo bản nháp Yêu cầu dịch vụ (REQ) để chuẩn bị lập Báo giá (QUO)."
        ),
    ]

    return {
        "blocked_injection": False,
        "masked_input": masked.masked_text,
        "normalized_text": norm_text,
        "intent": cls_res["intent"],
        "service_type": service_type,
        "priority": cls_res["priority"],
        "fields": ext_list,
        "missing_fields": missing_fields,
        "ambiguous_keywords": list(dict.fromkeys(ambiguous_keywords)),
        "data_risk_warnings": risk_warnings,
        "suggested_questions": clar_questions,
        "suggested_customer_reply": llm_reply,
        "next_steps": next_steps,
        "confidence": confidence,
        "low_confidence_warning": confidence < 0.70,
        "protected_tokens": protected_tokens,
        "llm_meta": meta.to_dict(),
    }
