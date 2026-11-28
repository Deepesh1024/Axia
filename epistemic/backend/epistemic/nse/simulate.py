"""Portfolio simulations on current NSE data (deterministic code; Gemini only chooses WHICH to run).

* backtest(): how a basket would have done over a past window vs NIFTYBEES (buy and hold, weights drift).
* forward_range(): range of outcomes over the next N weeks by replaying random blocks of the last ~2 years
  of joint daily returns (moving-block bootstrap, so cross-stock and market co-movement is preserved).
* shock(): estimated move if the Nifty moves X%, from each stock's 1-year beta (no stock-specific news assumed).
Every result carries a plain-language summary and the method used. Paper only; not advice.
"""
from __future__ import annotations

from functools import lru_cache

import numpy as np
import pandas as pd

from .data import adjusted_prices, detect_corporate_actions, load_indices, load_prices, raw_version
from .universe import all_symbols, name_of

BENCH = "NIFTYBEES"
# names people still use for renamed / demerged tickers
SYMBOL_ALIASES = {"ZOMATO": "ETERNAL", "TATAMOTORS": "TMPV", "BAJAJAUTO": "BAJAJ-AUTO", "MM": "M&M"}


@lru_cache(maxsize=2)
def _closes(version: str) -> pd.DataFrame:
    px = load_prices(version)
    adj = adjusted_prices(px, detect_corporate_actions(px, load_indices(version)))
    return adj.pivot(index="date", columns="symbol", values="adj_close").sort_index()


def closes() -> pd.DataFrame:
    return _closes(raw_version())


class HoldingsError(ValueError):
    pass


def resolve(holdings: list[dict]) -> dict[str, float]:
    """holdings: [{symbol, weight?|quantity?}] -> normalised weights. Quantities are valued at the last close."""
    C = closes()
    last = C.ffill().iloc[-1]
    valid = all_symbols()
    vals, unknown = {}, []
    for h in holdings or []:
        s = str(h.get("symbol", "")).upper().strip().replace(" ", "")
        s = SYMBOL_ALIASES.get(s, s)
        if s not in valid or s not in C.columns:
            unknown.append(s)
            continue
        if h.get("quantity") not in (None, ""):
            v = float(h["quantity"]) * float(last[s])
        elif h.get("weight") not in (None, ""):
            v = float(h["weight"])
        else:
            v = 1.0
        if v > 0:
            vals[s] = vals.get(s, 0.0) + v
    if unknown:
        raise HoldingsError(f"Not in the Nifty 50 desk: {', '.join(unknown)}")
    if not vals:
        raise HoldingsError("No holdings given")
    tot = sum(vals.values())
    return {s: v / tot for s, v in vals.items()}


def _fmt_pct(x: float) -> str:
    return f"{x * 100:+.1f}%"


