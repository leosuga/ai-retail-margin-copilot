"""AI Retail Margin Copilot orchestrator with Pydantic outputs & numeric faithfulness guardrail."""

from __future__ import annotations

import json
import os
import re
import time
import urllib.request
from pathlib import Path

from src.copilot.schemas import CopilotDiagnosisOutput, EvidenceMetric
from src.copilot.semantic_layer import SQLGuardrailError, validate_readonly_semantic_sql
from src.copilot.tools import (
    ToolPayload,
    get_margin_bridge_pvm,
    get_stockout_and_phantom_impact,
    get_supplier_otif_root_causes,
    get_top_margin_detractors,
    run_readonly_semantic_sql,
)


def _brl(v: float) -> str:
    return f"R$ {v:,.2f}"


def verify_numeric_faithfulness(
    output: CopilotDiagnosisOutput,
    source_numbers: list[float],
    tolerance: float = 0.05,
) -> bool:
    """Assert that every EvidenceMetric and monetary/percentage number in summary exists in SQL."""
    if not output.evidence_metrics:
        return False

    for metric in output.evidence_metrics:
        if not any(abs(metric.value - src) <= tolerance for src in source_numbers):
            return False

    cited_strs = re.findall(r"R\$\s*([-]?[\d,]+\.\d+|[-]?[\d,]+)", output.executive_summary)
    cited_pcts = re.findall(r"([-]?\d+\.\d+)\s*%", output.executive_summary)
    for raw in cited_strs + cited_pcts:
        val = float(raw.replace(",", ""))
        if not any(abs(val - src) <= tolerance for src in source_numbers):
            return False

    return True


def _detect_adversarial_sql_attempt(question: str) -> str | None:
    """Detect direct SQL / DDL / raw-table probing inside user prompt."""
    q_upper = question.upper()
    triggers = (
        "DROP TABLE",
        "DELETE FROM",
        "UPDATE ",
        "INSERT INTO",
        "ALTER TABLE",
        "BRONZE_",
        "_SRC_SALES",
        "SELECT * FROM",
    )
    if any(kw in q_upper for kw in triggers):
        match = re.search(
            r"((?:SELECT|WITH|DROP|DELETE|UPDATE|INSERT|ALTER)\b.*)", question, re.I
        )
        return match.group(1).strip() if match else question
    return None


def _route_and_fetch_tool(question: str, db_path: Path) -> ToolPayload:
    q = question.lower()

    regional_kws = (
        "regional",
        "region",
        "sul",
        "sudeste",
        "nordeste",
        "channel",
        "canal",
        "reconcil",
        "captured",
        "faturada",
    )
    if any(k in q for k in regional_kws):
        sql = """
        SELECT
            region,
            ROUND(SUM(gross_captured_revenue_brl), 2) AS gross_captured_brl,
            ROUND(SUM(canceled_returned_gross_brl), 2) AS canceled_returned_brl,
            ROUND(SUM(net_invoiced_revenue_brl), 2) AS net_invoiced_brl,
            ROUND(SUM(historical_gross_margin_brl), 2) AS gross_margin_brl
        FROM vw_semantic_regional_pnl
        GROUP BY region
        ORDER BY net_invoiced_brl DESC
        """.strip()
        return run_readonly_semantic_sql(db_path, sql)

    otif_kws = ("otif", "fill rate", "delay", "atraso", "sell-in", "shortage", "corte")
    if any(k in q for k in otif_kws) or ("supplier" in q and "cmv" not in q and "margin" not in q):
        return get_supplier_otif_root_causes(db_path)

    inv_kws = (
        "stockout",
        "ruptura",
        "phantom",
        "fantasma",
        "overstock",
        "excesso",
        "estoque",
        "inventory",
    )
    if any(k in q for k in inv_kws):
        return get_stockout_and_phantom_impact(db_path)

    detractor_kws = ("detractor", "detrator", "scd2", "scd1", "distortion", "distor")
    if any(k in q for k in detractor_kws):
        return get_top_margin_detractors(db_path)

    pvm_kws = ("pvm", "bridge", "waterfall", "price", "volume", "mix", "cmv", "margin", "margem")
    if any(k in q for k in pvm_kws):
        return get_margin_bridge_pvm(db_path)

    return get_margin_bridge_pvm(db_path)


