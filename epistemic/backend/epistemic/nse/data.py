"""NSE end-of-day data, point-in-time (DESIGN.md §2, §12).

Rules learned from verification:
* trading date = the file's internal DATE1, never the filename (holiday files repeat the previous day);
* duplicates are dropped; special sessions (e.g. Budget Sunday) are included if NSE published a file;
* PREV_CLOSE is NOT corporate-action adjusted, so we detect splits/bonuses ourselves and back-adjust;
* every row is available at 23:59 IST on its trade date (files land ~23:20-23:55 IST).
"""
from __future__ import annotations

import csv
import hashlib
from datetime import datetime, time, timedelta, timezone
from fractions import Fraction
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

from .universe import RAW_DIR, all_symbols, group_of

IST = timezone(timedelta(hours=5, minutes=30))
EXTRA_SYMBOLS = {"NIFTYBEES"}


def available_at(d) -> datetime:
    return datetime.combine(pd.Timestamp(d).date(), time(23, 59), tzinfo=IST)


def _num(x: str):
    x = x.strip()
    try:
        return float(x)
    except ValueError:
        return np.nan


def raw_version() -> str:
    """Hash of the raw file names + sizes: identifies the data snapshot used by a run."""
    h = hashlib.sha256()
    for sub in ("bhavcopy", "indices"):
        for p in sorted((RAW_DIR / sub).glob("*.csv")):
            h.update(f"{p.name}:{p.stat().st_size}".encode())
    return h.hexdigest()


@lru_cache(maxsize=2)
def load_prices(_version: str | None = None) -> pd.DataFrame:
    want = all_symbols() | EXTRA_SYMBOLS
    rows, files = [], sorted((RAW_DIR / "bhavcopy").glob("sec_bhavdata_full_*.csv"))
    for f in files:
        with open(f, newline="") as fh:
            rd = csv.reader(fh)
            hdr = [h.strip() for h in next(rd)]
            ix = {h: i for i, h in enumerate(hdr)}
            for r in rd:
                if r[ix["SERIES"]].strip() != "EQ":
                    continue
                sym = r[ix["SYMBOL"]].strip()
                if sym not in want:
                    continue
                rows.append((datetime.strptime(r[ix["DATE1"]].strip(), "%d-%b-%Y").date(), sym,
                             _num(r[ix["OPEN_PRICE"]]), _num(r[ix["HIGH_PRICE"]]), _num(r[ix["LOW_PRICE"]]),
                             _num(r[ix["CLOSE_PRICE"]]), _num(r[ix["PREV_CLOSE"]]), _num(r[ix["TTL_TRD_QNTY"]]),
                             _num(r[ix["TURNOVER_LACS"]]), _num(r[ix["DELIV_PER"]]), f.name))
    df = pd.DataFrame(rows, columns=["date", "symbol", "open", "high", "low", "close", "prev_close", "volume",
                                     "turnover_lacs", "deliv_per", "source_file"])
    n_raw = len(df)
    df = df.sort_values(["date", "symbol", "source_file"]).drop_duplicates(["date", "symbol"], keep="first")
    df["date"] = pd.to_datetime(df["date"])
    df.attrs["duplicates_dropped"] = int(n_raw - len(df))
    df.attrs["files"] = len(files)
    return df.reset_index(drop=True)


@lru_cache(maxsize=2)
def load_indices(_version: str | None = None) -> pd.DataFrame:
    rows = []
    for f in sorted((RAW_DIR / "indices").glob("ind_close_all_*.csv")):
        with open(f, newline="") as fh:
            for r in csv.DictReader(fh):
                try:
                    d = datetime.strptime(r["Index Date"].strip(), "%d-%m-%Y").date()
                except (KeyError, ValueError):
                    continue
                rows.append((d, r["Index Name"].strip(), _num(r["Open Index Value"]), _num(r["Closing Index Value"]),
                             _num(r.get("P/E", "")), _num(r.get("P/B", "")), _num(r.get("Div Yield", ""))))
    df = pd.DataFrame(rows, columns=["date", "index", "open", "close", "pe", "pb", "dy"])
    df = df.drop_duplicates(["date", "index"]).sort_values(["index", "date"])
    df["date"] = pd.to_datetime(df["date"])
    return df.reset_index(drop=True)


# ------------------------------------------------------------------ corporate actions
# Ratios that real Indian splits/bonuses produce: splits 1/2, 1/5, 1/10, 2/5; bonuses 1:1 -> 1/2, 1:2 -> 2/3,
# 1:3 -> 3/4, 1:4 -> 4/5, 2:1 -> 1/3, 3:1 -> 1/4; split + bonus combinations such as 1/10.
# A broad fraction grid caught a genuine crash (ADANIENT 21 Nov 2024, about 7/9), so the set is restricted.
_FRACTIONS = [Fraction(1, 2), Fraction(1, 3), Fraction(2, 3), Fraction(1, 4), Fraction(3, 4), Fraction(4, 5),
              Fraction(1, 5), Fraction(2, 5), Fraction(1, 10)]


