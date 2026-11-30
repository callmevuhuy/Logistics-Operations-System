"""IDP-02 & IDP-04: Attachment inspection, consistency validation & factual anti-liability summary."""

from __future__ import annotations

import io
import re
import time
from typing import Any

from pypdf import PdfReader
from sqlalchemy.orm import Session

from ai_enhancement.intake.vn_nlp import (
    extract_quantities_with_units,
    extract_weight_kg,
    normalize_text,
)
from ai_enhancement.llm_client import LLMClient
from ai_enhancement.pii_masker import mask_pii_for_llm
from ai_enhancement.telemetry import record_ai_run


def extract_text_from_attachment_bytes(data: bytes, mime_type: str) -> str:
    """Safely extract readable text from PDF bytes (non-OCR fallback for JPG/PNG)."""
    if not data:
        return ""
    if mime_type == "application/pdf":
        try:
            reader = PdfReader(io.BytesIO(data))
            pages = [p.extract_text() or "" for p in reader.pages[:10]]
            return "\n".join(pages).strip()
        except Exception:
            # Plain/minimal PDF fallback search
            decoded = data.decode("latin-1", errors="ignore")
            literals = re.findall(r"\(([^()]{3,200})\)", decoded)
            return " ".join(literals).strip()
    if mime_type.startswith("text/"):
        return data.decode("utf-8", errors="ignore").strip()
    return ""


def check_document_consistency(
    *,
    entity_type: str,
    record: dict[str, Any],
    attachments: list[dict[str, Any]] | None = None,
    extracted_doc_text: str = "",
    session: Session | None = None,
    run_id: str | None = None,
    user_id: int | None = None,
) -> dict[str, Any]:
    """IDP-02: Verify mandatory document fields, attachments, and numerical tolerance vs snapshot."""
    started = time.perf_counter()
    att_list = attachments or []
    issues: list[dict[str, str]] = []
    e_type = entity_type.strip().upper()

    if e_type == "TRIP":
        status = str(record.get("status") or "")
        planned_w = float(record.get("planned_weight_kg") or 0)
        actual_w = (
            float(record.get("actual_weight_kg") or 0) if record.get("actual_weight_kg") else None
        )
        cap_w = (
            float(record.get("vehicle_capacity_kg") or 0)
            if record.get("vehicle_capacity_kg")
            else None
        )

        if actual_w is not None and cap_w is not None and actual_w > cap_w:
            issues.append(
                {
                    "code": "OVER_VEHICLE_CAPACITY",
                    "severity": "HIGH",
                    "detail": f"Trọng lượng thực tế {actual_w:g} kg vượt tải trọng xe {cap_w:g} kg (TRN-03).",
                }
            )
        if actual_w is not None and planned_w > 0 and abs(actual_w - planned_w) / planned_w > 0.25:
            issues.append(
                {
                    "code": "WEIGHT_VARIANCE_HIGH",
                    "severity": "MEDIUM",
                    "detail": f"Chênh lệch cân nặng thực tế ({actual_w:g} kg) vs dự kiến ({planned_w:g} kg) > 25%.",
                }
            )
        if status in {"DELIVERED", "COMPLETED"} and len(att_list) == 0:
            issues.append(
                {
                    "code": "MISSING_DELIVERY_EVIDENCE",
                    "severity": "HIGH",
                    "detail": "Chuyến đã DELIVERED/COMPLETED nhưng thiếu chứng từ đính kèm (TRN-04).",
                }
            )

    elif e_type == "RENTAL":
        reports = record.get("handover_reports") or []
        ho = next((r for r in reports if r.get("report_type") == "HANDOVER"), None)
        ret = next((r for r in reports if r.get("report_type") == "RETURN"), None)
        if ho and ret:
            ho_odo = float(ho.get("odometer_km") or 0)
            ret_odo = float(ret.get("odometer_km") or 0)
            if ret_odo < ho_odo:
                issues.append(
                    {
                        "code": "ODOMETER_REGRESSION",
                        "severity": "HIGH",
                        "detail": f"Công-tơ-mét trả xe ({ret_odo:g} km) nhỏ hơn lúc giao ({ho_odo:g} km) (RNT-04).",
                    }
                )
        if record.get("status") == "COMPLETED" and (ho is None or ret is None):
            issues.append(
                {
                    "code": "MISSING_HANDOVER_OR_RETURN_REPORT",
                    "severity": "HIGH",
                    "detail": "Hợp đồng thuê COMPLETED nhưng thiếu biên bản giao hoặc nhận xe.",
                }
            )

    elif e_type == "WAREHOUSE_DOC":
        lines = record.get("lines") or []
        if not lines:
            issues.append(
                {
                    "code": "EMPTY_DOCUMENT_LINES",
                    "severity": "HIGH",
                    "detail": "Phiếu kho không có dòng hàng hóa.",
                }
            )
        if extracted_doc_text:
            doc_qtys = extract_quantities_with_units(extracted_doc_text)
            if doc_qtys and lines:
                total_doc_qty = sum(int(q["qty"]) for q in doc_qtys)  # type: ignore[call-overload]
                total_sys_qty = sum(int(ln.get("quantity") or 0) for ln in lines)
                if total_doc_qty != total_sys_qty:
                    issues.append(
                        {
                            "code": "MANIFEST_QTY_MISMATCH",
                            "severity": "HIGH",
                            "detail": f"Tổng số lượng trên chứng từ đính kèm ({total_doc_qty}) khác số liệu phiếu ({total_sys_qty}).",
                        }
                    )

    elif e_type == "SURCHARGE":
        amt = int(record.get("amount") or 0)
        if amt <= 0:
            issues.append(
                {
                    "code": "INVALID_SURCHARGE_AMOUNT",
                    "severity": "HIGH",
                    "detail": "Số tiền phụ phí phải là số nguyên VNĐ > 0.",
                }
            )
        if len(att_list) == 0:
            issues.append(
                {
                    "code": "MISSING_SURCHARGE_EVIDENCE",
                    "severity": "HIGH",
                    "detail": "Đề xuất phụ phí bắt buộc có ít nhất 01 chứng từ giải trình (SAL-08).",
                }
            )

    # Generic check on extracted PDF text weight mismatch if provided
    if extracted_doc_text and e_type == "TRIP":
        doc_w, _ = extract_weight_kg(extracted_doc_text)
        sys_w = float(record.get("actual_weight_kg") or record.get("planned_weight_kg") or 0)
        if doc_w is not None and sys_w > 0 and abs(doc_w - sys_w) > 5.0:
            issues.append(
                {
                    "code": "PDF_WEIGHT_MISMATCH",
                    "severity": "MEDIUM",
                    "detail": f"Trọng lượng trong chứng từ PDF ({doc_w:g} kg) khác hệ thống ({sys_w:g} kg).",
                }
            )

    consistent = len([i for i in issues if i["severity"] == "HIGH"]) == 0
    if session is not None:
        record_ai_run(
            session,
            requirement_id="IDP-02",
            backend="rule",
            slot="doc.upload.extract",
            run_id=run_id,
            user_id=user_id,
            entity_type=e_type,
            entity_id=str(record.get("id", "")),
            masked_input=f"{e_type} atts={len(att_list)}",
            output_summary={"consistent": consistent, "issue_codes": [i["code"] for i in issues]},
            latency_ms=(time.perf_counter() - started) * 1000.0,
        )
    return {
        "entity_type": e_type,
        "consistent": consistent,
        "attachment_count": len(att_list),
        "issues": issues,
        "entry_source": "AI_ASSISTED",
    }


