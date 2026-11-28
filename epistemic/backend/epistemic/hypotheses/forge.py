"""Hypothesis Forge (Module 5).

Generates COMPETING hypotheses (principle B), critiques them with a
deterministic checklist, proposes rivals, and formalises a hypothesis into a
validated ExperimentSpec. Without an LLM it uses a template library keyed on
concepts found in the question. With an LLM configured, extra proposals are
requested as JSON, validated against the Hypothesis schema, tagged
origin="llm", and still tested only by deterministic code.
"""
from __future__ import annotations

import re

from ..llm.interface import LLMNotConfigured, llm
from ..research.panel import FEATURES, OUTCOMES
from ..research.spec import (ExperimentSpec, FalsificationRule, Sample, TestSpec, Variables)
from .schema import Evidence, Hypothesis, HypothesisSet

LITERATURE = [
    Evidence(claim="Bernard & Noel (1991), 'Do Inventory Disclosures Predict Sales and Earnings?', J. of Accounting, "
                   "Auditing & Finance: inventory changes carry information about future sales and earnings.",
             kind="interpretation", source="curated_reference",
             note="Bibliographic details from model knowledge; verify before citing. Secondary, not tested here."),
    Evidence(claim="Lev & Thiagarajan (1993), 'Fundamental Information Analysis', J. of Accounting Research: an "
                   "inventory-growth-in-excess-of-sales signal is among analysts' fundamental signals.",
             kind="interpretation", source="curated_reference", note="Verify before citing."),
    Evidence(claim="Abarbanell & Bushee (1997), 'Fundamental Analysis, Future Earnings, and Stock Prices', J. of "
                   "Accounting Research: tests the inventory signal against future earnings changes.",
             kind="interpretation", source="curated_reference", note="Verify before citing."),
    Evidence(claim="Thomas & Zhang (2002), 'Inventory Changes and Future Returns', Review of Accounting Studies: "
                   "inventory increases are followed by lower returns in broad US samples.",
             kind="interpretation", source="curated_reference",
             note="Verify before citing. Broad-market finding; semiconductor-specific evidence may differ."),
]

STANDARD_CONTROLS = ["rev_growth", "gross_margin", "log_assets"]


def parse_question(q: str) -> dict:
    ql = q.lower()
    concepts = {
        "inventory": bool(re.search(r"inventor", ql)), "revenue": bool(re.search(r"revenue|sales", ql)),
        "margin": "margin" in ql, "returns": bool(re.search(r"return|stock|price|performance", ql)),
        "semiconductor": bool(re.search(r"semi|chip", ql)), "historical": "histor" in ql,
        "predict": bool(re.search(r"predict|subsequent|future|forward", ql)),
    }
    universe = "sic:3674" if concepts["semiconductor"] else "sic:3674 (default; question did not name a sector)"
    ambiguous = []
    if "performance" in ql:
        ambiguous.append("'performance' is ambiguous: tested as (a) future revenue growth, (b) future gross-margin "
                         "change and, where licensed prices exist, (c) future excess stock returns.")
    return {"concepts": concepts, "universe": universe, "ambiguities": ambiguous}


def _base(h: dict) -> Hypothesis:
    return Hypothesis(**h)


