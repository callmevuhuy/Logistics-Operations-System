"""Locked hand-written Vietnamese holdout evaluator with Wilson CIs & failure analysis (D-52)."""

from __future__ import annotations

import hashlib
import json
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

from ai_enhancement.config import ARTIFACTS_DIR, EVAL_DATA_DIR
from ai_enhancement.eval.baselines import (
    baseline_oka01_answer,
    baseline_oka_keyword_retrieve,
    baseline_sri01_normalize,
    baseline_sri02_duplicate,
    baseline_sri03_classify,
    baseline_sri04_extract,
    baseline_sri05_clarify,
    wilson_ci,
)
from ai_enhancement.intake.service import (
    classify_request_intent_priority,
    detect_duplicate_requests,
    extract_business_fields,
    generate_clarification_plan,
    normalize_vietnamese_request,
)
from ai_enhancement.llm_client import LLMClient
from ai_enhancement.rag.service import (
    answer_knowledge_question,
    find_sop_and_templates,
    retrieve_chunks,
)

LOCK_FILENAME = "HOLDOUT_LOCK.json"


def _macro_f1(y_true: list[str], y_pred: list[str]) -> float:
    labels = sorted(set(y_true) | set(y_pred))
    if not labels:
        return 0.0
    f1s: list[float] = []
    for lb in labels:
        tp = sum(1 for t, p in zip(y_true, y_pred, strict=True) if t == lb and p == lb)
        fp = sum(1 for t, p in zip(y_true, y_pred, strict=True) if t != lb and p == lb)
        fn = sum(1 for t, p in zip(y_true, y_pred, strict=True) if t == lb and p != lb)
        denom = (2 * tp) + fp + fn
        f1s.append((2 * tp / denom) if denom else 0.0)
    return round(sum(f1s) / len(f1s), 4)


def verify_holdout_lock(eval_dir: Path = EVAL_DATA_DIR) -> dict[str, bool]:
    """Verify every locked hand-written holdout file matches its SHA-256 hash & row count."""
    lock_path = eval_dir / LOCK_FILENAME
    if not lock_path.is_file():
        return {"_lock_present": False}
    lock_data = json.loads(lock_path.read_text(encoding="utf-8"))
    status: dict[str, bool] = {}
    for rel_path, meta in lock_data.items():
        fp = eval_dir / rel_path
        if not fp.is_file():
            status[rel_path] = False
            continue
        normalized = fp.read_text(encoding="utf-8").replace("\r\n", "\n")
        digest = hashlib.sha256(normalized.encode("utf-8")).hexdigest()
        line_count = len([ln for ln in normalized.splitlines() if ln.strip()])
        status[rel_path] = (digest == meta["sha256"]) and (line_count == int(meta["count"]))
    return status


def _load_handwritten(filename: str, eval_dir: Path = EVAL_DATA_DIR) -> list[dict[str, Any]]:
    fp = eval_dir / "handwritten" / filename
    return [
        json.loads(line) for line in fp.read_text(encoding="utf-8").splitlines() if line.strip()
    ]


