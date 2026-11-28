"""Historical Analogue Engine (Module 4).

Retrieval methods over point-in-time firm-quarter states:
  structured   same cycle regime and same signal tercile, ranked by |signal difference|
  euclidean    standardised Euclidean distance on the state features
  mahalanobis  Mahalanobis distance (pooled covariance, ridge-regularised)
  trajectory   correlation distance between z-normalised 6-quarter revenue-growth paths
  embedding    cosine similarity of hashed bag-of-tokens describing the state
               (discretised features + recent event types); offline stand-in for
               learned text embeddings, pgvector-ready
  composite    mean rank across euclidean, trajectory and structured

Temporal integrity: candidates must have their outcome observable BEFORE the
query's signal date, so no analogue's "subsequent outcome" is from the future.

Analogues are never evidence of truth. `evaluate_methods()` measures how well
each retrieval method's analogue-mean predicts realised outcomes out of sample.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import stats
from sklearn.feature_extraction.text import HashingVectorizer

from ..config import settings
from ..llm.interface import gemini_embed

STATE = ["inv_growth", "rev_growth", "gross_margin", "gm_change_yoy", "inv_to_rev"]
METHODS = ["structured", "euclidean", "mahalanobis", "trajectory", "embedding", "composite"]
LIMITATIONS = [
    "Analogues show what followed similar-looking states; they are not causal evidence or proof.",
    "Small k and overlapping firms make analogue averages noisy; see the bootstrap interval.",
    "Similarity is only over the measured features; unmeasured context (product cycles, macro) can differ.",
    "The method ranking in evaluate_methods() is itself estimated on one dataset and may not generalise.",
]


def _prep(panel: pd.DataFrame) -> pd.DataFrame:
    d = panel.dropna(subset=STATE).copy()
    for c in STATE:
        lo, hi = d[c].quantile([0.01, 0.99])
        d[c] = d[c].clip(lo, hi)
    d = d.sort_values(["entity_key", "signal_date"])
    paths = {}
    for k, g in d.groupby("entity_key"):
        vals = g["rev_growth"].to_numpy()
        for j, idx in enumerate(g.index):
            paths[idx] = vals[j - 5:j + 1] if j >= 5 else None
    d["traj"] = pd.Series(paths)
    med = d.groupby("bucket")["rev_growth"].transform("median")
    d["regime"] = np.where(med >= 0, "expanding", "contracting")
    d["sig_tercile"] = d.groupby("bucket")["inv_minus_rev_growth"].transform(
        lambda s: pd.qcut(s.rank(method="first"), 3, labels=False) if len(s) >= 3 else 1)
    return d


def _state_text(row) -> str:
    def b(v, cuts, names):
        return names[int(np.searchsorted(cuts, v))]
    return " ".join([
        "inv_" + b(row["inv_growth"], [-0.1, 0.1, 0.3], ["falling", "flat", "rising", "surging"]),
        "rev_" + b(row["rev_growth"], [-0.1, 0.05, 0.25], ["falling", "flat", "rising", "surging"]),
        "gm_" + b(row["gross_margin"], [0.4, 0.55], ["low", "mid", "high"]),
        "gmchg_" + b(row["gm_change_yoy"], [-0.02, 0.02], ["down", "flat", "up"]),
        "regime_" + row["regime"], *(row.get("event_tokens") or []),
    ])


def _distances(method: str, q, pool: pd.DataFrame, mu, sd, cov_inv, hv) -> np.ndarray:
    Z = ((pool[STATE] - mu) / sd).to_numpy()
    zq = ((q[STATE] - mu) / sd).to_numpy(dtype=float)
    if method == "euclidean":
        return np.sqrt(((Z - zq) ** 2).sum(axis=1))
    if method == "mahalanobis":
        diff = pool[STATE].to_numpy() - q[STATE].to_numpy(dtype=float)
        return np.sqrt(np.einsum("ij,jk,ik->i", diff, cov_inv, diff).clip(0))
    if method == "structured":
        same = (pool["regime"].to_numpy() == q["regime"]) & (pool["sig_tercile"].to_numpy() == q["sig_tercile"])
        return np.where(same, 0, 10) + np.abs(pool["inv_minus_rev_growth"].to_numpy() - q["inv_minus_rev_growth"])
    if method == "trajectory":
        tq = q["traj"]
        if tq is None or np.std(tq) == 0:
            return np.full(len(pool), np.inf)
        tq = (tq - tq.mean()) / tq.std()
        out = np.full(len(pool), np.inf)
        for j, t in enumerate(pool["traj"].to_numpy()):
            if t is not None and np.std(t) > 0:
                out[j] = 1 - np.corrcoef(tq, (t - t.mean()) / t.std())[0, 1]
        return out
    if method == "embedding":
        texts = [_state_text(r) for _, r in pool.iterrows()]
        q_text = _state_text(q)
        uniq = list(dict.fromkeys([q_text, *texts]))
        emb = gemini_embed(uniq, model=settings.gemini_embedding_model)
        if emb is not None and len(emb) == len(uniq):
            lookup = {t: emb[i] for i, t in enumerate(uniq)}
            vq = lookup[q_text]
            V = np.vstack([lookup[t] for t in texts])
            return 1 - (V @ vq)
        V = hv.transform(texts)
        vq = hv.transform([q_text])
        return 1 - (V @ vq.T).toarray().ravel()
    if method == "composite":
        ranks = [stats.rankdata(_distances(m, q, pool, mu, sd, cov_inv, hv)) for m in ("euclidean", "trajectory", "structured")]
        return np.mean(ranks, axis=0)
    raise ValueError(method)


def find_analogues(panel: pd.DataFrame, entity_key: str, period_end: str | None = None, method: str = "composite",
                   k: int = 8, outcomes=("fwd_rev_growth_4q", "fwd_gm_change_4q", "fwd_excess_ret_63d"),
                   exclude_same_firm: bool = False, _prepped: pd.DataFrame | None = None) -> dict:
    d = _prepped if _prepped is not None else _prep(panel)
    rows = d[d["entity_key"] == entity_key]
    if period_end:
        rows = rows[rows["period_end"] == pd.Timestamp(period_end)]
    if rows.empty:
        return {"ok": False, "reason": "query firm-quarter not found or missing state features"}
    q = rows.iloc[-1]
    oc = [o for o in outcomes if o in d.columns]
    pool = d[(d["outcome_available_at"] < q["signal_date"]) & d[oc[0]].notna()] if "outcome_available_at" in d else d.iloc[:0]
    if exclude_same_firm:
        pool = pool[pool["entity_key"] != entity_key]
    if len(pool) < 30:
        return {"ok": False, "reason": f"only {len(pool)} candidates with outcomes known before the query date"}
    mu, sd = pool[STATE].mean(), pool[STATE].std().replace(0, 1)
    cov = np.cov(pool[STATE].to_numpy().T) + 1e-6 * np.eye(len(STATE))
    hv = HashingVectorizer(n_features=256, alternate_sign=False, norm="l2")
    dist = _distances(method, q, pool, mu, sd, np.linalg.inv(cov), hv)
    order = np.argsort(dist)[:k]
    sel = pool.iloc[order]
    zq = (q[STATE] - mu) / sd
    items = []
    for (idx, r), dd in zip(sel.iterrows(), dist[order]):
        zr = (r[STATE] - mu) / sd
        gap = (zr - zq).abs()
        items.append({
            "entity_key": r["entity_key"], "name": r.get("name"), "period_end": str(r["period_end"].date()),
            "signal_date": str(r["signal_date"].date()), "distance": float(dd),
            "matched_on": [c for c in STATE if gap[c] < 0.5], "differed_on": {c: float(r[c] - q[c]) for c in STATE if gap[c] >= 1.0},
            "state": {c: float(r[c]) for c in STATE}, "regime": r["regime"],
            "subsequent": {o: (None if pd.isna(r.get(o)) else float(r[o])) for o in oc},
        })
    summary = {}
    rng = np.random.default_rng(5)
    for o in oc:
        vals = sel[o].dropna().to_numpy()
        base = pool[o].dropna()
        if len(vals) >= 3:
            boots = [rng.choice(vals, len(vals)).mean() for _ in range(1000)]
            summary[o] = {"analogue_mean": float(vals.mean()), "ci90_bootstrap": [float(np.percentile(boots, 5)), float(np.percentile(boots, 95))],
                          "pool_mean": float(base.mean()), "pool_median": float(base.median()), "n": int(len(vals))}
    return {"ok": True, "method": method, "k": k, "query": {"entity_key": entity_key, "name": q.get("name"),
            "period_end": str(q["period_end"].date()), "signal_date": str(q["signal_date"].date()),
            "state": {c: float(q[c]) for c in STATE}, "regime": q["regime"]},
            "candidate_pool": int(len(pool)), "analogues": items, "outcome_summary": summary,
            "uncertainty_method": "Percentile bootstrap (1000 draws, seed 5) of the analogue mean; compare with the pool mean.",
            "limitations": LIMITATIONS}


def evaluate_methods(panel: pd.DataFrame, outcome: str = "fwd_rev_growth_4q", k: int = 8, n_queries: int = 150,
                     seed: int = 9) -> dict:
    """Out-of-time evaluation: queries sampled from the later 60% of quarters; each method predicts the
    outcome as its analogues' mean; score = Spearman IC vs realised outcome and MAE vs the pool-mean baseline."""
    d = _prep(panel)
    d = d[d[outcome].notna()]
    buckets = sorted(d["bucket"].unique())
    late = d[d["bucket"] >= buckets[int(len(buckets) * 0.4)]]
    rng = np.random.default_rng(seed)
    qidx = rng.choice(late.index, size=min(n_queries, len(late)), replace=False)
    res = {m: {"pred": [], "base": [], "real": []} for m in METHODS}
    for i in qidx:
        q = d.loc[i]
        pool = d[(d["outcome_available_at"] < q["signal_date"])]
        if len(pool) < 30:
            continue
        mu, sd = pool[STATE].mean(), pool[STATE].std().replace(0, 1)
        cov = np.cov(pool[STATE].to_numpy().T) + 1e-6 * np.eye(len(STATE))
        hv = HashingVectorizer(n_features=256, alternate_sign=False, norm="l2")
        cinv = np.linalg.inv(cov)
        for m in METHODS:
            dist = _distances(m, q, pool, mu, sd, cinv, hv)
            sel = pool.iloc[np.argsort(dist)[:k]]
            res[m]["pred"].append(sel[outcome].mean())
            res[m]["base"].append(pool[outcome].mean())
            res[m]["real"].append(q[outcome])
    table = []
    for m, r in res.items():
        if len(r["real"]) < 20:
            continue
        p, b, y = map(np.asarray, (r["pred"], r["base"], r["real"]))
        ic = stats.spearmanr(p, y).statistic
        mae, mae_b = float(np.mean(np.abs(p - y))), float(np.mean(np.abs(b - y)))
        boots = []
        for _ in range(500):
            s = rng.integers(0, len(y), len(y))
            boots.append(stats.spearmanr(p[s], y[s]).statistic)
        table.append({"method": m, "n_queries": int(len(y)), "spearman_ic": float(ic),
                      "ic_ci90": [float(np.nanpercentile(boots, 5)), float(np.nanpercentile(boots, 95))],
                      "mae": mae, "mae_pool_mean_baseline": mae_b, "mae_skill": float(1 - mae / mae_b)})
    return {"outcome": outcome, "k": k, "results": sorted(table, key=lambda r: -r["spearman_ic"]),
            "method": ("Queries sampled (seed 9) from the later 60% of quarters; candidates restricted to rows whose outcome "
                       "was observable before each query's signal date; IC CI from 500 bootstrap resamples of queries; "
                       "mae_skill = 1 - MAE/MAE(pool-mean baseline)."),
            "limitations": LIMITATIONS}


