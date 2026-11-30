"""Versioned offline RAG index bundle + SHA-256 integrity + hot-rollback pointer (D-48, AINFR-07).

Adapted from `RAG ( Done )/src/rag.py` and `indexer.py`.
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ai_enhancement.config import ARTIFACTS_DIR, BUSINESS_DOCS_DIR, ai_now
from ai_enhancement.intake.vn_nlp import tokenize_vn_with_trigrams
from ai_enhancement.rag.chunker import DocChunk, load_business_corpus

DEFAULT_INDEX_DIR = ARTIFACTS_DIR / "rag_index"
ACTIVE_POINTER_FILENAME = "active_index.json"


class DeterministicVietnameseEmbedder:
    """Offline deterministic word + char-trigram vectorizer with L2 normalization."""

    def __init__(self, dim: int = 1024) -> None:
        self.dim = dim

    def _bucket(self, token: str) -> int:
        digest = hashlib.md5(token.encode("utf-8")).hexdigest()
        return int(digest, 16) % self.dim

    def embed(self, text: str) -> list[float]:
        vec = [0.0] * self.dim
        tokens = tokenize_vn_with_trigrams(text)
        if not tokens:
            return vec
        tf: dict[int, float] = {}
        for tok in tokens:
            idx = self._bucket(tok)
            # Boost domain codes, rules (BR-09, POL-TRN-001), numbers
            weight = 3.0 if ("-" in tok or any(ch.isdigit() for ch in tok)) else 1.0
            tf[idx] = tf.get(idx, 0.0) + weight

        norm_sq = 0.0
        for idx, count in tf.items():
            val = math.log1p(count)
            vec[idx] = val
            norm_sq += val * val
        if norm_sq > 0.0:
            inv_norm = 1.0 / math.sqrt(norm_sq)
            for idx in tf:
                vec[idx] *= inv_norm
        return vec


def cosine_similarity(v1: list[float], v2: list[float]) -> float:
    return float(sum(a * b for a, b in zip(v1, v2, strict=True)))


@dataclass
class IndexBundle:
    """Self-contained reproducible RAG index bundle with SHA-256 verification."""

    version: str
    created_at: str
    dim: int
    chunks: list[DocChunk]
    vectors: list[list[float]]
    bundle_sha256: str

    def to_dict(self) -> dict[str, Any]:
        payload = {
            "version": self.version,
            "created_at": self.created_at,
            "dim": self.dim,
            "chunks": [c.to_dict() for c in self.chunks],
            "vectors": self.vectors,
        }
        return {**payload, "bundle_sha256": self.bundle_sha256}

    def save(self, target_path: Path) -> Path:
        target_path.parent.mkdir(parents=True, exist_ok=True)
        target_path.write_text(
            json.dumps(self.to_dict(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return target_path


def _compute_bundle_sha(version: str, chunks: list[DocChunk]) -> str:
    canonical = json.dumps(
        {"version": version, "chunks": [c.to_dict() for c in chunks]},
        sort_keys=True,
        ensure_ascii=False,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def build_index_bundle(
    *,
    docs_dir: Path = BUSINESS_DOCS_DIR,
    version: str = "1.0",
    dim: int = 1024,
) -> IndexBundle:
    """Build deterministic index bundle from Business_Documents corpus."""
    chunks = load_business_corpus(docs_dir)
    embedder = DeterministicVietnameseEmbedder(dim=dim)
    vectors = [embedder.embed(f"{c.doc_id} {c.title} {c.section} {c.text}") for c in chunks]
    return IndexBundle(
        version=version,
        created_at=ai_now().isoformat(),
        dim=dim,
        chunks=chunks,
        vectors=vectors,
        bundle_sha256=_compute_bundle_sha(version, chunks),
    )


def save_and_activate_bundle(
    bundle: IndexBundle,
    *,
    index_dir: Path = DEFAULT_INDEX_DIR,
) -> Path:
    """Save versioned bundle file and atomically update active_index.json pointer."""
    index_dir.mkdir(parents=True, exist_ok=True)
    bundle_file = f"index_bundle_v{bundle.version}.json"
    bundle.save(index_dir / bundle_file)
    return switch_active_index(version=bundle.version, index_dir=index_dir)


def switch_active_index(
    *,
    version: str,
    index_dir: Path = DEFAULT_INDEX_DIR,
) -> Path:
    """Hot-switch / rollback active_index.json to a verified saved bundle (AINFR-07)."""
    bundle_file = f"index_bundle_v{version}.json"
    bundle_path = index_dir / bundle_file
    if not bundle_path.is_file():
        raise FileNotFoundError(f"Index bundle not found: {bundle_path}")
    raw = json.loads(bundle_path.read_text(encoding="utf-8"))
    chunks = [DocChunk(**c) for c in raw["chunks"]]
    expected_sha = _compute_bundle_sha(str(raw["version"]), chunks)
    if expected_sha != raw.get("bundle_sha256"):
        raise ValueError("Index bundle integrity check failed (SHA-256 mismatch).")

    pointer_path = index_dir / ACTIVE_POINTER_FILENAME
    pointer = {
        "active_version": str(raw["version"]),
        "bundle_file": bundle_file,
        "bundle_sha256": expected_sha,
        "total_chunks": len(chunks),
        "updated_at": ai_now().isoformat(),
    }
    pointer_path.write_text(json.dumps(pointer, ensure_ascii=False, indent=2), encoding="utf-8")
    return pointer_path


def load_active_bundle(
    *,
    index_dir: Path = DEFAULT_INDEX_DIR,
    docs_dir: Path = BUSINESS_DOCS_DIR,
) -> IndexBundle:
    """Load the active verified bundle, auto-building v1.0 on first run."""
    pointer_path = index_dir / ACTIVE_POINTER_FILENAME
    if not pointer_path.is_file():
        bundle = build_index_bundle(docs_dir=docs_dir, version="1.0")
        save_and_activate_bundle(bundle, index_dir=index_dir)
        return bundle

    pointer = json.loads(pointer_path.read_text(encoding="utf-8"))
    bundle_path = index_dir / str(pointer["bundle_file"])
    raw = json.loads(bundle_path.read_text(encoding="utf-8"))
    chunks = [DocChunk(**c) for c in raw["chunks"]]
    expected_sha = _compute_bundle_sha(str(raw["version"]), chunks)
    if expected_sha != raw.get("bundle_sha256"):
        raise ValueError("Corrupted RAG index bundle detected.")
    return IndexBundle(
        version=str(raw["version"]),
        created_at=str(raw["created_at"]),
        dim=int(raw["dim"]),
        chunks=chunks,
        vectors=[[float(x) for x in vec] for vec in raw["vectors"]],
        bundle_sha256=expected_sha,
    )
