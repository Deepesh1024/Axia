"""Hypothesis schema (Module 5): 18 fields + category. Evidence items carry an
explicit fact/interpretation label (principle A)."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

Category = Literal["exploratory", "explanatory", "predictive", "causal", "association", "strategy"]
Status = Literal["DRAFT", "FORMALIZED", "TESTING", "ACCEPTED", "REJECTED", "INCONCLUSIVE", "UNTESTABLE_WITH_CURRENT_DATA"]


class Evidence(BaseModel):
    claim: str
    kind: Literal["fact", "interpretation"]
    source: str  # e.g. "computed:edgar-semis@<version>", "curated_reference", "sec_edgar:<accession>"
    ref: str | None = None
    note: str | None = None


class Hypothesis(BaseModel):
    id: str = ""                                   # 1
    statement: str                                 # 2
    mechanism: str                                 # 3
    observed: list[Evidence] = Field(default_factory=list)                 # 4 what prompted it
    supporting_evidence: list[Evidence] = Field(default_factory=list)      # 5
    contradictory_evidence: list[Evidence] = Field(default_factory=list)   # 6
    assumptions: list[str] = Field(default_factory=list)                   # 7
    confounders: list[str] = Field(default_factory=list)                   # 8
    required_data: list[str] = Field(default_factory=list)                 # 9
    variables: dict = Field(default_factory=dict)                          # 10 {signal, outcome, controls}
    measurable_predictions: list[str] = Field(default_factory=list)        # 11
    math_formulation: str = ""                                             # 12
    falsification_conditions: list[str] = Field(default_factory=list)      # 13
    statistical_method: str = ""                                           # 14
    analogues: list[dict] = Field(default_factory=list)                    # 15
    uncertainty_method: str = ""                                           # 16
    limitations: list[str] = Field(default_factory=list)                   # 17
    status: Status = "DRAFT"                                               # 18
    category: Category
    expected_sign: Literal["negative", "positive", "nonzero"] = "negative"
    rival_of: list[str] = Field(default_factory=list)
    origin: Literal["template", "llm", "human"] = "template"
    status_reason: str | None = None


class HypothesisSet(BaseModel):
    hypotheses: list[Hypothesis]
