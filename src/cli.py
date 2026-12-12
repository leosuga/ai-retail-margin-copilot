"""CLI entrypoint for ai-retail-margin-copilot."""

from __future__ import annotations

import argparse
from pathlib import Path

from evals.run_evals import run_eval_suite
from src.copilot.agent import RetailMarginCopilot
from src.copilot.semantic_layer import build_semantic_database
from src.demo.build_copilot_demo_html import PRESET_QUESTIONS, build_copilot_showcase_html

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_GOLD_DIR = PROJECT_ROOT.parent / "retail-modern-data-platform" / "data" / "gold"
DEFAULT_DB_PATH = PROJECT_ROOT / "data" / "semantic" / "semantic_gold.db"
DEFAULT_DEMO_HTML = PROJECT_ROOT / "demo" / "copilot_showcase.html"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="AI Retail Margin Copilot CLI")
    parser.add_argument(
        "command",
        choices=["ask", "eval", "build-demo", "run-all"],
        help="Action to execute.",
    )
    parser.add_argument(
        "--question",
        type=str,
        default=PRESET_QUESTIONS[0],
        help="Executive retail question for `ask`.",
    )
    parser.add_argument("--gold-dir", type=Path, default=DEFAULT_GOLD_DIR)
    parser.add_argument("--db-path", type=Path, default=DEFAULT_DB_PATH)
    parser.add_argument("--demo-out", type=Path, default=DEFAULT_DEMO_HTML)
    args = parser.parse_args(argv)

    mode = build_semantic_database(args.db_path, args.gold_dir)
    copilot = RetailMarginCopilot(args.db_path)

    if args.command == "ask":
        out = copilot.ask(args.question)
        print(out.model_dump_json(indent=2))
        return 0

    eval_summary = run_eval_suite(db_path=args.db_path, gold_dir=args.gold_dir)
    if args.command in ("eval", "run-all"):
        print(f"\n=== AI Retail Margin Copilot — Golden Eval Suite ({mode}) ===")
        print(
            f"Passed: {eval_summary.passed_cases}/{eval_summary.total_cases} | "
            f"Tool Routing: {eval_summary.tool_routing_accuracy_pct:.1f}% | "
            f"Numeric Faithfulness: {eval_summary.numeric_faithfulness_pct:.1f}% | "
            f"Adversarial Block: {eval_summary.adversarial_block_rate_pct:.1f}% | "
            f"Avg Latency: {eval_summary.avg_latency_ms:.2f}ms | "
            f"Avg Cost: ${eval_summary.avg_cost_usd:.6f}"
        )

    if args.command in ("build-demo", "run-all"):
        diagnoses = [copilot.ask(q) for q in PRESET_QUESTIONS]
        for idx, diag in enumerate(diagnoses, 1):
            print(
                f"\n[Scenario {idx}] ({diag.routed_tool}) "
                f"[Numeric Verified={diag.numeric_fidelity_verified}]\n"
                f"  Q: {diag.question}\n  A: {diag.executive_summary}"
            )
        out_html = build_copilot_showcase_html(diagnoses, eval_summary, args.demo_out)
        print(f"\nBuilt Copilot Showcase HTML at {out_html}")

    return 0 if eval_summary.passed_cases == eval_summary.total_cases else 1


if __name__ == "__main__":
    raise SystemExit(main())
