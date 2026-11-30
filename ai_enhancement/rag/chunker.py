"""Deterministic Markdown chunker preserving doc_id, version, status, access_level, and H2 section."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any


@dataclass
class DocChunk:
    """Single structural section chunk from a single Business_Document version."""

    chunk_id: str
    doc_id: str
    title: str
    version: str
    status: str  # ACTIVE | SUPERSEDED
    effective_date: str
    access_level: str  # public | staff | mgr_admin
    module: str
    section: str
    text: str
    char_offset: int
    usable_as_evidence: bool

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def citation_tag(self) -> str:
        """Canonical business citation tag required by AGENTS_STAGE2 §3."""
        sec_code = self.section.split()[0] if self.section else "§0"
        return f"[{self.doc_id} §{sec_code} v{self.version} · {self.chunk_id}]"


def _parse_frontmatter(raw: str) -> tuple[dict[str, Any], str]:
    match = re.match(r"^---\s*\n(.*?)\n---\s*\n(.*)$", raw, flags=re.DOTALL)
    if not match:
        raise ValueError("Document missing YAML frontmatter header.")
    header_raw, body = match.group(1), match.group(2)
    meta: dict[str, Any] = {}
    for line in header_raw.splitlines():
        clean = line.strip()
        if not clean or clean.startswith("#") or ":" not in clean:
            continue
        k, v = clean.split(":", 1)
        val = v.strip().strip('"').strip("'")
        if val.lower() == "true":
            meta[k.strip()] = True
        elif val.lower() == "false":
            meta[k.strip()] = False
        else:
            meta[k.strip()] = val
    return meta, body


def chunk_markdown_document(path: Path) -> list[DocChunk]:
    """Chunk one Markdown document on H2 (`## `) boundaries without mixing versions/docs."""
    raw = path.read_text(encoding="utf-8")
    meta, body = _parse_frontmatter(raw)
    doc_id = str(meta["doc_id"])
    version = str(meta["version"])
    status = str(meta.get("status", "ACTIVE")).upper()
    usable = bool(meta.get("usable_as_evidence", status == "ACTIVE"))

    h2_matches = list(re.finditer(r"(?m)^##\s+(.+)$", body))
    chunks: list[DocChunk] = []
    if not h2_matches:
        chunks.append(
            DocChunk(
                chunk_id=f"{doc_id}-v{version}#c01",
                doc_id=doc_id,
                title=str(meta.get("title", doc_id)),
                version=version,
                status=status,
                effective_date=str(meta.get("effective_date", "2026-01-01")),
                access_level=str(meta.get("access_level", "staff")),
                module=str(meta.get("module", "general")),
                section="General",
                text=body.strip(),
                char_offset=0,
                usable_as_evidence=usable,
            )
        )
        return chunks

    for idx, m in enumerate(h2_matches):
        sec_title = m.group(1).strip()
        start = m.start()
        end = h2_matches[idx + 1].start() if idx + 1 < len(h2_matches) else len(body)
        sec_text = body[start:end].strip()
        chunks.append(
            DocChunk(
                chunk_id=f"{doc_id}-v{version}#c{idx + 1:02d}",
                doc_id=doc_id,
                title=str(meta.get("title", doc_id)),
                version=version,
                status=status,
                effective_date=str(meta.get("effective_date", "2026-01-01")),
                access_level=str(meta.get("access_level", "staff")),
                module=str(meta.get("module", "general")),
                section=sec_title,
                text=sec_text,
                char_offset=start,
                usable_as_evidence=usable,
            )
        )
    return chunks


def load_business_corpus(docs_dir: Path) -> list[DocChunk]:
    """Deterministically load and chunk all Markdown files in docs_dir."""
    all_chunks: list[DocChunk] = []
    for path in sorted(docs_dir.glob("*.md")):
        all_chunks.extend(chunk_markdown_document(path))
    return all_chunks
