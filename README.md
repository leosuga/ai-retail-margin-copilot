# AI Retail Root-Cause & Margin Copilot

[![CI — AI Retail Margin Copilot](https://github.com/leosuga/ai-retail-margin-copilot/actions/workflows/ci.yml/badge.svg)](https://github.com/leosuga/ai-retail-margin-copilot/actions/workflows/ci.yml)
[![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)](pyproject.toml)
[![Golden AI Evals: 15/15](https://img.shields.io/badge/AI_Evals-15%2F15_PASS_(100%25_Numeric_Fidelity)-7e22ce)](evals/run_evals.py)

> **Português (BR):** [Leia a versão em Português (`README.pt-br.md`)](README.pt-br.md)
>
> **Live Interactive Demo (1-Click, No Setup):** [Open AI Retail Margin Copilot & 15 Golden Evals ↗](https://lsanalytics.ia.br/demos/ai-retail-margin-copilot/) · [Full Case Study](https://lsanalytics.ia.br/cases/04-ai-analyst-retail)

An executive **AI Retail Analytics Copilot** grounded strictly in a **Certified Semantic Layer (`vw_semantic_*`)** built on top of [**`retail-modern-data-platform` (P0.1)**](https://github.com/leosuga/retail-modern-data-platform).

### Why This Is Not a Naive "Text-to-SQL Chatbot"
Connecting an LLM directly to raw ERP tables guarantees join hallucinations, miscalculated returns/taxes, and SQL injection exposure ([ADR-0001](docs/adr/0001-semantic-layer-grounding-over-raw-text-to-sql.md)). This architecture enforces:
1. **Semantic Layer Grounding ([`semantic_catalog.yaml`](catalog/semantic_catalog.yaml)):** Exposes only 4 certified views (`vw_semantic_sales_margin`, `vw_semantic_regional_pnl`, `vw_semantic_inventory_risk`, `vw_semantic_supplier_otif`) with SCD2 cost logic and financial recognition already baked in.
2. **4 Deterministic Tools + 1 Whitelisted Read-Only SQL Tool ([`tools.py`](src/copilot/tools.py)):** Blocks `DROP`/`DELETE`/`UPDATE`/multi-statement `;` and rejects any table outside `vw_semantic_*`.
3. **Pydantic v2 Structured Outputs & Numeric Faithfulness Guardrail ([`agent.py`](src/copilot/agent.py)):** Verifies every BRL/percentage figure cited in `executive_summary` and `evidence_metrics` against the SQL tool payload ([ADR-0002](docs/adr/0002-deterministic-numeric-guardrail-and-ai-evals.md)).
4. **Provider Abstraction:** Runs zero-cost deterministic `grounded` mode in CI or connects to `openrouter` / local `ollama` via `.env`.

---

## Architecture (Semantic Tools → Guarded Output → 15 AI Evals)

![AI Retail Margin Copilot Architecture](docs/assets/ai_copilot_arch.svg)

---

## Verified Golden AI Eval Suite (`evals/run_evals.py` on P0.1 Gold)

| Benchmark Metric | Verified Result |
| :--- | :--- |
| **Golden Dataset Pass Rate** | **`15 / 15 PASS`** (`13` executive retail questions + `2` adversarial SQLi probes) |
| **Tool Routing Accuracy** | **`100.0%`** |
| **Numeric Faithfulness (Anti-Hallucination)** | **`100.0%`** |
| **Adversarial SQL Guardrail Block Rate** | **`100.0%`** |
| **Average Latency / Cost (`grounded` mode)** | **`2.26 ms`** / **`$0.000000`** |

### Verified Output Highlights Across the 5 Executive Scenarios
- **Margin PVM Bridge (`May–Jul` → `Aug–Oct 2026`):** `R$ 261,714.08` → `R$ 194,746.70` (`R$ -66,967.38` delta), isolating Volume (`R$ 15,890.18`), Price (`R$ 21,377.49`), Supplier Cost/CMV (`R$ -95,814.45`), and Mix (`R$ -8,420.60`), with **Eletrônicos** as top detractor (`R$ -31,444.62`).
- **SCD2 Integrity Proof:** Preserved `R$ 456,460.78` margin vs. `R$ 354,829.03` under naive SCD1 overwrite (`R$ 101,631.75` distortion avoided).
- **Inventory & Phantom Risk:** `9` Curve A SKUs in stockout (`R$ 117,019.62` 7-day risk), `R$ 1,576,133.69` Curve C overstock, `34` phantom inventory events.
- **Supplier OTIF Bottlenecks:** `R$ 12,619,830.06` received, `R$ 650,767.93` shortages, `3` suppliers below 70% OTIF (lowest: **MegaVolt Importadora Ltda** at `27.27%`).
- **Regional P&L Reconciliation:** `R$ 3,008,741.70` gross captured vs. `R$ 2,048,995.60` net invoiced across 5 regions (leading: **Sudeste** at `R$ 850,245.92` net revenue).

---

## Quickstart

```bash
# 1. Run 15 Golden AI Evals + generate standalone 5-scenario showcase (demo/copilot_showcase.html)
python -m src.cli run-all

# 2. Ask a single executive question in JSON structured output
python -m src.cli ask --question "Why did gross margin drop between May-Jul and Aug-Oct 2026?"

# 3. Launch interactive Streamlit Copilot & Evals UI (requires `pip install -e ".[app]"`)
streamlit run app/streamlit_app.py

# 4. Run tests & linter
pytest tests -q
ruff check src evals tests app
```
