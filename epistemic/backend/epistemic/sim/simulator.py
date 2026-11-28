"""Strategy Simulator (Module 9). RESEARCH AND PAPER TRADING ONLY.

There is no brokerage connection anywhere in this codebase and no code path
that can place a real order (principle H).

Two strictly separate modes:
  * backtest(): historical simulation on stored data. Labelled BACKTEST.
  * PaperBook (forward paper trading): orders are accepted "now" and can only
    fill against price bars dated AFTER submission. With no live price provider
    configured they stay pending; nothing is back-filled from history.

Execution model (backtest):
  - Signal availability: firm-quarter signal_date (next business day 21:00 UTC after filing).
  - Entry threshold uses only signals from the trailing 365 days that were already
    available (no cross-sectional look-ahead within a quarter).
  - Orders are created at the first trading day after signal_date + delay_days and
    executed at that day's OPEN (market) or at the limit price if the day's range
    touches it (limit). Slippage (bps, adverse) and fees (bps of notional) apply.
  - Partial fills: at most participation_rate x day volume shares per day; the
    remainder carries to following days up to max_fill_days, then is cancelled.
  - Risk limits: max_position_weight per name, max_gross_exposure, max_positions.
  - Exits after holding_days at the open (market). Delisted names are closed at the
    last available close and flagged (delisting returns not modelled).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Literal

import numpy as np
import pandas as pd
from pydantic import BaseModel, Field

from ..research.panel import build_panel, load_prices


class StrategySpec(BaseModel):
    name: str = "inventory-build short"
    dataset: str
    signal: str = "inv_minus_rev_growth"
    direction: Literal["short_high", "long_low", "long_short"] = "short_high"
    quantile: float = Field(0.8, ge=0.5, le=0.99)
    holding_days: int = Field(63, ge=5, le=252)
    delay_days: int = Field(0, ge=0, le=10)
    order_type: Literal["market", "limit"] = "market"
    limit_offset_bps: float = Field(25, ge=0, le=500)
    position_weight: float = Field(0.05, gt=0, le=0.25)
    max_position_weight: float = Field(0.08, gt=0, le=0.3)
    max_gross_exposure: float = Field(1.0, gt=0, le=2.0)
    max_positions: int = Field(30, ge=1, le=200)
    fees_bps: float = Field(5, ge=0, le=100)
    slippage_bps: float = Field(10, ge=0, le=200)
    borrow_bps_annual: float = Field(50, ge=0, le=2000)
    participation_rate: float = Field(0.05, gt=0, le=0.5)
    max_fill_days: int = Field(3, ge=1, le=10)
    initial_capital: float = Field(1_000_000, gt=0)
    start: date | None = None
    end: date | None = None
    seed: int = 17


@dataclass
class _Order:
    key: str
    side: int  # +1 buy, -1 sell
    shares: float
    kind: str
    created: pd.Timestamp
    purpose: str  # open|close
    limit: float | None = None
    days_tried: int = 0
    filled: float = 0.0
    trade_id: int = -1


@dataclass
class _Trade:
    id: int
    key: str
    direction: int
    entry_date: pd.Timestamp | None = None
    entry_px: float = 0.0
    shares: float = 0.0
    exit_date: pd.Timestamp | None = None
    exit_px: float = 0.0
    costs: float = 0.0
    planned_exit: pd.Timestamp | None = None
    flags: list = field(default_factory=list)


def _metrics(eq: pd.Series, bench: pd.Series, trades: list[_Trade], gross: pd.Series, net: pd.Series,
             traded_notional: float, seed: int) -> dict:
    r = eq.pct_change().dropna()
    br = bench.pct_change().dropna().reindex(r.index).fillna(0)
    n = len(r)
    yrs = n / 252
    tot = eq.iloc[-1] / eq.iloc[0] - 1
    ann = (1 + tot) ** (1 / yrs) - 1 if yrs > 0 and tot > -1 else np.nan
    vol = r.std() * np.sqrt(252)
    sharpe = r.mean() / r.std() * np.sqrt(252) if r.std() > 0 else np.nan
    dn = r[r < 0].std()
    sortino = r.mean() / dn * np.sqrt(252) if dn and dn > 0 else np.nan
    dd = eq / eq.cummax() - 1
    pnl = [((t.exit_px - t.entry_px) * t.shares * t.direction - t.costs) for t in trades if t.exit_date is not None and t.shares > 0]
    wins = [p for p in pnl if p > 0]
    losses = [p for p in pnl if p <= 0]
    attribution = {}
    for t, p in zip([t for t in trades if t.exit_date is not None and t.shares > 0], pnl):
        attribution[t.key] = attribution.get(t.key, 0.0) + p
    attr_sorted = sorted(attribution.items(), key=lambda kv: kv[1])
    # stationary block bootstrap of daily returns for a Sharpe interval
    rng = np.random.default_rng(seed)
    arr = r.to_numpy()
    sh = []
    if n > 60:
        for _ in range(500):
            idx = []
            while len(idx) < n:
                s = rng.integers(0, n)
                L = rng.geometric(1 / 20)
                idx.extend(range(s, min(s + L, n)))
            x = arr[idx[:n]]
            if x.std() > 0:
                sh.append(x.mean() / x.std() * np.sqrt(252))
    ex = r - br
    return {
        "total_return": float(tot), "annualized_return": float(ann), "annualized_volatility": float(vol),
        "sharpe": float(sharpe), "sharpe_ci90_block_bootstrap": [float(np.percentile(sh, 5)), float(np.percentile(sh, 95))] if sh else None,
        "sortino": float(sortino), "max_drawdown": float(dd.min()),
        "turnover_annual": float(traded_notional / eq.mean() / yrs) if yrs > 0 else None,
        "avg_gross_exposure": float(gross.mean()), "avg_net_exposure": float(net.mean()),
        "benchmark_total_return": float(bench.iloc[-1] / bench.iloc[0] - 1),
        "excess_return_ann_vs_benchmark": float(ex.mean() * 252), "tracking_error": float(ex.std() * np.sqrt(252)),
        "n_trades": len(pnl), "win_rate": float(len(wins) / len(pnl)) if pnl else None,
        "profit_factor": float(sum(wins) / -sum(losses)) if losses and sum(losses) < 0 else None,
        "attribution_top": attr_sorted[-5:][::-1], "attribution_bottom": attr_sorted[:5],
        "pnl_share_top3_names": float(sum(v for _, v in attr_sorted[-3:]) / sum(v for _, v in attr_sorted if v > 0))
        if any(v > 0 for _, v in attr_sorted) else None,
        "methods": {"sharpe": "mean/std of daily returns x sqrt(252), risk-free rate assumed 0",
                    "sharpe_ci": "stationary block bootstrap (mean block 20 days, 500 draws)",
                    "benchmark": "equal-weighted universe (includes firms until they stop trading)"},
    }


def backtest(spec: StrategySpec) -> dict:
    panel = build_panel(spec.dataset)
    px = load_prices(spec.dataset)
    if px.empty:
        return {"ok": False, "reason": f"dataset '{spec.dataset}' has no price data. Configure a licensed price provider "
                                       "(see DEVELOPMENT.md) or use the SYNTHETIC dataset."}
    px = px.copy()
    adj = (px["adj_close"] / px["close"]).where(px["close"] > 0, 1.0)  # apply split/dividend adjustment to O/H/L
    for c in ("open", "high", "low"):
        px[c] = px[c].fillna(px["close"]) * adj
    O = px.pivot(index="date", columns="entity_key", values="open").sort_index()
    C = px.pivot(index="date", columns="entity_key", values="adj_close").reindex(O.index)
    V = px.pivot(index="date", columns="entity_key", values="volume").reindex(O.index)
    H = px.pivot(index="date", columns="entity_key", values="high").reindex(O.index)
    L = px.pivot(index="date", columns="entity_key", values="low").reindex(O.index)
    dates = O.index
    if spec.start:
        dates = dates[dates >= pd.Timestamp(spec.start)]
    if spec.end:
        dates = dates[dates <= pd.Timestamp(spec.end)]
    sig = panel.dropna(subset=[spec.signal]).sort_values("signal_date")
    sig["sd"] = sig["signal_date"].dt.tz_convert("UTC").dt.tz_localize(None)
    # trailing-window thresholds, computed only from already-available signals
    hist_vals, hist_dates, events = [], [], []
    for _, r in sig.iterrows():
        window = [v for v, d0 in zip(hist_vals, hist_dates) if (r["sd"] - d0).days <= 365]
        if len(window) >= 20:
            hi_thr, lo_thr = np.quantile(window, spec.quantile), np.quantile(window, 1 - spec.quantile)
            side = 0
            if spec.direction in ("short_high", "long_short") and r[spec.signal] >= hi_thr:
                side = -1
            elif spec.direction in ("long_low", "long_short") and r[spec.signal] <= lo_thr:
                side = 1
            if side:
                j = dates.searchsorted(r["sd"], side="right") + spec.delay_days
                if j < len(dates):
                    events.append((dates[j], r["entity_key"], side, float(r[spec.signal])))
        hist_vals.append(r[spec.signal])
        hist_dates.append(r["sd"])
    ev_by_day: dict = {}
    for d0, k, s, v in events:
        ev_by_day.setdefault(d0, []).append((k, s, v))

    cash = spec.initial_capital
    pos: dict[str, float] = {}
    open_trades: dict[str, _Trade] = {}
    trades: list[_Trade] = []
    orders: list[_Order] = []
    log, eq_curve, gross_s, net_s = [], [], [], []
    traded = 0.0
    rejected = {"risk_limit": 0, "max_positions": 0, "no_price": 0, "unfilled_cancelled": 0}
    last_close: dict[str, float] = {}
    tid = 0
    slip = spec.slippage_bps / 1e4
    fee = spec.fees_bps / 1e4
    for di, d0 in enumerate(dates):
        crow, orow, vrow = C.loc[d0], O.loc[d0], V.loc[d0]
        for k, v in crow.items():
            if not np.isnan(v):
                last_close[k] = v
        equity = cash + sum(sh * last_close.get(k, 0) for k, sh in pos.items())
        # delisted: a held name with no price for 5 consecutive days is closed at last close
        for k in list(pos):
            if np.isnan(crow.get(k, np.nan)):
                t = open_trades.get(k)
                if t and di > 0 and all(np.isnan(C[k].iloc[max(0, C.index.get_loc(d0) - x)]) for x in range(5)):
                    cash += pos[k] * last_close[k]
                    t.exit_date, t.exit_px = d0, last_close[k]
                    t.flags.append("closed_at_last_price_delisting_not_modelled")
                    del pos[k], open_trades[k]
        # scheduled exits -> market close orders
        for k, t in list(open_trades.items()):
            if t.planned_exit is not None and d0 >= t.planned_exit and not any(o.key == k and o.purpose == "close" for o in orders):
                orders.append(_Order(k, -t.direction, abs(pos.get(k, 0)), "market", d0, "close", trade_id=t.id))
        # new entries
        for k, side, v in ev_by_day.get(d0, []):
            if k in open_trades or any(o.key == k for o in orders):
                continue
            if len(open_trades) >= spec.max_positions:
                rejected["max_positions"] += 1
                continue
            p_ref = last_close.get(k)
            if p_ref is None or np.isnan(orow.get(k, np.nan)):
                rejected["no_price"] += 1
                continue
            gross_now = sum(abs(sh) * last_close.get(kk, 0) for kk, sh in pos.items())
            notional = min(spec.position_weight, spec.max_position_weight) * equity
            if (gross_now + notional) / equity > spec.max_gross_exposure:
                rejected["risk_limit"] += 1
                continue
            shares = notional / p_ref
            lim = None
            if spec.order_type == "limit":
                lim = p_ref * (1 - spec.limit_offset_bps / 1e4) if side > 0 else p_ref * (1 + spec.limit_offset_bps / 1e4)
            tid += 1
            t = _Trade(tid, k, side)
            trades.append(t)
            open_trades[k] = t
            orders.append(_Order(k, side, shares, spec.order_type, d0, "open", lim, trade_id=tid))
        # execute orders at today's open
        still = []
        for o in orders:
            op = orow.get(o.key, np.nan)
            vol = vrow.get(o.key, np.nan)
            t = next((tt for tt in trades if tt.id == o.trade_id), None)
            if np.isnan(op) or np.isnan(vol):
                o.days_tried += 1
                if o.days_tried < spec.max_fill_days or o.purpose == "close":
                    still.append(o)
                continue
            px_fill = op
            if o.kind == "limit":
                lo, hi = L.loc[d0].get(o.key, op), H.loc[d0].get(o.key, op)
                touched = (o.side > 0 and lo <= o.limit) or (o.side < 0 and hi >= o.limit)
                if not touched:
                    o.days_tried += 1
                    if o.days_tried < spec.max_fill_days:
                        still.append(o)
                    else:
                        rejected["unfilled_cancelled"] += 1
                        if o.purpose == "open" and t and t.shares == 0:
                            open_trades.pop(o.key, None)
                    continue
                px_fill = min(op, o.limit) if o.side > 0 else max(op, o.limit)
            px_fill *= (1 + slip) if o.side > 0 else (1 - slip)
            remaining = o.shares - o.filled
            q = min(remaining, spec.participation_rate * vol)
            notional = q * px_fill
            cost = notional * fee
            cash -= o.side * notional + cost
            pos[o.key] = pos.get(o.key, 0) + o.side * q
            traded += notional
            o.filled += q
            if t:
                t.costs += cost
                if o.purpose == "open":
                    t.entry_px = (t.entry_px * t.shares + px_fill * q) / (t.shares + q)
                    t.shares += q
                    t.entry_date = t.entry_date or d0
                    if t.planned_exit is None:
                        j = min(di + spec.holding_days, len(dates) - 1)
                        t.planned_exit = dates[j]
                else:
                    t.exit_px, t.exit_date = px_fill, d0
            log.append({"date": str(d0.date()), "key": o.key, "side": "BUY" if o.side > 0 else "SELL", "qty": round(q, 2),
                        "price": round(px_fill, 4), "purpose": o.purpose, "partial": q < remaining - 1e-9})
            if o.filled < o.shares - 1e-9:
                o.days_tried += 1
                if o.days_tried < spec.max_fill_days or o.purpose == "close":
                    still.append(o)
                else:
                    rejected["unfilled_cancelled"] += 1
            if o.purpose == "close" and o.filled >= o.shares - 1e-9:
                pos.pop(o.key, None)
                open_trades.pop(o.key, None)
        orders = still
        # borrow cost on shorts, daily
        short_val = sum(-sh * last_close.get(k, 0) for k, sh in pos.items() if sh < 0)
        cash -= short_val * spec.borrow_bps_annual / 1e4 / 252
        mv = {k: sh * last_close.get(k, 0) for k, sh in pos.items()}
        equity = cash + sum(mv.values())
        eq_curve.append(equity)
        gross_s.append(sum(abs(v) for v in mv.values()) / equity if equity else 0)
        net_s.append(sum(mv.values()) / equity if equity else 0)
    eq = pd.Series(eq_curve, index=dates)
    rets = C.loc[dates].pct_change(fill_method=None).mean(axis=1).fillna(0)
    bench = spec.initial_capital * (1 + rets).cumprod()
    m = _metrics(eq, bench, trades, pd.Series(gross_s, index=dates), pd.Series(net_s, index=dates), traded, spec.seed)
    step = max(1, len(eq) // 600)
    return {
        "ok": True, "mode": "BACKTEST", "spec": spec.model_dump(mode="json"), "metrics": m,
        "equity_curve": [{"date": str(d.date()), "equity": float(v), "benchmark": float(b)}
                         for d, v, b in zip(eq.index[::step], eq.values[::step], bench.values[::step])],
        "n_signal_events": len(events), "rejections": rejected, "fills_sample": log[:200], "n_fills": len(log),
        "trades_sample": [{"key": t.key, "dir": t.direction, "entry": str(t.entry_date.date()) if t.entry_date else None,
                           "exit": str(t.exit_date.date()) if t.exit_date else None, "entry_px": t.entry_px,
                           "exit_px": t.exit_px, "shares": t.shares, "flags": t.flags} for t in trades[:100]],
        "assumptions": (__doc__ or "").split("Execution model (backtest):")[-1].strip(),
        "warnings": ["Backtest results are hypothetical, in-sample with respect to the research that motivated the "
                     "strategy, and do not validate it.",
                     "High/low ranges are not provided by every source; when absent, limit fills use the open/close range."],
    }


class PaperBook:
    """Forward paper trading. Separate from backtests. No brokerage, no real money."""

    def __init__(self, session):
        self.s = session

    def create(self, name: str, dataset: str, cash: float, is_synthetic: bool):
        import uuid
        from ..db import PaperAccount
        a = PaperAccount(id="PA-" + uuid.uuid4().hex[:8], name=name, dataset=dataset, starting_cash=cash, cash=cash,
                         positions={}, params={"fees_bps": 5, "slippage_bps": 10}, is_synthetic=is_synthetic)
        self.s.add(a)
        self.s.commit()
        return a

    def submit(self, account_id: str, key: str, side: str, qty: float, order_type: str, limit_price: float | None):
        from ..db import PaperOrder, utcnow
        if side not in ("BUY", "SELL") or qty <= 0 or order_type not in ("market", "limit"):
            raise ValueError("invalid order")
        if order_type == "limit" and (limit_price is None or limit_price <= 0):
            raise ValueError("limit order needs a positive limit_price")
        o = PaperOrder(account_id=account_id, entity_key=key, side=side, qty=qty, order_type=order_type,
                       limit_price=limit_price, status="pending", eligible_from=(utcnow().date()),
                       note="fills only against bars dated after submission")
        self.s.add(o)
        self.s.commit()
        return o

    def process(self, account_id: str) -> dict:
        """Try to fill pending orders using bars dated strictly after the submission date."""
        from sqlalchemy import select
        from ..db import PaperAccount, PaperOrder, Price
        a = self.s.get(PaperAccount, account_id)
        filled = 0
        for o in self.s.execute(select(PaperOrder).where(PaperOrder.account_id == account_id, PaperOrder.status == "pending")).scalars():
            bar = self.s.execute(select(Price).where(Price.dataset == a.dataset, Price.entity_key == o.entity_key,
                                                     Price.date > o.eligible_from).order_by(Price.date).limit(1)).scalar_one_or_none()
            if bar is None:
                continue
            p = bar.open or bar.close
            if o.order_type == "limit":
                lo, hi = (bar.low or min(bar.open, bar.close)), (bar.high or max(bar.open, bar.close))
                if (o.side == "BUY" and lo > o.limit_price) or (o.side == "SELL" and hi < o.limit_price):
                    continue
                p = min(p, o.limit_price) if o.side == "BUY" else max(p, o.limit_price)
            sgn = 1 if o.side == "BUY" else -1
            p *= 1 + sgn * a.params.get("slippage_bps", 10) / 1e4
            fee = p * o.qty * a.params.get("fees_bps", 5) / 1e4
            a.cash -= sgn * p * o.qty + fee
            pos = dict(a.positions or {})
            pos[o.entity_key] = pos.get(o.entity_key, 0) + sgn * o.qty
            a.positions = pos
            o.status, o.filled_qty, o.avg_price, o.fees, o.filled_at = "filled", o.qty, p, fee, bar.date
            filled += 1
        self.s.commit()
        return {"filled": filled}
