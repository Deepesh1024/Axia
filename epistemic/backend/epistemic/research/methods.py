"""Deterministic statistical methods (principle C: no LLM computes anything).

Every function returns plain dicts with the numbers AND a `method` string
describing exactly how each uncertainty figure was obtained (principle F).
Functions take a panel DataFrame with columns: entity_key, bucket (calendar
quarter of the signal date), signal_date, the signal x, outcome y, controls.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import statsmodels.api as sm
from scipy import stats


def _clean(df: pd.DataFrame, cols: list[str]) -> pd.DataFrame:
    return df.dropna(subset=cols).replace([np.inf, -np.inf], np.nan).dropna(subset=cols)


def winsorize_by_bucket(df: pd.DataFrame, cols: list[str], p: float) -> pd.DataFrame:
    if p <= 0:
        return df
    out = df.copy()
    for c in cols:
        lo = out.groupby("bucket")[c].transform(lambda s: s.quantile(p))
        hi = out.groupby("bucket")[c].transform(lambda s: s.quantile(1 - p))
        out[c] = out[c].clip(lo, hi)
    return out


def newey_west_mean(x: np.ndarray, lags: int) -> dict:
    x = np.asarray(x, dtype=float)
    x = x[~np.isnan(x)]
    n = len(x)
    if n < 3:
        return {"mean": float(np.mean(x)) if n else None, "se": None, "t": None, "p": None, "n": n}
    mu = x.mean()
    e = x - mu
    gamma0 = e @ e / n
    s = gamma0
    for L in range(1, min(lags, n - 1) + 1):
        w = 1 - L / (lags + 1)
        s += 2 * w * (e[L:] @ e[:-L]) / n
    se = np.sqrt(max(s, 1e-18) / n)
    t = mu / se
    p = 2 * stats.t.sf(abs(t), df=n - 1)
    return {"mean": float(mu), "se": float(se), "t": float(t), "p": float(p), "n": n}


def pooled_ols(df: pd.DataFrame, y: str, x: str, controls: list[str], time_fe: bool = True) -> dict:
    cols = [y, x, *controls]
    d = _clean(df, cols)
    if len(d) < 30:
        return {"ok": False, "reason": f"only {len(d)} complete observations"}
    X = d[[x, *controls]].astype(float)
    if time_fe:
        X = pd.concat([X, pd.get_dummies(d["bucket"], prefix="t", drop_first=True, dtype=float)], axis=1)
    X = sm.add_constant(X, has_constant="add")
    groups_firm = pd.factorize(d["entity_key"])[0]
    groups_time = pd.factorize(d["bucket"])[0]
    n_firms, n_times = len(set(groups_firm)), len(set(groups_time))
    model = sm.OLS(d[y].astype(float), X)
    if n_firms >= 10 and n_times >= 10:
        res = model.fit(cov_type="cluster", cov_kwds={"groups": np.column_stack([groups_firm, groups_time])})
        se_method = "two-way clustered (firm, quarter) standard errors, statsmodels cluster cov"
    else:
        res = model.fit(cov_type="cluster", cov_kwds={"groups": groups_firm})
        se_method = "firm-clustered standard errors (too few clusters for two-way)"
    ci = res.conf_int().loc[x]
    return {
        "ok": True, "coef": float(res.params[x]), "se": float(res.bse[x]), "t": float(res.tvalues[x]),
        "p": float(res.pvalues[x]), "ci95": [float(ci[0]), float(ci[1])], "n_obs": int(res.nobs),
        "n_firms": n_firms, "n_periods": n_times, "r2": float(res.rsquared),
        "controls": {c: {"coef": float(res.params[c]), "t": float(res.tvalues[c])} for c in controls},
        "time_fixed_effects": time_fe,
        "method": f"Pooled OLS of {y} on {x} + controls{' + quarter fixed effects' if time_fe else ''}; {se_method}.",
    }


def fama_macbeth(df: pd.DataFrame, y: str, x: str, controls: list[str], min_obs: int = 8, nw_lags: int = 4) -> dict:
    cols = [y, x, *controls]
    d = _clean(df, cols)
    slopes, buckets = [], []
    for b, g in d.groupby("bucket"):
        if len(g) < max(min_obs, len(controls) + 3):
            continue
        X = np.column_stack([np.ones(len(g)), g[[x, *controls]].to_numpy(dtype=float)])
        if np.linalg.matrix_rank(X) < X.shape[1]:
            continue
        beta = np.linalg.lstsq(X, g[y].to_numpy(dtype=float), rcond=None)[0]
        if np.isfinite(beta[1]):
            slopes.append(float(beta[1]))
            buckets.append(b)
    if len(slopes) < 6:
        return {"ok": False, "reason": f"only {len(slopes)} cross-sections with >= {min_obs} firms"}
    nw = newey_west_mean(np.array(slopes), nw_lags)
    return {"ok": True, "mean_slope": nw["mean"], "se": nw["se"], "t": nw["t"], "p": nw["p"],
            "n_periods": len(slopes), "share_negative": float(np.mean(np.array(slopes) < 0)),
            "series": [{"bucket": b, "slope": s} for b, s in zip(buckets, slopes)],
            "method": (f"Fama-MacBeth: per-quarter cross-sectional OLS (>= {min_obs} firms), time-series mean of slopes; "
                       f"Newey-West SE with {nw_lags} lags because 4-quarter-ahead outcomes overlap.")}


def sort_spread(df: pd.DataFrame, y: str, x: str, n_groups: int = 3, min_obs: int = 9, nw_lags: int = 4,
                n_boot: int = 1000, seed: int = 7) -> dict:
    d = _clean(df, [y, x])
    rows = []
    for b, g in d.groupby("bucket"):
        if len(g) < min_obs:
            continue
        ranks = g[x].rank(method="first")
        grp = np.ceil(ranks / len(g) * n_groups).clip(1, n_groups)
        means = g.groupby(grp)[y].mean()
        if 1 in means and n_groups in means:
            rows.append({"bucket": b, "low": float(means[1]), "high": float(means[n_groups]),
                         "spread": float(means[n_groups] - means[1])})
    if len(rows) < 6:
        return {"ok": False, "reason": f"only {len(rows)} quarters with >= {min_obs} firms"}
    sp = np.array([r["spread"] for r in rows])
    nw = newey_west_mean(sp, nw_lags)
    rng = np.random.default_rng(seed)
    block = 4
    boots = []
    for _ in range(n_boot):  # moving-block bootstrap over quarters
        idx = []
        while len(idx) < len(sp):
            st = rng.integers(0, max(1, len(sp) - block + 1))
            idx.extend(range(st, min(st + block, len(sp))))
        boots.append(sp[idx[:len(sp)]].mean())
    lo, hi = np.percentile(boots, [2.5, 97.5])
    return {"ok": True, "mean_spread_high_minus_low": nw["mean"], "t_nw": nw["t"], "p_nw": nw["p"],
            "ci95_block_bootstrap": [float(lo), float(hi)], "n_periods": len(rows), "n_groups": n_groups,
            "share_negative": float(np.mean(sp < 0)), "series": rows,
            "method": (f"Each quarter, sort firms into {n_groups} groups by {x}; spread = mean {y} of top group minus "
                       f"bottom group. NW({nw_lags}) t-stat on the spread series; 95% CI from a moving-block bootstrap "
                       f"(block={block} quarters, {n_boot} draws, seed={seed}).")}


def permutation_test(df: pd.DataFrame, y: str, x: str, controls: list[str], n_perm: int = 500, seed: int = 11,
                     min_obs: int = 8) -> dict:
    """Shuffle x within each quarter (keeps time structure and controls) and recompute the FM mean slope."""
    d = _clean(df, [y, x, *controls]).copy()
    base = fama_macbeth(d, y, x, controls, min_obs=min_obs)
    if not base.get("ok"):
        return {"ok": False, "reason": base.get("reason")}
    rng = np.random.default_rng(seed)
    obs = base["mean_slope"]
    null = []
    for _ in range(n_perm):
        d["_xp"] = d.groupby("bucket")[x].transform(lambda s: rng.permutation(s.values))
        r = fama_macbeth(d, y, "_xp", controls, min_obs=min_obs)
        if r.get("ok"):
            null.append(r["mean_slope"])
    null = np.array(null)
    p = (1 + np.sum(np.abs(null) >= abs(obs))) / (1 + len(null))
    return {"ok": True, "observed_mean_slope": obs, "p_two_sided": float(p), "n_permutations": len(null),
            "null_quantiles": {q: float(np.quantile(null, q)) for q in (0.025, 0.5, 0.975)},
            "method": (f"Within-quarter permutation of {x} ({len(null)} draws, seed={seed}); p = (1 + #|null| >= |obs|)/(1 + n). "
                       "Tests the null of no cross-sectional association while preserving each quarter's distribution.")}


def walk_forward(df: pd.DataFrame, y: str, x: str, controls: list[str], min_train_periods: int = 12,
                 outcome_avail_col: str = "outcome_available_at") -> dict:
    """Expanding window. To predict quarter b we fit only on rows whose OUTCOME was already
    observable before the first signal date in b (prevents leakage via overlapping horizons)."""
    d = _clean(df, [y, x, *controls]).copy()
    if outcome_avail_col not in d.columns:
        return {"ok": False, "reason": f"missing {outcome_avail_col}"}
    buckets = sorted(d["bucket"].unique())
    ics, preds_rows = [], []
    for b in buckets:
        test = d[d["bucket"] == b]
        t0 = test["signal_date"].min()
        train = d[d[outcome_avail_col] < t0]
        if train["bucket"].nunique() < min_train_periods or len(test) < 6:
            continue
        X = sm.add_constant(train[[x, *controls]].astype(float), has_constant="add")
        r = sm.OLS(train[y].astype(float), X).fit()
        Xt = sm.add_constant(test[[x, *controls]].astype(float), has_constant="add")
        pred = r.predict(Xt)
        ic = stats.spearmanr(pred, test[y]).statistic
        if np.isfinite(ic):
            ics.append(float(ic))
            preds_rows.append({"bucket": b, "rank_ic": float(ic), "train_rows": int(len(train)),
                               "coef_signal": float(r.params[x])})
    if len(ics) < 4:
        return {"ok": False, "reason": f"only {len(ics)} out-of-sample quarters"}
    nw = newey_west_mean(np.array(ics), 4)
    return {"ok": True, "mean_oos_rank_ic": nw["mean"], "t_nw": nw["t"], "p_nw": nw["p"], "n_oos_periods": len(ics),
            "share_positive_ic": float(np.mean(np.array(ics) > 0)),
            "coef_sign_stability": float(np.mean(np.sign([r["coef_signal"] for r in preds_rows]) ==
                                               np.sign(preds_rows[-1]["coef_signal"]))),
            "series": preds_rows,
            "method": (f"Expanding-window walk-forward; train only on rows whose outcome was observable before the test "
                       f"quarter's first signal date; min {min_train_periods} training quarters; Spearman rank IC "
                       f"between OOS predictions and realised {y}; NW(4) t-stat on the IC series.")}


def change_points(series: list[float], labels: list[str], max_cp: int = 2, n_perm: int = 500, seed: int = 3) -> dict:
    """Binary segmentation on mean shifts; each split's significance from a permutation CUSUM test."""
    x = np.asarray(series, dtype=float)
    rng = np.random.default_rng(seed)

    def best_split(a):
        n = len(a)
        if n < 8:
            return None, 0.0
        c = np.cumsum(a - a.mean())
        k = np.arange(1, n)
        stat = np.abs(c[:-1]) / np.sqrt(k * (n - k) / n)
        i = int(np.argmax(stat[2:-2]) + 2) if n > 6 else int(np.argmax(stat))
        return i + 1, float(stat[i])

    found = []
    segments = [(0, len(x))]
    for _ in range(max_cp):
        best = None
        for (s, e) in segments:
            k, st = best_split(x[s:e])
            if k is None:
                continue
            null = [best_split(rng.permutation(x[s:e]))[1] for _ in range(n_perm)]
            p = (1 + sum(n_ >= st for n_ in null)) / (1 + n_perm)
            if best is None or p < best[2]:
                best = (s, e, p, s + k, st)
        if best is None or best[2] > 0.05:
            break
        s, e, p, k, st = best
        found.append({"index": k, "at": labels[k] if k < len(labels) else None, "p_perm": float(p),
                      "mean_before": float(x[s:k].mean()), "mean_after": float(x[k:e].mean())})
        segments.remove((s, e))
        segments += [(s, k), (k, e)]
    return {"change_points": found,
            "method": (f"Binary segmentation (max {max_cp}) on mean shifts using the standardised CUSUM statistic; each "
                       f"split's p-value from {n_perm} permutations of the segment (seed={seed}); accept if p <= 0.05.")}


