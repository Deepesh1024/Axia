"""Controlled execution of a validated ExperimentSpec.

Only registered methods are dispatched (dict lookup, no eval/exec). The
executor drives the lifecycle FORMALIZED -> DATA_VALIDATED -> EXECUTED ->
EVALUATED -> ROBUSTNESS_TESTED -> ACCEPTED/REJECTED/INCONCLUSIVE.
"""
from __future__ import annotations

import time
import warnings

import numpy as np
import pandas as pd

from ..audit.integrity import post_execution_checks, pre_execution_checks
from ..lab.lifecycle import DECISION_RULE, Lifecycle
from ..provenance import manifest
from ..pulse.service import dataset_info
from . import methods as M
from .panel import OUTCOMES, attach_price_outcomes, build_panel, load_prices
from .spec import ExperimentSpec, validate_spec

warnings.filterwarnings("ignore", category=RuntimeWarning)

_panel_cache: dict[tuple, pd.DataFrame] = {}


def get_panel(dataset: str, version: str | None, with_prices: bool) -> pd.DataFrame:
    key = (dataset, version, with_prices)
    if key not in _panel_cache:
        p = build_panel(dataset)
        if with_prices and not p.empty:
            p = attach_price_outcomes(p, load_prices(dataset))
        _panel_cache[key] = p
    return _panel_cache[key].copy()


def _get(d: dict, path: str):
    cur = d
    for part in path.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return None
        cur = cur[part]
    return cur


def _eval_rule(val, op, target):
    if val is None or (isinstance(val, float) and np.isnan(val)):
        return None
    return {"<": val < target, "<=": val <= target, ">": val > target, ">=": val >= target,
            "abs<": abs(val) < target, "sign_eq": np.sign(val) == np.sign(target),
            "sign_ne": np.sign(val) != np.sign(target)}[op]


def _run_test(method: str, d: pd.DataFrame, spec: ExperimentSpec, params: dict, prices: pd.DataFrame | None,
              outcome_avail_col: str) -> dict:
    y, x, ctl = spec.variables.outcome, spec.variables.signal, spec.variables.controls
    mo = spec.sample.min_firms_per_period
    if method == "pooled_ols":
        return M.pooled_ols(d, y, x, ctl)
    if method == "fama_macbeth":
        return M.fama_macbeth(d, y, x, ctl, min_obs=mo, nw_lags=params.get("nw_lags", 4))
    if method == "sort_spread":
        return M.sort_spread(d, y, x, n_groups=int(params.get("n_groups", 3)), min_obs=max(mo, 9),
                             n_boot=int(params.get("n_boot", 1000)), seed=spec.random_seed)
    if method == "permutation_test":
        return M.permutation_test(d, y, x, ctl, n_perm=int(params.get("n_perm", 300)), seed=spec.random_seed, min_obs=mo)
    if method == "walk_forward":
        return M.walk_forward(d, y, x, ctl, min_train_periods=int(params.get("min_train_periods", 12)),
                              outcome_avail_col=outcome_avail_col)
    if method == "regime_split":
        return M.regime_split(d, y, x, ctl)
    if method == "change_points":
        fm = M.fama_macbeth(d, y, x, ctl, min_obs=mo)
        if not fm.get("ok"):
            return {"ok": False, "reason": fm.get("reason")}
        r = M.change_points([s["slope"] for s in fm["series"]], [s["bucket"] for s in fm["series"]],
                            max_cp=int(params.get("max_cp", 2)), seed=spec.random_seed)
        r["ok"] = True
        return r
    if method == "event_study":
        if prices is None or prices.empty:
            return {"ok": False, "reason": "event study needs prices"}
        q = spec.event_definition.quantile if spec.event_definition else 0.8
        thr = d.groupby("bucket")[x].transform(lambda s: s.quantile(q))
        ev = d[d[x] >= thr].dropna(subset=["entry_date"])
        events = pd.DataFrame({"entity_key": ev["entity_key"], "event_date": ev["entry_date"]})
        return M.event_study(prices, events, pre=int(params.get("pre", 5)), post=int(params.get("post", 63)))
    raise ValueError(f"method {method} not registered")  # unreachable: validated upstream


def _primary_estimate(res: dict, method: str):
    r = res.get(method, {})
    for k in ("mean_slope", "coef", "mean_spread_high_minus_low", "observed_mean_slope", "car_end_mean"):
        if r.get(k) is not None:
            p = r.get("p", r.get("p_nw", r.get("p_two_sided")))
            return r[k], p
    return None, None


