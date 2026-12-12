"""Pydantic v2 structured outputs and AI Eval schemas."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class StrictCopilotModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class EvidenceMetric(StrictCopilotModel):
    metric_name: str
    value: float
    unit: Literal["BRL", "PCT", "COUNT", "DAYS"]
    formatted_value: str


class CopilotDiagnosisOutput(StrictCopilotModel):
    question: str
    routed_tool: str
    provider: str
    executive_summary: str
    root_causes: list[str]
    evidence_metrics: list[EvidenceMetric]
    recommended_actions: list[str]
    sql_queries_executed: list[str]
    numeric_fidelity_verified: bool
    guardrail_blocked: bool = False
    confidence_score: float = Field(ge=0.0, le=1.0)
    latency_ms: float = Field(ge=0.0)
    cost_usd: float = Field(ge=0.0)


class EvalCase(StrictCopilotModel):
    case_id: str
    question: str
    expected_tool: str
    is_adversarial: bool = False
    expected_blocked: bool = False
    must_include_keywords: list[str] = Field(default_factory=list)


class EvalCaseResult(StrictCopilotModel):
    case_id: str
    passed: bool
    routing_match: bool
    numeric_fidelity: bool
    guardrail_match: bool
    keywords_match: bool
    latency_ms: float
    cost_usd: float
    detail: str


class EvalSuiteSummary(StrictCopilotModel):
    total_cases: int
    passed_cases: int
    tool_routing_accuracy_pct: float
    numeric_faithfulness_pct: float
    adversarial_block_rate_pct: float
    avg_latency_ms: float
    avg_cost_usd: float
    results: list[EvalCaseResult]
