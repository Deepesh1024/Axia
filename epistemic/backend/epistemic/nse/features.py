"""Weekly point-in-time feature panel and labels (DESIGN.md §1, §3).

Decision date t = last trading session of each ISO week. Features use only sessions <= t.
Label window: open of the first session after t -> close of the next decision date.
y = 1 if the stock's return over that window beats the Nifty 50 index's return.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .data import adjusted_prices, detect_corporate_actions, load_indices, load_prices, raw_version
from .universe import group_of, members_on, name_of

STOCK_FEATURES = ["mom_6_1", "mom_3m", "rs_group_1m", "trend_50", "rev_1w", "vol_20", "beta_60", "ivol_60",
                  "deliv_z", "deliv_x_ret", "vol_shock"]
JURORS = {
    "M1_momentum": ["mom_6_1", "mom_3m", "rs_group_1m", "trend_50"],
    "M2_reversal": ["rev_1w"],
    "M3_risk": ["vol_20", "beta_60", "ivol_60"],
    "M4_conviction": ["deliv_z", "deliv_x_ret", "vol_shock"],
}
FEATURE_DOCS = {
    "mom_6_1": "6-month return skipping the latest month (momentum)",
    "mom_3m": "3-month return",
    "rs_group_1m": "1-month return minus the sector group's equal-weight 1-month return",
    "trend_50": "close / 50-session average - 1",
    "rev_1w": "last 5-session return (short-term reversal candidate)",
    "vol_20": "20-session realised volatility (annualised)",
    "beta_60": "60-session beta to the Nifty 50",
    "ivol_60": "60-session idiosyncratic volatility",
    "deliv_z": "5-session mean delivery % vs the stock's own prior 60 sessions (z-score)",
    "deliv_x_ret": "delivery z-score x last-week return (conviction behind the move)",
    "vol_shock": "log(5-session mean volume / prior 60-session mean volume)",
}


def _xs_standardise(df: pd.DataFrame, cols: list[str]) -> pd.DataFrame:
    out = df.copy()
    for c in cols:
        g = out.groupby("decision_date")[c]
        lo, hi = g.transform(lambda s: s.quantile(0.02)), g.transform(lambda s: s.quantile(0.98))
        x = out[c].clip(lo, hi)
        mu, sd = x.groupby(out["decision_date"]).transform("mean"), x.groupby(out["decision_date"]).transform("std")
        out[c + "_z"] = ((x - mu) / sd.replace(0, np.nan)).fillna(0.0)
    return out


def build(version: str | None = None, horizon_weeks: int = 1) -> dict:
    """horizon_weeks: label window ends at the close of the decision date `horizon_weeks` weeks later."""
    version = version or raw_version()
    px = load_prices(version)
    idx = load_indices(version)
    actions = detect_corporate_actions(px, idx)
    adj = adjusted_prices(px, actions)
    nifty = idx[idx["index"] == "Nifty 50"].set_index("date").sort_index()
    T = sorted(set(adj["date"]) & set(nifty.index))
    T = pd.DatetimeIndex(T)
    C = adj.pivot(index="date", columns="symbol", values="adj_close").reindex(T)
    O = adj.pivot(index="date", columns="symbol", values="adj_open").reindex(T)
    V = adj.pivot(index="date", columns="symbol", values="adj_volume").reindex(T)
    DP = adj.pivot(index="date", columns="symbol", values="deliv_per").reindex(T)
    NC, NO = nifty["close"].reindex(T), nifty["open"].reindex(T)
    R = C.pct_change(fill_method=None)
    NR = NC.pct_change()
    iso = pd.Series(T.isocalendar().year.astype(str) + "-" + T.isocalendar().week.astype(str).str.zfill(2), index=T)
    dec_dates = list(pd.Series(T, index=T).groupby(iso.values).max().sort_values())
    pos = {d: i for i, d in enumerate(T)}
    groups, names = group_of(), name_of()
    rows = []
    for k, t in enumerate(dec_dates):
        j = pos[t]
        if j < 130:
            continue
        mem = members_on(t.date())
        nxt = dec_dates[k + horizon_weeks] if k + horizon_weeks < len(dec_dates) else None
        e_pos = j + 1 if nxt is not None else None
        x_pos = pos[nxt] if nxt is not None else None
        win = R.iloc[j - 19:j + 1]
        win60 = R.iloc[j - 59:j + 1]
        nr60 = NR.iloc[j - 59:j + 1]
        r21 = C.iloc[j] / C.iloc[j - 21] - 1
        grp_mean = pd.Series({s: r21.get(s) for s in mem}).groupby(lambda s: groups.get(s, "Other")).mean()
        for s in mem:
            if s not in C.columns or np.isnan(C.iloc[j].get(s, np.nan)):
                continue
            c = C[s].to_numpy()
            if np.isnan(c[j - 126]) or np.isnan(c[j - 63]):
                continue
            rr, mr = win60[s].to_numpy(), nr60.to_numpy()
            ok = ~np.isnan(rr) & ~np.isnan(mr)
            beta = np.cov(rr[ok], mr[ok])[0, 1] / np.var(mr[ok], ddof=1) if ok.sum() > 30 else np.nan
            resid = rr[ok] - beta * mr[ok] if ok.sum() > 30 else np.array([np.nan])
            dp = DP[s].to_numpy()
            base_dp = dp[j - 64:j - 4]
            deliv_z = (np.nanmean(dp[j - 4:j + 1]) - np.nanmean(base_dp)) / (np.nanstd(base_dp) or np.nan)
            v = V[s].to_numpy()
            rev_1w = c[j] / c[j - 5] - 1
            rec = {
                "decision_date": t, "symbol": s, "name": names.get(s, s), "group": groups.get(s, "Other"),
                "features_asof": t, "close": float(c[j]),
                "mom_6_1": c[j - 21] / c[j - 126] - 1, "mom_3m": c[j] / c[j - 63] - 1,
                "rs_group_1m": r21.get(s) - grp_mean.get(groups.get(s, "Other"), np.nan),
                "trend_50": c[j] / np.nanmean(c[j - 49:j + 1]) - 1, "rev_1w": rev_1w,
                "vol_20": np.nanstd(win[s].to_numpy(), ddof=1) * np.sqrt(252), "beta_60": beta,
                "ivol_60": np.nanstd(resid, ddof=1) * np.sqrt(252) if resid.size > 1 else np.nan,
                "deliv_z": deliv_z, "deliv_x_ret": (deliv_z if np.isfinite(deliv_z) else 0.0) * rev_1w,
                "vol_shock": np.log(np.nanmean(v[j - 4:j + 1]) / np.nanmean(v[j - 64:j - 4])),
            }
            if nxt is not None:
                o_in, c_out = O[s].iloc[e_pos], C[s].iloc[x_pos]
                if np.isfinite(o_in) and np.isfinite(c_out):
                    rec["entry_date"], rec["exit_date"] = T[e_pos], T[x_pos]
                    rec["ret"] = c_out / o_in - 1
                    rec["nifty_ret"] = NC.iloc[x_pos] / NO.iloc[e_pos] - 1
                    rec["excess"] = rec["ret"] - rec["nifty_ret"]
                    rec["y"] = int(rec["excess"] > 0)
            rows.append(rec)
    panel = pd.DataFrame(rows)
    panel = _xs_standardise(panel, STOCK_FEATURES)
    # market context (M6, not a stock signal)
    vix = idx[idx["index"] == "India VIX"].set_index("date")["close"].reindex(T)
    ctx = []
    for t in dec_dates:
        j = pos[t]
        ctx.append({"decision_date": t, "nifty_close": float(NC.iloc[j]),
                    "nifty_above_200dma": bool(NC.iloc[j] > NC.iloc[max(0, j - 199):j + 1].mean()),
                    "india_vix": float(vix.iloc[j]) if np.isfinite(vix.iloc[j]) else None,
                    "nifty_pe": float(nifty["pe"].reindex(T).iloc[j]) if np.isfinite(nifty["pe"].reindex(T).iloc[j]) else None})
    # NIFTYBEES open/close for the portfolio's benchmark sleeve
    nb = adj[adj["symbol"] == "NIFTYBEES"].set_index("date").reindex(T)
    return {"panel": panel, "context": pd.DataFrame(ctx), "decision_dates": dec_dates, "trading_dates": T,
            "corporate_actions": actions, "prices_raw": px, "adj_open": O, "adj_close": C,
            "niftybees": nb[["adj_open", "adj_close"]], "nifty_open": NO, "nifty_close": NC, "data_version": version,
            "horizon_weeks": horizon_weeks}