def template_hypotheses(question: str, facts: list[Evidence], has_prices: bool) -> list[Hypothesis]:
    parsed = parse_question(question)
    if not parsed["concepts"]["inventory"]:
        return [_base(dict(
            statement=f"Exploratory: {question}", mechanism="Unspecified; question did not map to the template library.",
            category="exploratory", expected_sign="nonzero", status="DRAFT",
            limitations=["No template matched; configure an LLM or write the hypothesis manually."],
            required_data=["Define signal and outcome from the feature registry: " + ", ".join(FEATURES)]))]
    common_conf = ["industry cycle (common shocks)", "firm size", "contemporaneous revenue growth (mean reversion)",
                   "product-cycle timing / new product ramps", "acquisitions that add inventory",
                   "fiscal-year-end differences", "accounting changes (ASC 606 adoption, write-down policy)"]
    hs = [
        dict(statement="Inventory growing faster than revenue predicts WEAKER subsequent revenue growth in semiconductor firms.",
             mechanism="Demand-shortfall: unsold inventory builds when demand falls short of plans; demand shocks persist, "
                       "so revenue growth over the next year is lower.",
             category="predictive", expected_sign="negative",
             variables={"signal": "inv_minus_rev_growth", "outcome": "fwd_rev_growth_4q", "controls": STANDARD_CONTROLS},
             measurable_predictions=["Fama-MacBeth slope of fwd_rev_growth_4q on inv_minus_rev_growth < 0",
                                     "High-minus-low signal tercile spread in fwd revenue growth < 0",
                                     "Out-of-sample rank IC of the fitted model > 0"],
             math_formulation="g_{i,q→q+4} = a_t + b·(ΔInv_{i,q}^{YoY} − ΔRev_{i,q}^{YoY}) + c'·X_{i,q} + e_{i,q},  H1: b < 0",
             falsification_conditions=["b significantly > 0 (signed t < −1.96)", "OOS rank IC ≤ 0",
                                       "sign flips in more than half of robustness variants"]),
        dict(statement="Inventory build ahead of revenue reflects ANTICIPATED demand (strategic stocking, product ramps) and "
                       "predicts STRONGER or unchanged subsequent revenue growth.",
             mechanism="Firms with visibility into orders build inventory before shipments; supply-constrained periods "
                       "encourage buffer stock.",
             category="predictive", expected_sign="positive",
             variables={"signal": "inv_minus_rev_growth", "outcome": "fwd_rev_growth_4q", "controls": STANDARD_CONTROLS},
             measurable_predictions=["Fama-MacBeth slope > 0"],
             math_formulation="Same regression as H1; H2: b > 0",
             falsification_conditions=["b significantly < 0", "OOS rank IC ≤ 0"]),
        dict(statement="Inventory build relative to revenue predicts gross-margin COMPRESSION over the next year.",
             mechanism="Excess inventory leads to write-downs, price cuts to clear stock, and factory under-utilisation.",
             category="predictive", expected_sign="negative",
             variables={"signal": "inv_minus_rev_growth", "outcome": "fwd_gm_change_4q", "controls": STANDARD_CONTROLS},
             measurable_predictions=["Fama-MacBeth slope of fwd_gm_change_4q on signal < 0"],
             math_formulation="Δgm_{i,q→q+4} = a_t + b·signal_{i,q} + c'·X_{i,q} + e,  H3: b < 0",
             falsification_conditions=["b significantly > 0", "OOS rank IC ≤ 0"]),
        dict(statement="Any measured association is an ARTEFACT: revenue mean reversion (signal and outcome share current "
                       "revenue) and industry-wide cycles, not firm-specific inventory information.",
             mechanism="A transitory revenue spike lowers the signal and lowers subsequent growth mechanically; industry "
                       "cycles move all firms together.",
             category="explanatory", expected_sign="nonzero",
             variables={"signal": "dlog_inv_to_rev", "outcome": "fwd_gm_change_4q", "controls": ["rev_growth", "gm_change_yoy"]},
             measurable_predictions=["The slope shrinks toward 0 when controlling for rev_growth and using an outcome "
                                     "that does not share the revenue base", "Slope sign differs across cycle regimes"],
             math_formulation="Compare b across specifications; artefact predicts |b| falls toward 0 and regime-dependence",
             falsification_conditions=["A robust, regime-stable slope that survives the alternative outcome"]),
    ]
    if has_prices:
        hs.append(dict(
            statement="The market under-reacts: firms with inventory growing faster than revenue earn NEGATIVE excess "
                      "returns over the next 63 trading days.",
            mechanism="Investors focus on headline revenue/EPS and under-weight balance-sheet inventory signals.",
            category="predictive", expected_sign="negative",
            variables={"signal": "inv_minus_rev_growth", "outcome": "fwd_excess_ret_63d", "controls": ["rev_growth", "log_assets"]},
            measurable_predictions=["FM slope of 63-day excess return on signal < 0", "Top-quintile event CAR < 0"],
            math_formulation="r^{ex}_{i,t→t+63} = a_t + b·signal_{i,q} + c'·X + e,  b < 0",
            falsification_conditions=["b significantly > 0", "OOS rank IC ≤ 0"]))
        hs.append(dict(
            statement="STRATEGY: shorting the top quintile of inventory-minus-revenue growth (vs the equal-weighted "
                      "universe) earns positive risk-adjusted returns after costs.",
            mechanism="Exploits the under-reaction in the hypothesis above, if it exists.",
            category="strategy", expected_sign="negative",
            variables={"signal": "inv_minus_rev_growth", "outcome": "fwd_excess_ret_63d", "controls": []},
            measurable_predictions=["Simulated Sharpe > 0 after 20 bps round-trip costs, stable across halves"],
            math_formulation="Event-driven short positions, 63-day holding, trailing-quantile entry threshold",
            falsification_conditions=["Sharpe ≤ 0 after costs", "returns concentrated in < 3 names"]))
    else:
        hs.append(dict(
            statement="The market under-reacts to inventory build (negative subsequent excess returns).",
            mechanism="Investors under-weight balance-sheet inventory signals.",
            category="predictive", expected_sign="negative", status="UNTESTABLE_WITH_CURRENT_DATA",
            status_reason="No licensed price provider is configured for the real dataset (set TIINGO_API_KEY or review "
                          "Alpha Vantage terms). Testable on the SYNTHETIC dataset only as a pipeline demo.",
            variables={"signal": "inv_minus_rev_growth", "outcome": "fwd_excess_ret_63d", "controls": ["rev_growth", "log_assets"]},
            measurable_predictions=["FM slope of 63-day excess return on signal < 0"],
            math_formulation="r^{ex}_{i,t→t+63} = a_t + b·signal + c'·X + e,  b < 0",
            falsification_conditions=["b significantly > 0"]))
    out = []
    for i, h in enumerate(hs):
        h.setdefault("observed", facts[:3])
        h.setdefault("assumptions", [
            "Filing date + 1 business day is a conservative availability time for XBRL values",
            "YoY same-quarter comparisons remove most seasonality",
            "The SIC-3674 universe is a reasonable proxy for 'semiconductor companies'"])
        h.setdefault("confounders", common_conf)
        h.setdefault("required_data", ["Point-in-time quarterly revenue, inventory, gross profit, assets (EDGAR XBRL)"]
                     + (["Daily adjusted prices"] if "ret" in h["variables"]["outcome"] else []))
        h.setdefault("statistical_method", "Fama-MacBeth (NW SE) primary; pooled OLS with quarter FE and two-way "
                                           "clustered SE; tercile sort with block bootstrap; within-quarter permutation "
                                           "test; walk-forward OOS rank IC; regime split; change-points")
        h.setdefault("uncertainty_method", "Newey-West (4 lags) SEs for overlapping horizons; block-bootstrap CI; "
                                           "permutation p-values; Holm adjustment within experiment")
        h.setdefault("limitations", [
            "Universe from a seed list filtered by current SIC code (selection/survivorship risk)",
            "XBRL coverage starts ~2009; earlier cycles (2001) unavailable from companyfacts",
            "Tag changes over time (e.g. ASC 606 revenue tags) are merged by priority order",
            "Association is not causation; the design is predictive, not causal"])
        h.setdefault("supporting_evidence", [])
        h.setdefault("contradictory_evidence", [])
        h["origin"] = "template"
        out.append(Hypothesis(**h))
    # rival links
    out[0].rival_of = ["H2", "H4"]
    out[1].rival_of = ["H1"]
    out[3].rival_of = ["H1", "H3"]
    for i, h in enumerate(out):
        h.id = f"H{i + 1}"
    # literature as interpretation-level supporting context for H1/H3 (never as proof)
    out[0].supporting_evidence = LITERATURE[:]
    out[2].supporting_evidence = LITERATURE[2:3]
    return out


