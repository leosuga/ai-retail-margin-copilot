"""Interactive Streamlit Copilot & AI Evals Console."""

from __future__ import annotations

from pathlib import Path

import streamlit as st

from evals.run_evals import run_eval_suite
from src.copilot.agent import RetailMarginCopilot
from src.copilot.semantic_layer import build_semantic_database
from src.demo.build_copilot_demo_html import PRESET_QUESTIONS

PROJECT_ROOT = Path(__file__).resolve().parents[1]
GOLD_DIR = PROJECT_ROOT.parent / "retail-modern-data-platform" / "data" / "gold"
DB_PATH = PROJECT_ROOT / "data" / "semantic" / "semantic_streamlit.db"


def main() -> None:
    st.set_page_config(page_title="AI Retail Margin Copilot", layout="wide")
    st.title("AI Retail Root-Cause & Margin Copilot")
    st.caption(
        "Agente analítico ancorado em Views Semânticas Certificadas (vw_semantic_*), "
        "Pydantic Structured Outputs e Guardrail Numérico anti-alucinação."
    )

    mode = build_semantic_database(DB_PATH, GOLD_DIR)
    copilot = RetailMarginCopilot(DB_PATH)

    tab1, tab2 = st.tabs(["Executive Copilot", "15 Golden AI Evals"])

    with tab1:
        st.caption(f"Semantic Layer Source: `{mode}`")
        preset = st.selectbox("Cenários Executivos Pré-Carregados:", PRESET_QUESTIONS)
        custom_q = st.text_input(
            "Ou faça sua pergunta executiva (ou teste SQL Injection):",
            value=preset,
        )
        if st.button("Executar Diagnóstico Auditado", type="primary"):
            out = copilot.ask(custom_q)
            if out.guardrail_blocked:
                st.error(out.executive_summary)
            else:
                st.success(
                    f"Tool: `{out.routed_tool}` | Numeric Fidelity Verified: "
                    f"`{out.numeric_fidelity_verified}` | Latency: `{out.latency_ms:.2f} ms`"
                )
                st.write(out.executive_summary)
                cols = st.columns(max(1, len(out.evidence_metrics)))
                for col, m in zip(cols, out.evidence_metrics, strict=True):
                    col.metric(m.metric_name, m.formatted_value)
                st.subheader("Causas-Raiz & Ações")
                st.write(
                    {
                        "root_causes": out.root_causes,
                        "recommended_actions": out.recommended_actions,
                    }
                )
                st.subheader("SQL Auditado Executado")
                st.code("\n\n".join(out.sql_queries_executed), language="sql")

    with tab2:
        summary = run_eval_suite(db_path=DB_PATH, gold_dir=GOLD_DIR)
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Passed", f"{summary.passed_cases} / {summary.total_cases}")
        c2.metric("Routing Accuracy", f"{summary.tool_routing_accuracy_pct:.1f}%")
        c3.metric("Numeric Faithfulness", f"{summary.numeric_faithfulness_pct:.1f}%")
        c4.metric("Adversarial Block", f"{summary.adversarial_block_rate_pct:.1f}%")
        st.dataframe([r.model_dump() for r in summary.results], use_container_width=True)


if __name__ == "__main__":
    main()
