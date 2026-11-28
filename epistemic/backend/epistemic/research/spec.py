"""Formal experiment specification (Module 6).

A natural-language hypothesis (human- or LLM-authored) becomes an
ExperimentSpec. The spec is pure data: it can only reference variables,
outcomes and methods that exist in the registries below. Validation rejects
anything else, so an LLM can never smuggle code into execution (principle C).
"""
from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from .panel import FEATURES, OUTCOMES

METHODS = {
    "pooled_ols": "Pooled OLS with quarter fixed effects and clustered SEs",
    "fama_macbeth": "Fama-MacBeth cross-sectional regressions, Newey-West SE",
    "sort_spread": "Quantile sort high-minus-low spread with block-bootstrap CI",
    "permutation_test": "Within-quarter permutation test of the FM slope",
    "walk_forward": "Expanding-window out-of-sample rank IC",
    "change_points": "Change-point detection on the per-quarter slope series",
    "regime_split": "Fama-MacBeth by industry-cycle regime",
    "event_study": "Market-adjusted CAR around signal events (needs prices)",
}
ROBUSTNESS = {
    "subperiod_halves": "Re-estimate FM in first and second half of the sample",
    "alt_signal": "Replace signal with dlog_inv_to_rev",
    "winsor_5pct": "Winsorize at 5%/95% instead of 1%/99%",
    "exclude_largest": "Drop the 5 firms with the largest average total assets",
    "no_derived_q4": "Drop firm-quarters whose revenue was derived as FY - 9M",
    "drop_controls": "Univariate FM (no controls)",
    "survivors_only_contrast": "Re-run on firms still filing (shows survivorship sensitivity)",
}


class Variables(BaseModel):
    signal: str
    outcome: str
    controls: list[str] = Field(default_factory=list)

    @field_validator("signal")
    @classmethod
    def _sig(cls, v):
        if v not in FEATURES:
            raise ValueError(f"unknown signal '{v}'. Allowed: {sorted(FEATURES)}")
        return v

    @field_validator("outcome")
    @classmethod
    def _out(cls, v):
        if v not in OUTCOMES:
            raise ValueError(f"unknown outcome '{v}'. Allowed: {sorted(OUTCOMES)}")
        return v

    @field_validator("controls")
    @classmethod
    def _ctl(cls, v):
        bad = [c for c in v if c not in FEATURES]
        if bad:
            raise ValueError(f"unknown controls {bad}")
        if len(v) > 6:
            raise ValueError("at most 6 controls")
        return v


class Sample(BaseModel):
    dataset: str
    universe: str = "sic:3674"
    start_date: date | None = None
    end_date: date | None = None
    min_firms_per_period: int = Field(8, ge=5, le=200)


class EventDefinition(BaseModel):
    kind: Literal["signal_top_quantile"] = "signal_top_quantile"
    quantile: float = Field(0.8, ge=0.5, le=0.99)
    description: str = "Firm-quarter whose signal is in the top quintile of its quarter's cross-section"


class TestSpec(BaseModel):
    method: str
    params: dict = Field(default_factory=dict)

    @field_validator("method")
    @classmethod
    def _m(cls, v):
        if v not in METHODS:
            raise ValueError(f"unknown method '{v}'. Allowed: {sorted(METHODS)}")
        return v

    @field_validator("params")
    @classmethod
    def _p(cls, v):
        allowed = {"n_groups": (2, 10), "n_perm": (50, 5000), "min_train_periods": (6, 40), "n_boot": (100, 5000),
                   "nw_lags": (0, 12), "pre": (1, 20), "post": (5, 252), "max_cp": (1, 4)}
        for k, val in v.items():
            if k not in allowed:
                raise ValueError(f"param '{k}' not allowed")
            lo, hi = allowed[k]
            if not isinstance(val, (int, float)) or not lo <= val <= hi:
                raise ValueError(f"param '{k}'={val} outside [{lo}, {hi}]")
        return v


class FalsificationRule(BaseModel):
    """Structured rule evaluated by code: metric (dotted path into results) op value."""
    name: str
    metric: str
    op: Literal["<", "<=", ">", ">=", "abs<", "sign_eq", "sign_ne"]
    value: float
    meaning: str


