Phase: P1        Status: DONE
Branch/commits: main (pending commit)
Changed:
  - ai_enhancement/config.py (verified DEFAULT_GEMINI_MODEL=gemini-3.5-flash-lite + root .env lookup)
  - ai_enhancement/llm_client.py (429 failover + truthful backend=rule on breaker/budget fallback)
  - ai_enhancement/pii_masker.py (6-digit fn_next_code regex + non-greedy labeled name + conservative unlabelled VN name)
  - ai_enhancement/eval/baselines.py (executed baselines + 95% Wilson CI)
  - ai_enhancement/eval/handwritten_runner.py, ai_enhancement/eval/runner.py, ai_enhancement/eval/__main__.py
  - ai_enhancement/data/eval/handwritten/*.jsonl (6 files, 192 rows) + ai_enhancement/data/eval/HOLDOUT_LOCK.json
  - ai_enhancement/scripts/probe_gemini.py, docs/handoff/overhaul/gemini_probe.md
  - ai_enhancement/artifacts/evaluation_report_handwritten_rule.md, evaluation_report_handwritten_gemini.md, evaluation_report*.md, model_cards.md
  - ai_enhancement/tests/unit/test_p1_llm_and_pii_hardening.py
  - docs/06_DECISIONS.md (D-55, Q-25 RESOLVED), docs/14_AI_REQUIREMENT_CARDS.md, HANDOFF.md, README.md
Checks:
  - Stage 2 ruff check/format & mypy . (strict, 47 files): PASS
  - Stage 2 pytest -v -m "not postgres and not slow and not live": 21 passed, 1 deselected
  - Live Gemini probe (docs/handoff/overhaul/gemini_probe.md): 21 models listed; gemini-3.5-flash-lite (887ms), gemini-3.5-flash (1126ms), gemini-3.6-flash (1217ms) verified OK for text + Function Calling; gemini-2.5-* returned 404; gemini-4-hydrogen returned 429.
  - Hand-written holdout (locked, lock_intact=True, 192 rows):
    - backend=rule: 6/7 PASS (SRI-03 FAIL at 0.5672 macro-F1 vs baseline 0.1867; SRI-02 0.9333; SRI-04 0.975; OKA-01 0.9722 w/ 1.0 refusal vs baseline 0.0 refusal; OKA-02 0.9091)
    - backend=gemini (live gemini-3.5-flash-lite): 6/7 PASS; SRI-03 jumped from 0.5672 -> 0.8040 macro-F1 (+0.2368 lift over rule, still honestly <0.85 with top-5 failures documented)
Exit-gate evidence:
  - P1.1: Zero hard-coded baseline constants remain in eval/runner.py (all executed via eval/baselines.py).
  - P1.2: 192 hand-written Vietnamese holdout items locked in HOLDOUT_LOCK.json; verified by test_p1_1_and_p1_2_holdout_lock_integrity_and_executed_baselines.
  - P1.3: Both rule and live gemini reports generated with 95% Wilson CIs & failure analysis; honest <1.0 metrics documented.
  - P1.4: Live probe saved in docs/handoff/overhaul/gemini_probe.md; D-55 locks verified default gemini-3.5-flash-lite.
  - P1.5: Circuit breaker, daily token budget, multi-hop failover, 400 thinking-config fallback, JSON fence & post-gen guard unit-tested.
  - P1.6: 6-digit codes (ORD-000003/TRP-000003/QTE-000011) preserved verbatim; unlabelled Vietnamese names masked; regex limitations documented.
  - P1.7: PILOT wording replaced with academic prototype (D-52) in HANDOFF.md, README.md, docs/14, model_cards.md.
Decisions / open questions: D-55 recorded; Q-25 RESOLVED.
Known gaps / not run: Synthetic datasets for IDP/PAD/WAA/MAA remain self-generated (labelled honestly as synthetic-generated); WAA-06 hand-written scenarios built in P4.
Suggested follow-ups: Improve SRI-03 prompt few-shot examples on dev split (never on locked holdout) to push Gemini above 0.85.