def llm_hypotheses(question: str, facts: list[Evidence]) -> tuple[list[Hypothesis], str | None]:
    if not llm.available:
        return [], "LLM not configured; template hypotheses only."
    system = ("You are a falsification-minded quantitative researcher. Propose competing hypotheses. Use ONLY these "
              f"signal/control names: {sorted(FEATURES)} and outcomes: {sorted(OUTCOMES)}. Never output code.")
    user = f"Question: {question}\nComputed facts:\n" + "\n".join(f"- {f.claim}" for f in facts)
    try:
        hs = llm.structured(system, user, HypothesisSet).hypotheses
    except (LLMNotConfigured, ValueError) as e:
        return [], f"LLM proposals rejected: {e}"
    valid = []
    for h in hs[:6]:
        v = h.variables or {}
        if v.get("signal") in FEATURES and v.get("outcome") in OUTCOMES and all(c in FEATURES for c in v.get("controls", [])):
            h.origin = "llm"
            h.status = "DRAFT"
            valid.append(h)
    return valid, None


def critique(h: Hypothesis, has_prices: bool) -> list[dict]:
    """Deterministic checklist critique. Each item: {severity, issue, suggestion}."""
    out = []
    v = h.variables or {}
    if not h.falsification_conditions:
        out.append({"severity": "high", "issue": "No falsification conditions", "suggestion": "State what result would refute it."})
    if not h.measurable_predictions:
        out.append({"severity": "high", "issue": "No measurable predictions", "suggestion": "Name a statistic and its expected sign."})
    if v.get("outcome") in OUTCOMES and OUTCOMES[v["outcome"]]["needs_prices"] and not has_prices:
        out.append({"severity": "high", "issue": "Outcome needs prices that are not available for this dataset",
                    "suggestion": "Use fwd_rev_growth_4q / fwd_gm_change_4q, or configure a licensed price provider."})
    uncontrolled = [c for c in h.confounders if not any(k in c for k in ("size", "revenue growth", "cycle"))]
    if uncontrolled:
        out.append({"severity": "medium", "issue": f"Confounders without a control variable: {uncontrolled}",
                    "suggestion": "Add proxies (e.g. M&A event flags, product-cycle data) or record as limitations."})
    if v.get("signal") == "inv_minus_rev_growth" and v.get("outcome") == "fwd_rev_growth_4q":
        out.append({"severity": "medium", "issue": "Mechanical link: signal and outcome both use current revenue",
                    "suggestion": "Keep rev_growth as a control and replicate with fwd_gm_change_4q or dlog_inv_to_rev."})
    if h.category == "causal":
        out.append({"severity": "high", "issue": "Causal claim from observational panel",
                    "suggestion": "Needs an identification strategy (instrument, natural experiment); otherwise call it predictive."})
    if not h.contradictory_evidence:
        out.append({"severity": "low", "issue": "No contradictory evidence recorded",
                    "suggestion": "Run the experiment; record results that cut against the hypothesis."})
    if any(e.source == "curated_reference" for e in h.supporting_evidence):
        out.append({"severity": "low", "issue": "Supporting evidence includes unverified literature references",
                    "suggestion": "Treat as context only; verify citations before relying on them."})
    return out


