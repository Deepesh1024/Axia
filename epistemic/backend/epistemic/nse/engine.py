"""Decision engine (DESIGN.md §4-§9): walk-forward models, jury pooling, empirical-Bayes sector
confidence, tiers, paper portfolio, scoring. Everything here is deterministic code; Gemini's juror
probabilities enter only through `extra_jurors` for LIVE weeks (§6b).

PRE-REGISTERED CONSTANTS (fixed in DESIGN.md before any replay was run; do not tune on results).
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy import stats
from sklearn.linear_model import LogisticRegression, Ridge

from .features import JURORS, STOCK_FEATURES
from .universe import VERIFIED_FROM

PREREG = {
    "registered": "2026-11-28 (DESIGN.md v0.2, before the first replay run)",
    "min_train_weeks": 16, "train_window_weeks": 104, "logit_C": 0.3, "ridge_alpha": 10.0,
    "calibration_window_weeks": 26, "calibration_min_weeks": 8,
    "hedge_eta": 5.0, "init_weights": {"main": 0.5, "M1_momentum": 0.1, "M2_reversal": 0.1, "M3_risk": 0.1,
                                        "M4_conviction": 0.1, "gemini": 0.1},
    "conf_half_life_weeks": 13, "kappa_grid": [2, 5, 10, 20, 40, 80, 160],
    "cost_round_trip": 0.003,
    "tiers": {"prescribe": {"p": 0.60, "mu_x_cost": 2, "C": 0.90, "agree": 3},
              "recommend": {"p": 0.55, "mu_x_cost": 1, "C": 0.75},
              "not_advised": {"p": 0.45, "C": 0.75}, "insufficient_C": 0.75, "ci_width_insufficient": 0.20},
    "contested_gap": 0.15,
    "portfolio": {"capital": 1_000_000, "stock_cap": 0.10, "group_cap": 0.30, "no_trade_band": 0.02},
    "skill_claim": "52-week BSS > 0 with 90% block-bootstrap CI excluding 0 AND Diebold-Mariano vs base rate p < alpha",
    "family": {"variants_tested": ["H1 (1-week)", "H4 (4-week, PREREG-H4)"], "alpha_family": 0.05, "alpha_per_test": 0.025,
               "correction": "Bonferroni"},
}


def _logit(p):
    p = np.clip(p, 1e-4, 1 - 1e-4)
    return np.log(p / (1 - p))


def _sigmoid(x):
    return 1 / (1 + np.exp(-x))


# ------------------------------------------------------------------ walk-forward models
def walk_forward(panel: pd.DataFrame, dates: list) -> pd.DataFrame:
    zcols = [c + "_z" for c in STOCK_FEATURES]
    groups = sorted(panel["group"].unique())
    out = []
    oos_hist = []  # (week, p_raw, y) for Platt calibration
    for k, t in enumerate(dates):
        cur = panel[panel["decision_date"] == t]
        if cur.empty:
            continue
        # labels known at t: exit_date <= t
        train = panel[(panel["exit_date"] <= t) & panel["y"].notna()]
        train_weeks = sorted(train["decision_date"].unique())[-PREREG["train_window_weeks"]:]
        train = train[train["decision_date"].isin(train_weeks)]
        res = cur[["decision_date", "symbol", "name", "group"]].copy()
        if len(train_weeks) < PREREG["min_train_weeks"]:
            continue
        Xg = lambda d: np.column_stack([d[zcols].to_numpy(), *(d["group"].eq(g).to_numpy(float) for g in groups[1:])])
        m = LogisticRegression(C=PREREG["logit_C"], max_iter=500).fit(Xg(train), train["y"].astype(int))
        res["p_raw"] = m.predict_proba(Xg(cur))[:, 1]
        # Platt calibration on recent out-of-sample predictions only
        known = [h for h in oos_hist if h[3] <= t]  # only labels resolved by the decision date
        kw = set(sorted({h[0] for h in known})[-PREREG["calibration_window_weeks"]:])
        recent = [h for h in known if h[0] in kw]
        if len(kw) >= PREREG["calibration_min_weeks"]:
            lr = np.array([[_logit(h[1])] for h in recent])
            yy = np.array([h[2] for h in recent])
            cal = LogisticRegression(C=1.0).fit(lr, yy)
            res["p_main"] = cal.predict_proba(_logit(res["p_raw"].to_numpy()).reshape(-1, 1))[:, 1]
            res["calibrated"] = True
        else:
            res["p_main"] = res["p_raw"]
            res["calibrated"] = False
        coefs = dict(zip([c[:-2] for c in zcols], m.coef_[0][:len(zcols)]))
        res["contrib"] = [{f: float(coefs[f] * row[f + "_z"]) for f in STOCK_FEATURES} for _, row in cur.iterrows()]
        for jn, feats in JURORS.items():
            zc = [f + "_z" for f in feats]
            mj = LogisticRegression(C=PREREG["logit_C"], max_iter=300).fit(train[zc], train["y"].astype(int))
            res[f"p_{jn}"] = mj.predict_proba(cur[zc])[:, 1]
        rg = Ridge(alpha=PREREG["ridge_alpha"]).fit(Xg(train), train["excess"].clip(-0.15, 0.15))
        res["mu"] = rg.predict(Xg(cur))
        resid = train["excess"].clip(-0.15, 0.15) - rg.predict(Xg(train))
        res["sigma"] = float(np.std(resid))
        res["base_rate"] = float(train["y"].mean())
        res["n_train_rows"] = len(train)
        res["n_train_weeks"] = len(train_weeks)
        for c in ("y", "excess", "ret", "nifty_ret", "entry_date", "exit_date", "rev_1w"):
            res[c] = cur[c].to_numpy() if c in cur else np.nan
        res["features"] = [{f: (None if pd.isna(row[f]) else float(row[f])) for f in STOCK_FEATURES} for _, row in cur.iterrows()]
        out.append(res)
        lab = res.dropna(subset=["y"])
        oos_hist += [(t, p, int(y), ex) for p, y, ex in zip(lab["p_raw"], lab["y"], lab["exit_date"])]
    return pd.concat(out, ignore_index=True) if out else pd.DataFrame()


# ------------------------------------------------------------------ jury (Hedge-weighted log pool)
def jury(pred: pd.DataFrame, dates: list, extra_jurors: dict | None = None) -> tuple[pd.DataFrame, list]:
    names = ["main", *JURORS.keys()]
    w = {n: PREREG["init_weights"][n] for n in names}
    hist = []
    pred = pred.copy()
    pred["p_star"] = np.nan
    cols = {"main": "p_main", **{j: f"p_{j}" for j in JURORS}}
    pending: list = []  # weeks whose outcomes have not yet resolved
    for t in dates:
        m = pred["decision_date"] == t
        if not m.any():
            continue
        # apply Hedge updates for every earlier week whose labels resolved by t (exit_date <= t)
        still = []
        for wk in pending:
            lab = pred[(pred["decision_date"] == wk)].dropna(subset=["y"])
            if len(lab) and (lab["exit_date"] <= t).all():
                for n in names:
                    brier = float(np.mean((lab[cols[n]] - lab["y"]) ** 2))
                    w[n] *= math.exp(-PREREG["hedge_eta"] * brier)
                s_ = sum(w.values())
                w = {n: v / s_ for n, v in w.items()}
            else:
                still.append(wk)
        pending = still
        active = dict(w)
        extra = (extra_jurors or {}).get(pd.Timestamp(t))
        if extra is not None:
            active["gemini"] = PREREG["init_weights"]["gemini"]
        tot = sum(active.values())
        z = sum((active[n] / tot) * _logit(pred.loc[m, cols[n]].to_numpy()) for n in names)
        if extra is not None:
            gp = pred.loc[m, "symbol"].map(extra).to_numpy(dtype=float)
            has = np.isfinite(gp)
            z = np.where(has, z + (active["gemini"] / tot) * _logit(np.where(has, gp, 0.5)), z * tot / (tot - active["gemini"]))
            pred.loc[m, "p_gemini"] = gp
        pred.loc[m, "p_star"] = _sigmoid(z)
        hist.append({"decision_date": t, "weights": {n: active[n] / tot for n in active}})
        pending.append(t)
    return pred, hist


# ------------------------------------------------------------------ empirical-Bayes sector confidence
def _relative_hits(d: pd.DataFrame, col: str = "p_star") -> pd.Series:
    pm = d.groupby("decision_date")[col].transform("median")
    em = d.groupby("decision_date")["excess"].transform("median")
    return ((d[col] > pm) == (d["excess"] > em)).astype(float)

def _icc(df: pd.DataFrame) -> float:
    """One-way ANOVA intraclass correlation of hits within sector-week clusters."""
    g = df.groupby(["decision_date", "group"])["hit"]
    k = g.size()
    k = k[k > 1]
    if len(k) < 5:
        return 0.0
    d = df.set_index(["decision_date", "group"]).loc[k.index]
    gm = d["hit"].mean()
    means = d.groupby(level=[0, 1])["hit"].mean()
    msb = (k * (means - gm) ** 2).sum() / (len(k) - 1)
    msw = ((d["hit"] - means.reindex(d.index).to_numpy()) ** 2).sum() / (k.sum() - len(k))
    k0 = (k.sum() - (k ** 2).sum() / k.sum()) / (len(k) - 1)
    icc = (msb - msw) / (msb + (k0 - 1) * msw) if (msb + (k0 - 1) * msw) > 0 else 0.0
    return float(max(0.0, icc))


def _fit_kappa(h: np.ndarray, n: np.ndarray, pbar: float) -> float:
    best, best_ll = 20.0, -np.inf
    for kappa in PREREG["kappa_grid"]:
        a, b = kappa * pbar, kappa * (1 - pbar)
        ll = sum(stats.betabinom.logpmf(int(round(hh)), int(round(nn)), a, b) for hh, nn in zip(h, n) if nn >= 1)
        if ll > best_ll:
            best, best_ll = float(kappa), ll
    return best


def sector_confidence(scored: pd.DataFrame, asof) -> dict:
    """Uses only weeks whose outcome was known at `asof` and inside the verified-membership window."""
    d = scored[(scored["exit_date"] <= asof) & scored["y"].notna() &
               (scored["decision_date"] >= pd.Timestamp(VERIFIED_FROM))].copy()
    if d.empty:
        return {"asof": str(pd.Timestamp(asof).date()), "sectors": {}, "pooled": None}
    # Cross-sectional ("relative") hit: was the stock ranked above this week's median p* AND did it beat this
    # week's median excess return (or both below)? Base rate is 50% by construction, so guessing the majority
    # outcome earns nothing. (Changed from an absolute p>0.5 hit after the first run: that definition rewarded
    # base-rate guessing. Logged in DESIGN.md §14.)
    d["hit"] = _relative_hits(d)
    age = (pd.Timestamp(asof) - d["decision_date"]).dt.days / 7.0
    d["w"] = 0.5 ** (age / PREREG["conf_half_life_weeks"])
    rho = _icc(d)
    pbar = float((d["hit"] * d["w"]).sum() / d["w"].sum())
    per = {}
    raw_h, raw_n = [], []
    for g, x in d.groupby("group"):
        m = x.groupby("decision_date").size().mean()
        deff = 1 + (m - 1) * rho
        n_eff = x["w"].sum() / deff
        h_eff = (x["hit"] * x["w"]).sum() / deff
        per[g] = {"n_calls": int(len(x)), "n_weeks": int(x["decision_date"].nunique()), "n_eff": float(n_eff),
                  "h_eff": float(h_eff), "design_effect": float(deff),
                  "raw_hit_rate": float(x["hit"].mean()),
                  "brier": float(np.mean((x["p_star"] - x["y"]) ** 2)),
                  "brier_base": float(np.mean((x["base_rate"] - x["y"]) ** 2))}
        raw_h.append(h_eff)
        raw_n.append(n_eff)
    kappa = _fit_kappa(np.array(raw_h), np.array(raw_n), pbar)
    for g, v in per.items():
        a = kappa * pbar + v["h_eff"]
        b = kappa * (1 - pbar) + v["n_eff"] - v["h_eff"]
        lo, hi = stats.beta.ppf([0.05, 0.95], a, b)
        v.update({"posterior_mean": float(a / (a + b)), "ci90": [float(lo), float(hi)],
                  "C": float(1 - stats.beta.cdf(0.5, a, b)),
                  "bss": float(1 - v["brier"] / v["brier_base"]) if v["brier_base"] > 0 else None,
                  "insufficient": bool(hi - lo > PREREG["tiers"]["ci_width_insufficient"])})
        last4 = sorted(d["decision_date"].unique())[-4:]
        x4 = d[(d["group"] == g) & d["decision_date"].isin(last4)]
        v["last4"] = {"hits": int(x4["hit"].sum()), "calls": int(len(x4))}
    return {"asof": str(pd.Timestamp(asof).date()), "sectors": per, "pooled_hit_rate": pbar, "icc": rho,
            "kappa": kappa,
            "hit_definition": "cross-sectional: above-median p* vs above-median realised excess within the same week",
            "method": ("Empirical-Bayes beta-binomial: hits weighted by recency (half-life 13 weeks), deflated by the "
                       "design effect 1+(m-1)ρ for within-sector-week correlation; prior Beta(κ·p̄, κ·(1-p̄)) with κ "
                       "chosen by marginal likelihood; C = P(hit rate > 0.5 | data).")}


# ------------------------------------------------------------------ tiers
def tier_row(r, conf: dict) -> tuple[str, list[str]]:
    T = PREREG["tiers"]
    c = PREREG["cost_round_trip"]
    s = conf.get("sectors", {}).get(r["group"])
    reasons = []
    C = s["C"] if s else 0.0
    if not s or s["insufficient"] or C < T["insufficient_C"]:
        reasons.append(f"sector track record not proven (C={C:.2f}" + (", interval too wide" if s and s["insufficient"] else "") + ")")
        return "INSUFFICIENT_EVIDENCE", reasons
    p, mu = r["p_star"], r["mu"]
    agree = sum(np.sign(r[f"p_{j}"] - 0.5) == np.sign(p - 0.5) for j in JURORS)
    contested = pd.notna(r.get("p_gemini")) and (r["p_gemini"] - 0.5) * (r["p_main"] - 0.5) < 0 and \
        abs(r["p_gemini"] - 0.5) > PREREG["contested_gap"] and abs(r["p_main"] - 0.5) > PREREG["contested_gap"]
    if contested:
        reasons.append("Gemini juror and quant model strongly disagree")
    pr, rc, na = T["prescribe"], T["recommend"], T["not_advised"]
    if p >= pr["p"] and mu > pr["mu_x_cost"] * c and C >= pr["C"] and agree >= pr["agree"] and not contested:
        return "PRESCRIBE", [f"p={p:.2f}, expected excess {mu:+.2%} > 2x cost, sector C={C:.2f}, {agree}/4 jurors agree"]
    if p >= rc["p"] and mu > rc["mu_x_cost"] * c and C >= rc["C"]:
        return "RECOMMEND", reasons + [f"p={p:.2f}, expected excess {mu:+.2%} > cost, sector C={C:.2f}"]
    if p <= na["p"] and C >= na["C"]:
        return "NOT_ADVISED", reasons + [f"p={p:.2f} (likely to lag Nifty), sector C={C:.2f}"]
    return "NEUTRAL", reasons + [f"p={p:.2f}, expected excess {mu:+.2%}: no edge after costs"]


# ------------------------------------------------------------------ scoring
def _nw_se(x: np.ndarray, lags: int = 2) -> float:
    x = x - x.mean()
    n = len(x)
    s = x @ x / n
    for L in range(1, min(lags, n - 1) + 1):
        s += 2 * (1 - L / (lags + 1)) * (x[L:] @ x[:-L]) / n
    return math.sqrt(max(s, 1e-18) / n)


def score(scored: pd.DataFrame, label: str) -> dict:
    d = scored.dropna(subset=["y"]).copy()
    if d.empty:
        return {"label": label, "n_calls": 0}
    y = d["y"].astype(float).to_numpy()
    out = {"label": label, "n_calls": int(len(d)), "n_weeks": int(d["decision_date"].nunique())}
    models = {"jury (p*)": d["p_star"], "main model": d["p_main"], **{j: d[f"p_{j}"] for j in JURORS},
              "B0 coin flip": pd.Series(0.5, index=d.index), "B1 base rate": d["base_rate"],
              "B2 winners continue": 0.5 + 0.05 * np.sign(d["rev_1w"]), "B3 losers rebound": 0.5 - 0.05 * np.sign(d["rev_1w"])}
    base_loss = (d["base_rate"] - d["y"]) ** 2
    rng = np.random.default_rng(7)
    weeks = sorted(d["decision_date"].unique())
    table = []
    for name, p in models.items():
        loss = (p - d["y"]) ** 2
        hit = ((p > 0.5).astype(int) == d["y"].astype(int)) if name not in ("B0 coin flip",) else pd.Series(np.nan, index=d.index)
        bss = 1 - loss.mean() / base_loss.mean()
        diff_w = (loss - base_loss).groupby(d["decision_date"]).mean().to_numpy()  # weekly loss differential
        dm_t = diff_w.mean() / _nw_se(diff_w) if len(diff_w) > 3 else np.nan
        dm_p = float(2 * stats.t.sf(abs(dm_t), df=len(diff_w) - 1)) if np.isfinite(dm_t) else None
        boots = []
        lw = loss.groupby(d["decision_date"]).mean()
        bw = base_loss.groupby(d["decision_date"]).mean()
        for _ in range(500):  # moving-block bootstrap over weeks (block 4)
            idx = []
            while len(idx) < len(weeks):
                s0 = rng.integers(0, max(1, len(weeks) - 3))
                idx.extend(range(s0, min(s0 + 4, len(weeks))))
            idx = idx[:len(weeks)]
            boots.append(1 - lw.iloc[idx].mean() / bw.iloc[idx].mean())
        rel = None
        if name not in ("B0 coin flip", "B1 base rate"):
            tmp = d.assign(_p=p.to_numpy())
            rel = float(_relative_hits(tmp, "_p").mean())
        table.append({"model": name, "brier": float(loss.mean()), "bss_vs_base_rate": float(bss),
                      "relative_hit_rate": rel,
                      "bss_ci90": [float(np.percentile(boots, 5)), float(np.percentile(boots, 95))],
                      "hit_rate": None if hit.isna().all() else float(hit.mean()),
                      "dm_t_vs_base_rate": None if not np.isfinite(dm_t) else float(dm_t), "dm_p": dm_p})
    out["models"] = table
    # calibration bins for the jury
    bins = np.linspace(0, 1, 11)
    cb = []
    for lo, hi in zip(bins[:-1], bins[1:]):
        m = (d["p_star"] >= lo) & (d["p_star"] < hi)
        if m.sum() >= 10:
            cb.append({"bin": f"{lo:.1f}-{hi:.1f}", "mean_p": float(d.loc[m, "p_star"].mean()),
                       "observed": float(d.loc[m, "y"].mean()), "n": int(m.sum())})
    out["calibration"] = cb
    ic = d.groupby("decision_date").apply(lambda g: stats.spearmanr(g["mu"], g["excess"]).statistic if len(g) > 5 else np.nan,
                                          include_groups=False).dropna()
    out["rank_ic"] = {"mean": float(ic.mean()), "t_nw": float(ic.mean() / _nw_se(ic.to_numpy())) if len(ic) > 3 else None,
                      "n_weeks": int(len(ic))}
    jury_row = table[0]
    out["skill_claim"] = {
        "rule": PREREG["skill_claim"],
        "alpha": PREREG["family"]["alpha_per_test"],
        "met": bool(jury_row["bss_vs_base_rate"] > 0 and jury_row["bss_ci90"][0] > 0 and
                    (jury_row["dm_p"] or 1) < PREREG["family"]["alpha_per_test"]),
    }
    out["base_rate_outperform"] = float(d["y"].mean())
    out["methods"] = {"bss": "1 - Brier/Brier(base rate from each week's training window)",
                      "ci": "moving-block bootstrap over weeks (block 4, 500 draws, seed 7)",
                      "dm": "Diebold-Mariano on weekly mean Brier differential vs base rate, Newey-West (2 lags)",
                      "rank_ic": "weekly Spearman(mu, realised excess), NW t"}
    return out


# ------------------------------------------------------------------ paper portfolio
def portfolio(scored: pd.DataFrame, bundle: dict, start) -> dict:
    P = PREREG["portfolio"]
    c_side = PREREG["cost_round_trip"] / 2
    O, C = bundle["adj_open"], bundle["adj_close"]
    nb = bundle["niftybees"]
    T = bundle["trading_dates"]
    pos = {d: i for i, d in enumerate(T)}
    weeks = [t for t in sorted(scored["decision_date"].unique()) if t >= pd.Timestamp(start)]
    w_prev: dict = {}
    equity, bench, cost_total, turnover = 1.0, 1.0, 0.0, 0.0
    curve, holdings_log = [], []
    for k, t in enumerate(weeks):
        cur = scored[scored["decision_date"] == t]
        act = cur[cur["tier"].isin(["PRESCRIBE", "RECOMMEND"])].copy()
        tgt: dict = {}
        if len(act):
            raw = (act["mu"] / (act["sigma"] ** 2)).clip(lower=0)
            if raw.sum() > 0:
                wts = (raw / raw.sum()).clip(upper=P["stock_cap"])
                for (_, r), wv in zip(act.iterrows(), wts):
                    tgt[r["symbol"]] = float(wv)
                for g in set(act["group"]):
                    gs = [s for s in tgt if act.set_index("symbol").loc[s, "group"] == g]
                    tot = sum(tgt[s] for s in gs)
                    if tot > P["group_cap"]:
                        for s in gs:
                            tgt[s] *= P["group_cap"] / tot
        # no-trade band: keep previous weight if change is small and tier unchanged
        for s in set(w_prev) | set(tgt):
            if abs(tgt.get(s, 0) - w_prev.get(s, 0)) <= P["no_trade_band"] and s in w_prev and s in tgt:
                tgt[s] = w_prev[s]
        tgt["NIFTYBEES"] = max(0.0, 1 - sum(v for s, v in tgt.items() if s != "NIFTYBEES"))
        trade = sum(abs(tgt.get(s, 0) - w_prev.get(s, 0)) for s in set(tgt) | set(w_prev))
        cost = trade * c_side
        j = pos[t]
        if j + 1 >= len(T):
            holdings_log.append({"decision_date": str(t.date()), "weights": tgt, "live": True})
            break
        e = j + 1
        nxt = weeks[k + 1] if k + 1 < len(weeks) else None
        x = (pos[nxt] + 1) if nxt is not None and pos[nxt] + 1 < len(T) else len(T) - 1
        use_close = nxt is None or pos[nxt] + 1 >= len(T)

        def ret(px_o, px_c_or_o):
            return px_c_or_o / px_o - 1
        port_r = 0.0
        for s, wv in tgt.items():
            if s == "NIFTYBEES":
                r = ret(nb["adj_open"].iloc[e], (nb["adj_close"] if use_close else nb["adj_open"]).iloc[x])
            else:
                r = ret(O[s].iloc[e], (C[s] if use_close else O[s]).iloc[x])
            port_r += wv * (0.0 if not np.isfinite(r) else r)
        b_r = ret(nb["adj_open"].iloc[e], (nb["adj_close"] if use_close else nb["adj_open"]).iloc[x])
        equity *= (1 + port_r - cost)
        bench *= (1 + b_r)
        cost_total += cost
        turnover += trade
        curve.append({"decision_date": str(t.date()), "equity": equity, "benchmark": bench, "week_return": port_r - cost,
                      "bench_return": b_r, "n_active": len(tgt) - 1, "active_weight": 1 - tgt["NIFTYBEES"], "cost": cost})
        holdings_log.append({"decision_date": str(t.date()), "weights": tgt})
        w_prev = tgt
    rs = np.array([c["week_return"] for c in curve]) if curve else np.array([0.0])
    bs = np.array([c["bench_return"] for c in curve]) if curve else np.array([0.0])
    ex = rs - bs
    eq = np.array([c["equity"] for c in curve]) if curve else np.array([1.0])
    return {"curve": curve, "holdings": holdings_log,
            "metrics": {"total_return": float(equity - 1), "benchmark_return": float(bench - 1),
                        "excess_return": float(equity - bench), "weeks": len(curve),
                        "info_ratio_ann": float(ex.mean() / ex.std() * np.sqrt(52)) if ex.std() > 0 else None,
                        "max_drawdown": float((eq / np.maximum.accumulate(eq) - 1).min()) if len(eq) else 0.0,
                        "cost_drag": float(cost_total), "avg_weekly_turnover": float(turnover / max(1, len(curve))),
                        "avg_active_weight": float(np.mean([c["active_weight"] for c in curve])) if curve else 0.0},
            "method": ("Long-only; active names weighted by mu/sigma^2, capped 10%/stock and 30%/group; remainder in "
                       "NIFTYBEES; trades at Monday open; 0.15% cost per side on traded weight; no-trade band 2pp. "
                       "Paper only, no broker.")}
