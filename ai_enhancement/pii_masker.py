"""Local deterministic PII extractor & gateway masker (D-35, docs/12 §10, AINFR-08)."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field

_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_PHONE_RE = re.compile(r"(?<!\d)(?:\+?84|0)(?:[.\s-]?\d){8,11}(?!\d)")
_CITIZEN_ID_RE = re.compile(
    r"(?i)\b(?:cccd|cmnd|căn\s*cước(?:\s*công\s*dân)?|chứng\s*minh(?:\s*nhân\s*dân)?|mã\s*số\s*thuế|mst)\b"
    r"\s*(?:số)?\s*[:\-]?\s*(\d{9,13})\b"
    r"|(?<![A-Z0-9-])(\d{12})(?!\d)"
)
_API_KEY_RE = re.compile(r"AIza[0-9A-Za-z_-]{10,}")
_JWT_RE = re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b")

_LABELED_NAME_RE = re.compile(
    r"(?i)\b(?:tên\s*(?:khách|liên\s*hệ|người\s*(?:nhận|gửi))?|người\s*liên\s*hệ|công\s*ty|cty|anh|chị|ông|bà|khách\s*hàng)\b\s*[:\-]?\s*"
    r"([A-ZÀ-Ỹ][^\n,;|]{1,60}?)"
    r"(?=\s+(?:gửi|đặt|cần|muốn|hỏi|báo|đơn|chuyến|tại|ở|gọi|sđt|đt|cccd|cmnd|mst|\[ID_|\[PHONE_|\[EMAIL_|xe\b|nặng\b|ngày\b|"
    r"REQ|QTE|QUO|ORD|TRP|RNT|LOT|WDOC|ADJ|SUR|PAY|CUS|VEH|DRV)|[,;|\n]|$)"
)
_LABELED_ADDR_RE = re.compile(
    r"(?i)\b(?:địa\s*chỉ(?:\s*(?:giao|nhận|lấy)\s*hàng)?|giao\s*(?:tới|đến|về)|lấy\s*(?:tại|ở)|(?:địa\s*chỉ\s+)?kho\s*[:\-])\b\s*[:\-]?\s*"
    r"(?!\s*(?:REQ|QTE|QUO|ORD|TRP|RNT|LOT|WDOC|ADJ|SUR|PAY|CUS|VEH|DRV)\b)"
    r"([^\n;|]{4,100}?)(?=\s*(?:\.\s+|\.\s*$|[;|\n]|$|\s+(?:REQ|QTE|QUO|ORD|TRP|RNT|LOT|WDOC|ADJ|SUR|PAY|CUS|VEH|DRV|xe|nặng|ngày|liên\s*hệ|sđt|\d+\s*(?:kg|tấn|kiện|thùng|pallet))\b|[,]\s*(?:REQ|QTE|QUO|ORD|TRP|RNT|LOT|WDOC|ADJ|SUR|PAY|CUS|VEH|DRV|xe|nặng|ngày|\d+\s*(?:kg|tấn|kiện|thùng|pallet))\b))"
)
_BARE_STREET_RE = re.compile(
    r"(?i)\b\d{1,5}[A-Za-z]?(?:/\d{1,4})*\s+(?:đường|duong|phố|pho|lê|nguyễn|trần|phạm|hùng|cộng|võ|hoàng|hai|lý)[^\n;|]{4,80}?(?=\s*(?:\.\s+|\.\s*$|[;|\n]|$|\s+(?:REQ|QTE|QUO|ORD|TRP|RNT|LOT|WDOC|ADJ|SUR|PAY|CUS|VEH|DRV|xe|nặng|ngày|liên\s*hệ|sđt|\d+\s*(?:kg|tấn))\b|[,]\s*(?:REQ|QTE|QUO|ORD|TRP|RNT|LOT|WDOC|ADJ|SUR|PAY|CUS|VEH|DRV|xe|nặng|ngày|\d+\s*(?:kg|tấn))\b))"
)

# Conservative unlabelled Vietnamese full-name pattern (3-4 capitalized tokens starting with common surname;
# does NOT mask street names like "đường Nguyễn Trãi" because street masking runs before/avoids street prefixes).
# Known limitation (D-52): unlabelled lowercase or uncommon single-word names may not be caught by regex alone.
_UNLABELED_VN_NAME_RE = re.compile(
    r"(?<!đường\s)(?<!duong\s)(?<!phố\s)(?<!pho\s)"
    r"\b(?:Nguyễn|Trần|Lê|Phạm|Hoàng|Huỳnh|Phan|Vũ|Võ|Đặng|Bùi|Đỗ|Hồ|Ngô|Dương|Lý)"
    r"(?:\s+[A-ZÀ-Ỹ][a-zà-ỹ]{1,15}){2,3}\b"
)

# Identifiers preserved verbatim by AINFR-08 (both 6-digit Phase 1 fn_next_code format e.g. TRP-000003
# and legacy YYYY-NNNN synthetic format e.g. REQ-2026-0001).
_BIZ_CODE_RE = re.compile(
    r"\b(?:REQ|QTE|QUO|ORD|TRP|RNT|LOT|WDOC|ADJ|SUR|PAY|CUS|VEH|DRV)-(?:\d{4}-\d{3,6}|\d{5,8})\b"
)
_PLATE_RE = re.compile(r"\b\d{2}[A-Z]{1,2}[-\s.]?\d{3,5}(?:\.\d{2})?\b")


@dataclass
class MaskResult:
    """Masked text plus placeholder map & locally extracted identifiers (D-35)."""

    masked_text: str
    placeholders: dict[str, str] = field(default_factory=dict)
    extracted_codes: list[str] = field(default_factory=list)
    extracted_plates: list[str] = field(default_factory=list)
    extracted_phones: list[str] = field(default_factory=list)

    def unmask(self, text: str) -> str:
        """Restore masked placeholders locally when displaying back to authorized internal staff."""
        out = text
        for token, original in self.placeholders.items():
            out = out.replace(token, original)
        return out


def hash_identifier(value: str) -> str:
    """Stable SHA-256 hex digest used for trace references without storing raw PII."""
    return hashlib.sha256(value.strip().lower().encode("utf-8")).hexdigest()[:16]


def redact_secrets(text: str) -> str:
    """Strip any accidental API keys or JWT tokens before logging or persisting traces."""
    cleaned = _API_KEY_RE.sub("[REDACTED_KEY]", text)
    cleaned = _JWT_RE.sub("[REDACTED_JWT]", cleaned)
    return cleaned


# [CORE-PRIVACY / D-35, AINFR-08] Che PII cục bộ trước khi gửi dữ liệu ra LLM ngoài:
# Thay Email/SĐT/Tên/Địa chỉ (có biên từ \b tránh nhận nhầm 'danh sách'/'tài khoản') và
# che khóa bí mật AIza.../JWT, nhưng bảo toàn 100% mã nghiệp vụ 6 chữ số & biển số xe.
def mask_pii_for_llm(text: str) -> MaskResult:
    """Mask direct PII (emails, phones, names, addresses) while keeping codes/amounts/dates intact."""
    if not text:
        return MaskResult(masked_text="")

    safe = redact_secrets(text)
    codes = list(dict.fromkeys(_BIZ_CODE_RE.findall(safe)))
    plates = list(dict.fromkeys(_PLATE_RE.findall(safe)))
    phones: list[str] = []
    placeholders: dict[str, str] = {}

    def _sub_match(pattern: re.Pattern[str], tag: str, src: str, group_idx: int = 0) -> str:
        idx = 0

        def _repl(match: re.Match[str]) -> str:
            nonlocal idx
            raw_val = match.group(group_idx).strip()
            if not raw_val:
                return match.group(0)
            idx += 1
            token = f"[{tag}_{idx}]"
            placeholders[token] = raw_val
            if tag == "PHONE":
                phones.append(raw_val)
            if group_idx == 0:
                return token
            full = match.group(0)
            return full.replace(match.group(group_idx), token, 1)

        return pattern.sub(_repl, src)

    safe = _sub_match(_EMAIL_RE, "EMAIL", safe)
    # Mask explicit CCCD/CMND/MST numbers before generic phone regex so 079... 12-digit IDs become [ID_1]
    id_idx = 0

    def _repl_id(m: re.Match[str]) -> str:
        nonlocal id_idx
        val = (m.group(1) or m.group(2) or "").strip()
        if not val:
            return m.group(0)
        id_idx += 1
        token = f"[ID_{id_idx}]"
        placeholders[token] = val
        return m.group(0).replace(val, token, 1)

    safe = _CITIZEN_ID_RE.sub(_repl_id, safe)
    safe = _sub_match(_PHONE_RE, "PHONE", safe)
    safe = _sub_match(_LABELED_NAME_RE, "NAME", safe, group_idx=1)
    safe = _sub_match(_LABELED_ADDR_RE, "ADDR", safe, group_idx=1)
    safe = _sub_match(_BARE_STREET_RE, "ADDR_STREET", safe)
    safe = _sub_match(_UNLABELED_VN_NAME_RE, "NAME_UNLABELED", safe)

    return MaskResult(
        masked_text=safe,
        placeholders=placeholders,
        extracted_codes=codes,
        extracted_plates=plates,
        extracted_phones=phones,
    )
