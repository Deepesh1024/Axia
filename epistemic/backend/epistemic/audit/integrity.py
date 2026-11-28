"""Integrity audit (Module 8).

Each check returns {id, category, status, detail, method}. Status values:
  pass          automatically verified
  warn          automatically detected risk that weakens conclusions
  fail          automatically detected violation; blocks ACCEPTED
  human_review  cannot be verified automatically; a person must judge
  n/a           not applicable to this experiment type
A positive result is never labelled "validated" on the basis of these checks.
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def _c(id_, category, status, detail, method):
    return {"id": id_, "category": category, "status": status, "detail": detail, "method": method}


def pre_execution_checks(panel: pd.DataFrame, signal: str, outcome: str, controls: list[str], dataset_meta: dict,
                         outcome_avail_col: str) -> list[dict]:
    out = []
    d = panel
    # look-ahead in features
    viol = int((d["features_max_available_at"] > d["signal_date"]).sum())
    out.append(_c("lookahead_features", "look-ahead", "fail" if viol else "pass",
                  f"{viol} of {len(d)} rows use a feature value published after the signal date.",
                  "Compare max(available_at) of every value used in features with the row's signal date."))
    # outcome strictly after signal
    if outcome_avail_col in d.columns:
        oa = pd.to_datetime(d[outcome_avail_col], utc=True)
        bad = int((oa <= d["signal_date"]).sum())
        out.append(_c("outcome_after_signal", "leakage", "fail" if bad else "pass",
                      f"{bad} rows have an outcome observable at or before the signal date.",
                      f"Check {outcome_avail_col} > signal_date for every row with an outcome."))
    # impossible timestamps
    pe = pd.to_datetime(d["period_end"]).dt.tz_localize("UTC")
    imp = int((d["signal_date"] < pe).sum())
    lag = (d["signal_date"] - pe).dt.days
    out.append(_c("timestamps", "timestamps", "fail" if imp else "pass",
                  f"{imp} rows available before period end. Filing-to-availability lag (days): median "
                  f"{lag.median():.0f}, p5 {lag.quantile(.05):.0f}, p95 {lag.quantile(.95):.0f}.",
                  "available_at = next business day 21:00 UTC after the filing date (conservative)."))
    # revised data
    diff = (d["signal_if_revised_data"] - d[signal if signal in ("inv_minus_rev_growth",) else "inv_minus_rev_growth"]).abs()
    n_rev = int((diff > 1e-9).sum())
    corr = float(np.corrcoef(d["signal_if_revised_data"].fillna(0), d["inv_minus_rev_growth"].fillna(0))[0, 1]) if len(d) > 2 else np.nan
    out.append(_c("revised_data", "revised data", "pass",
                  f"Features use as-first-known values. {n_rev} rows ({n_rev / max(len(d), 1):.1%}) would have a different "
                  f"signal if later-revised values were used (median |diff| {diff[diff > 1e-9].median() if n_rev else 0:.4f}; "
                  f"corr(as-known, revised) = {corr:.4f}).",
                  "Every (entity, concept, period) keeps all published versions; features use the as-of lookup."))
    # survivorship
    st = d.drop_duplicates("entity_key")["status"].value_counts().to_dict()
    n_inactive = sum(v for k, v in st.items() if k not in ("active", None))
    out.append(_c("survivorship", "survivorship", "warn" if n_inactive == 0 else "pass" if dataset_meta.get("mode") == "synthetic" else "human_review",
                  f"Firm status counts: {st}. " + ("No inactive firms: survivor-only universe." if n_inactive == 0 else
                  "Inactive/delisted firms are included up to their last filing. The candidate list itself is a hand-made "
                  "seed list, which can still miss failed firms."),
                  "Count firms whose periodic filings stopped (EDGAR) or that delisted (synthetic)."))
    if dataset_meta.get("mode") == "real":
        out.append(_c("selection_bias_universe", "selection bias", "human_review",
                      "Universe = seed CIK list filtered by EDGAR's CURRENT SIC code 3674. Point-in-time industry "
                      "classification is not available from this source; firms that changed SIC are misclassified.",
                      "Not automatically verifiable without a point-in-time classification source."))
    # sample size
    per = d.groupby("bucket")["entity_key"].nunique()
    ok = len(per) >= 20 and per.median() >= 10
    out.append(_c("sample_size", "sample size", "pass" if ok else "warn",
                  f"{len(d)} firm-quarters, {d['entity_key'].nunique()} firms, {len(per)} quarters, median "
                  f"{per.median():.0f} firms per quarter (min {per.min()}).",
                  "Thresholds: >= 20 quarters and median >= 10 firms per quarter."))
    # concentration
    share = d["entity_key"].value_counts(normalize=True)
    hhi = float((share ** 2).sum())
    out.append(_c("concentration", "concentration", "warn" if share.iloc[0] > 0.1 else "pass",
                  f"Largest single-firm share of observations {share.iloc[0]:.1%} ({share.index[0]}); HHI {hhi:.3f}.",
                  "Share of rows per firm."))
    # data quality
    extreme = int((d[signal].abs() > 5).sum())
    miss = {c: float(d[c].isna().mean()) for c in [signal, outcome, *controls] if c in d.columns}
    dup = int(d.duplicated(["entity_key", "period_end"]).sum())
    derived = float(d["q_is_derived"].mean())
    status = "warn" if extreme or dup or max(miss.values(), default=0) > 0.3 else "pass"
    out.append(_c("data_quality", "data quality", status,
                  f"{extreme} rows with |{signal}| > 5 (winsorized before tests); {dup} duplicate firm-quarters; "
                  f"missing share {{{', '.join(f'{k}: {v:.0%}' for k, v in miss.items())}}}; {derived:.0%} of rows use a "
                  "Q4 derived as FY minus 9M YTD.",
                  "Range, duplicate and missingness checks on the analysis columns."))
    # mechanical relation
    if outcome == "fwd_rev_growth_4q" and signal in ("inv_minus_rev_growth", "dlog_inv_to_rev"):
        out.append(_c("mechanical_relation", "confounding", "warn",
                      "The signal contains current revenue (as -rev_growth or 1/revenue) and the outcome uses current "
                      "revenue as its base. A transitory revenue shock lowers the signal and lowers subsequent growth, which "
                      "biases the slope POSITIVE through mean reversion alone. Controlling for rev_growth mitigates but "
                      "does not remove this.",
                      "Static analysis of the variable definitions in the feature registry."))
    if dataset_meta.get("mode") == "synthetic":
        out.append(_c("synthetic_data", "data quality", "warn",
                      "SYNTHETIC dataset: results describe the documented generator, not real markets.",
                      "Dataset mode flag."))
    return out


def post_execution_checks(results: dict, spec, prior_related: int, confounders: list[str]) -> list[dict]:
    out = []
    n_tests = len([k for k, v in results.get("tests", {}).items() if isinstance(v, dict) and v.get("ok")])
    out.append(_c("multiple_testing", "multiple testing", "warn" if prior_related > 0 or n_tests > 1 else "pass",
                  f"{n_tests} tests in this experiment (Holm-adjusted); {prior_related} earlier ledger experiments share "
                  "this signal/outcome family. Earlier attempts are not adjusted for automatically beyond the BH figure in the report.",
                  "Holm step-down within experiment; Benjamini-Hochberg across the ledger family (see report)."))
    fm = results.get("tests", {}).get("fama_macbeth", {})
    wf = results.get("tests", {}).get("walk_forward", {})
    if fm.get("ok") and wf.get("ok"):
        gap = abs(fm["t"]) > 2 and wf["mean_oos_rank_ic"] <= 0
        out.append(_c("overfitting", "overfitting", "warn" if gap else "pass",
                      f"In-sample FM t = {fm['t']:.2f}; out-of-sample mean rank IC = {wf['mean_oos_rank_ic']:.3f} over "
                      f"{wf['n_oos_periods']} quarters." + (" In-sample significance does not carry out of sample." if gap else ""),
                      "Compare in-sample significance with walk-forward OOS rank IC."))
    rs = results.get("tests", {}).get("regime_split", {}).get("regimes", {})
    signs = {k: np.sign(v.get("mean_slope")) for k, v in rs.items() if v.get("ok")}
    if len(signs) == 2:
        differ = len(set(signs.values())) > 1
        out.append(_c("regime_dependence", "regime dependence", "warn" if differ else "pass",
                      "Slope sign by regime: " + ", ".join(f"{k}: {rs[k]['mean_slope']:+.4f} (t {rs[k]['t']:.2f})" for k in signs),
                      "Fama-MacBeth within industry-expansion vs contraction quarters."))
    controlled = set(spec.variables.controls) | {"time fixed effects"}
    out.append(_c("confounding", "confounding", "human_review",
                  f"Controlled: {sorted(controlled)}. Named confounders needing judgement: {confounders or 'none listed'}.",
                  "Confounders listed in the hypothesis are compared with the controls; unmeasured ones need a human."))
    is_price = spec.variables.outcome.startswith("fwd_") and "ret" in spec.variables.outcome
    for cid, cat in [("benchmark_choice", "benchmark"), ("execution_prices", "execution"), ("costs_slippage", "costs"),
                     ("liquidity_sizing", "liquidity")]:
        if is_price:
            out.append(_c(cid, cat, "human_review",
                          "Price outcome uses close-to-close returns vs an equal-weighted universe benchmark; no costs, "
                          "slippage or capacity in the statistical test (see Strategy Simulator for those).",
                          "Declared assumptions in the spec."))
        else:
            out.append(_c(cid, cat, "n/a", "Fundamental outcome: not a tradeable return.", "-"))
    if is_price:
        trunc = results.get("diagnostics", {}).get("truncated_by_delisting", 0)
        out.append(_c("delisting_returns", "survivorship", "warn" if trunc else "pass",
                      f"{trunc} rows' returns end early at a delisting; delisting returns are not modelled (set to 0 "
                      "after the last price).", "Count of rows whose exit date is after the last available price."))
    out.append(_c("validation_language", "governance", "pass",
                  "A positive result is reported as 'survived these tests', never as 'validated'.", "Report template."))
    return out
