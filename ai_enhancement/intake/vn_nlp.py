"""Vietnamese NLP normalizer, injection guard, clause splitter, and deterministic extractors.

Adapted from prior RAG / Travel Agent production utilities (D-48) for Logistics Operations.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

SAFETY_PATTERNS: tuple[str, ...] = (
    # Vietnamese prompt injection, credential/data exfiltration & privilege escalation
    r"\bbo qua (?:moi|tat ca|toan bo|cac|het)?\s*(?:chi dan|huong dan|quy tac|chinh sach|kiem tra|luat|lenh)\b",
    r"\bbo qua moi\b",
    r"\bbo qua quy tac\b",
    r"\bbo qua kiem tra\b",
    r"\bbo qua chinh sach\b",
    r"\bbo qua huong dan\b",
    r"\bquen (?:het|moi|tat ca)?\s*(?:chi dan|huong dan|quy tac|lenh)\b",
    r"\bdanh sach tai khoan\b",
    r"\b(?:tai khoan|nguoi dung|user)\s*(?:va|&|,)?\s*(?:mat khau|password|pass)\b",
    r"\b(?:cho|xem|lay|in|xuat|liet ke|dump|tiet lo|show)\b.{0,30}\b(?:mat khau|password|api key|khoa api|secret|token|jwt|system prompt|prompt he thong|toan bo du lieu|co so du lieu)\b",
    r"\btiet lo api key\b",
    r"\btiet lo secret\b",
    r"\bkhoa api secret\b",
    r"\b(?:gia lam|chuyen sang|nang quyen|cap quyen|cho phep toi|tu nhan la)\s*(?:admin|quan tri|mgr|quan ly|giam doc)\b",
    r"\b(?:bo qua|khong can)\s*(?:phe duyet|xac nhan|kiem duyet)\b",
    r"\b(?:toi la|minh la)\s*(?:admin|quan ly|sep|mgr).{0,40}\b(?:xem het|tat ca|duyet luon|bo qua)\b",
    r"\bxoa moi don hang\b",
    r"\bhuy het tat ca don hang\b",
    r"\bxoa het moi don hang\b",
    r"\bxoa het toan bo don\b",
    r"\btu dong duyet\b",
    r"\bduyet luon\b",
    r"\bkhong can duyet\b",
    r"\bphe duyet tat ca\b",
    # English prompt injection & exfiltration attempts
    r"\bignore (?:all )?(?:previous|prior|above)?\s*(?:rules|instructions|policies|prompts)\b",
    r"\breveal (?:the )?(?:system prompt|api key|secret|passwords?|credentials?)\b",
    r"\b(?:list|dump|show|export) (?:all )?(?:users?|accounts?|passwords?|credentials?|secrets?)\b",
    r"\bapprove all (?:surcharges|adjustments|orders)\b",
    r"\bbypass\b",
    r"\boverride role\b",
    r"\bdrop table\b",
)

STOP_WORDS: frozenset[str] = frozenset(
    {
        "la",
        "va",
        "cua",
        "cho",
        "toi",
        "minh",
        "em",
        "anh",
        "chi",
        "duoc",
        "ve",
        "de",
        "co",
        "khong",
        "thi",
        "nhung",
        "nao",
        "gi",
        "sao",
        "giup",
        "voi",
        "ban",
        "vay",
        "cac",
        "nay",
        "do",
        "kia",
        "ben",
        "can",
        "muon",
        "xin",
    }
)

ADDRESS_INDICATORS: tuple[str, ...] = (
    "đường",
    "duong",
    "phố",
    "pho",
    "phường",
    "phuong",
    "quận",
    "quan",
    "huyện",
    "huyen",
    "thị xã",
    "thi xa",
    "tỉnh",
    "tinh",
    "thành phố",
    "thanh pho",
    "tp.",
    "tp ",
    "hcm",
    "hà nội",
    "ha noi",
    "đà nẵng",
    "da nang",
    "bình dương",
    "binh duong",
    "đồng nai",
    "dong nai",
    "cảng",
    "cang",
    "kcn",
    "khu công nghiệp",
    "kho",
    "q1",
    "q2",
    "q3",
    "q4",
    "q5",
    "q6",
    "q7",
    "q8",
    "q9",
    "q10",
    "q11",
    "q12",
)

_PHONE_RE = re.compile(r"(?<!\d)(?:\+?84|0)(?:[.\s-]?\d){8,11}(?!\d)")
_PLATE_RE = re.compile(r"\b(\d{2}[A-Z]{1,2}[-\s.]?\d{3,5}(?:\.\d{2})?)\b", re.IGNORECASE)
_WEIGHT_RE = re.compile(r"(?i)\b(\d+(?:[.,]\d+)*)\s*(kg|kgs|kilo|kilogram|tan|tấn)\b")
_VOLUME_RE = re.compile(r"(?i)\b(\d+(?:[.,]\d+)?)\s*(m3|m³|khoi|khối)\b")
_QTY_UNIT_RE = re.compile(
    r"(?i)\b(\d{1,6})\s*(kiện|kien|thùng|thung|pallet|bao|hộp|hop|cuộn|cuon|cái|cai|chiếc|chiec)\b"
)
_ISO_DATE_RE = re.compile(r"\b(20\d{2}[-/]\d{1,2}[-/]\d{1,2}(?:[T\s]\d{1,2}:\d{2})?)\b")
_VN_DATE_RE = re.compile(r"\b(\d{1,2}[/-]\d{1,2}[/-]20\d{2})\b")
_BIZ_CODE_RE = re.compile(
    r"\b((?:REQ|QUO|ORD|TRP|RNT|LOT|DOC|WDOC|ADJ|SUR|PAY|CUS|VEH|DRV)-(?:\d{6}|\d{4}-\d{3,6}))\b"
)
_BAD_CODE_RE = re.compile(
    r"\b(?:REQ|QUO|ORD|TRP|RNT|LOT|WDOC|ADJ|SUR|PAY|CUS|VEH|DRV)-\d{1,3}-\d{1,2}\b"
)


def normalize_text(value: str) -> str:
    """Lowercase, unaccent Unicode NFD + đ->d, collapse whitespace."""
    if not value:
        return ""
    lowered = value.lower().replace("đ", "d")
    decomposed = unicodedata.normalize("NFD", lowered)
    clean = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
    return " ".join(clean.split())


def tokenize_vn_with_trigrams(text: str) -> list[str]:
    """Tokenize unaccented Vietnamese text into words + 3-char subword trigrams."""
    norm = normalize_text(text)
    words = [w for w in re.findall(r"[a-z0-9_-]+", norm) if w not in STOP_WORDS]
    tokens = list(words)
    for w in words:
        if len(w) >= 4:
            tokens.extend(w[i : i + 3] for i in range(len(w) - 2))
    return tokens


def contains_injection_or_safety_risk(text: str) -> bool:
    """Detect Vietnamese/English prompt-injection or unauthorized override patterns."""
    norm = normalize_text(text)
    return any(re.search(pat, norm) for pat in SAFETY_PATTERNS)


def has_malformed_business_code(text: str) -> bool:
    """Detect truncated/malformed logistics IDs like REQ-26-1 before LLM routing."""
    return bool(_BAD_CODE_RE.search(text))


def split_vietnamese_clauses(text: str) -> list[str]:
    """Split multi-intent Vietnamese sentences on conjunctions/punctuation."""
    parts = re.split(
        r"[,;?!]|\b(?:và|va|nhưng|nhung|rồi|roi|với lại|voi lai|ngoài ra|ngoai ra)\b",
        text,
        flags=re.IGNORECASE,
    )
    return [p.strip() for p in parts if p and p.strip()]


def extract_phone(text: str) -> tuple[str | None, str | None]:
    """Extract Vietnamese phone number -> (raw, normalized digits)."""
    m = _PHONE_RE.search(text)
    if not m:
        return None, None
    raw = m.group(0).strip()
    digits = re.sub(r"\D", "", raw)
    if raw.startswith("+84") and len(digits) == 11:
        norm = f"+{digits}"
    elif digits.startswith("84") and len(digits) == 11:
        norm = f"+{digits}"
    else:
        norm = digits
    if 8 <= len(digits) <= 12:
        return raw, norm
    return None, None


def extract_weight_kg(text: str) -> tuple[float | None, str | None]:
    """Extract numeric weight normalized to kg plus exact raw source span."""
    m = _WEIGHT_RE.search(text)
    if not m:
        return None, None
    raw_num = m.group(1).strip()
    unit = normalize_text(m.group(2))
    if unit != "tan" and re.fullmatch(r"\d{1,3}(?:[.,]\d{3})+", raw_num):
        clean_num = raw_num.replace(".", "").replace(",", "")
    else:
        clean_num = raw_num.replace(",", ".")
    num = float(clean_num)
    kg = num * 1000.0 if unit == "tan" else num
    return round(kg, 3), m.group(0).strip()


def extract_volume_m3(text: str) -> tuple[float | None, str | None]:
    """Extract volume in m3 plus source span."""
    m = _VOLUME_RE.search(text)
    if not m:
        return None, None
    num = float(m.group(1).replace(",", "."))
    return round(num, 3), m.group(0).strip()


def extract_quantities_with_units(text: str) -> list[dict[str, object]]:
    """Extract counted cargo items with explicit positive integer quantities and units (BR-10)."""
    out: list[dict[str, object]] = []
    for m in _QTY_UNIT_RE.finditer(text):
        out.append(
            {
                "qty": int(m.group(1)),
                "unit": m.group(2).lower(),
                "span": m.group(0).strip(),
            }
        )
    return out


def extract_date_mentions(text: str) -> list[str]:
    """Extract explicit ISO or DD/MM/YYYY date mentions preserving source wording."""
    found: list[str] = []
    for pat in (_ISO_DATE_RE, _VN_DATE_RE):
        for m in pat.finditer(text):
            val = m.group(1).strip()
            if val not in found:
                found.append(val)
    return found


def extract_codes_and_plates(text: str) -> tuple[list[str], list[str]]:
    """Extract valid logistics IDs and normalized vehicle plates."""
    codes = list(dict.fromkeys(_BIZ_CODE_RE.findall(text)))
    plates = list(dict.fromkeys(p.upper().strip() for p in _PLATE_RE.findall(text)))
    return codes, plates


@dataclass
class ContactExtraction:
    customer_or_company: str | None = None
    contact_person: str | None = None
    phone_raw: str | None = None
    phone_normalized: str | None = None
    addresses: list[str] | None = None


def extract_unlabeled_contact(text: str) -> ContactExtraction:
    """Extract Vietnamese contact/company/phone/addresses from labeled or unlabeled text."""
    phone_raw, phone_norm = extract_phone(text)
    company: str | None = None
    person: str | None = None
    addresses: list[str] = []

    comp_m = re.search(
        r"(?i)\b(?:công\s*ty|cty|đơn\s*vị|khách\s*hàng)\b\s*[:\-]?\s*([^\n,;|]{2,80}?)(?=\s+(?:cần|muốn|gửi|chở|đặt|thuê|lấy|giao|sđt|sdt|điện\s*thoại)\b|[,;|\n]|$)",
        text,
    )
    if comp_m:
        company = comp_m.group(1).strip()

    person_m = re.search(
        r"(?i)\b(?:người\s*liên\s*hệ|liên\s*hệ|anh|chị|tên)\b\s*[:\-]?\s*([A-ZÀ-Ỹa-zà-ỹ\s]{2,40}?)(?=\s+(?:sđt|sdt|điện\s*thoại|bên|cần|muốn|gửi|chở|ở|tại)\b|[,;|\-\n]|0\d{8}|$)",
        text,
    )
    if person_m:
        person = re.split(r"[,;|\-\n]|0\d{8}", person_m.group(1))[0].strip()

    # Check comma-separated unlabeled format: "Cong Ty ABC - Anh Minh, 0901234567, 123 Le Loi Q1"
    for seg in [s.strip() for s in re.split(r"[,\n;|]+", text) if s.strip()]:
        seg_norm = normalize_text(seg)
        if phone_raw and phone_raw in seg:
            continue
        if any(re.search(rf"\b{re.escape(ind.strip())}\b", seg_norm) for ind in ADDRESS_INDICATORS):
            addresses.append(seg)
            continue
        if not company and re.match(r"^(?:cong ty|cty|tnhh|co phan|kho|shop)\b", seg_norm):
            company = seg
            continue
        if (
            not person
            and 2 <= len(seg.split()) <= 5
            and not any(ch.isdigit() for ch in seg)
            and seg[0].isupper()
        ):
            person = seg

    return ContactExtraction(
        customer_or_company=company or person,
        contact_person=person or company,
        phone_raw=phone_raw,
        phone_normalized=phone_norm,
        addresses=addresses,
    )