def run_experiment(spec: ExperimentSpec, prior_related: int = 0, confounders: list[str] | None = None,
                   progress=lambda m: None) -> dict:
    t_start = time.time()
    lc = Lifecycle("DRAFT")
    lc.to("FORMALIZED", "spec parsed against schema")
    meta_full = dataset_info(spec.sample.dataset)
    meta = {**(meta_full or {}).get("meta", {}), "mode": (meta_full or {}).get("mode")}
    v = validate_spec(spec, meta if meta_full else None)
    result: dict = {"spec": spec.model_dump(mode="json"), "validation": v, "dataset": meta_full and
                    {k: meta_full[k] for k in ("name", "mode", "version", "built_at")}, "is_synthetic": meta.get("mode") == "synthetic"}
    if not v["ok"]:
        lc.to("INCONCLUSIVE", "spec failed validation: " + "; ".join(v["errors"]))
        result.update(status="INCONCLUSIVE", lifecycle=lc.trail, decision={"status": "INCONCLUSIVE",
                      "reasons": v["errors"]})
        return result

    progress("building point-in-time panel")
    y, x, ctl = spec.variables.outcome, spec.variables.signal, spec.variables.controls
    needs_px = OUTCOMES[y]["needs_prices"] or "past_ret_126d" in ctl or any(t.method == "event_study" for t in spec.tests)
    panel = get_panel(spec.sample.dataset, meta_full["version"], needs_px)
    prices = load_prices(spec.sample.dataset) if needs_px else None
    if spec.sample.start_date:
        panel = panel[panel["signal_date"].dt.date >= spec.sample.start_date]
    if spec.sample.end_date:
        panel = panel[panel["signal_date"].dt.date <= spec.sample.end_date]
    outcome_avail_col = "outcome_available_at"
    if OUTCOMES[y]["needs_prices"]:
        h = y.rsplit("_", 1)[-1]
        outcome_avail_col = f"exit_date_{h}"
    panel = panel.dropna(subset=[x, y])
    # Rows whose outcome was already public at the signal date (e.g. a quarter first reported only as a
    # comparative inside the q+4 filing) are excluded and reported, never silently kept.
    leak_mask = pd.to_datetime(panel[outcome_avail_col], utc=True) <= panel["signal_date"]
    excluded = panel.loc[leak_mask, ["entity_key", "name", "period_end", "signal_date"]]
    panel = panel[~leak_mask]

    progress("data validation and leakage checks")
    pre = pre_execution_checks(panel, x, y, ctl, meta, outcome_avail_col)
    if len(excluded):
        pre.insert(0, {"id": "leakage_exclusions", "category": "leakage", "status": "warn",
                       "detail": f"{len(excluded)} rows excluded because their outcome was observable at or before the "
                                 "signal date: " + "; ".join(f"{r.name} {r.period_end.date()}" for r in excluded.itertuples())[:600],
                       "method": f"Drop rows with {outcome_avail_col} <= signal_date before any test."})
    result["audit_pre"] = pre
    if any(c["status"] == "fail" for c in pre):
        lc.to("INCONCLUSIVE", "pre-execution integrity failure")
        result.update(status="INCONCLUSIVE", lifecycle=lc.trail, audit_post=[],
                      decision={"status": "INCONCLUSIVE", "reasons": [c["detail"] for c in pre if c["status"] == "fail"]})
        return result
    lc.to("DATA_VALIDATED", f"{len(panel)} rows passed pre-execution checks")

    wcols = [c for c in {x, y, *ctl, "rev_growth", "gross_margin"} if c in panel.columns]
    d = M.winsorize_by_bucket(panel, wcols, spec.constraints.winsor_p)
    tests = {}
    for t in spec.tests:
        progress(f"running {t.method}")
        try:
            tests[t.method] = _run_test(t.method, d, spec, t.params, prices, outcome_avail_col)
        except Exception as e:  # recorded, never hidden
            tests[t.method] = {"ok": False, "reason": f"error: {type(e).__name__}: {e}"}
        if time.time() - t_start > spec.constraints.max_runtime_s:
            tests["_timeout"] = {"ok": False, "reason": "max_runtime_s exceeded"}
            break
    result["tests"] = tests
    result["diagnostics"] = {"n_rows": int(len(d)), "n_firms": int(d["entity_key"].nunique()),
                             "n_quarters": int(d["bucket"].nunique()),
                             "truncated_by_delisting": int(d.get("truncated_by_delisting", pd.Series(dtype=bool)).sum()),
                             "signal_summary": d[x].describe().to_dict(), "outcome_summary": d[y].describe().to_dict()}
    lc.to("EXECUTED", f"{len(tests)} tests run")

    # ---------------- evaluate
    exp_sign = {"negative": -1, "positive": 1, "nonzero": 0}[spec.expected_sign]
    est, p_primary = _primary_estimate(tests, spec.primary_test)
    pvals = {}
    for name, r in tests.items():
        if isinstance(r, dict) and r.get("ok"):
            p = r.get("p", r.get("p_nw", r.get("p_two_sided")))
            if p is not None:
                pvals[name] = p
    holm = M.holm(pvals)
    fm_t = tests.get("fama_macbeth", {}).get("t")
    derived = {"primary_estimate": est, "primary_p": p_primary, "primary_p_holm": holm.get(spec.primary_test),
               "signed_t": (fm_t * (exp_sign or 1)) if fm_t is not None else None}
    result["evaluation"] = {"holm_adjusted_p": holm, "derived": derived}
    lc.to("EVALUATED", "primary estimate and multiplicity adjustment computed")

    # ---------------- robustness
    progress("robustness checks")
    rob = {}
    base_fm = lambda dd, xx=x, cc=ctl: M.fama_macbeth(dd, y, xx, cc, min_obs=spec.sample.min_firms_per_period)
    for r_name in spec.robustness:
        try:
            if r_name == "subperiod_halves":
                mid = sorted(d["bucket"].unique())[len(d["bucket"].unique()) // 2]
                a, b = base_fm(d[d["bucket"] < mid]), base_fm(d[d["bucket"] >= mid])
                rob["first_half"] = a
                rob["second_half"] = b
                continue
            if r_name == "alt_signal":
                alt = "dlog_inv_to_rev" if x != "dlog_inv_to_rev" else "inv_minus_rev_growth"
                rr = base_fm(M.winsorize_by_bucket(panel.dropna(subset=[alt]), [alt, y, *ctl], spec.constraints.winsor_p), alt)
            elif r_name == "winsor_5pct":
                rr = base_fm(M.winsorize_by_bucket(panel, wcols, 0.05))
            elif r_name == "exclude_largest":
                big = d.groupby("entity_key")["log_assets"].mean().nlargest(5).index
                rr = base_fm(d[~d["entity_key"].isin(big)])
            elif r_name == "no_derived_q4":
                rr = base_fm(d[~d["q_is_derived"]])
            elif r_name == "drop_controls":
                rr = base_fm(d, x, [])
            elif r_name == "survivors_only_contrast":
                rr = base_fm(d[d["status"] == "active"])
            else:
                continue
            rob[r_name] = rr
        except Exception as e:
            rob[r_name] = {"ok": False, "reason": f"error: {e}"}
    for v_ in rob.values():
        v_.pop("series", None)
    ok_r = [v_ for v_ in rob.values() if v_.get("ok")]
    if exp_sign:
        share = float(np.mean([np.sign(v_["mean_slope"]) == exp_sign for v_ in ok_r])) if ok_r else None
    else:
        share = float(np.mean([v_["p"] < spec.constraints.alpha for v_ in ok_r])) if ok_r else None
    derived["robust_sign_share"] = share
    result["robustness"] = rob
    lc.to("ROBUSTNESS_TESTED", f"{len(ok_r)} robustness variants estimated")

    # ---------------- falsification + decision
    fals = []
    for rule in spec.falsification_tests:
        val = derived.get(rule.metric.split(".", 1)[1]) if rule.metric.startswith("derived.") else _get(tests, rule.metric)
        hit = _eval_rule(val, rule.op, rule.value)
        fals.append({**rule.model_dump(), "observed": val, "triggered": hit})
    result["falsification"] = fals
    post = post_execution_checks(result, spec, prior_related, confounders or [])
    result["audit_post"] = post
    reasons = []
    alpha = spec.constraints.alpha
    wf = tests.get("walk_forward", {})
    conds = {
        "holm_p_below_alpha": derived["primary_p_holm"] is not None and derived["primary_p_holm"] < alpha,
        "expected_sign": est is not None and (exp_sign == 0 or np.sign(est) == exp_sign),
        "robust_sign_share_ge_0.7": share is not None and share >= 0.7,
        "oos_rank_ic_positive": bool(wf.get("ok")) and wf.get("mean_oos_rank_ic", 0) > 0,
        "no_falsification_triggered": not any(f["triggered"] for f in fals),
        "no_audit_fail": not any(c["status"] == "fail" for c in pre + post),
        "no_unresolved_confounding_warning": not any(c["status"] == "warn" and c["category"] == "confounding"
                                                     for c in pre + post),
    }
    if any(f["triggered"] for f in fals):
        status = "REJECTED"
        reasons = [f"Falsification '{f['name']}' triggered: {f['metric']} = {f['observed']:.4g} {f['op']} {f['value']} "
                   f"({f['meaning']})" for f in fals if f["triggered"]]
    elif all(conds.values()):
        status = "ACCEPTED"
        reasons = ["All acceptance conditions met. This means the hypothesis survived these specific tests on this "
                   "data; it is not validated."]
    else:
        status = "INCONCLUSIVE"
        reasons = [f"Condition not met: {k}" for k, ok in conds.items() if not ok]
    lc.to(status, "; ".join(reasons)[:500])
    result.update(status=status, lifecycle=lc.trail,
                  decision={"status": status, "reasons": reasons, "conditions": conds, "rule": DECISION_RULE})
    result["manifest"] = manifest(params=spec.model_dump(mode="json"),
                                  datasets={spec.sample.dataset: meta_full.get("version")},
                                  seeds={"random_seed": spec.random_seed})
    result["runtime_s"] = round(time.time() - t_start, 2)
    return result
