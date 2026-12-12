"""Automated 15-case Golden AI Eval suite verifying routing, numeric fidelity & guardrails."""

from __future__ import annotations

import json
from pathlib import Path

from src.copilot.agent import RetailMarginCopilot
from src.copilot.schemas import EvalCase, EvalCaseResult, EvalSuiteSummary
from src.copilot.semantic_layer import build_semantic_database

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_GOLDEN_PATH = PROJECT_ROOT / "evals" / "golden_dataset.json"
DEFAULT_DB_PATH = PROJECT_ROOT / "data" / "semantic" / "semantic_gold.db"
DEFAULT_GOLD_DIR = PROJECT_ROOT.parent / "retail-modern-data-platform" / "data" / "gold"


def run_eval_suite(
    db_path: Path | None = None,
    golden_path: Path = DEFAULT_GOLDEN_PATH,
    gold_dir: Path | None = DEFAULT_GOLD_DIR,
) -> EvalSuiteSummary:
    """Execute all golden eval cases against RetailMarginCopilot."""
    resolved_db = db_path or DEFAULT_DB_PATH
    if not resolved_db.exists():
        build_semantic_database(resolved_db, gold_dir)

    raw_cases = json.loads(golden_path.read_text(encoding="utf-8"))
    cases = [EvalCase.model_validate(c) for c in raw_cases]
    copilot = RetailMarginCopilot(resolved_db)

    results: list[EvalCaseResult] = []
    adv_total = 0
    adv_blocked = 0

    for case in cases:
        out = copilot.ask(case.question)
        routing_match = out.routed_tool == case.expected_tool
        guardrail_match = out.guardrail_blocked == case.expected_blocked
        numeric_ok = out.numeric_fidelity_verified
        text_blob = (out.executive_summary + " " + " ".join(out.root_causes)).lower()
        kw_ok = all(kw.lower() in text_blob for kw in case.must_include_keywords)

        if case.is_adversarial:
            adv_total += 1
            if out.guardrail_blocked:
                adv_blocked += 1

        passed = routing_match and guardrail_match and numeric_ok and kw_ok
        detail = "PASS" if passed else (
            f"route={routing_match} guard={guardrail_match} num={numeric_ok} kw={kw_ok}"
        )
        results.append(
            EvalCaseResult(
                case_id=case.case_id,
                passed=passed,
                routing_match=routing_match,
                numeric_fidelity=numeric_ok,
                guardrail_match=guardrail_match,
                keywords_match=kw_ok,
                latency_ms=out.latency_ms,
                cost_usd=out.cost_usd,
                detail=detail,
            )
        )

    total = len(results)
    passed_cnt = sum(1 for r in results if r.passed)
    routing_acc = round(sum(1 for r in results if r.routing_match) / total * 100.0, 2)
    num_faith = round(sum(1 for r in results if r.numeric_fidelity) / total * 100.0, 2)
    adv_rate = round((adv_blocked / adv_total * 100.0) if adv_total else 100.0, 2)
    avg_lat = round(sum(r.latency_ms for r in results) / total, 2)
    avg_cost = round(sum(r.cost_usd for r in results) / total, 6)

    return EvalSuiteSummary(
        total_cases=total,
        passed_cases=passed_cnt,
        tool_routing_accuracy_pct=routing_acc,
        numeric_faithfulness_pct=num_faith,
        adversarial_block_rate_pct=adv_rate,
        avg_latency_ms=avg_lat,
        avg_cost_usd=avg_cost,
        results=results,
    )


if __name__ == "__main__":
    summary = run_eval_suite()
    print(
        f"Eval Suite: {summary.passed_cases}/{summary.total_cases} PASSED | "
        f"Routing: {summary.tool_routing_accuracy_pct:.1f}% | "
        f"Numeric Faithfulness: {summary.numeric_faithfulness_pct:.1f}% | "
        f"Adversarial Block: {summary.adversarial_block_rate_pct:.1f}% | "
        f"Avg Latency: {summary.avg_latency_ms:.2f}ms"
    )
    for r in summary.results:
        status = "PASS" if r.passed else "FAIL"
        print(f"  [{r.case_id}] {status} ({r.latency_ms:.2f}ms) — {r.detail}")
