"""CLI entrypoint: `python -m ai_enhancement.eval run --requirement ALL --split test`."""

from __future__ import annotations

import argparse
import json
import sys

from ai_enhancement.eval.handwritten_runner import evaluate_handwritten_holdout
from ai_enhancement.eval.runner import run_full_evaluation


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m ai_enhancement.eval")
    sub = parser.add_subparsers(dest="cmd", required=True)
    run_p = sub.add_parser("run", help="Run Stage 2 evaluation suite")
    run_p.add_argument("--requirement", default="ALL")
    run_p.add_argument("--split", default="test", choices=["dev", "test", "holdout", "all"])
    run_p.add_argument("--backend", default="rule", choices=["rule", "gemini"])
    run_p.add_argument(
        "--handwritten", action="store_true", help="Evaluate locked handwritten holdout"
    )

    args = parser.parse_args(argv)
    if args.cmd == "run":
        if args.handwritten:
            summary = evaluate_handwritten_holdout(backend=args.backend)
            print(json.dumps(summary, ensure_ascii=False, indent=2))
            return 0 if summary["lock_intact"] else 1
        summary = run_full_evaluation(
            requirement=args.requirement,
            split=args.split,
            backend=args.backend,
        )
        print(
            json.dumps(
                {
                    "split": summary["split"],
                    "backend": summary["backend"],
                    "leakage_clean": summary["leakage_clean"],
                    "passed": f"{summary['passed_count']}/{summary['total_count']}",
                    "all_passed": summary["all_passed"],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0 if summary["all_passed"] else 1
    return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
