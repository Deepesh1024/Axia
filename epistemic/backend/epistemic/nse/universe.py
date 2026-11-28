"""Nifty 50 universe: point-in-time membership and sector groups (DESIGN.md §5, §12)."""
from __future__ import annotations

import csv
import os
from datetime import date
from pathlib import Path

from ..config import PROJECT_DIR

RAW_DIR = Path(os.environ.get("NSE_RAW_DIR", str(PROJECT_DIR.parent / "gemini-finance" / "data" / "raw")))

# Verified index changes inside the data window (NSE Indices press release 10 Aug 2026;
# effective close of 29 Sep 2026). The Feb-2026 review made no Nifty 50 changes.
INDEX_CHANGES = [
    {"effective": date(2026, 9, 30), "added": "BSE", "removed": "WIPRO",
     "source": "https://niftyindices.com/Press_Release/ind_prs10082026.pdf"},
]
# Membership before 30 Sep 2025 (the Sep-2025 review) is NOT verified here: weeks before that date are
# used only as training warm-up, never as scored evidence. See DESIGN.md §12.
VERIFIED_FROM = date(2025, 9, 30)

GROUPS = {
    "Banking": ["HDFCBANK", "ICICIBANK", "SBIN", "KOTAKBANK", "AXISBANK"],
    "Financial Services": ["BAJFINANCE", "BAJAJFINSV", "SHRIRAMFIN", "JIOFIN", "BSE"],
    "Insurance": ["HDFCLIFE", "SBILIFE"],
    "Energy": ["RELIANCE", "ONGC", "COALINDIA", "NTPC", "POWERGRID"],
    "Logistics & Transport": ["ADANIPORTS", "INDIGO"],
}
NSE_TO_GROUP = {
    "Information Technology": "IT", "Fast Moving Consumer Goods": "FMCG", "Automobile and Auto Components": "Auto",
    "Healthcare": "Healthcare", "Metals & Mining": "Metals", "Consumer Services": "Consumer",
    "Consumer Durables": "Consumer", "Construction Materials": "Construction & Capital Goods",
    "Construction": "Construction & Capital Goods", "Capital Goods": "Construction & Capital Goods",
    "Telecommunication": "Telecom", "Power": "Energy", "Oil Gas & Consumable Fuels": "Energy",
    "Services": "Logistics & Transport", "Financial Services": "Financial Services",
}


def constituents() -> list[dict]:
    rows = list(csv.DictReader(open(RAW_DIR / "ind_nifty50list.csv", newline="")))
    out = []
    explicit = {s: g for g, ss in GROUPS.items() for s in ss}
    for r in rows:
        sym = r["Symbol"].strip()
        grp = explicit.get(sym) or NSE_TO_GROUP.get(r["Industry"].strip(), r["Industry"].strip())
        out.append({"symbol": sym, "name": r["Company Name"].strip(), "nse_industry": r["Industry"].strip(),
                    "group": grp, "isin": r["ISIN Code"].strip()})
    # WIPRO was a member until 29 Sep 2026; it held the slot BSE now holds. Grouped by its own industry (IT).
    out.append({"symbol": "WIPRO", "name": "Wipro Ltd.", "nse_industry": "Information Technology", "group": "IT",
                "isin": "", "exited": "2026-09-30"})
    return out


def members_on(d: date) -> set[str]:
    syms = {c["symbol"] for c in constituents()}
    for ch in INDEX_CHANGES:
        if d < ch["effective"]:
            syms.discard(ch["added"])
            syms.add(ch["removed"])
        else:
            syms.discard(ch["removed"])
    return syms


def all_symbols() -> set[str]:
    return {c["symbol"] for c in constituents()}


def group_of() -> dict[str, str]:
    return {c["symbol"]: c["group"] for c in constituents()}


def name_of() -> dict[str, str]:
    return {c["symbol"]: c["name"] for c in constituents()}
