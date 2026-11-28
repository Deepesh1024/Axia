"""Point-in-time firm-quarter panel (principle E).

For each firm-quarter q the *signal date* t_q is the first moment both the
quarter's revenue and inventory were available (max of their available_at).
Every feature is computed from the versions of the data known at t_q
("as-of" lookup), never from later revisions. Outcomes are measured at their
own realisation time. For the integrity audit we also compute the same
signal from the *final* (latest revised) values and record the difference;
those revised values are never used as features.
"""
from __future__ import annotations

import bisect
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta

import numpy as np
import pandas as pd
from sqlalchemy import select

from ..db import Entity, Observation, Price, SessionLocal, as_utc


@dataclass
class Versions:
    avail: list[datetime]
    vals: list[float]
    refs: list[str]
    derived: list[bool]

    def asof(self, t: datetime):
        i = bisect.bisect_right(self.avail, t) - 1
        if i < 0:
            return None
        return self.vals[i], self.avail[i], self.refs[i], self.derived[i]

    def first(self):
        return self.vals[0], self.avail[0], self.refs[0], self.derived[0]

    def final(self):
        return self.vals[-1]


FEATURES = {
    "inv_minus_rev_growth": "YoY inventory growth minus YoY revenue growth (same fiscal quarter), as known at signal date",
    "dlog_inv_to_rev": "log(inventory/revenue)_q - log(inventory/revenue)_{q-4}, as known at signal date",
    "inv_growth": "YoY inventory growth",
    "rev_growth": "YoY revenue growth",
    "gross_margin": "gross profit / revenue for quarter q",
    "gm_change_yoy": "gross margin_q - gross margin_{q-4}",
    "log_assets": "log total assets (size control)",
    "inv_to_rev": "inventory / quarterly revenue",
    "past_ret_126d": "price return over the 126 trading days before entry (requires prices)",
}
OUTCOMES = {
    "fwd_rev_growth_4q": {"desc": "revenue growth from q to q+4, measured when q+4 is first reported", "needs_prices": False},
    "fwd_gm_change_4q": {"desc": "gross margin change from q to q+4, measured when q+4 is first reported", "needs_prices": False},
    "fwd_ret_63d": {"desc": "63-trading-day return from entry", "needs_prices": True},
    "fwd_excess_ret_63d": {"desc": "63-day return minus equal-weighted universe return over the same window", "needs_prices": True},
    "fwd_excess_ret_126d": {"desc": "126-day excess return vs equal-weighted universe", "needs_prices": True},
    "fwd_excess_ret_252d": {"desc": "252-day excess return vs equal-weighted universe", "needs_prices": True},
}


def _find(ends: list, target, lo_days: int, hi_days: int):
    for e in ends:
        d = (e - target).days
        if lo_days <= d <= hi_days:
            return e
    return None


def load_versions(dataset: str) -> tuple[dict, dict]:
    with SessionLocal() as s:
        rows = s.execute(select(Observation.entity_key, Observation.concept, Observation.period_end,
                                Observation.available_at, Observation.value, Observation.source_ref,
                                Observation.is_derived, Observation.revision_seq)
                         .where(Observation.dataset == dataset)
                         .order_by(Observation.entity_key, Observation.concept, Observation.period_end,
                                   Observation.revision_seq)).all()
        ents = {e.key: {"name": e.name, **(e.attrs or {})} for e in
                s.execute(select(Entity).where(Entity.dataset == dataset, Entity.kind == "company")).scalars()}
    data: dict = defaultdict(lambda: defaultdict(dict))
    for key, concept, pend, avail, val, ref, derived, _seq in rows:
        v = data[key][concept].setdefault(pend, Versions([], [], [], []))
        v.avail.append(as_utc(avail))
        v.vals.append(val)
        v.refs.append(ref)
        v.derived.append(bool(derived))
    # versions are ordered by revision_seq which follows publication order; enforce sort by availability
    for key in data:
        for concept in data[key]:
            for pend, v in data[key][concept].items():
                order = np.argsort([a.timestamp() for a in v.avail], kind="stable")
                data[key][concept][pend] = Versions([v.avail[i] for i in order], [v.vals[i] for i in order],
                                                    [v.refs[i] for i in order], [v.derived[i] for i in order])
    return data, ents


