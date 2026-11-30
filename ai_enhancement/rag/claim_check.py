"""Vietnamese + English claim-to-evidence grounding verification (D-48, OKA-01)."""

from __future__ import annotations

import re
from typing import Any

from ai_enhancement.intake.vn_nlp import tokenize_vn_with_trigrams
from ai_enhancement.rag.chunker import DocChunk

_NEGATION_TOKENS: frozenset[str] = frozenset(
    {
        "khong",
        "chua",
        "cam",
        "nghiem",
        "khong duoc",
        "khong the",
        "not",
        "never",
        "no",
        "cannot",
    }
)


def _content_words(text: str) -> set[str]:
    return {
        t for t in tokenize_vn_with_trigrams(text) if len(t) >= 3 or any(c.isdigit() for c in t)
    }


def check_claim_against_chunks(claim: str, chunks: list[DocChunk]) -> dict[str, Any]:
    """Verify key claim terms and polarity appear in at least one ACTIVE usable evidence chunk."""
    claim_terms = _content_words(claim)
    if not claim_terms:
        return {"grounded": False, "citations": [], "overlap_ratio": 0.0}

    claim_has_neg = bool(claim_terms & _NEGATION_TOKENS)
    best_ratio = 0.0
    citations: list[str] = []

    for chunk in chunks:
        if not chunk.usable_as_evidence or chunk.status != "ACTIVE":
            continue
        for sentence in re.split(r"(?<=[.!?;])\s+", chunk.text):
            sent_terms = _content_words(sentence)
            if not sent_terms:
                continue
            sent_has_neg = bool(sent_terms & _NEGATION_TOKENS)
            overlap = len(claim_terms & sent_terms) / len(claim_terms)
            if overlap > best_ratio:
                best_ratio = overlap
            if overlap >= 0.45 and claim_has_neg == sent_has_neg:
                citations.append(chunk.citation_tag())
                break

    return {
        "grounded": bool(citations),
        "citations": list(dict.fromkeys(citations)),
        "overlap_ratio": round(best_ratio, 3),
    }