def summarize_document_or_incident(
    *,
    source_type: str,
    title: str,
    raw_text: str,
    metadata: dict[str, Any] | None = None,
    llm_client: LLMClient | None = None,
    session: Session | None = None,
    run_id: str | None = None,
    user_id: int | None = None,
) -> dict[str, Any]:
    """IDP-04: Factual Vietnamese summary with source snippets and zero liability admission."""
    started = time.perf_counter()
    llm = llm_client or LLMClient()
    meta = metadata or {}
    clean_text = " ".join(raw_text.split())
    sentences = [s.strip() for s in re.split(r"(?<=[.!?;])\s+", clean_text) if len(s.strip()) > 6]
    key_snippets = sentences[:3]

    # Strip any suggestive liability / blame admission phrases deterministically
    safe_bullets: list[str] = []
    for snip in key_snippets:
        norm = normalize_text(snip)
        if any(
            risk in norm
            for risk in ("cam ket boi thuong", "loi hoan toan thuoc ve chung toi", "mien cuoc 100")
        ):
            continue
        safe_bullets.append(snip)

    draft_lines = [f"Tóm tắt {source_type} ({title}):"]
    if meta.get("occurred_at"):
        draft_lines.append(f"- Thời điểm ghi nhận: {meta['occurred_at']}")
    if meta.get("status"):
        draft_lines.append(f"- Trạng thái hiện hành: {meta['status']}")
    for b in safe_bullets:
        draft_lines.append(f"- Sự kiện thực tế: {b}")
    draft_lines.append(
        "- Ghi chú tuân thủ: Bản tóm tắt chỉ phản ánh sự kiện đã ghi nhận; không thay thế kết luận hoặc phê duyệt bồi thường của MGR."
    )
    deterministic_draft = "\n".join(draft_lines)

    final_summary, call_meta = llm.synthesize_grounded_text(
        raw_question=clean_text,
        deterministic_draft=deterministic_draft,
        context_payload={"source_type": source_type, "title": title, "metadata": meta},
        allow_approval_claim=False,
    )

    if session is not None:
        record_ai_run(
            session,
            requirement_id="IDP-04",
            backend=call_meta.backend,
            model_name=call_meta.model,
            slot="doc.upload.extract",
            run_id=run_id,
            user_id=user_id,
            masked_input=mask_pii_for_llm(clean_text).masked_text,
            output_summary={"snippet_count": len(safe_bullets)},
            latency_ms=call_meta.latency_ms or (time.perf_counter() - started) * 1000.0,
            input_tokens=call_meta.input_tokens,
            output_tokens=call_meta.output_tokens,
            fallback_used=call_meta.fallback_used,
            fallback_reason=call_meta.fallback_reason,
        )

    return {
        "source_type": source_type,
        "title": title,
        "summary": final_summary,
        "source_snippets": safe_bullets,
        "liability_disclaimer_enforced": True,
        "llm_meta": call_meta.to_dict(),
    }