def build_panel(dataset: str) -> pd.DataFrame:
    data, ents = load_versions(dataset)
    recs = []
    for key, concepts in data.items():
        rev, inv = concepts.get("revenue", {}), concepts.get("inventory", {})
        gp, assets = concepts.get("gross_profit", {}), concepts.get("assets", {})
        cogs = concepts.get("cogs", {})
        rev_ends = sorted(rev)
        inv_ends = sorted(inv)
        for q in rev_ends:
            iq = q if q in inv else _find(inv_ends, q, -5, 5)
            if iq is None:
                continue
            r0, i0 = rev[q].first(), inv[iq].first()
            t = max(r0[1], i0[1])
            qp = _find(rev_ends, q, -385, -345)
            ip = _find(inv_ends, iq, -385, -345)
            if qp is None or ip is None:
                continue
            got = [rev[q].asof(t), rev[qp].asof(t), inv[iq].asof(t), inv[ip].asof(t)]
            if any(g is None for g in got):
                continue
            (rq, a1, ref_q, d_q), (rp, a2, _, _), (iq_v, a3, _, _), (ip_v, a4, _, _) = got
            if rq <= 0 or rp <= 0 or iq_v <= 0 or ip_v <= 0:
                continue

            def gm_at(qq, tt):
                g = gp.get(qq).asof(tt) if qq in gp else None
                r = rev[qq].asof(tt)
                if g is None and qq in cogs and cogs[qq].asof(tt) is not None and r is not None:
                    g = (r[0] - cogs[qq].asof(tt)[0], cogs[qq].asof(tt)[1])
                if g is None or r is None or r[0] <= 0:
                    return None, None
                return g[0] / r[0], max(g[1], r[1])

            gm_q, a5 = gm_at(q, t)
            gm_p, a6 = gm_at(qp, t)
            ae = _find(sorted(assets), q, -5, 5)
            a_v = assets[ae].asof(t) if ae else None
            feat_avail = max(x for x in [a1, a2, a3, a4, a5, a6, a_v[1] if a_v else None] if x is not None)
            inv_g, rev_g = iq_v / ip_v - 1, rq / rp - 1
            # same signal from final (revised) values, audit only
            rf, rpf, iqf, ipf = rev[q].final(), rev[qp].final(), inv[iq].final(), inv[ip].final()
            sig_final = (iqf / ipf - 1) - (rf / rpf - 1) if min(rf, rpf, iqf, ipf) > 0 else np.nan
            rec = {
                "entity_key": key, "name": ents.get(key, {}).get("name"), "period_end": pd.Timestamp(q),
                "signal_date": pd.Timestamp(t), "features_max_available_at": pd.Timestamp(feat_avail),
                "source_ref": ref_q, "q_is_derived": d_q,
                "revenue": rq, "inventory": iq_v, "inv_growth": inv_g, "rev_growth": rev_g,
                "inv_minus_rev_growth": inv_g - rev_g,
                "dlog_inv_to_rev": np.log(iq_v / rq) - np.log(ip_v / rp), "inv_to_rev": iq_v / rq,
                "gross_margin": gm_q, "gm_change_yoy": (gm_q - gm_p) if gm_q is not None and gm_p is not None else np.nan,
                "log_assets": np.log(a_v[0]) if a_v and a_v[0] > 0 else np.nan,
                "signal_if_revised_data": sig_final,
                "n_versions_used_later_revised": int(sum(len(v.vals) > 1 for v in (rev[q], rev[qp], inv[iq], inv[ip]))),
                "status": ents.get(key, {}).get("status"),
            }
            # fundamental outcomes, measured at the first report of q+4
            qf = _find(rev_ends, q, 345, 385)
            if qf is not None:
                tf = rev[qf].first()[1]
                rf_v, rq_f = rev[qf].asof(tf), rev[q].asof(tf)
                if rf_v and rq_f and rq_f[0] > 0:
                    rec["fwd_rev_growth_4q"] = rf_v[0] / rq_f[0] - 1
                    gm_f, _ = gm_at(qf, tf)
                    gm_qf, _ = gm_at(q, tf)
                    rec["fwd_gm_change_4q"] = (gm_f - gm_qf) if gm_f is not None and gm_qf is not None else np.nan
                    rec["outcome_available_at"] = pd.Timestamp(tf)
            recs.append(rec)
    df = pd.DataFrame(recs)
    if df.empty:
        return df
    df["fwd_rev_growth_4q"] = df.get("fwd_rev_growth_4q", np.nan)
    df["fwd_gm_change_4q"] = df.get("fwd_gm_change_4q", np.nan)
    df["bucket"] = df["signal_date"].dt.tz_convert("UTC").dt.tz_localize(None).dt.to_period("Q").astype(str)
    df = df.sort_values(["signal_date", "entity_key"]).reset_index(drop=True)
    return df


