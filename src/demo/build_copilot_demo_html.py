"""Standalone HTML showcase generator with 5 pre-computed executive scenarios + AI Evals."""

from __future__ import annotations

import html
from pathlib import Path

from src.copilot.schemas import CopilotDiagnosisOutput, EvalSuiteSummary

PRESET_QUESTIONS: list[str] = [
    "Why did gross margin drop between May-Jul and Aug-Oct 2026?",
    "Which category was the top margin detractor and how much distortion did SCD2 prevent?",
    "What is the 7-day revenue at risk from Curve A stockouts and phantom inventory?",
    "Which suppliers have OTIF below 70% and highest order shortages?",
    "Compare gross captured vs net invoiced revenue across regions",
]


def build_copilot_showcase_html(
    diagnoses: list[CopilotDiagnosisOutput],
    eval_summary: EvalSuiteSummary,
    output_path: Path,
) -> Path:
    """Render standalone interactive HTML showcasing 5 executive scenarios + 15 AI Evals."""
    output_path.parent.mkdir(parents=True, exist_ok=True)

    buttons_html = "\n".join(
        f'<button class="sc-btn {"active" if idx == 0 else ""}" '
        f'onclick="showScenario({idx}, this)">'
        f"Scenario {idx + 1}: {html.escape(d.routed_tool)}</button>"
        for idx, d in enumerate(diagnoses)
    )

    cards_html = []
    for idx, d in enumerate(diagnoses):
        metrics_html = "\n".join(
            f'<div class="m-box"><span>{html.escape(m.metric_name)}</span>'
            f"<strong>{html.escape(m.formatted_value)}</strong></div>"
            for m in d.evidence_metrics
        )
        causes_html = "\n".join(f"<li>{html.escape(c)}</li>" for c in d.root_causes)
        actions_html = "\n".join(f"<li>{html.escape(a)}</li>" for a in d.recommended_actions)
        sql_html = "\n\n".join(html.escape(s) for s in d.sql_queries_executed)
        fid_badge = (
            '<span class="ok-pill">NUMERIC FAITHFULNESS: VERIFIED (100%)</span>'
            if d.numeric_fidelity_verified
            else '<span class="bad-pill">UNVERIFIED</span>'
        )
        cards_html.append(
            f"""
            <div id="sc-{idx}" class="sc-panel {'active' if idx == 0 else ''}">
              <div class="q-head">
                <div>
                  <div class="q-lbl">Executive Question</div>
                  <h2>{html.escape(d.question)}</h2>
                </div>
                <div style="text-align:right;">
                  {fid_badge}
                  <div class="tele">
                    Tool: <code>{html.escape(d.routed_tool)}</code> ·
                    Latency: {d.latency_ms:.2f} ms · Cost: ${d.cost_usd:.4f}
                  </div>
                </div>
              </div>
              <div class="m-grid">{metrics_html}</div>
              <div class="summary-box">
                <strong>Executive Summary:</strong> {html.escape(d.executive_summary)}
              </div>
              <div class="cols-2">
                <div class="subcard">
                  <h3>Diagnosed Root Causes</h3>
                  <ul>{causes_html}</ul>
                </div>
                <div class="subcard">
                  <h3>Recommended Actions</h3>
                  <ul>{actions_html}</ul>
                </div>
              </div>
              <div class="subcard">
                <h3>Audited SQL Executed Against Certified Semantic Views</h3>
                <pre>{sql_html}</pre>
              </div>
            </div>
            """
        )

    eval_rows = "\n".join(
        f"<tr><td><code>{r.case_id}</code></td>"
        f"<td class='{'ok' if r.passed else 'bad'}'><strong>"
        f"{'PASS' if r.passed else 'FAIL'}</strong></td>"
        f"<td>{'YES' if r.routing_match else 'NO'}</td>"
        f"<td>{'YES' if r.numeric_fidelity else 'NO'}</td>"
        f"<td>{'YES' if r.guardrail_match else 'NO'}</td>"
        f"<td class='num'>{r.latency_ms:.2f} ms</td></tr>"
        for r in eval_summary.results
    )

    page = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>AI Retail Margin Copilot — Semantic Grounding &amp; Evals</title>