def regime_split(df: pd.DataFrame, y: str, x: str, controls: list[str]) -> dict:
    """Regime = sign of the cross-sectional median revenue growth in that quarter (known at the time)."""
    d = df.copy()
    med = d.groupby("bucket")["rev_growth"].transform("median")
    d["_regime"] = np.where(med >= 0, "industry_expanding", "industry_contracting")
    out = {}
    for reg, g in d.groupby("_regime"):
        out[reg] = fama_macbeth(g, y, x, controls)
        out[reg].pop("series", None)
    return {"regimes": out, "method": "Quarters split by the sign of the contemporaneous cross-sectional median YoY "
                                      "revenue growth; Fama-MacBeth within each regime."}


def event_study(prices_long: pd.DataFrame, events: pd.DataFrame, pre: int = 5, post: int = 63) -> dict:
    """Market-adjusted (vs equal-weighted universe) cumulative abnormal returns around event dates.
    events: columns entity_key, event_date (first trading day the event is usable)."""
    if prices_long.empty or events.empty:
        return {"ok": False, "reason": "no prices or no events"}
    px = prices_long.pivot(index="date", columns="entity_key", values="adj_close").sort_index()
    rets = px.pct_change(fill_method=None)
    ar = rets.sub(rets.mean(axis=1), axis=0)
    dates = px.index
    paths = []
    for _, e in events.iterrows():
        k = e["entity_key"]
        if k not in ar.columns:
            continue
        j = dates.searchsorted(pd.Timestamp(e["event_date"]).tz_localize(None) if pd.Timestamp(e["event_date"]).tzinfo else pd.Timestamp(e["event_date"]))
        if j - pre < 1 or j + post >= len(dates):
            continue
        seg = ar[k].iloc[j - pre:j + post + 1].values
        if np.isnan(seg).mean() > 0.2:
            continue
        paths.append(np.nancumsum(seg))
    if len(paths) < 10:
        return {"ok": False, "reason": f"only {len(paths)} usable events"}
    P = np.vstack(paths)
    caar = P.mean(axis=0)
    se = P.std(axis=0, ddof=1) / np.sqrt(len(P))
    final = P[:, -1]
    t = final.mean() / (final.std(ddof=1) / np.sqrt(len(final)))
    return {"ok": True, "n_events": len(P), "caar": caar.tolist(), "se": se.tolist(), "rel_days": list(range(-pre, post + 1)),
            "car_end_mean": float(final.mean()), "t_cross_sectional": float(t),
            "p": float(2 * stats.t.sf(abs(t), df=len(final) - 1)),
            "method": ("Market-adjusted abnormal return = stock return minus equal-weighted universe return; CAR summed "
                       f"from day -{pre} to +{post}; cross-sectional t-test on CAR(+{post}). Ignores event clustering "
                       "in calendar time (overlapping events inflate t); see audit.")}


def holm(pvals: dict[str, float]) -> dict[str, float]:
    items = sorted(((k, v) for k, v in pvals.items() if v is not None), key=lambda kv: kv[1])
    m = len(items)
    out, running = {}, 0.0
    for i, (k, p) in enumerate(items):
        adj = min(1.0, (m - i) * p)
        running = max(running, adj)
        out[k] = running
    return out


def benjamini_hochberg(pvals: list[float]) -> list[float]:
    p = np.asarray(pvals, dtype=float)
    n = len(p)
    if n == 0:
        return []
    order = np.argsort(p)
    ranked = p[order] * n / (np.arange(n) + 1)
    adj = np.minimum.accumulate(ranked[::-1])[::-1].clip(0, 1)
    out = np.empty(n)
    out[order] = adj
    return out.tolist()