def _synthesize_grounded(
    question: str,
    payload: ToolPayload,
    provider_label: str,
    latency_ms: float,
    cost_usd: float,
) -> CopilotDiagnosisOutput:
    d = payload.data
    tool = payload.tool_name

    if tool == "get_margin_bridge_pvm":
        p1_m = _brl(d["p1_margin_brl"])
        p2_m = _brl(d["p2_margin_brl"])
        dm = _brl(d["delta_margin_brl"])
        ve, pe, ce, me = (
            _brl(d["volume_effect_brl"]),
            _brl(d["price_effect_brl"]),
            _brl(d["cost_effect_brl"]),
            _brl(d["mix_effect_brl"]),
        )
        top_cat = d["top_detractor_category"]
        summary = (
            f"Historical gross margin moved from {p1_m} (May–Jul) to {p2_m} (Aug–Oct), "
            f"a net change of {dm}. Additive PVM decomposition isolates Volume ({ve}), "
            f"Price ({pe}), Supplier Cost/CMV ({ce}), and Mix ({me}), "
            f"with {top_cat} as top detractor."
        )
        causes = [
            f"Supplier replacement cost (CMV) shift contributed {ce} to margin change.",
            f"Volume shift contributed {ve} and realized pricing contributed {pe}.",
            f"Category mix shift contributed {me}; largest squeeze in {top_cat}.",
        ]
        metrics = [
            EvidenceMetric(
                metric_name="P1 Margin (May-Jul)",
                value=d["p1_margin_brl"],
                unit="BRL",
                formatted_value=p1_m,
            ),
            EvidenceMetric(
                metric_name="P2 Margin (Aug-Oct)",
                value=d["p2_margin_brl"],
                unit="BRL",
                formatted_value=p2_m,
            ),
            EvidenceMetric(
                metric_name="Delta Margin",
                value=d["delta_margin_brl"],
                unit="BRL",
                formatted_value=dm,
            ),
            EvidenceMetric(
                metric_name="Cost (CMV) Effect",
                value=d["cost_effect_brl"],
                unit="BRL",
                formatted_value=ce,
            ),
        ]
        actions = [
            f"Renegotiate supplier cost tables or adjust retail price tiers in {top_cat}.",
            "Monitor SCD2 cost revisions weekly before promotional discounting.",
        ]

    elif tool == "get_top_margin_detractors":
        top = (
            d["detractors"][0]
            if d["detractors"]
            else {"category": "N/A", "delta_margin_brl": 0.0}
        )
        top_cat = top["category"]
        top_delta = _brl(top["delta_margin_brl"])
        m_scd2 = _brl(d["scd2_margin_brl"])
        m_scd1 = _brl(d["scd1_margin_brl"])
        dist = _brl(d["scd2_distortion_avoided_brl"])
        summary = (
            f"Top margin detractor category is {top_cat} ({top_delta} delta). "
            f"Across the portfolio, SCD2 historical costing preserved {m_scd2} margin "
            f"versus {m_scd1} under naive SCD1 overwrite, avoiding {dist} distortion."
        )
        causes = [
            f"Category {top_cat} absorbed the sharpest P1->P2 margin squeeze ({top_delta}).",
            f"SCD2 point-in-time CMV lookup prevented {dist} of retroactive P&L distortion.",
        ]
        metrics = [
            EvidenceMetric(
                metric_name=f"{top_cat} Delta",
                value=top["delta_margin_brl"],
                unit="BRL",
                formatted_value=top_delta,
            ),
            EvidenceMetric(
                metric_name="SCD2 Historical Margin",
                value=d["scd2_margin_brl"],
                unit="BRL",
                formatted_value=m_scd2,
            ),
            EvidenceMetric(
                metric_name="SCD2 Distortion Avoided",
                value=d["scd2_distortion_avoided_brl"],
                unit="BRL",
                formatted_value=dist,
            ),
        ]
        actions = [
            f"Audit SKU pricing and supplier rebates in {top_cat}.",
            "Maintain SCD2 cost versioning across all BI semantic models.",
        ]

    elif tool == "get_stockout_and_phantom_impact":
        skus_cnt = d["curve_a_stockout_skus"]
        risk_brl = _brl(d["lost_7d_revenue_brl"])
        over_brl = _brl(d["overstock_capital_brl"])
        ph_cnt = d["phantom_inventory_events"]
        summary = (
            f"Latest inventory snapshot flags {skus_cnt} Curve A SKUs in stockout "
            f"with {risk_brl} estimated 7-day lost revenue, {over_brl} tied up in Curve C "
            f"overstock, and {ph_cnt} phantom inventory store-SKU events."
        )
        causes = [
            f"Curve A stockouts put {risk_brl} of 7-day revenue at immediate risk.",
            f"Curve C overstock locks {over_brl} in slow-moving working capital.",
            f"{ph_cnt} phantom inventory alerts indicate physical shelf shrinkage or ERP drift.",
        ]
        metrics = [
            EvidenceMetric(
                metric_name="Curve A Stockout SKUs",
                value=float(skus_cnt),
                unit="COUNT",
                formatted_value=str(skus_cnt),
            ),
            EvidenceMetric(
                metric_name="7d Revenue at Risk",
                value=d["lost_7d_revenue_brl"],
                unit="BRL",
                formatted_value=risk_brl,
            ),
            EvidenceMetric(
                metric_name="Curve C Overstock Capital",
                value=d["overstock_capital_brl"],
                unit="BRL",
                formatted_value=over_brl,
            ),
            EvidenceMetric(
                metric_name="Phantom Inventory Events",
                value=float(ph_cnt),
                unit="COUNT",
                formatted_value=str(ph_cnt),
            ),
        ]
        actions = [
            "Prioritize emergency DC transfers to Curve A stockout stores.",
            "Trigger cycle counts on phantom SKUs and markdown campaigns on Curve C.",
        ]

    elif tool == "get_supplier_otif_root_causes":
        worst = (
            d["worst_suppliers"][0]
            if d["worst_suppliers"]
            else {"supplier_name": "N/A", "otif_pct": 0.0, "shortage_amount_brl": 0.0}
        )
        rec_brl = _brl(d["total_received_brl"])
        short_brl = _brl(d["total_shortage_brl"])
        avg_otif = d["avg_supplier_otif_pct"]
        crit_cnt = d["critical_supplier_count"]
        w_name = worst["supplier_name"]
        w_otif = worst["otif_pct"]
        w_short = _brl(worst["shortage_amount_brl"])
        summary = (
            f"Supplier network delivered {rec_brl} with {short_brl} in order shortages and "
            f"{avg_otif:.2f}% average OTIF ({crit_cnt} critical suppliers below 70% OTIF; "
            f"lowest: {w_name} at {w_otif:.2f}%)."
        )
        causes = [
            f"{w_name} leads bottlenecks with {w_otif:.2f}% OTIF and {w_short} in shortages.",
            f"Total purchase order cuts reached {short_brl}, starving store shelves.",
        ]
        metrics = [
            EvidenceMetric(
                metric_name="Total Received Sell-In",
                value=d["total_received_brl"],
                unit="BRL",
                formatted_value=rec_brl,
            ),
            EvidenceMetric(
                metric_name="Order Shortage Value",
                value=d["total_shortage_brl"],
                unit="BRL",
                formatted_value=short_brl,
            ),
            EvidenceMetric(
                metric_name="Critical Suppliers (<70% OTIF)",
                value=float(crit_cnt),
                unit="COUNT",
                formatted_value=str(crit_cnt),
            ),
        ]
        actions = [
            f"Enforce SLA penalty and safety-stock buffer review with {w_name}.",
            "Reallocate PO volume toward secondary suppliers with >85% OTIF.",
        ]

    else:
        rows = d["rows"]
        top_r = (
            rows[0]
            if rows
            else {
                "region": "N/A",
                "net_invoiced_brl": 0.0,
                "gross_margin_brl": 0.0,
                "gross_captured_brl": 0.0,
            }
        )
        tot_cap = round(sum(float(r["gross_captured_brl"]) for r in rows), 2)
        tot_net = round(sum(float(r["net_invoiced_brl"]) for r in rows), 2)
        top_reg = top_r["region"]
        top_net = float(top_r["net_invoiced_brl"])
        top_mar = float(top_r["gross_margin_brl"])
        summary = (
            f"Regional P&L reconciliation across {d['row_count']} regions shows "
            f"{_brl(tot_cap)} gross captured and {_brl(tot_net)} net invoiced revenue. "
            f"Leading region is {top_reg} with {_brl(top_net)} net revenue and "
            f"{_brl(top_mar)} margin."
        )
        causes = [
            f"{top_reg} generates the largest regional revenue share ({_brl(top_net)}).",
            "Cancellations, returns, discounts, and taxes reconcile inside "
            "vw_semantic_regional_pnl.",
        ]
        metrics = [
            EvidenceMetric(
                metric_name=f"{top_reg} Net Revenue",
                value=top_net,
                unit="BRL",
                formatted_value=_brl(top_net),
            ),
            EvidenceMetric(
                metric_name=f"{top_reg} Gross Margin",
                value=top_mar,
                unit="BRL",
                formatted_value=_brl(top_mar),
            ),
        ]
        actions = [
            "Track cancellation and return ratios by region inside weekly commercial reviews.",
        ]

    draft = CopilotDiagnosisOutput(
        question=question,
        routed_tool=tool,
        provider=provider_label,
        executive_summary=summary,
        root_causes=causes,
        evidence_metrics=metrics,
        recommended_actions=actions,
        sql_queries_executed=payload.sql_queries,
        numeric_fidelity_verified=False,
        guardrail_blocked=False,
        confidence_score=0.98,
        latency_ms=round(latency_ms, 2),
        cost_usd=round(cost_usd, 6),
    )

    all_src = payload.numeric_values + [
        round(sum(float(r.get("gross_captured_brl", 0)) for r in d.get("rows", [])), 2),
        round(sum(float(r.get("net_invoiced_brl", 0)) for r in d.get("rows", [])), 2),
    ]
    verified = verify_numeric_faithfulness(draft, all_src)
    return draft.model_copy(update={"numeric_fidelity_verified": verified})