<style>
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    background: #f8fafc;
    color: #0f172a;
  }}
  header {{
    background: linear-gradient(120deg, #0f172a 0%, #581c87 100%);
    color: #fff;
    padding: 20px 28px;
  }}
  header h1 {{ margin: 0; font-size: 1.35rem; }}
  header p {{ margin: 4px 0 0 0; color: #e9d5ff; font-size: 0.88rem; }}
  main {{ max-width: 1260px; margin: 0 auto; padding: 20px 28px; }}
  .eval-strip {{
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(190px, 1fr));
    gap: 12px;
    margin-bottom: 18px;
  }}
  .ev-card {{
    background: #fff;
    border: 1px solid #e2e8f0;
    border-radius: 10px;
    padding: 12px 14px;
  }}
  .ev-card span {{
    font-size: 0.74rem;
    color: #64748b;
    text-transform: uppercase;
    font-weight: 700;
  }}
  .ev-card strong {{ display: block; font-size: 1.3rem; color: #581c87; margin-top: 4px; }}
  .btn-row {{ display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 14px; }}
  .sc-btn {{
    border: 1px solid #cbd5e1;
    background: #fff;
    padding: 8px 12px;
    border-radius: 8px;
    font-size: 0.82rem;
    font-weight: 700;
    cursor: pointer;
    color: #334155;
  }}
  .sc-btn.active {{ background: #581c87; color: #fff; border-color: #581c87; }}
  .sc-panel {{
    display: none;
    background: #fff;
    border: 1px solid #e2e8f0;
    border-radius: 12px;
    padding: 18px;
    margin-bottom: 20px;
  }}
  .sc-panel.active {{ display: block; }}
  .q-head {{
    display: flex;
    justify-content: space-between;
    align-items: flex-start;
    gap: 12px;
    border-bottom: 1px solid #e2e8f0;
    padding-bottom: 12px;
    margin-bottom: 14px;
  }}
  .q-lbl {{ font-size: 0.75rem; text-transform: uppercase; color: #64748b; font-weight: 700; }}
  .q-head h2 {{ margin: 4px 0 0 0; font-size: 1.1rem; }}
  .tele {{ font-size: 0.78rem; color: #475569; margin-top: 6px; }}
  .ok-pill {{
    background: #dcfce7;
    color: #166534;
    padding: 3px 10px;
    border-radius: 999px;
    font-size: 0.76rem;
    font-weight: 800;
  }}
  .bad-pill {{ background: #fee2e2; color: #991b1b; padding: 3px 10px; border-radius: 999px; }}
  .m-grid {{
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
    gap: 10px;
    margin-bottom: 14px;
  }}
  .m-box {{
    background: #faf5ff;
    border: 1px solid #e9d5ff;
    border-radius: 8px;
    padding: 10px 12px;
  }}
  .m-box span {{ font-size: 0.74rem; color: #6b21a8; font-weight: 700; display: block; }}
  .m-box strong {{ font-size: 1.15rem; color: #0f172a; margin-top: 3px; display: block; }}
  .summary-box {{
    background: #f8fafc;
    border-left: 4px solid #7e22ce;
    padding: 12px 14px;
    border-radius: 6px;
    margin-bottom: 14px;
    font-size: 0.92rem;
    line-height: 1.48;
  }}
  .cols-2 {{
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(300px, 1fr));
    gap: 14px;
  }}
  .subcard {{
    background: #f8fafc;
    border: 1px solid #e2e8f0;
    border-radius: 8px;
    padding: 12px 14px;
    margin-bottom: 12px;
  }}
  .subcard h3 {{ margin: 0 0 8px 0; font-size: 0.9rem; color: #1e3a5f; }}
  pre {{
    margin: 0;
    background: #0f172a;
    color: #e2e8f0;
    padding: 10px 12px;
    border-radius: 6px;
    font-size: 0.78rem;
    overflow-x: auto;
  }}
  table {{ width: 100%; border-collapse: collapse; font-size: 0.82rem; }}
  th {{
    background: #f1f5f9;
    text-align: left;
    padding: 7px 10px;
    border-bottom: 1px solid #cbd5e1;
  }}
  td {{ padding: 7px 10px; border-bottom: 1px solid #e2e8f0; }}
  .num {{ text-align: right; font-variant-numeric: tabular-nums; }}
  .ok {{ color: #15803d; }}
  .bad {{ color: #b91c1c; }}
</style>
</head>
<body>
<header>
  <h1>AI Retail Root-Cause &amp; Margin Copilot</h1>
  <p>Certified Semantic Views (vw_semantic_*) + Pydantic Structured Outputs + 15 Golden AI Evals</p>
</header>
<main>
  <div class="eval-strip">
    <div class="ev-card">
      <span>Eval Suite Score</span>
      <strong>{eval_summary.passed_cases} / {eval_summary.total_cases} PASS</strong>
    </div>
    <div class="ev-card">
      <span>Tool Routing Accuracy</span>
      <strong>{eval_summary.tool_routing_accuracy_pct:.1f}%</strong>
    </div>
    <div class="ev-card">
      <span>Numeric Faithfulness</span>
      <strong>{eval_summary.numeric_faithfulness_pct:.1f}%</strong>
    </div>
    <div class="ev-card">
      <span>Adversarial SQL Block</span>
      <strong>{eval_summary.adversarial_block_rate_pct:.1f}%</strong>
    </div>
    <div class="ev-card">
      <span>Avg Latency</span>
      <strong>{eval_summary.avg_latency_ms:.2f} ms</strong>
    </div>
  </div>

  <div class="btn-row">{buttons_html}</div>
  {"".join(cards_html)}

  <div class="sc-panel active">
    <h2 style="margin-top:0; font-size:1.05rem;">
      Automated Golden Eval Suite Breakdown (15 Cases)
    </h2>
    <table>
      <thead>
        <tr>
          <th>Case</th>
          <th>Status</th>
          <th>Tool Routing</th>
          <th>Numeric Fidelity</th>
          <th>Guardrail</th>
          <th class="num">Latency</th>
        </tr>
      </thead>
      <tbody>{eval_rows}</tbody>
    </table>
  </div>
</main>
<script>
  function showScenario(idx, btn) {{
    document.querySelectorAll('.sc-panel').forEach(p => {{
      if (p.id.startsWith('sc-')) p.classList.remove('active');
    }});
    document.querySelectorAll('.sc-btn').forEach(b => b.classList.remove('active'));
    document.getElementById('sc-' + idx).classList.add('active');
    btn.classList.add('active');
  }}
</script>
</body>
</html>
"""
    output_path.write_text(page, encoding="utf-8")
    return output_path
