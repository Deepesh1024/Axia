"""Turn raw reported facts into versioned quarterly observations.

Rules (all deterministic, documented in ARCHITECTURE.md ADR-005):
* Flow concepts (revenue, cogs, gross_profit): keep 3-month facts (70-110 days).
  Q4 is usually only reported as a fiscal-year total, so derive
  Q4 = FY - 9M YTD, where the 9M figure is the latest version published on or
  before the FY filing (no look-ahead). Derived rows are flagged.
* Instant concepts (inventory, assets): one value per balance-sheet date.
* Versions of the same (concept, period_end) are ordered by publication; a
  later filing that reports a *different* value is a revision (revision_seq+1).
  A later filing that repeats the same value is not stored again.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import timedelta

from ..providers.base import FactRecord

FLOW = {"revenue", "cogs", "gross_profit"}


def _dur(f: FactRecord) -> int | None:
    return (f.period_end - f.period_start).days if f.period_start else None


def derive_quarters(facts: list[FactRecord]) -> list[FactRecord]:
    out: list[FactRecord] = []
    by_concept: dict[str, list[FactRecord]] = defaultdict(list)
    for f in facts:
        by_concept[f.concept].append(f)
    for concept, fs in by_concept.items():
        if concept not in FLOW:
            out.extend(fs)
            continue
        quarterly = [f for f in fs if _dur(f) is not None and 70 <= _dur(f) <= 110]
        annual = [f for f in fs if _dur(f) is not None and 340 <= _dur(f) <= 390]
        ytd9 = [f for f in fs if _dur(f) is not None and 250 <= _dur(f) <= 290]
        direct = {(f.period_end, f.published_at) for f in quarterly}
        out.extend(quarterly)
        for a in annual:
            if (a.period_end, a.published_at) in direct:
                continue
            cands = [y for y in ytd9 if abs((y.period_start - a.period_start).days) <= 7
                     and y.period_end < a.period_end and y.published_at <= a.published_at]
            if not cands:
                continue
            y = max(cands, key=lambda r: r.published_at)
            out.append(FactRecord(
                concept=concept, value=a.value - y.value, unit=a.unit, period_start=y.period_end + timedelta(days=1),
                period_end=a.period_end, published_at=a.published_at, available_at=max(a.available_at, y.available_at),
                source=a.source, source_ref=f"{a.source_ref}|{y.source_ref}", form=a.form, fiscal_period=a.fiscal_period,
                tag=a.tag, is_derived=True, derivation=f"Q4 = FY({a.source_ref}) - 9M YTD({y.source_ref})"))
    return out


def version_facts(facts: list[FactRecord]) -> list[tuple[FactRecord, int]]:
    """Return (fact, revision_seq) for every distinct published value."""
    groups: dict[tuple, list[FactRecord]] = defaultdict(list)
    for f in derive_quarters(facts):
        groups[(f.concept, f.period_end)].append(f)
    out = []
    for (_, _), fs in groups.items():
        fs.sort(key=lambda r: (r.published_at, r.is_derived))
        last_val = None
        seq = -1
        for f in fs:
            if last_val is not None and abs(f.value - last_val) <= max(1.0, abs(last_val) * 1e-9):
                continue
            seq += 1
            last_val = f.value
            out.append((f, seq))
    return out