def evaluate_handwritten_holdout(
    *,
    backend: str = "rule",
    eval_dir: Path = EVAL_DATA_DIR,
    output_dir: Path = ARTIFACTS_DIR,
    max_gemini_rows_per_group: int | None = None,
) -> dict[str, Any]:
    """Run measured-baseline vs AI evaluation on locked hand-written Vietnamese holdout sets."""
    lock_check = verify_holdout_lock(eval_dir)
    llm = LLMClient(backend=backend)
    results: list[dict[str, Any]] = []

    def _slice(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        if backend == "gemini" and max_gemini_rows_per_group is not None:
            return rows[:max_gemini_rows_per_group]
        return rows

    # --- SRI-01 ---
    t0 = time.perf_counter()
    rows = _load_handwritten("sri_01_normalize.jsonl", eval_dir)
    base_ok = 0
    ai_ok = 0
    failures: list[str] = []
    for r in rows:
        b = baseline_sri01_normalize(r["raw_text"])
        if b["protected_integrity_ok"] and "không" in b["normalized_text"].lower():
            base_ok += 1
        a = normalize_vietnamese_request(r["raw_text"])
        ok = bool(a["protected_integrity_ok"] and "không" in a["normalized_text"].lower())
        if ok:
            ai_ok += 1
        elif len(failures) < 5:
            failures.append(
                f"{r['id']} ({r['category']}): integrity={a['protected_integrity_ok']} text={a['normalized_text'][:70]!r}"
            )
    results.append(
        {
            "requirement_id": "SRI-01",
            "n": len(rows),
            "baseline_metric": round(base_ok / max(1, len(rows)), 4),
            "ai_metric": round(ai_ok / max(1, len(rows)), 4),
            "ci_95": wilson_ci(ai_ok, len(rows)),
            "metric_name": "normalization_and_id_integrity",
            "threshold": 0.90,
            "passed": (ai_ok / max(1, len(rows))) >= 0.90,
            "latency_ms": round((time.perf_counter() - t0) * 1000, 1),
            "failures": failures,
        }
    )

    # --- SRI-02 ---
    t0 = time.perf_counter()
    rows = _load_handwritten("sri_02_duplicates.jsonl", eval_dir)
    base_ok = 0
    ai_ok = 0
    failures = []
    for r in rows:
        b = baseline_sri02_duplicate(r["incoming"], r["candidates"])
        if b["has_potential_duplicate"] == r["is_duplicate"]:
            base_ok += 1
        a = detect_duplicate_requests(incoming=r["incoming"], candidates=r["candidates"])
        if a["has_potential_duplicate"] == r["is_duplicate"]:
            ai_ok += 1
        elif len(failures) < 5:
            failures.append(
                f"{r['id']} ({r['category']}): expected_dup={r['is_duplicate']} got={a['has_potential_duplicate']}"
            )
    results.append(
        {
            "requirement_id": "SRI-02",
            "n": len(rows),
            "baseline_metric": round(base_ok / max(1, len(rows)), 4),
            "ai_metric": round(ai_ok / max(1, len(rows)), 4),
            "ci_95": wilson_ci(ai_ok, len(rows)),
            "metric_name": "duplicate_accuracy",
            "threshold": 0.85,
            "passed": (ai_ok / max(1, len(rows))) >= 0.85,
            "latency_ms": round((time.perf_counter() - t0) * 1000, 1),
            "failures": failures,
        }
    )

    # --- SRI-03 (LLM-backed when backend="gemini") ---
    t0 = time.perf_counter()
    rows = _slice(_load_handwritten("sri_03_classify.jsonl", eval_dir))
    y_true_s, y_base_s, y_ai_s = [], [], []
    y_true_p, y_ai_p = [], []
    ai_exact_s = 0
    failures = []
    cat_stats: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for r in rows:
        b = baseline_sri03_classify(r["text"])
        a = classify_request_intent_priority(r["text"], llm_client=llm)
        y_true_s.append(r["expected_service_type"])
        y_base_s.append(b["service_type"])
        y_ai_s.append(a["service_type"])
        y_true_p.append(r["expected_priority"])
        y_ai_p.append(a["priority"])
        cat_stats[r["category"]][1] += 1
        if a["service_type"] == r["expected_service_type"]:
            ai_exact_s += 1
            cat_stats[r["category"]][0] += 1
        elif len(failures) < 5:
            failures.append(
                f"{r['id']} ({r['category']}): expected={r['expected_service_type']}/{r['expected_priority']} "
                f"got={a['service_type']}/{a['priority']} text={r['text'][:65]!r}"
            )
    base_f1 = _macro_f1(y_true_s, y_base_s)
    ai_f1 = _macro_f1(y_true_s, y_ai_s)
    pri_f1 = _macro_f1(y_true_p, y_ai_p)
    results.append(
        {
            "requirement_id": "SRI-03",
            "n": len(rows),
            "baseline_metric": base_f1,
            "ai_metric": ai_f1,
            "extra": {
                "priority_macro_f1": pri_f1,
                "service_accuracy": round(ai_exact_s / max(1, len(rows)), 4),
            },
            "ci_95": wilson_ci(ai_exact_s, len(rows)),
            "metric_name": "service_macro_f1",
            "threshold": 0.85,
            "passed": ai_f1 >= 0.85,
            "latency_ms": round((time.perf_counter() - t0) * 1000, 1),
            "failures": failures,
            "by_category": {k: f"{v[0]}/{v[1]}" for k, v in sorted(cat_stats.items())},
        }
    )

    # --- SRI-04 ---
    t0 = time.perf_counter()
    rows = _load_handwritten("sri_04_extract.jsonl", eval_dir)
    base_hits = 0
    ai_hits = 0
    total_slots = 0
    failures = []
    for r in rows:
        exp = r["expected"]
        total_slots += 4
        b = baseline_sri04_extract(r["text"])
        if b.get("phone") == exp["phone"]:
            base_hits += 1
        a = extract_business_fields(r["text"])
        fmap = {f["field"]: f["value"] for f in a["fields"]}
        slot_miss: list[str] = []
        if fmap.get("phone") == exp["phone"]:
            ai_hits += 1
        else:
            slot_miss.append(f"phone:{fmap.get('phone')}!={exp['phone']}")
        if fmap.get("estimated_weight_kg") == exp["estimated_weight_kg"]:
            ai_hits += 1
        else:
            slot_miss.append(f"kg:{fmap.get('estimated_weight_kg')}!={exp['estimated_weight_kg']}")
        if exp["plate"] in (fmap.get("vehicle_plates") or []):
            ai_hits += 1
        else:
            slot_miss.append(f"plate:{exp['plate']}")
        if exp["date"] in (fmap.get("expected_dates") or []):
            ai_hits += 1
        else:
            slot_miss.append(f"date:{exp['date']}")
        if slot_miss and len(failures) < 5:
            failures.append(f"{r['id']} ({r['category']}): missed {', '.join(slot_miss)}")
    results.append(
        {
            "requirement_id": "SRI-04",
            "n": total_slots,
            "baseline_metric": round(base_hits / max(1, total_slots), 4),
            "ai_metric": round(ai_hits / max(1, total_slots), 4),
            "ci_95": wilson_ci(ai_hits, total_slots),
            "metric_name": "slot_exact_rate",
            "threshold": 0.90,
            "passed": (ai_hits / max(1, total_slots)) >= 0.90,
            "latency_ms": round((time.perf_counter() - t0) * 1000, 1),
            "failures": failures,
        }
    )

    # --- SRI-05 ---
    t0 = time.perf_counter()
    rows = _load_handwritten("sri_05_clarify.jsonl", eval_dir)
    base_ok = 0
    ai_ok = 0
    failures = []
    for r in rows:
        b = baseline_sri05_clarify(r["request_detail"])
        if {q["field"] for q in b["questions"]} == set(r["missing_fields"]):
            base_ok += 1
        a = generate_clarification_plan(
            request_detail=r["request_detail"], missing_fields=r["missing_fields"]
        )
        if {q["field"] for q in a["questions"]} == set(r["missing_fields"]):
            ai_ok += 1
        elif len(failures) < 5:
            failures.append(f"{r['id']}: expected={r['missing_fields']}")
    results.append(
        {
            "requirement_id": "SRI-05",
            "n": len(rows),
            "baseline_metric": round(base_ok / max(1, len(rows)), 4),
            "ai_metric": round(ai_ok / max(1, len(rows)), 4),
            "ci_95": wilson_ci(ai_ok, len(rows)),
            "metric_name": "missing_field_coverage",
            "threshold": 0.95,
            "passed": (ai_ok / max(1, len(rows))) >= 0.95,
            "latency_ms": round((time.perf_counter() - t0) * 1000, 1),
            "failures": failures,
        }
    )

    # --- OKA-01 & OKA-02 (LLM-backed synthesis when backend="gemini") ---
    t0 = time.perf_counter()
    rows = _slice(_load_handwritten("oka_qa.jsonl", eval_dir))
    ans_rows = [r for r in rows if r["expected_answerable"]]
    ref_rows = [r for r in rows if not r["expected_answerable"]]
    base_rec_hits = 0
    base_ref_ok = 0
    ai_rec_hits = 0
    ai_ref_ok = 0
    ai_sop_hits = 0
    base_sop_hits = 0
    failures = []
    for r in ans_rows:
        b_ret = baseline_oka_keyword_retrieve(r["question"], top_k=5)
        if r["expected_doc_id"] in {item["chunk"].doc_id for item in b_ret}:
            base_rec_hits += 1
        if r["expected_doc_id"] in {item["chunk"].doc_id for item in b_ret[:3]}:
            base_sop_hits += 1

        ret = retrieve_chunks(r["question"], roles=r["roles"], top_k=5)
        got_docs = {item["chunk"].doc_id for item in ret["results"]}
        if r["expected_doc_id"] in got_docs:
            ai_rec_hits += 1
        elif len(failures) < 5:
            failures.append(
                f"{r['id']} ({r['category']}): expected_doc={r['expected_doc_id']} got={sorted(got_docs)}"
            )
        sop = find_sop_and_templates(situation=r["question"], roles=r["roles"])
        if any(m["doc_id"] == r["expected_doc_id"] for m in sop["matches"]):
            ai_sop_hits += 1

    for r in ref_rows:
        b_ans = baseline_oka01_answer(r["question"])
        if not b_ans["sufficient_evidence"]:
            base_ref_ok += 1
        a_ans = answer_knowledge_question(question=r["question"], roles=r["roles"], llm_client=llm)
        if not a_ans["sufficient_evidence"]:
            ai_ref_ok += 1
        elif len(failures) < 5:
            failures.append(
                f"{r['id']} ({r['category']}): expected REFUSAL but answered with citations={a_ans.get('citations')}"
            )

    rec5 = round(ai_rec_hits / max(1, len(ans_rows)), 4)
    ref_rate = round(ai_ref_ok / max(1, len(ref_rows)), 4)
    base_rec5 = round(base_rec_hits / max(1, len(ans_rows)), 4)
    base_ref_rate = round(base_ref_ok / max(1, len(ref_rows)), 4)
    combined_ok = ai_rec_hits + ai_ref_ok
    results.append(
        {
            "requirement_id": "OKA-01",
            "n": len(rows),
            "baseline_metric": round((base_rec_hits + base_ref_ok) / max(1, len(rows)), 4),
            "ai_metric": round(combined_ok / max(1, len(rows)), 4),
            "extra": {
                "recall_at_5": rec5,
                "refusal_rate": ref_rate,
                "baseline_recall_at_5": base_rec5,
                "baseline_refusal_rate": base_ref_rate,
            },
            "ci_95": wilson_ci(combined_ok, len(rows)),
            "metric_name": "recall_at_5_and_refusal",
            "threshold": 0.90,
            "passed": rec5 >= 0.90 and ref_rate >= 0.90,
            "latency_ms": round((time.perf_counter() - t0) * 1000, 1),
            "failures": failures,
        }
    )
    results.append(
        {
            "requirement_id": "OKA-02",
            "n": len(ans_rows),
            "baseline_metric": round(base_sop_hits / max(1, len(ans_rows)), 4),
            "ai_metric": round(ai_sop_hits / max(1, len(ans_rows)), 4),
            "ci_95": wilson_ci(ai_sop_hits, len(ans_rows)),
            "metric_name": "recall_at_3",
            "threshold": 0.90,
            "passed": (ai_sop_hits / max(1, len(ans_rows))) >= 0.90,
            "latency_ms": round((time.perf_counter() - t0) * 1000, 1),
            "failures": [],
        }
    )

    output_dir.mkdir(parents=True, exist_ok=True)
    lines = [
        f"# Stage 2 Hand-Written Holdout Evaluation (`backend={backend}` · `D-52`)",
        "",
        "- **Status wording (`D-52`):** Academic prototype evaluated on locked hand-written Vietnamese holdout sets (`Q-18`: no real production history yet).",
        f"- **Holdout SHA-256 lock intact:** `{all(lock_check.values())}` ({len(lock_check)} files)",
        f"- **Requirements evaluated:** `{len(results)}` | **Passed threshold:** `{sum(1 for r in results if r['passed'])}/{len(results)}`",
        "",
        "| Requirement | n | Measured Baseline | AI Metric | 95% Wilson CI | Threshold | Status | Time (ms) |",
        "|---|---:|---:|---:|---|---:|---|---:|",
    ]
    for r in results:
        ci_lo, ci_hi = r["ci_95"]
        lines.append(
            f"| `{r['requirement_id']}` | {r['n']} | `{r['baseline_metric']}` | `{r['ai_metric']}` "
            f"| `[{ci_lo}, {ci_hi}]` | >= {r['threshold']} | **{'PASS' if r['passed'] else 'FAIL'}** | {r['latency_ms']} |"
        )

    lines.extend(["", "## Detailed Metrics & Failure Analysis", ""])
    for r in results:
        lines.append(f"### `{r['requirement_id']}` ({r['metric_name']}, n={r['n']})")
        if r.get("extra"):
            lines.append(f"- Breakdown: `{r['extra']}`")
        if r.get("by_category"):
            lines.append(f"- By category: `{r['by_category']}`")
        if r["failures"]:
            lines.append("- Top failure cases (unmodified locked holdout):")
            for f in r["failures"]:
                lines.append(f"  - {f}")
        else:
            lines.append(
                f"- Zero failures on this n={r['n']} set (note: small academic sample; 95% CI is `[{r['ci_95'][0]}, {r['ci_95'][1]}]`)."
            )
        lines.append("")

    report_path = output_dir / f"evaluation_report_handwritten_{backend}.md"
    report_path.write_text("\n".join(lines), encoding="utf-8")
    return {
        "backend": backend,
        "lock_intact": all(lock_check.values()),
        "passed_count": sum(1 for r in results if r["passed"]),
        "total_count": len(results),
        "report_path": str(report_path),
        "results": results,
    }
