"""SYNTHETIC demo data generator. NEVER real market data.

Purpose: (1) a fully offline demo of every module including prices and the
strategy simulator; (2) a ground-truth test bed for evaluating the research
methods themselves, because the data-generating process is known.

All entities are named "SYN-*", carry is_synthetic=True, source="SYNTHETIC",
and the API/UI label every synthetic response.

Data-generating process (documented so effect recovery can be checked):
  industry cycle   c_t = 0.6 c_{t-1} + 0.05 sin(2πt/14) + N(0, 0.03²)   (quarterly log growth)
  firm demand      g_it = c_t + a_i + e_it,  e_it = ρ e_i,t-1 + N(0, σ_e²), ρ = DEMAND_PERSISTENCE
  revenue          R_it = R_i,t-1 · exp(g_it)
  inventory        I_it = k_i · R_it · exp(-β·(g_it - E_{t-1}[g_it]) + s_it + N(0, 0.04²))
                   s_it = strategic stockpiling shock (AR(1)), which raises inventory and
                   is followed by HIGHER demand with coefficient STOCKPILE_LEAD (a rival mechanism)
  gross margin     gm_it = m_i + 0.8 g_it - 0.05 (log I/R deviation) + N(0, 0.01²)
  prices           daily log return = b_i·mkt_d + ind_d + ε_d, plus a planted drift of
                   -PRICE_DRIFT_PER_SD per day per SD of the inventory-surprise component for
                   63 trading days after the filing becomes available.
Reporting mimics EDGAR: 10-Q with 3M and YTD values, 10-K with FY only (so Q4 must be
derived), prior-period comparatives (where ~8% of values are revised), filing lags of
25-45 days (10-Q) and 45-65 days (10-K), and ~20% of firms delist mid-sample.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

import numpy as np

from .base import FactRecord, PriceBar, ProviderInfo
from .edgar import availability_from_filing_date

DEMAND_PERSISTENCE = 0.55
INVENTORY_SURPRISE_BETA = 1.2
STOCKPILE_LEAD = 0.15
PRICE_DRIFT_PER_SD = 0.0003
N_FIRMS = 32
START_Q = (2008, 1)
N_QUARTERS = 70
SEED = 20261127

PARAMS = {"demand_persistence": DEMAND_PERSISTENCE, "inventory_surprise_beta": INVENTORY_SURPRISE_BETA,
          "stockpile_lead": STOCKPILE_LEAD, "price_drift_per_sd_per_day": PRICE_DRIFT_PER_SD,
          "n_firms": N_FIRMS, "n_quarters": N_QUARTERS, "seed": SEED}


def _qend(y: int, q: int) -> date:
    return {1: date(y, 3, 31), 2: date(y, 6, 30), 3: date(y, 9, 30), 4: date(y, 12, 31)}[q]


def _qstart(y: int, q: int) -> date:
    return date(y, 3 * q - 2, 1)


@dataclass
class SynFirm:
    key: str
    cik: str
    ticker: str
    name: str
    delist_q: int | None


class SyntheticProvider:
    def __init__(self, seed: int = SEED) -> None:
        self.info = ProviderInfo(
            name="synthetic", kinds=["fundamentals", "prices", "events"], terms_status="synthetic",
            terms_url=None, terms_checked_on=None, enabled=True, requires_key=False,
            terms_summary="Generated data with a documented data-generating process. NOT real market data.",
            commercial_use="n/a (synthetic)", notes=["Every entity is prefixed SYN-; every row is_synthetic=True."])
        self.seed = seed
        self._built = False

    # ---------------------------------------------------------------- generation
    def _build(self) -> None:
        if self._built:
            return
        rng = np.random.default_rng(self.seed)
        T, N = N_QUARTERS, N_FIRMS
        quarters = []
        y, q = START_Q
        for _ in range(T):
            quarters.append((y, q))
            q += 1
            if q == 5:
                y, q = y + 1, 1
        self.quarters = quarters
        c = np.zeros(T)
        for t in range(1, T):
            c[t] = 0.6 * c[t - 1] + 0.05 * np.sin(2 * np.pi * t / 14) + rng.normal(0, 0.03)
        self.cycle = c
        firms = []
        for i in range(N):
            delist = int(rng.integers(20, T - 4)) if rng.random() < 0.2 else None
            firms.append(SynFirm(key=f"syn:{i + 1:03d}", cik=f"SYN{i + 1:07d}", ticker=f"SYN{i + 1:02d}",
                                 name=f"SYN-SEMI {i + 1:02d} Corp (synthetic)", delist_q=delist))
        self.firms = firms
        a = rng.normal(0.01, 0.01, N)
        k = rng.uniform(0.35, 0.9, N)
        m = rng.uniform(0.35, 0.62, N)
        R = np.zeros((T, N))
        I = np.zeros((T, N))
        GM = np.zeros((T, N))
        surprise = np.zeros((T, N))
        R[0] = rng.lognormal(np.log(400e6), 0.8, N)
        e = np.zeros(N)
        s = np.zeros(N)
        for t in range(T):
            s_prev = s.copy()
            s = 0.5 * s + rng.normal(0, 0.05, N)
            exp_g = (0.6 * c[t - 1] if t else 0) + a + DEMAND_PERSISTENCE * e
            e = DEMAND_PERSISTENCE * e + rng.normal(0, 0.05, N) + STOCKPILE_LEAD * s_prev
            g = c[t] + a + e
            if t:
                R[t] = R[t - 1] * np.exp(g)
            surprise[t] = g - exp_g
            I[t] = k * R[t] * np.exp(-INVENTORY_SURPRISE_BETA * surprise[t] + s + rng.normal(0, 0.04, N))
            GM[t] = np.clip(m + 0.8 * g - 0.05 * np.log(I[t] / (k * R[t])) + rng.normal(0, 0.01, N), 0.05, 0.85)
        self.R, self.I, self.GM, self.surprise = R, I, GM, surprise
        self.assets = 1.6 * 4 * R * rng.uniform(0.9, 1.1, (T, N))
        # filing dates
        self.filed = np.empty((T, N), dtype=object)
        for t, (yy, qq) in enumerate(quarters):
            for i in range(N):
                lag = int(rng.integers(45, 66)) if qq == 4 else int(rng.integers(25, 46))
                fd = _qend(yy, qq) + timedelta(days=lag)
                while fd.weekday() >= 5:
                    fd += timedelta(days=1)
                self.filed[t, i] = fd
        # revisions applied in the comparative column of the next-year filing
        self.revise = rng.random((T, N)) < 0.08
        self.revise_mult = 1 + rng.normal(0, 0.03, (T, N))
        self._rng_prices = np.random.default_rng(self.seed + 1)
        self._built = True

    def _alive(self, i: int, t: int) -> bool:
        d = self.firms[i].delist_q
        return d is None or t <= d

    # ---------------------------------------------------------------- interface
    def universe(self) -> list[dict]:
        self._build()
        out = []
        for i, f in enumerate(self.firms):
            last_q = f.delist_q if f.delist_q is not None else N_QUARTERS - 1
            out.append({"key": f.key, "cik": f.cik, "ticker": f.ticker, "name": f.name, "sic": "3674",
                        "status": "delisted" if f.delist_q is not None else "active",
                        "last_period_end": _qend(*self.quarters[last_q]).isoformat()})
        return out

    def company_profile(self, key: str) -> dict:
        self._build()
        i = int(key.split(":")[1]) - 1
        f = self.firms[i]
        filings = []
        for t, (yy, qq) in enumerate(self.quarters):
            if not self._alive(i, t):
                break
            fd = self.filed[t, i]
            filings.append({"accessionNumber": f"SYN-{f.ticker}-{yy}Q{qq}", "filingDate": fd.isoformat(),
                            "form": "10-K" if qq == 4 else "10-Q", "reportDate": _qend(yy, qq).isoformat(), "items": ""})
            filings.append({"accessionNumber": f"SYN-{f.ticker}-{yy}Q{qq}-8K", "filingDate": (fd - timedelta(days=1)).isoformat(),
                            "form": "8-K", "reportDate": (fd - timedelta(days=1)).isoformat(), "items": "2.02,9.01"})
        return {"cik": f.cik, "name": f.name, "sic": "3674", "sic_description": "Semiconductors (SYNTHETIC)",
                "tickers": [f.ticker], "exchanges": ["SYNTHETIC"], "filings": list(reversed(filings)),
                "status": "delisted" if f.delist_q is not None else "active", "is_synthetic": True}

    def fundamentals(self, key: str) -> list[FactRecord]:
        self._build()
        i = int(key.split(":")[1]) - 1
        f = self.firms[i]
        out: list[FactRecord] = []

        def add(concept, val, start, end, filed, accn, form, fp):
            pub = datetime(filed.year, filed.month, filed.day, tzinfo=timezone.utc)
            out.append(FactRecord(concept=concept, value=float(val), unit="USD", period_start=start, period_end=end,
                                  published_at=pub, available_at=availability_from_filing_date(filed),
                                  source="SYNTHETIC", source_ref=accn, form=form, fiscal_period=fp, tag="synthetic"))

        for t, (yy, qq) in enumerate(self.quarters):
            if not self._alive(i, t):
                break
            fd = self.filed[t, i]
            accn = f"SYN-{f.ticker}-{yy}Q{qq}"
            form = "10-K" if qq == 4 else "10-Q"
            qs, qe = _qstart(yy, qq), _qend(yy, qq)
            ys = date(yy, 1, 1)
            ytd = range(t - qq + 1, t + 1)
            gp = self.GM[t, i] * self.R[t, i]
            if qq < 4:
                add("revenue", self.R[t, i], qs, qe, fd, accn, form, f"{yy}Q{qq}")
                add("gross_profit", gp, qs, qe, fd, accn, form, f"{yy}Q{qq}")
                add("cogs", self.R[t, i] - gp, qs, qe, fd, accn, form, f"{yy}Q{qq}")
                if qq > 1 and min(ytd) >= 0:
                    add("revenue", self.R[list(ytd), i].sum(), ys, qe, fd, accn, form, f"{yy}Q{qq}")
                    gp_ytd = (self.GM[list(ytd), i] * self.R[list(ytd), i]).sum()
                    add("gross_profit", gp_ytd, ys, qe, fd, accn, form, f"{yy}Q{qq}")
            elif min(ytd) >= 0:
                add("revenue", self.R[list(ytd), i].sum(), ys, qe, fd, accn, form, f"{yy}FY")
                gp_fy = (self.GM[list(ytd), i] * self.R[list(ytd), i]).sum()
                add("gross_profit", gp_fy, ys, qe, fd, accn, form, f"{yy}FY")
                add("cogs", self.R[list(ytd), i].sum() - gp_fy, ys, qe, fd, accn, form, f"{yy}FY")
            add("inventory", self.I[t, i], None, qe, fd, accn, form, f"{yy}Q{qq}")
            add("assets", self.assets[t, i], None, qe, fd, accn, form, f"{yy}Q{qq}")
            # prior-year comparative (same quarter), possibly revised
            p = t - 4
            if p >= 0 and qq < 4:
                py, pq = self.quarters[p]
                mult = self.revise_mult[p, i] if self.revise[p, i] else 1.0
                add("revenue", self.R[p, i] * mult, _qstart(py, pq), _qend(py, pq), fd, accn, form, f"{yy}Q{qq}")
                add("gross_profit", self.GM[p, i] * self.R[p, i] * mult, _qstart(py, pq), _qend(py, pq), fd, accn,
                    form, f"{yy}Q{qq}")
                add("inventory", self.I[p, i] * (self.revise_mult[p, i] if self.revise[p, i] else 1.0), None,
                    _qend(py, pq), fd, accn, form, f"{yy}Q{qq}")
        return out

    def daily_prices(self, key: str) -> list[PriceBar]:
        """Deterministic per firm; generated jointly so market/industry factors are shared."""
        self._build()
        if not hasattr(self, "_prices"):
            self._gen_prices()
        return self._prices.get(key, [])

    def _gen_prices(self) -> None:
        rng = self._rng_prices
        start = _qstart(*self.quarters[0])
        end = _qend(*self.quarters[-1]) + timedelta(days=120)
        days = []
        d = start
        while d <= end:
            if d.weekday() < 5:
                days.append(d)
            d += timedelta(days=1)
        D, N = len(days), N_FIRMS
        mkt = rng.normal(0.0003, 0.011, D)
        # industry factor tied to the quarterly cycle
        qidx = np.array([min((dd.year - self.quarters[0][0]) * 4 + (dd.month - 1) // 3, N_QUARTERS - 1) for dd in days])
        ind = self.cycle[qidx] / 63 + rng.normal(0, 0.008, D)
        beta = rng.uniform(0.8, 1.6, N)
        idio = rng.normal(0, 0.022, (D, N))
        drift = np.zeros((D, N))
        sd = self.surprise.std()
        day_index = {dd: j for j, dd in enumerate(days)}
        for t in range(N_QUARTERS):
            for i in range(N):
                if not self._alive(i, t):
                    continue
                avail = availability_from_filing_date(self.filed[t, i]).date()
                j = next((day_index[x] for x in (avail + timedelta(days=k) for k in range(1, 6)) if x in day_index), None)
                if j is None:
                    continue
                # inventory build (negative demand surprise) -> negative drift
                z = self.surprise[t, i] / sd
                drift[j + 1:j + 64, i] += PRICE_DRIFT_PER_SD * z
        logret = beta * mkt[:, None] + ind[:, None] + idio + drift
        px = 30 * np.exp(np.cumsum(logret, axis=0))
        vol = rng.lognormal(np.log(2e6), 0.5, (D, N))
        self._prices = {}
        for i, f in enumerate(self.firms):
            last = None
            if f.delist_q is not None:
                last = self.filed[f.delist_q, i] + timedelta(days=30)
            bars = []
            for j, dd in enumerate(days):
                if last and dd > last:
                    break
                c = float(px[j, i])
                o = c * float(np.exp(rng.normal(0, 0.004)))
                hi = max(o, c) * (1 + abs(rng.normal(0, 0.006)))
                lo = min(o, c) * (1 - abs(rng.normal(0, 0.006)))
                bars.append(PriceBar(date=dd, open=o, high=hi, low=lo, close=c, adj_close=c, volume=float(vol[j, i])))
            self._prices[f.key] = bars

    def events(self, key: str) -> list[dict]:
        self._build()
        i = int(key.split(":")[1]) - 1
        f = self.firms[i]
        rng = np.random.default_rng(self.seed + 100 + i)
        out = []
        for t, (yy, qq) in enumerate(self.quarters):
            if not self._alive(i, t):
                break
            fd = self.filed[t, i] - timedelta(days=1)
            out.append({"event_type": "earnings_release", "date": fd, "title": f"{f.ticker} reports {yy}Q{qq} results (synthetic)",
                        "ref": f"SYN-{f.ticker}-{yy}Q{qq}-8K", "items": ["2.02"]})
            if rng.random() < 0.08:
                direction = "raised" if self.surprise[t, i] > 0 else "lowered"
                out.append({"event_type": "guidance_change", "date": fd, "ref": f"SYN-{f.ticker}-{yy}Q{qq}-8K",
                            "title": f"{f.ticker} {direction} next-quarter guidance (synthetic)", "direction": direction})
            if rng.random() < 0.02:
                out.append({"event_type": "m_and_a", "date": fd, "ref": f"SYN-{f.ticker}-{yy}Q{qq}-8K-MA",
                            "title": f"{f.ticker} completes acquisition (synthetic)", "items": ["2.01"]})
        if f.delist_q is not None:
            d = self.filed[f.delist_q, i] + timedelta(days=30)
            out.append({"event_type": "delisting", "date": d, "ref": f"SYN-{f.ticker}-DELIST",
                        "title": f"{f.ticker} delisted (synthetic)", "items": ["3.01"]})
        return out


_syn: SyntheticProvider | None = None


def synthetic() -> SyntheticProvider:
    global _syn
    if _syn is None:
        _syn = SyntheticProvider()
    return _syn
