"""OpenAPI schema conversion, JSON fence parsing, error sanitization & post-gen guard (D-49)."""

from __future__ import annotations

import json
import re
from typing import Any

from ai_enhancement.intake.vn_nlp import contains_injection_or_safety_risk
from ai_enhancement.pii_masker import redact_secrets

_CITATION_TOKEN_RE = re.compile(r"\[([A-Z0-9-]+(?:\s+§[^\s\],·]+)?[^\]]*)\]")
_APPROVAL_OR_LIABILITY_CLAIM_RE = re.compile(
    r"(?<!chưa\s)(?<!không\s)(?<!chờ\s)(?<!not\s)(?<!pending\s)"
    r"\b(?:đã\s+(?:được\s+)?phê\s+duyệt|tự\s+động\s+duyệt|"
    r"cam\s+kết\s+bồi\s+thường|chịu\s+hoàn\s+toàn\s+trách\s+nhiệm\s+pháp\s+lý|"
    r"miễn\s+cước\s+100%|approved\s+automatically|we\s+accept\s+full\s+legal\s+liability)\b",
    re.IGNORECASE,
)


def sanitize_error_reason(exc: Exception) -> str:
    """Produce concise error telemetry guaranteed free of AIza... keys or JWTs (D-49)."""
    msg = redact_secrets(str(exc))
    low = msg.lower()
    if "timeout" in low or "timed out" in low:
        return "timeout"
    if "429" in low or "quota" in low or "resource_exhausted" in low:
        return "rate_limited"
    code = getattr(exc, "code", None)
    status = getattr(exc, "status", None)
    detail = getattr(exc, "message", None) or msg
    detail = redact_secrets(str(detail or ""))
    if code or status:
        short = " ".join(detail.split())[:120]
        return f"{type(exc).__name__}({code or ''} {status or ''}: {short})".strip()
    return f"{type(exc).__name__}: {' '.join(msg.split())[:100]}" if msg else type(exc).__name__


def to_gemini_openapi_schema(raw: dict[str, Any]) -> dict[str, Any]:
    """Convert JSON Schema Draft 2020-12 to Gemini-compatible OpenAPI Schema dict (D-49 §2)."""
    schema_type = raw.get("type", "object")
    nullable = bool(raw.get("nullable"))
    if isinstance(schema_type, list):
        nullable = nullable or ("null" in schema_type)
        non_null = [t for t in schema_type if t != "null"]
        schema_type = non_null[0] if non_null else "string"

    out: dict[str, Any] = {"type": str(schema_type).upper()}
    if nullable:
        out["nullable"] = True
    if isinstance(raw.get("description"), str) and raw["description"]:
        out["description"] = raw["description"]
    if isinstance(raw.get("enum"), list) and raw["enum"]:
        out["enum"] = [str(v) for v in raw["enum"]]

    if out["type"] == "OBJECT":
        props = raw.get("properties")
        if isinstance(props, dict) and props:
            out["properties"] = {
                k: to_gemini_openapi_schema(v) for k, v in props.items() if isinstance(v, dict)
            }
        elif raw.get("additionalProperties") is True:
            out["properties"] = {"summary": {"type": "STRING"}}
        if isinstance(raw.get("required"), list) and isinstance(out.get("properties"), dict):
            req = [r for r in raw["required"] if r in out["properties"]]
            if req:
                out["required"] = req
    elif out["type"] == "ARRAY":
        items = raw.get("items")
        out["items"] = to_gemini_openapi_schema(
            items if isinstance(items, dict) else {"type": "string"}
        )
    return out


def strip_json_code_fence(raw_text: str) -> dict[str, Any] | list[Any] | None:
    """Safely parse JSON payload even if LLM wrapped it in Markdown ```json fences."""
    if not raw_text:
        return None
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(
            r"^```(?:json)?\s*|\s*```$",
            "",
            cleaned,
            flags=re.IGNORECASE | re.DOTALL,
        ).strip()
    start_obj, end_obj = cleaned.find("{"), cleaned.rfind("}")
    start_arr, end_arr = cleaned.find("["), cleaned.rfind("]")
    if start_obj != -1 and (start_arr == -1 or start_obj < start_arr) and end_obj > start_obj:
        cleaned = cleaned[start_obj : end_obj + 1]
    elif start_arr != -1 and end_arr > start_arr:
        cleaned = cleaned[start_arr : end_arr + 1]
    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError:
        return None
    if isinstance(parsed, (dict, list)):
        return parsed
    return None


def check_generated_response(
    generated_text: str,
    citations: list[str] | None = None,
    *,
    require_all_citations: bool = False,
    allow_approval_claim: bool = False,
) -> tuple[bool, str | None]:
    """Post-Generation Guard preventing fabricated approvals, liability claims, or missing cites."""
    if (
        not isinstance(generated_text, str)
        or not generated_text.strip()
        or len(generated_text) > 6000
    ):
        return False, "empty_or_oversized_response"
    if contains_injection_or_safety_risk(generated_text):
        return False, "unsafe_output_pattern"
    if not allow_approval_claim and _APPROVAL_OR_LIABILITY_CLAIM_RE.search(generated_text):
        return False, "unverified_approval_or_liability_claim"
    if citations:
        tags: list[str] = []
        for cit in citations:
            m = _CITATION_TOKEN_RE.search(cit)
            tag = m.group(1) if m else cit.strip("[]").split("·")[0].strip()
            if tag:
                tags.append(tag)
        if tags:
            if require_all_citations and not all(t in generated_text for t in tags):
                return False, "missing_required_citations"
            if not require_all_citations and not any(t in generated_text for t in tags):
                return False, "missing_any_citation"
    return True, None
