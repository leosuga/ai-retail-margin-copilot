"""Automated tests for semantic SQL guardrail, numeric faithfulness, 15 AI Evals & demo."""

from __future__ import annotations

import py_compile
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from evals.run_evals import run_eval_suite
from src.copilot.agent import RetailMarginCopilot, verify_numeric_faithfulness
from src.copilot.schemas import CopilotDiagnosisOutput, EvidenceMetric
from src.copilot.semantic_layer import (
    SQLGuardrailError,
    build_semantic_database,
    validate_readonly_semantic_sql,
)
from src.copilot.tools import run_readonly_semantic_sql
from src.demo.build_copilot_demo_html import PRESET_QUESTIONS, build_copilot_showcase_html

PROJECT_ROOT = Path(__file__).resolve().parents[1]
P01_GOLD_DIR = PROJECT_ROOT.parent / "retail-modern-data-platform" / "data" / "gold"


def test_sql_guardrail_allows_certified_views_and_blocks_destructive_or_raw_sql() -> None:
    ok_sql = (
        "SELECT region, SUM(net_invoiced_revenue_brl) "
        "FROM vw_semantic_regional_pnl GROUP BY region"
    )
    assert "vw_semantic_regional_pnl" in validate_readonly_semantic_sql(ok_sql)

    bad_queries = [
        "DROP TABLE vw_semantic_sales_margin",
        "DELETE FROM vw_semantic_sales_margin WHERE 1=1",
        "SELECT * FROM vw_semantic_regional_pnl; DROP TABLE _src_sales",
        "SELECT * FROM _src_sales",
        "SELECT * FROM bronze_order_headers",
    ]
    for bad in bad_queries:
        with pytest.raises(SQLGuardrailError):
            validate_readonly_semantic_sql(bad)


def test_numeric_faithfulness_guardrail_rejects_hallucinated_numbers(tmp_path: Path) -> None:
    db_path = tmp_path / "sem.db"
    build_semantic_database(db_path, None)
    copilot = RetailMarginCopilot(db_path)
    out = copilot.ask("Why did gross margin drop between May-Jul and Aug-Oct 2026?")
    assert out.numeric_fidelity_verified is True

    # Tamper with an EvidenceMetric value -> guardrail must catch the hallucination
    hallucinated = CopilotDiagnosisOutput(
        **{
            **out.model_dump(),
            "evidence_metrics": [
                EvidenceMetric(
                    metric_name="Fake Margin",
                    value=999999.99,
                    unit="BRL",
                    formatted_value="R$ 999,999.99",
                )
            ],
        }
    )
    assert verify_numeric_faithfulness(hallucinated, [100.0, 200.0]) is False


def test_golden_eval_suite_passes_all_15_cases_on_fallback_and_p01(tmp_path: Path) -> None:
    db_fb = tmp_path / "sem_fb.db"
    build_semantic_database(db_fb, PROJECT_ROOT / "non_existent_dir")
    fb_summary = run_eval_suite(db_path=db_fb, gold_dir=None)
    assert fb_summary.total_cases == 15
    assert fb_summary.passed_cases == 15, [r for r in fb_summary.results if not r.passed]
    assert fb_summary.tool_routing_accuracy_pct == 100.0
    assert fb_summary.numeric_faithfulness_pct == 100.0
    assert fb_summary.adversarial_block_rate_pct == 100.0

    if P01_GOLD_DIR.exists():
        db_p01 = tmp_path / "sem_p01.db"
        mode = build_semantic_database(db_p01, P01_GOLD_DIR)
        assert mode == "p0_1_gold_export"
        p01_summary = run_eval_suite(db_path=db_p01, gold_dir=P01_GOLD_DIR)
        assert p01_summary.passed_cases == 15


def test_readonly_sql_tool_and_demo_artifacts(tmp_path: Path) -> None:
    db_path = tmp_path / "sem_demo.db"
    build_semantic_database(db_path, P01_GOLD_DIR if P01_GOLD_DIR.exists() else None)

    sql_res = run_readonly_semantic_sql(
        db_path, "SELECT region, net_invoiced_revenue_brl FROM vw_semantic_regional_pnl"
    )
    assert sql_res.data["row_count"] >= 1

    copilot = RetailMarginCopilot(db_path)
    diagnoses = [copilot.ask(q) for q in PRESET_QUESTIONS]
    eval_summary = run_eval_suite(db_path=db_path)
    out_html = build_copilot_showcase_html(diagnoses, eval_summary, tmp_path / "showcase.html")
    assert out_html.exists()
    html_text = out_html.read_text(encoding="utf-8")
    assert "NUMERIC FAITHFULNESS: VERIFIED (100%)" in html_text

    py_compile.compile(str(PROJECT_ROOT / "app" / "streamlit_app.py"), doraise=True)
    svg_path = PROJECT_ROOT / "docs" / "assets" / "ai_copilot_arch.svg"
    ET.fromstring(svg_path.read_text(encoding="utf-8"))