# ------------------------------------------------------------------ prices
def load_prices(dataset: str) -> pd.DataFrame:
    """Wide adj-close panel (dates x entities)."""
    with SessionLocal() as s:
        rows = s.execute(select(Price.entity_key, Price.date, Price.adj_close, Price.open, Price.volume, Price.close,
                                Price.high, Price.low).where(Price.dataset == dataset)).all()
    if not rows:
        return pd.DataFrame()
    df = pd.DataFrame(rows, columns=["entity_key", "date", "adj_close", "open", "volume", "close", "high", "low"])
    df["date"] = pd.to_datetime(df["date"])
    return df


def attach_price_outcomes(panel: pd.DataFrame, prices_long: pd.DataFrame) -> pd.DataFrame:
    """Entry = close of the first trading day strictly after the signal date
    (signal_date is 21:00 UTC, after the US close, so the first eligible full day
    is the next one). Exit = close h trading days later. If a firm stops trading
    before exit, the return runs to its last available price and the row is
    flagged (delisting returns are NOT modelled; see audit)."""
    if prices_long.empty or panel.empty:
        return panel
    px = prices_long.pivot(index="date", columns="entity_key", values="adj_close").sort_index()
    rets = px.pct_change(fill_method=None)
    ew = rets.mean(axis=1, skipna=True).fillna(0.0)
    ew_idx = (1 + ew).cumprod()
    dates = px.index
    out = panel.copy()
    for h in (63, 126, 252):
        out[f"fwd_ret_{h}d"] = np.nan
        out[f"fwd_excess_ret_{h}d"] = np.nan
        out[f"exit_date_{h}d"] = pd.NaT
    out["past_ret_126d"] = np.nan
    out["entry_date"] = pd.NaT
    out["truncated_by_delisting"] = False
    for i, row in out.iterrows():
        k = row["entity_key"]
        if k not in px.columns:
            continue
        sd = row["signal_date"].tz_convert("UTC").tz_localize(None).normalize()
        j = dates.searchsorted(sd, side="right")
        if j >= len(dates):
            continue
        series = px[k]
        if pd.isna(series.iloc[j]):
            continue
        p0 = series.iloc[j]
        out.at[i, "entry_date"] = dates[j]
        if j - 126 >= 0 and not pd.isna(series.iloc[j - 126]):
            out.at[i, "past_ret_126d"] = series.iloc[j - 1] / series.iloc[j - 126] - 1 if not pd.isna(series.iloc[j - 1]) else np.nan
        last_valid = series.iloc[j:].last_valid_index()
        for h in (63, 126, 252):
            je = j + h
            if je >= len(dates):
                continue
            exit_date = dates[je]
            trunc = last_valid is not None and last_valid < exit_date
            pe = series.loc[last_valid] if trunc else series.iloc[je]
            if pd.isna(pe):
                continue
            r = pe / p0 - 1
            b = ew_idx.iloc[je] / ew_idx.iloc[j] - 1
            out.at[i, f"fwd_ret_{h}d"] = r
            out.at[i, f"fwd_excess_ret_{h}d"] = r - b
            out.at[i, f"exit_date_{h}d"] = exit_date
            if trunc:
                out.at[i, "truncated_by_delisting"] = True
    for h in (63, 126, 252):  # a price outcome is known after the exit-day close
        out[f"exit_date_{h}d"] = (pd.to_datetime(out[f"exit_date_{h}d"]) + pd.Timedelta(hours=21)).dt.tz_localize("UTC")
    return out
