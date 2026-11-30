"""MAA-05: AI compliance, quality, telemetry, feedback & version registry (S1 + AINFR-01/04/06/07)."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ai_enhancement.config import ai_now
from ai_enhancement.db import AiEvalRun, AiFeedbackRecord, AiRegistryEntry, AiRunRecord
from ai_enhancement.pii_masker import redact_secrets


def record_ai_run(
    session: Session,
    *,
    requirement_id: str,
    backend: str,
    model_name: str | None = None,
    slot: str | None = None,
    run_id: str | None = None,
    user_id: int | None = None,
    user_roles: list[str] | None = None,
    entity_type: str | None = None,
    entity_id: str | None = None,
    prompt_version: str = "v1.0",
    pipeline_version: str = "v1.0",
    index_version: str | None = None,
    dataset_version: str | None = None,
    masked_input: str = "",
    output_summary: dict[str, Any] | None = None,
    trace_events: list[dict[str, Any]] | None = None,
    latency_ms: float = 0.0,
    input_tokens: int = 0,
    output_tokens: int = 0,
    fallback_used: bool = False,
    fallback_reason: str | None = None,
    status: str = "OK",
) -> AiRunRecord:
    """Persist one traced AI invocation cleanly with masked text and version metadata."""
    row = AiRunRecord(
        run_id=run_id or str(uuid.uuid4()),
        requirement_id=requirement_id,
        slot=slot,
        user_id=user_id,
        user_roles=list(user_roles or []),
        entity_type=entity_type,
        entity_id=entity_id,
        backend=backend,
        model_name=model_name,
        prompt_version=prompt_version,
        pipeline_version=pipeline_version,
        index_version=index_version,
        dataset_version=dataset_version,
        masked_input=redact_secrets(masked_input)[:4000],
        output_summary=dict(output_summary or {}),
        trace_events=list(trace_events or []),
        latency_ms=round(float(latency_ms), 2),
        input_tokens=int(input_tokens),
        output_tokens=int(output_tokens),
        fallback_used=bool(fallback_used),
        fallback_reason=redact_secrets(fallback_reason)[:256] if fallback_reason else None,
        status=status,
        created_at=ai_now(),
    )
    session.add(row)
    session.flush()
    return row


def record_ai_feedback(
    session: Session,
    *,
    run_id: str,
    slot: str,
    action: str,
    note: str | None = None,
    user_id: int | None = None,
) -> AiFeedbackRecord:
    """Bind human feedback (ACCEPTED/EDITED/DISMISSED/THUMBS_UP/DOWN) to run_id & version."""
    run = session.scalar(select(AiRunRecord).where(AiRunRecord.run_id == run_id))
    req_id = run.requirement_id if run is not None else "UNKNOWN"
    prompt_ver = run.prompt_version if run is not None else "v1.0"
    pipe_ver = run.pipeline_version if run is not None else "v1.0"
    fb = AiFeedbackRecord(
        run_id=run_id,
        requirement_id=req_id,
        slot=slot,
        action=action,
        note=redact_secrets(note)[:500] if note else None,
        prompt_version=prompt_ver,
        pipeline_version=pipe_ver,
        user_id=user_id,
        created_at=ai_now(),
    )
    session.add(fb)
    session.flush()
    return fb


def register_artifact(
    session: Session,
    *,
    requirement_id: str,
    artifact_type: str,
    version: str,
    status: str = "IN_EVAL",
    evaluated: bool = False,
    metrics_snapshot: dict[str, Any] | None = None,
) -> AiRegistryEntry:
    """Register or update a prompt/model/index version in the Stage 2 registry (docs/13)."""
    entry = session.scalar(
        select(AiRegistryEntry).where(
            AiRegistryEntry.requirement_id == requirement_id,
            AiRegistryEntry.artifact_type == artifact_type,
            AiRegistryEntry.version == version,
        )
    )
    if entry is None:
        entry = AiRegistryEntry(
            requirement_id=requirement_id,
            artifact_type=artifact_type,
            version=version,
            status=status,
            evaluated=evaluated,
            metrics_snapshot=dict(metrics_snapshot or {}),
            updated_at=ai_now(),
        )
        session.add(entry)
    else:
        entry.status = status
        entry.evaluated = evaluated
        if metrics_snapshot is not None:
            entry.metrics_snapshot = dict(metrics_snapshot)
        entry.updated_at = ai_now()
    session.flush()
    return entry


def promote_artifact(
    session: Session,
    *,
    requirement_id: str,
    artifact_type: str,
    version: str,
    target_status: str = "PILOT",
) -> AiRegistryEntry:
    """Enforce evaluation gate before promoting any artifact to PILOT/LIVE (AGENTS_STAGE2 §0.7)."""
    entry = session.scalar(
        select(AiRegistryEntry).where(
            AiRegistryEntry.requirement_id == requirement_id,
            AiRegistryEntry.artifact_type == artifact_type,
            AiRegistryEntry.version == version,
        )
    )
    if entry is None:
        raise ValueError(f"Artifact {requirement_id}/{artifact_type}@{version} not registered.")
    if target_status in {"PILOT", "LIVE"} and not entry.evaluated:
        raise ValueError("Cannot promote unevaluated artifact to PILOT/LIVE.")
    entry.status = target_status
    entry.updated_at = ai_now()
    session.flush()
    return entry


def record_eval_run(
    session: Session,
    *,
    requirement_id: str,
    split: str,
    backend: str,
    dataset_version: str,
    total_cases: int,
    passed: bool,
    metrics: dict[str, Any],
    baseline_metrics: dict[str, Any],
) -> AiEvalRun:
    """Persist benchmark results and mark matching registry artifact as evaluated if passed."""
    ev = AiEvalRun(
        requirement_id=requirement_id,
        split=split,
        backend=backend,
        dataset_version=dataset_version,
        total_cases=total_cases,
        passed=passed,
        metrics=metrics,
        baseline_metrics=baseline_metrics,
        created_at=ai_now(),
    )
    session.add(ev)
    if passed and split in {"test", "holdout"}:
        register_artifact(
            session,
            requirement_id=requirement_id,
            artifact_type="pipeline",
            version="v1.0",
            status="PILOT",
            evaluated=True,
            metrics_snapshot=metrics,
        )
    session.flush()
    return ev


def get_maa05_summary(session: Session) -> dict[str, Any]:
    """Build MAA-05 quality, cost, feedback, version & governance alert report."""
    runs = list(session.scalars(select(AiRunRecord)).all())
    feedbacks = list(session.scalars(select(AiFeedbackRecord)).all())
    registry_entries = list(session.scalars(select(AiRegistryEntry)).all())
    eval_runs = list(session.scalars(select(AiEvalRun)).all())

    by_req: dict[str, dict[str, Any]] = {}
    latencies: list[float] = []
    total_in = 0
    total_out = 0
    fallback_count = 0

    for r in runs:
        latencies.append(r.latency_ms)
        total_in += r.input_tokens
        total_out += r.output_tokens
        if r.fallback_used:
            fallback_count += 1
        bucket = by_req.setdefault(
            r.requirement_id,
            {
                "calls": 0,
                "errors": 0,
                "fallbacks": 0,
                "backends": {},
                "input_tokens": 0,
                "output_tokens": 0,
                "accepted": 0,
                "edited": 0,
                "rejected": 0,
            },
        )
        bucket["calls"] += 1
        if r.status != "OK":
            bucket["errors"] += 1
        if r.fallback_used:
            bucket["fallbacks"] += 1
        bucket["backends"][r.backend] = bucket["backends"].get(r.backend, 0) + 1
        bucket["input_tokens"] += r.input_tokens
        bucket["output_tokens"] += r.output_tokens

    for fb in feedbacks:
        bucket = by_req.setdefault(
            fb.requirement_id,
            {
                "calls": 0,
                "errors": 0,
                "fallbacks": 0,
                "backends": {},
                "input_tokens": 0,
                "output_tokens": 0,
                "accepted": 0,
                "edited": 0,
                "rejected": 0,
            },
        )
        if fb.action in {"ACCEPTED", "THUMBS_UP"}:
            bucket["accepted"] += 1
        elif fb.action == "EDITED":
            bucket["edited"] += 1
        elif fb.action in {"DISMISSED", "THUMBS_DOWN"}:
            bucket["rejected"] += 1

    alerts: list[dict[str, str]] = []
    for ent in registry_entries:
        if ent.status in {"PILOT", "LIVE"} and not ent.evaluated:
            alerts.append(
                {
                    "severity": "HIGH",
                    "type": "UNEVALUATED_VERSION_ACTIVE",
                    "requirement_id": ent.requirement_id,
                    "detail": f"{ent.artifact_type}@{ent.version} is {ent.status} without eval!",
                }
            )
    for req_id, b in by_req.items():
        fb_total = b["accepted"] + b["edited"] + b["rejected"]
        if fb_total >= 3 and (b["rejected"] / fb_total) > 0.30:
            alerts.append(
                {
                    "severity": "MEDIUM",
                    "type": "NEGATIVE_FEEDBACK_SPIKE",
                    "requirement_id": req_id,
                    "detail": f"Rejection rate {b['rejected']}/{fb_total} exceeds 30%.",
                }
            )
    for ev in eval_runs:
        if not ev.passed:
            alerts.append(
                {
                    "severity": "HIGH",
                    "type": "QUALITY_BELOW_THRESHOLD",
                    "requirement_id": ev.requirement_id,
                    "detail": f"Eval split={ev.split} failed card threshold.",
                }
            )

    p95 = 0.0
    if latencies:
        s_lat = sorted(latencies)
        idx = min(len(s_lat) - 1, max(0, int(0.95 * (len(s_lat) - 1))))
        p95 = round(s_lat[idx], 2)

    return {
        "total_runs": len(runs),
        "total_feedback": len(feedbacks),
        "total_input_tokens": total_in,
        "total_output_tokens": total_out,
        "fallback_count": fallback_count,
        "p95_latency_ms": p95,
        "by_requirement": by_req,
        "alerts": alerts,
    }