class ExecutionAssumptions(BaseModel):
    entry: str = "close of first trading day after availability (available_at = next business day 21:00 UTC after filing)"
    costs_bps: float = Field(10, ge=0, le=200)
    slippage_bps: float = Field(10, ge=0, le=200)
    notes: str = "Fundamental outcomes are not tradeable returns; execution assumptions apply to price outcomes and simulation."


class Constraints(BaseModel):
    alpha: float = Field(0.05, gt=0, le=0.2)
    max_runtime_s: int = Field(600, ge=10, le=3600)
    winsor_p: float = Field(0.01, ge=0, le=0.1)


class ExperimentSpec(BaseModel):
    spec_version: Literal["1.0"] = "1.0"
    title: str = Field(..., max_length=300)
    objective: str = Field(..., max_length=2000)
    hypothesis_id: str | None = None
    expected_sign: Literal["negative", "positive", "nonzero"] = "negative"
    variables: Variables
    sample: Sample
    event_definition: EventDefinition | None = None
    horizon: str = "4 fiscal quarters (fundamental outcomes) / N trading days (price outcomes)"
    benchmark: Literal["none", "ew_universe"] = "none"
    tests: list[TestSpec]
    primary_test: str = "fama_macbeth"
    metrics: list[str] = Field(default_factory=lambda: ["mean_slope", "t", "p", "rank_ic", "spread"])
    validation: dict = Field(default_factory=lambda: {"walk_forward": True, "min_train_periods": 12})
    robustness: list[str] = Field(default_factory=lambda: list(ROBUSTNESS))
    falsification_tests: list[FalsificationRule] = Field(default_factory=list)
    execution_assumptions: ExecutionAssumptions = Field(default_factory=ExecutionAssumptions)
    constraints: Constraints = Field(default_factory=Constraints)
    random_seed: int = 11

    @field_validator("robustness")
    @classmethod
    def _rob(cls, v):
        bad = [r for r in v if r not in ROBUSTNESS]
        if bad:
            raise ValueError(f"unknown robustness checks {bad}")
        return v


def validate_spec(spec: ExperimentSpec, dataset_meta: dict | None) -> dict:
    """Semantic validation beyond the schema. Returns {ok, errors, warnings}."""
    errors, warnings = [], []
    v = spec.variables
    if dataset_meta is None:
        errors.append(f"dataset '{spec.sample.dataset}' has not been built")
    else:
        if OUTCOMES[v.outcome]["needs_prices"] and not dataset_meta.get("has_prices"):
            errors.append(f"outcome '{v.outcome}' needs prices but dataset '{spec.sample.dataset}' has none "
                          "(no licensed price provider configured). Use a fundamental outcome or the synthetic dataset.")
        if "past_ret_126d" in v.controls and not dataset_meta.get("has_prices"):
            errors.append("control 'past_ret_126d' needs prices")
    if v.signal in v.controls:
        errors.append("signal cannot also be a control")
    if v.signal in {"inv_minus_rev_growth", "dlog_inv_to_rev"} and "inv_growth" in v.controls and "rev_growth" in v.controls:
        errors.append("controlling for both inv_growth and rev_growth makes the signal perfectly collinear")
    if any(t.method == "event_study" for t in spec.tests) and spec.event_definition is None:
        errors.append("event_study requires an event_definition")
    if spec.primary_test not in {t.method for t in spec.tests}:
        errors.append(f"primary_test '{spec.primary_test}' is not among the tests")
    if not spec.falsification_tests:
        warnings.append("no falsification rules: the experiment cannot be REJECTED, only ACCEPTED/INCONCLUSIVE")
    if v.outcome.startswith("fwd_excess") and spec.benchmark == "none":
        warnings.append("excess-return outcome implies benchmark 'ew_universe'")
    if not v.controls:
        warnings.append("no controls: confounding by size/growth/margin not addressed in the primary test")
    if spec.sample.start_date and spec.sample.end_date and spec.sample.start_date >= spec.sample.end_date:
        errors.append("start_date must be before end_date")
    return {"ok": not errors, "errors": errors, "warnings": warnings}
