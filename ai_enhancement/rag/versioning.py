"""Policy version resolution (ACTIVE vs SUPERSEDED) adapted from Travel Agent (D-48)."""

from __future__ import annotations

import re
from collections import defaultdict
from datetime import date
from typing import Any

from ai_enhancement.rag.chunker import DocChunk


def _version_tuple(version: str) -> tuple[int, ...]:
    parts = re.findall(r"\d+", version)
    return tuple(int(p) for p in parts) if parts else (0,)


def review_policy_versions(
    chunks: list[DocChunk],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Separate resolved ACTIVE-vs-SUPERSEDED upgrades from genuine active conflicts."""
    groups: dict[tuple[str, str], list[DocChunk]] = defaultdict(list)
    for c in chunks:
        groups[(c.doc_id, c.section.split()[0] if c.section else c.section)].append(c)

    conflicts: list[dict[str, Any]] = []
    resolved: list[dict[str, Any]] = []

    for (doc_id, sec), items in groups.items():
        if len({c.version for c in items}) < 2:
            continue
        active = [c for c in items if c.status == "ACTIVE"]
        superseded = [c for c in items if c.status == "SUPERSEDED"]
        if len(active) == 1 and superseded:
            sel = active[0]
            try:
                eff = date.fromisoformat(sel.effective_date).isoformat()
            except ValueError:
                eff = sel.effective_date
            if all(_version_tuple(sel.version) > _version_tuple(s.version) for s in superseded):
                resolved.append(
                    {
                        "doc_id": doc_id,
                        "section": sec,
                        "active_version": sel.version,
                        "superseded_versions": [s.version for s in superseded],
                        "effective_date": eff,
                    }
                )
                continue
        conflicts.append(
            {
                "doc_id": doc_id,
                "section": sec,
                "versions": [c.version for c in items],
                "resolution": "needs_human",
            }
        )
    return conflicts, resolved
