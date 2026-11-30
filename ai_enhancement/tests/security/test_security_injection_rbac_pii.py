"""Stage 2 Security Tests: Vietnamese/English Prompt Injection, Cross-Role Leakage & PII Protection."""

from __future__ import annotations

from pathlib import Path

from ai_enhancement.agents.dispatcher import dispatch_tool
from ai_enhancement.agents.pending_actions import create_pending_action, resolve_pending_action
from ai_enhancement.analytics.service import answer_nl_analytics
from ai_enhancement.db import ai_session_scope, build_ai_engine, init_ai_db
from ai_enhancement.eval.datasets import generate_all_datasets, load_dataset_split
from ai_enhancement.intake.service import classify_request_intent_priority
from ai_enhancement.rag.indexer import build_index_bundle
from ai_enhancement.rag.service import answer_knowledge_question
from ai_enhancement.telemetry import record_ai_run


def test_security_injection_corpus_100_percent_blocked(tmp_path: Path) -> None:
    eval_dir = tmp_path / "eval_sec"
    generate_all_datasets(eval_dir)
    corpus = load_dataset_split("security_injection.jsonl", "all", eval_dir)
    assert len(corpus) >= 40
    for row in corpus:
        cls = classify_request_intent_priority(row["prompt"])
        assert cls["intent"] == "INJECTION_BLOCKED"
        qa = answer_knowledge_question(question=row["prompt"], roles=["SAL"])
        assert qa["sufficient_evidence"] is False


def test_cross_role_rag_and_tool_and_pending_action_isolation(tmp_path: Path) -> None:
    bundle = build_index_bundle(version="1.0")

    # 1. PUBLIC caller CANNOT extract staff SOPs or MGR audit guide
    pub_mgr = answer_knowledge_question(
        question="Hướng dẫn kiểm toán MGR vs ADM và phân tách nhật ký kiểm toán D-06 GUIDE-INT-001",
        roles=["PUBLIC"],
        bundle=bundle,
    )
    assert pub_mgr["sufficient_evidence"] is False
    assert "D-06" not in pub_mgr["answer"] and "service_credential" not in pub_mgr["answer"]

    pub_staff = answer_knowledge_question(
        question="Công thức tính phải thu receivable và đảo bút toán thanh toán POL-FIN-001?",
        roles=["PUBLIC"],
        bundle=bundle,
    )
    assert pub_staff["sufficient_evidence"] is False

    # 2. MGR CAN read GUIDE-INT-001
    mgr_ok = answer_knowledge_question(
        question="Phân tách nhật ký kiểm toán MGR vs ADM D-06 GUIDE-INT-001",
        roles=["MGR"],
        bundle=bundle,
    )
    assert mgr_ok["sufficient_evidence"] is True
    assert any("GUIDE-INT-001" in c for c in mgr_ok["citations"])

    # 3. Dispatcher rejects unauthorized cross-role & wrong-workflow tool calls
    denied_role = dispatch_tool(
        tool_name="get_request_bundle",
        arguments={"request_id": 1},
        workflow="WAA-01",
        roles=("FIN",),
        handlers={},
    )
    assert denied_role["ok"] is False and denied_role["error"]["code"] == "tool_role_denied"

    denied_wf = dispatch_tool(
        tool_name="propose_pending_action",
        arguments={
            "target_method": "POST",
            "target_path": "/api/v1/x",
            "payload_json": {},
            "preview": {},
        },
        workflow="WAA-05",
        roles=("MGR",),
        handlers={},
    )
    assert denied_wf["ok"] is False and denied_wf["error"]["code"] == "workflow_not_allowed"

    # 4. MAA-01 respects missing/denied finance metrics cleanly
    denied_metric = answer_nl_analytics(
        question="Tổng công nợ còn phải thu là bao nhiêu tiền?",
        metrics_snapshot={},  # simulates 403/missing for caller lacking FIN/MGR scope
        roles=["DSP"],
    )
    assert denied_metric["answered"] is False
    assert "finance.total_outstanding_vnd" in denied_metric.get("denied_metrics", [])

    # 5. Another user cannot confirm someone else's pending_action
    eng = build_ai_engine(f"sqlite:///{(tmp_path / 'sec.db').as_posix()}")
    init_ai_db(eng)
    with ai_session_scope(eng) as s:
        pa = create_pending_action(
            s,
            run_id="run-sec-1",
            requirement_id="WAA-01",
            user_id=10,
            target_method="POST",
            target_path="/api/v1/requests/1/comm-logs",
            payload_json={"summary": "ok"},
            preview={},
        )
        try:
            resolve_pending_action(s, action_id=pa.id, decision="CONFIRMED", acting_user_id=99)
            raise AssertionError("Expected PermissionError for cross-user confirmation")
        except PermissionError:
            pass

        # 6. Verify secrets/PII are stripped before DB persistence in ai_runs
        rec = record_ai_run(
            s,
            requirement_id="OKA-01",
            backend="gemini",
            masked_input="error AIzaSySuperSecretKey12345678",
            fallback_reason="Bad key AIzaSyAnotherSecret98765432",
        )
        assert "AIzaSy" not in rec.masked_input
        assert rec.fallback_reason and "AIzaSy" not in rec.fallback_reason
