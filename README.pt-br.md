# AI Retail Root-Cause & Margin Copilot (PT-BR)

> **English Version:** [Read the English README (`README.md`)](README.md)
>
> **Demo Interativa Ao Vivo (1 clique):** [Abrir Copiloto de IA & 15 Golden Evals ↗](https://lsanalytics.ia.br/demos/ai-retail-margin-copilot/) · [Case completo](https://lsanalytics.ia.br/cases/04-ai-analyst-retail)

Copiloto analítico de **Diagnóstico de Causa-Raiz e Margem no Varejo**, ancorado em uma **Camada Semântica Certificada (`vw_semantic_*`)** sobre os dados Gold do [**`retail-modern-data-platform` (P0.1)**](https://github.com/leosuga/retail-modern-data-platform).

### Engenharia de IA Auditável (Zero Alucinação Numérica)
1. **Camada Semântica Governada ([`semantic_catalog.yaml`](catalog/semantic_catalog.yaml)):** restringe consultas às 4 views certificadas (`vw_semantic_sales_margin`, `vw_semantic_regional_pnl`, `vw_semantic_inventory_risk`, `vw_semantic_supplier_otif`).
2. **4 Tools Determinísticas + 1 Tool SQL Somente-Leitura com Whitelist ([`tools.py`](src/copilot/tools.py)):** bloqueia `DROP`, `DELETE`, `UPDATE`, múltiplas queries (`;`) e acessos fora das views certificadas.
3. **Structured Outputs (`Pydantic v2`) + Guardrail Numérico ([`agent.py`](src/copilot/agent.py)):** confere cada valor em `R$` ou `%` citado no resumo executivo contra os dados reais retornados pelo banco.
4. **Suíte de 15 AI Evals ([`evals/run_evals.py`](evals/run_evals.py)):** `15/15 PASS`, `100,0%` de precisão de roteamento, `100,0%` de fidelidade numérica e `100,0%` de bloqueio adversarial (latência média `2,26 ms` em modo `grounded`, com suporte opcional a `openrouter` e `ollama`).

---

## Arquitetura

![AI Retail Margin Copilot Architecture](docs/assets/ai_copilot_arch.svg)

---

## Como Executar Localmente

```bash
# 1. Rodar os 15 AI Evals + gerar showcase HTML interativo (demo/copilot_showcase.html)
python -m src.cli run-all

# 2. Abrir interface Streamlit interativa (opcional: pip install -e ".[app]")
streamlit run app/streamlit_app.py

# 3. Rodar testes e linter
pytest tests -q
ruff check src evals tests app
```