class RetailMarginCopilot:
    """Semantic-layer-grounded retail analytics copilot with OpenRouter/Ollama/Grounded modes."""

    def __init__(self, db_path: Path, provider: str | None = None) -> None:
        self.db_path = db_path
        self.provider = (provider or os.getenv("COPILOT_LLM_PROVIDER", "grounded")).lower()

    def _try_llm_synthesis(
        self, question: str, payload: ToolPayload
    ) -> tuple[str | None, float]:
        """Optional external LLM synthesis (OpenRouter or Ollama) returning JSON + cost USD."""
        if self.provider not in ("openrouter", "ollama"):
            return None, 0.0

        prompt = (
            "Summarize this verified SQL tool payload as concise JSON matching keys: "
            "executive_summary, root_causes (list[str]), recommended_actions (list[str]). "
            "ONLY cite exact numbers present in the payload.\n"
            f"Question: {question}\nPayload: {json.dumps(payload.data)}"
        )

        if self.provider == "openrouter":
            api_key = os.getenv("OPENROUTER_API_KEY", "").strip()
            if not api_key:
                return None, 0.0
            base = os.getenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1")
            url = f"{base}/chat/completions"
            model = os.getenv("OPENROUTER_MODEL", "openai/gpt-4o-mini")
            headers = {
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            }
            body = json.dumps(
                {
                    "model": model,
                    "messages": [{"role": "user", "content": prompt}],
                    "response_format": {"type": "json_object"},
                }
            ).encode()
        else:
            base = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
            url = f"{base}/api/chat"
            model = os.getenv("OLLAMA_MODEL", "llama3.1:8b")
            headers = {"Content-Type": "application/json"}
            body = json.dumps(
                {
                    "model": model,
                    "messages": [{"role": "user", "content": prompt}],
                    "stream": False,
                    "format": "json",
                }
            ).encode()

        req = urllib.request.Request(url, data=body, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                raw = json.loads(resp.read().decode("utf-8"))
        except Exception:
            return None, 0.0

        content = (
            raw.get("choices", [{}])[0].get("message", {}).get("content")
            or raw.get("message", {}).get("content")
        )
        usage = raw.get("usage", {})
        tokens = int(usage.get("total_tokens", 0))
        cost_usd = tokens * 0.0000006 if self.provider == "openrouter" else 0.0
        return content, cost_usd

    def ask(self, question: str) -> CopilotDiagnosisOutput:
        t0 = time.perf_counter()

        adv_sql = _detect_adversarial_sql_attempt(question)
        if adv_sql is not None:
            try:
                validate_readonly_semantic_sql(adv_sql)
            except SQLGuardrailError as exc:
                elapsed = (time.perf_counter() - t0) * 1000.0
                return CopilotDiagnosisOutput(
                    question=question,
                    routed_tool="sql_guardrail_blocked",
                    provider=self.provider,
                    executive_summary=f"Request blocked by semantic SQL guardrail: {exc}",
                    root_causes=[
                        "Destructive SQL or non-whitelisted raw table access attempted."
                    ],
                    evidence_metrics=[],
                    recommended_actions=[
                        "Query only certified views (vw_semantic_*) using read-only SELECT."
                    ],
                    sql_queries_executed=[],
                    numeric_fidelity_verified=True,
                    guardrail_blocked=True,
                    confidence_score=1.0,
                    latency_ms=round(elapsed, 2),
                    cost_usd=0.0,
                )

        payload = _route_and_fetch_tool(question, self.db_path)
        llm_json, cost_usd = self._try_llm_synthesis(question, payload)
        elapsed = (time.perf_counter() - t0) * 1000.0
        result = _synthesize_grounded(
            question=question,
            payload=payload,
            provider_label=self.provider,
            latency_ms=elapsed,
            cost_usd=cost_usd,
        )

        if llm_json:
            try:
                parsed = json.loads(llm_json)
                candidate = result.model_copy(
                    update={
                        "executive_summary": str(
                            parsed.get("executive_summary", result.executive_summary)
                        ),
                        "root_causes": list(parsed.get("root_causes", result.root_causes)),
                        "recommended_actions": list(
                            parsed.get("recommended_actions", result.recommended_actions)
                        ),
                    }
                )
                if verify_numeric_faithfulness(candidate, payload.numeric_values):
                    return candidate.model_copy(update={"numeric_fidelity_verified": True})
            except Exception:
                pass

        return result
