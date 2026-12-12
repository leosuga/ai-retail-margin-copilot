# ADR-0002: Deterministic Numeric Faithfulness Guardrail & Golden AI Evals

- **Status:** Accepted
- **Date:** 2026-12-12
- **Context:** Even when an LLM receives accurate SQL results, generative summaries can invert signs, round inconsistently, or fabricate figures when synthesizing multi-row tables — which destroys executive trust immediately.

## Decision

1. **Pydantic v2 `Structured Outputs` (`CopilotDiagnosisOutput`):** Force responses into typed `executive_summary`, `root_causes`, `evidence_metrics`, `recommended_actions`, `sql_queries_executed`, and telemetry fields (`latency_ms`, `cost_usd`).
2. **Post-Generation Numeric Faithfulness Guardrail (`verify_numeric_faithfulness`):** Extract monetary/numeric values asserted in the narrative/evidence and assert deterministic tolerance matching against the exact SQL tool return payload before marking `numeric_fidelity_verified = True`.
3. **Golden Eval Suite (`evals/golden_dataset.json`, 15 cases):** Run automated regression testing in CI measuring **Tool Routing Accuracy**, **Numeric Faithfulness**, **Adversarial SQL Block Rate**, latency, and cost.

## Consequences

- **Positive:** 100% verifiable numeric faithfulness in CI and runtime; instant visibility into model cost and latency trade-offs across `grounded`, `openrouter`, and `ollama` providers.
- **Negative / Trade-off:** Strict numeric checks require formatting numbers consistently between tool outputs and narrative summaries.