def alternatives(h: Hypothesis) -> list[Hypothesis]:
    v = h.variables or {}
    flip = {"negative": "positive", "positive": "negative", "nonzero": "nonzero"}[h.expected_sign]
    base = dict(observed=h.observed, assumptions=h.assumptions, confounders=h.confounders, required_data=h.required_data,
                statistical_method=h.statistical_method, uncertainty_method=h.uncertainty_method,
                limitations=h.limitations, rival_of=[h.id], origin="template")
    return [
        Hypothesis(statement=f"Opposite direction: {h.statement}", mechanism="Rival mechanism with the opposite sign.",
                   category=h.category, expected_sign=flip, variables=v,
                   measurable_predictions=[f"slope sign {flip}"], falsification_conditions=["slope significantly in the original direction"],
                   math_formulation=h.math_formulation, **base),
        Hypothesis(statement=f"Null: no cross-sectional relation between {v.get('signal')} and {v.get('outcome')} after controls.",
                   mechanism="Any raw association is explained by controls / time effects.", category="association",
                   expected_sign="nonzero", variables=v, measurable_predictions=["permutation p > 0.1"],
                   falsification_conditions=["permutation p < 0.01 with a stable sign"], math_formulation="b = 0", **base),
        Hypothesis(statement=f"Confounded: {v.get('signal')} proxies for firm size/growth; the slope vanishes once they are controlled.",
                   mechanism="Omitted-variable bias.", category="explanatory", expected_sign="nonzero",
                   variables={**v, "controls": sorted(set(v.get("controls", [])) | {"log_assets", "rev_growth", "gross_margin"})},
                   measurable_predictions=["|b| falls by > 50% when controls are added"],
                   falsification_conditions=["b unchanged when controls are added"], math_formulation="compare b with/without controls", **base),
    ]


def formalize(h: Hypothesis, dataset: str, has_prices: bool) -> ExperimentSpec:
    v = h.variables
    outcome = v["outcome"]
    tests = [TestSpec(method="fama_macbeth"), TestSpec(method="pooled_ols"), TestSpec(method="sort_spread", params={"n_groups": 3}),
             TestSpec(method="permutation_test", params={"n_perm": 300}), TestSpec(method="walk_forward", params={"min_train_periods": 12}),
             TestSpec(method="regime_split"), TestSpec(method="change_points")]
    event_def = None
    if OUTCOMES[outcome]["needs_prices"]:
        tests.append(TestSpec(method="event_study", params={"pre": 5, "post": 63}))
        from ..research.spec import EventDefinition
        event_def = EventDefinition()
    exp = h.expected_sign
    rules = []
    if exp in ("negative", "positive"):
        rules = [
            FalsificationRule(name="significant_opposite_sign", metric="derived.signed_t", op="<", value=-1.96,
                              meaning="primary FM slope is significantly in the direction opposite to the hypothesis"),
            FalsificationRule(name="no_out_of_sample_power", metric="walk_forward.mean_oos_rank_ic", op="<=", value=0.0,
                              meaning="the fitted relation has no out-of-sample predictive power"),
            FalsificationRule(name="unstable_sign", metric="derived.robust_sign_share", op="<", value=0.5,
                              meaning="expected sign holds in fewer than half of robustness variants"),
        ]
    return ExperimentSpec(
        title=h.statement[:300], objective=f"Test {h.id}: {h.statement}", hypothesis_id=h.id, expected_sign=exp,
        variables=Variables(signal=v["signal"], outcome=outcome, controls=v.get("controls", [])),
        sample=Sample(dataset=dataset), event_definition=event_def,
        benchmark="ew_universe" if "excess" in outcome else "none", tests=tests, primary_test="fama_macbeth",
        falsification_tests=rules)