def industry_episodes(panel: pd.DataFrame, top: int = 6) -> dict:
    """Industry-level historical context: quarters with the most widespread inventory build, and what followed."""
    g = panel.groupby("bucket").agg(median_signal=("inv_minus_rev_growth", "median"),
                                     share_inv_outgrowing_rev=("inv_minus_rev_growth", lambda s: float((s > 0).mean())),
                                     median_fwd_rev_growth=("fwd_rev_growth_4q", "median"),
                                     median_fwd_gm_change=("fwd_gm_change_4q", "median"),
                                     n_firms=("entity_key", "nunique")).reset_index()
    g = g[g["n_firms"] >= 8]
    with_outcome = g.dropna(subset=["median_fwd_rev_growth"])
    rho = stats.spearmanr(with_outcome["median_signal"], with_outcome["median_fwd_rev_growth"]).statistic if len(with_outcome) > 8 else None
    eps = g.sort_values("median_signal", ascending=False).head(top)
    return {"episodes": eps.to_dict("records"), "series": g.to_dict("records"),
            "time_series_spearman_signal_vs_fwd_growth": None if rho is None else float(rho),
            "method": "Per calendar quarter (>= 8 firms): median signal and median subsequent outcomes. The time-series "
                      "correlation uses overlapping 4-quarter outcomes, so its effective sample is much smaller than the "
                      "number of quarters; no p-value is reported for it.",
            "note": "Descriptive context, not a test. Industry-level co-movement cannot separate firm-level information "
                    "from the common cycle."}
