"""Market Pulse ingestion: builds point-in-time datasets from providers.

Datasets
  edgar-semis          REAL. SEC EDGAR XBRL fundamentals for SIC 3674 companies.
                       Prices only if a licensed price provider key is configured.
  synthetic-semis-v1   SYNTHETIC. Generated, labelled, never real market data.
"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta, timezone
from typing import Callable

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ..db import Dataset, Edge, Entity, EventRow, Observation, Price, SessionLocal, utcnow
from ..logging_setup import get_logger
from ..objectstore import sha256_json
from ..provenance import code_version
from ..providers.base import ProviderUnavailable
from ..providers.edgar import availability_from_filing_date, edgar
from ..providers.registry import active_price_provider
from ..providers.synthetic import PARAMS as SYN_PARAMS
from ..providers.synthetic import synthetic
from .normalize import version_facts

log = get_logger("pulse")

REAL_DATASET = "edgar-semis"
SYN_DATASET = "synthetic-semis-v1"

# Candidate CIKs for SIC 3674. This seed list is NOT trusted: every CIK is checked
# against EDGAR's own SIC code at build time and non-3674 filers are excluded.
# It deliberately includes companies that were acquired/delisted to reduce (not
# eliminate) survivorship bias. A seed list is itself a selection step; see audit.
SEED_CIKS = [
    1045810, 2488, 50863, 97476, 6281, 827054, 723125, 804328, 1730168, 1097864, 1835632, 4127, 1604778,
    1280452, 855658, 1038074, 833640, 88941, 772406, 29002, 1047127, 1493594, 917273, 1451809, 1387467,
    866291, 895419, 1280263, 1413447, 817720, 1288469, 6951,
    # acquired / delisted / ceased filing (candidates)
    743988, 743316, 791915, 791907, 768251, 703361, 1036960, 310568, 703360, 872448, 316793, 1356104,
    1175609, 1160958, 1058057,
]

ITEM_EVENT = {
    "1.01": "material_agreement", "1.02": "agreement_termination", "1.05": "cybersecurity_incident",
    "2.01": "m_and_a", "2.02": "earnings_release", "2.03": "debt_obligation", "2.05": "restructuring",
    "2.06": "impairment", "3.01": "delisting_notice", "4.01": "auditor_change", "4.02": "restatement",
    "5.02": "executive_change", "7.01": "reg_fd_disclosure", "8.01": "other_event",
}

Progress = Callable[[str], None]


def _noop(_: str) -> None:
    pass


def _store_facts(s: Session, dataset: str, key: str, facts, is_synthetic: bool) -> int:
    s.execute(delete(Observation).where(Observation.dataset == dataset, Observation.entity_key == key))
    rows = []
    for f, seq in version_facts(facts):
        rows.append(Observation(
            dataset=dataset, entity_key=key, concept=f.concept, value=f.value, unit=f.unit,
            period_start=f.period_start, period_end=f.period_end,
            event_time=datetime(f.period_end.year, f.period_end.month, f.period_end.day, tzinfo=timezone.utc),
            published_at=f.published_at, available_at=f.available_at, source=f.source, source_ref=f.source_ref,
            form=f.form, fiscal_period=f.fiscal_period, revision_seq=seq, is_derived=f.is_derived,
            derivation=f.derivation, is_synthetic=is_synthetic))
    s.add_all(rows)
    return len(rows)


def _store_prices(s: Session, dataset: str, key: str, bars, source: str, is_synthetic: bool) -> int:
    s.execute(delete(Price).where(Price.dataset == dataset, Price.entity_key == key))
    s.add_all([Price(dataset=dataset, entity_key=key, date=b.date, open=b.open, high=b.high, low=b.low, close=b.close,
                     adj_close=b.adj_close if b.adj_close is not None else b.close, volume=b.volume,
                     # a daily bar is usable after that day's close
                     available_at=datetime(b.date.year, b.date.month, b.date.day, 21, 0, tzinfo=timezone.utc),
                     source=source, is_synthetic=is_synthetic) for b in bars])
    return len(bars)


def build_synthetic_dataset(progress: Progress = _noop) -> dict:
    syn = synthetic()
    with SessionLocal() as s:
        for tbl in (Observation, Price, EventRow, Edge, Entity):
            s.execute(delete(tbl).where(tbl.dataset == SYN_DATASET))
        s.add(Entity(dataset=SYN_DATASET, key="sic:3674", kind="sector", name="Semiconductors (SYNTHETIC)", is_synthetic=True))
        n_obs = n_px = 0
        for u in syn.universe():
            progress(f"synthetic: {u['name']}")
            s.add(Entity(dataset=SYN_DATASET, key=u["key"], kind="company", name=u["name"], is_synthetic=True,
                         attrs={"tickers": [u["ticker"]], "sic": "3674", "status": u["status"], "cik": u["cik"]}))
            s.add(Edge(dataset=SYN_DATASET, src=u["key"], dst="sic:3674", rel="in_sector", provenance="verified",
                       source_ref="SYNTHETIC generator", method="generator assignment"))
            n_obs += _store_facts(s, SYN_DATASET, u["key"], syn.fundamentals(u["key"]), True)
            n_px += _store_prices(s, SYN_DATASET, u["key"], syn.daily_prices(u["key"]), "SYNTHETIC", True)
            for e in syn.events(u["key"]):
                d = e["date"]
                s.add(EventRow(dataset=SYN_DATASET, entity_key=u["key"], event_type=e["event_type"],
                               event_time=datetime(d.year, d.month, d.day, tzinfo=timezone.utc),
                               published_at=datetime(d.year, d.month, d.day, tzinfo=timezone.utc),
                               available_at=availability_from_filing_date(d), title=e["title"],
                               details={k: v for k, v in e.items() if k not in {"date", "title"}},
                               citations=[{"source": "SYNTHETIC", "ref": e["ref"]}],
                               extraction_method="synthetic generator", is_synthetic=True))
        version = sha256_json({"params": SYN_PARAMS, "code": code_version()["source_tree_sha256"]})
        s.merge(Dataset(name=SYN_DATASET, mode="synthetic", version=version, built_at=utcnow(),
                        description="SYNTHETIC semiconductor-like panel with a documented, planted data-generating process.",
                        meta={"params": SYN_PARAMS, "n_observations": n_obs, "n_price_bars": n_px,
                              "has_prices": True, "label": "SYNTHETIC — NOT REAL MARKET DATA"}))
        s.commit()
    return {"dataset": SYN_DATASET, "observations": n_obs, "price_bars": n_px, "version": version}


def build_real_dataset(ciks: list[int] | None = None, progress: Progress = _noop) -> dict:
    ed = edgar()
    ciks = ciks or SEED_CIKS
    included, excluded, raw_versions = [], [], {}
    price_p = active_price_provider()
    with SessionLocal() as s:
        for tbl in (Observation, Price, EventRow, Edge, Entity):
            s.execute(delete(tbl).where(tbl.dataset == REAL_DATASET))
        s.add(Entity(dataset=REAL_DATASET, key="sic:3674", kind="sector", name="Semiconductors & Related Devices (SIC 3674)"))
        n_obs = n_px = 0
        for cik in ciks:
            try:
                prof = ed.company_profile(cik)
            except ProviderUnavailable as e:
                excluded.append({"cik": cik, "reason": str(e)})
                continue
            if str(prof.get("sic")) != "3674":
                excluded.append({"cik": cik, "name": prof.get("name"), "reason": f"SIC {prof.get('sic')} != 3674"})
                continue
            key = f"cik:{prof['cik']}"
            progress(f"edgar: {prof['name']}")
            last_filing = max((f["filingDate"] for f in prof["filings"] if f.get("form") in {"10-K", "10-Q"}), default=None)
            status = "active" if last_filing and date.fromisoformat(last_filing) > date.today() - timedelta(days=200) else "ceased_periodic_filing"
            s.add(Entity(dataset=REAL_DATASET, key=key, kind="company", name=prof["name"],
                         attrs={"tickers": prof["tickers"], "sic": prof["sic"], "sic_description": prof["sic_description"],
                                "status": status, "last_periodic_filing": last_filing, "cik": prof["cik"],
                                "fiscal_year_end": prof.get("fiscal_year_end"), "former_names": prof.get("former_names")}))
            s.add(Edge(dataset=REAL_DATASET, src=key, dst="sic:3674", rel="in_sector", provenance="verified",
                       source_ref=f"https://data.sec.gov/submissions/CIK{prof['cik']}.json", method="EDGAR SIC code"))
            for t in prof["tickers"]:
                s.add(Edge(dataset=REAL_DATASET, src=key, dst=f"ticker:{t}", rel="has_security", provenance="verified",
                           source_ref=f"https://data.sec.gov/submissions/CIK{prof['cik']}.json", method="EDGAR tickers"))
            try:
                facts = ed.fundamentals(cik)
            except ProviderUnavailable as e:
                excluded.append({"cik": cik, "name": prof["name"], "reason": f"companyfacts: {e}"})
                facts = []
            n_obs += _store_facts(s, REAL_DATASET, key, facts, False)
            raw_versions[key] = {"companyfacts": ed.raw_version(f"/api/xbrl/companyfacts/CIK{prof['cik']}.json"),
                                 "submissions": prof.get("source_version")}
            for f in prof["filings"]:
                if f.get("form") != "8-K" or not f.get("items"):
                    continue
                fd = date.fromisoformat(f["filingDate"])
                acc = f["accessionNumber"]
                url = (f"https://www.sec.gov/Archives/edgar/data/{int(prof['cik'])}/{acc.replace('-', '')}/"
                       f"{f.get('primaryDocument', '')}")
                for item in str(f["items"]).split(","):
                    item = item.strip()
                    et = ITEM_EVENT.get(item)
                    if not et:
                        continue
                    acc_dt = f.get("acceptanceDateTime")
                    pub = datetime.fromisoformat(acc_dt.replace("Z", "+00:00")) if acc_dt else \
                        datetime(fd.year, fd.month, fd.day, tzinfo=timezone.utc)
                    s.add(EventRow(dataset=REAL_DATASET, entity_key=key, event_type=et, event_time=pub, published_at=pub,
                                   available_at=pub if acc_dt else availability_from_filing_date(fd),
                                   title=f"8-K item {item}: {et.replace('_', ' ')}",
                                   details={"item": item, "form": "8-K", "accession": acc},
                                   citations=[{"source": "sec_edgar", "ref": acc, "url": url}],
                                   extraction_method="EDGAR 8-K item code mapping (structured, no text parsing)"))
            if price_p and prof["tickers"]:
                try:
                    bars = price_p.daily_prices(prof["tickers"][0], date(2005, 1, 1), date.today())
                    n_px += _store_prices(s, REAL_DATASET, key, bars, price_p.info.name, False)
                except Exception as e:  # provider failure is recorded, never papered over
                    excluded.append({"cik": cik, "name": prof["name"], "reason": f"prices unavailable: {e}"})
            s.add_all(ed.pending_artifacts)
            ed.pending_artifacts.clear()
            included.append({"key": key, "name": prof["name"], "tickers": prof["tickers"], "status": status})
            s.commit()
        version = sha256_json({"raw": raw_versions, "code": code_version()["source_tree_sha256"]})
        s.merge(Dataset(name=REAL_DATASET, mode="real", version=version, built_at=utcnow(),
                        description="SEC EDGAR XBRL companyfacts for SIC 3674 filers (point-in-time by filing date).",
                        meta={"included": included, "excluded": excluded, "raw_versions": raw_versions,
                              "n_observations": n_obs, "n_price_bars": n_px, "has_prices": n_px > 0,
                              "price_provider": price_p.info.name if price_p else None,
                              "label": "REAL — SEC EDGAR", "seed_ciks": ciks}))
        s.commit()
    return {"dataset": REAL_DATASET, "included": len(included), "excluded": excluded, "observations": n_obs,
            "price_bars": n_px, "version": version}


def dataset_info(name: str) -> dict | None:
    with SessionLocal() as s:
        d = s.get(Dataset, name)
        if not d:
            return None
        return {"name": d.name, "mode": d.mode, "description": d.description, "version": d.version,
                "built_at": d.built_at.isoformat() if d.built_at else None, "meta": d.meta}


def list_datasets() -> list[dict]:
    with SessionLocal() as s:
        names = [d.name for d in s.execute(select(Dataset)).scalars()]
    return [dataset_info(n) for n in names]


_SAFE = re.compile(r"^[a-zA-Z0-9:\-_.]+$")


def safe_key(k: str) -> str:
    if not _SAFE.match(k) or len(k) > 80:
        raise ValueError("invalid key")
    return k