def detect_corporate_actions(px: pd.DataFrame, idx: pd.DataFrame) -> list[dict]:
    """Flag days where (a) close/previous close moves > 20%, (b) the OPEN/previous close is within 4% of a
    split/bonus ratio (on a true ex-date the stock opens at about previous close x factor; a crash gaps by an
    arbitrary amount), (c) the close is within 12% of the same ratio, and (d) the Nifty 50 moved < 5%.
    Calibrated on the 2024-26 data: genuine actions open 0.1-2.5% from the factor, while the ADANIENT crash
    (21 Nov 2024) opened 20% away. Status stays 'auto-detected; pending human confirmation' (DESIGN.md §12)."""
    nifty = idx[idx["index"] == "Nifty 50"].set_index("date")["close"].pct_change()
    out = []
    for sym, g in px.sort_values("date").groupby("symbol"):
        c = g["close"].to_numpy()
        o = g["open"].to_numpy()
        d = g["date"].to_numpy()
        for i in range(1, len(c)):
            r = c[i] / c[i - 1]
            if abs(r - 1) < 0.20:
                continue
            ro = o[i] / c[i - 1]
            f = min(_FRACTIONS, key=lambda q: abs(float(q) - ro))
            mkt = abs(nifty.get(pd.Timestamp(d[i]), 0.0) or 0.0)
            if abs(ro / float(f) - 1) < 0.04 and abs(r / float(f) - 1) < 0.12 and mkt < 0.05:
                out.append({"symbol": sym, "ex_date": str(pd.Timestamp(d[i]).date()), "factor": float(f),
                            "ratio_label": f"{f.numerator}/{f.denominator}", "observed_ratio": round(float(r), 4),
                            "prev_close": float(c[i - 1]), "close": float(c[i]),
                            "status": "auto-detected; pending human confirmation",
                            "open_ratio": round(float(ro), 4),
                            "method": "open within 4% and close within 12% of a split/bonus ratio; Nifty 50 moved < 5%"})
    return out


def adjusted_prices(px: pd.DataFrame, actions: list[dict]) -> pd.DataFrame:
    """Back-adjust prices before each ex-date by the factor (and volumes by 1/factor)."""
    out = px.copy()
    out["adj_factor"] = 1.0
    for a in actions:
        m = (out["symbol"] == a["symbol"]) & (out["date"] < pd.Timestamp(a["ex_date"]))
        out.loc[m, "adj_factor"] *= a["factor"]
    for c in ("open", "high", "low", "close"):
        out[f"adj_{c}"] = out[c] * out["adj_factor"]
    out["adj_volume"] = out["volume"] / out["adj_factor"]
    return out


def integrity_report(px: pd.DataFrame, actions: list[dict]) -> list[dict]:
    """Data checks from DESIGN.md §12, reported with status and method."""
    checks = []
    checks.append({"id": "holiday_duplicates", "status": "pass",
                   "detail": f"{px.attrs.get('duplicates_dropped', 0)} duplicate symbol-days dropped (files dated on "
                             "holidays repeat the previous session); trading date = internal DATE1.",
                   "method": "deduplicate on (DATE1, symbol)"})
    adj = adjusted_prices(px, actions)
    big = []
    for sym, g in adj.sort_values("date").groupby("symbol"):
        r = g["adj_close"].pct_change().abs()
        for d in g.loc[r > 0.20, "date"]:
            big.append(f"{sym} {d.date()}")
    checks.append({"id": "unexplained_jumps", "status": "warn" if big else "pass",
                   "detail": (f"{len(big)} daily moves > 20% remain after adjustment: {', '.join(big[:8])}" if big
                              else "No daily move > 20% remains after corporate-action adjustment."),
                   "method": "adjusted close-to-close returns"})
    checks.append({"id": "corporate_actions", "status": "human_review" if actions else "pass",
                   "detail": "; ".join(f"{a['symbol']} {a['ex_date']} ×{a['ratio_label']}" for a in actions) or "none",
                   "method": "auto-detected; a person must confirm each against the company's filing"})
    gaps = []
    piv = px.pivot(index="date", columns="symbol", values="close").sort_index()
    pc = px.pivot(index="date", columns="symbol", values="prev_close").reindex(piv.index)
    mism = (np.abs(pc / piv.shift(1) - 1) > 0.005).sum(axis=1)
    for d, n in mism.items():
        if n > 10:
            gaps.append(str(d.date()))
    checks.append({"id": "missing_sessions", "status": "warn" if gaps else "pass",
                   "detail": (f"Sessions where most PREV_CLOSE values disagree with the prior close (a missing file): "
                              f"{', '.join(gaps)}" if gaps else "No missing sessions detected."),
                   "method": "count symbols with PREV_CLOSE ≠ previous close by > 0.5%"})
    return checks
