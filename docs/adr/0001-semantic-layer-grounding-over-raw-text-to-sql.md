# ADR-0001: Semantic Layer Grounding over Unconstrained Raw Text-to-SQL

- **Status:** Accepted
- **Date:** 2026-12-12
- **Context:** Naive Text-to-SQL copilots connected directly to raw ERP/Bronze tables frequently hallucinate join conditions, forget to exclude canceled/returned orders, apply wrong tax rules, or fall prey to SQL injection / destructive DDL/DML queries.

## Decision

Restrict the AI Copilot to:
1. **Four Certified Semantic Views (`vw_semantic_*`)** declared in `catalog/semantic_catalog.yaml` where SCD2 cost logic, financial recognition filters, and inventory flags are already enforced upstream.
2. **Four Deterministic Analytical Tools** (`get_margin_bridge_pvm`, `get_top_margin_detractors`, `get_stockout_and_phantom_impact`, `get_supplier_otif_root_causes`) handling all core C-level diagnostics with zero SQL generation risk.
3. **One Strictly Validated Read-Only SQL Tool (`run_readonly_semantic_sql`):** Parses queries to enforce `SELECT`/`WITH`-only execution, single statement (no `;` chaining), keyword blocking (`DROP`, `DELETE`, `UPDATE`, `INSERT`, `ALTER`, `ATTACH`, `PRAGMA`), and strict table whitelist matching only `vw_semantic_*`.

## Consequences

- **Positive:** Eliminates join hallucination, blocks destructive prompts, and ensures executive metrics always match the Power BI / Dataform Gold layer.
- **Negative / Trade-off:** Ad-hoc questions outside the four certified semantic views require expanding the semantic layer contract rather than querying raw tables directly.