def backtest(weights: dict[str, float], months: int = 6) -> dict:
    C = closes()
    end = C.index[-1]
    start = end - pd.DateOffset(months=months)
    W = C.loc[C.index >= start, list(weights) + [BENCH]].ffill().dropna(axis=1, how="all")
    rel = W / W.iloc[0]
    port = sum(rel[s] * w for s, w in weights.items() if s in rel)
    bench = rel[BENCH]
    dd = (port / port.cummax() - 1).min()
    step = max(1, len(port) // 120)
    tot, btot = float(port.iloc[-1] - 1), float(bench.iloc[-1] - 1)
    best = max(weights, key=lambda s: rel[s].iloc[-1]) if weights else None
    worst = min(weights, key=lambda s: rel[s].iloc[-1]) if weights else None
    return {
        "kind": "backtest", "months": months, "from": str(W.index[0].date()), "to": str(end.date()),
        "total_return": tot, "nifty_return": btot, "excess": tot - btot, "max_drawdown": float(dd),
        "best": {"symbol": best, "return": float(rel[best].iloc[-1] - 1)} if best else None,
        "worst": {"symbol": worst, "return": float(rel[worst].iloc[-1] - 1)} if worst else None,
        "curve": [{"date": str(d.date()), "portfolio": float(p), "nifty": float(b)}
                  for d, p, b in zip(port.index[::step], port.values[::step], bench.values[::step])],
        "summary": (f"Over the last {months} months this mix returned {_fmt_pct(tot)} vs {_fmt_pct(btot)} for the Nifty "
                    f"({'ahead' if tot > btot else 'behind'} by {abs(tot - btot) * 100:.1f} points). "
                    f"Its worst fall from a peak was {abs(dd) * 100:.1f}%."),
        "method": "Buy and hold from the start date (weights drift with prices); split/bonus-adjusted NSE closes; "
                  "no costs or dividends.",
    }


def forward_range(weights: dict[str, float], horizon_weeks: int = 4, n: int = 3000, history_days: int = 500,
                  block: int = 5, seed: int = 7) -> dict:
    C = closes()
    R = C[list(weights) + [BENCH]].pct_change(fill_method=None).iloc[-history_days:]
    R = R.dropna(how="any")
    w = np.array([weights[s] for s in weights])
    port_d = R[list(weights)].to_numpy() @ w
    bench_d = R[BENCH].to_numpy()
    T = len(port_d)
    H = horizon_weeks * 5
    rng = np.random.default_rng(seed)
    port_out, bench_out, worst = np.empty(n), np.empty(n), np.empty(n)
    for k in range(n):
        idx = []
        while len(idx) < H:
            s0 = rng.integers(0, T - block)
            idx.extend(range(s0, s0 + block))
        idx = idx[:H]
        pp = np.cumprod(1 + port_d[idx])
        port_out[k] = pp[-1] - 1
        bench_out[k] = np.prod(1 + bench_d[idx]) - 1
        worst[k] = (pp / np.maximum.accumulate(pp) - 1).min()
    q = {p: float(np.percentile(port_out, p)) for p in (5, 25, 50, 75, 95)}
    p_beat = float(np.mean(port_out > bench_out))
    p_loss5 = float(np.mean(port_out < -0.05))
    hz = f"{horizon_weeks}-week" if horizon_weeks > 1 else "1-week"
    return {
        "kind": "forward_range", "horizon_weeks": horizon_weeks, "simulations": n,
        "percentiles": q, "p_beat_nifty": p_beat, "p_loss_over_5pct": p_loss5,
        "median_worst_dip": float(np.median(worst)),
        "histogram": np.histogram(port_out, bins=24)[0].tolist(),
        "hist_edges": [float(x) for x in np.histogram(port_out, bins=24)[1]],
        "summary": (f"In 9 out of 10 simulated {hz} periods this mix ended between {_fmt_pct(q[5])} and {_fmt_pct(q[95])} "
                    f"(middle outcome {_fmt_pct(q[50])}). It beat the Nifty in {p_beat * 100:.0f}% of them, and lost more "
                    f"than 5% in {p_loss5 * 100:.0f}%."),
        "method": (f"Replays random {block}-day blocks of the last {T} trading days for all holdings and the Nifty "
                   f"together ({n} simulations, seed {seed}). It assumes the coming weeks look like the recent past; "
                   "it is a range of plausible outcomes, not a forecast."),
    }


def shock(weights: dict[str, float], nifty_move: float, beta_days: int = 250) -> dict:
    C = closes()
    R = C[list(weights) + [BENCH]].pct_change(fill_method=None).iloc[-beta_days:].dropna(how="any")
    m = R[BENCH].to_numpy()
    rows, total = [], 0.0
    for s, w in weights.items():
        b = float(np.cov(R[s].to_numpy(), m)[0, 1] / np.var(m, ddof=1))
        mv = b * nifty_move
        total += w * mv
        rows.append({"symbol": s, "name": name_of().get(s, s), "weight": w, "beta": round(b, 2), "est_move": mv})
    rows.sort(key=lambda r: r["est_move"])
    return {
        "kind": "shock", "nifty_move": nifty_move, "est_portfolio_move": total, "rows": rows,
        "summary": (f"If the Nifty moves {_fmt_pct(nifty_move)}, this mix would typically move about {_fmt_pct(total)}. "
                    f"Most sensitive: {rows[0]['symbol'] if nifty_move < 0 else rows[-1]['symbol']}."),
        "method": f"Each holding's sensitivity (beta) to the Nifty over the last {beta_days} trading days x the Nifty move. "
                  "Ignores company-specific news, so real moves can differ a lot.",
    }


def run(holdings: list[dict], kind: str = "forward_range", horizon_weeks: int = 4, months: int = 6,
        nifty_move: float = -0.05) -> dict:
    w = resolve(holdings)
    base = {"holdings": [{"symbol": s, "name": name_of().get(s, s), "weight": round(v, 4)} for s, v in w.items()],
            "data_last_session": str(closes().index[-1].date()),
            "disclaimer": "Simulation on past NSE data. Paper only; not investment advice."}
    if kind == "backtest":
        return {**base, **backtest(w, months)}
    if kind == "shock":
        return {**base, **shock(w, nifty_move)}
    return {**base, **forward_range(w, horizon_weeks)}
