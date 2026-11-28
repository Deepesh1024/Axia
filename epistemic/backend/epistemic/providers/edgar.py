"""SEC EDGAR provider (submissions + XBRL companyfacts) on data.sec.gov.

Terms (read 2026-11-27, https://www.sec.gov/os/accessing-edgar-data and
https://www.sec.gov/search-filings/edgar-application-programming-interfaces):
no API key; max 10 requests/second; requests must declare a User-Agent
(SEC asks for a company name and admin contact e-mail; set SEC_USER_AGENT).
We throttle to SEC_MAX_RPS (default 5) and cache every raw response in the
object store with its sha256 so each dataset build is reproducible.

Availability timestamp: companyfacts gives the filing *date* only (not the
acceptance time, and late-day filings can be accepted up to 22:00 ET). We
therefore set available_at = next business day after the filing date at
21:00 UTC (after the US close). Signals built at that time can trade at the
following open. This is conservative by ~1 day; see ARCHITECTURE.md ADR-004.
"""
from __future__ import annotations

import json
import threading
import time
from datetime import date, datetime, timedelta, timezone

import httpx
from ..config import settings
from ..db import RawArtifact, utcnow
from ..logging_setup import get_logger
from ..objectstore import store
from .base import FactRecord, ProviderInfo, ProviderUnavailable

log = get_logger("providers.edgar")

CONCEPTS: dict[str, dict] = {
    "inventory": {"tags": ["InventoryNet"], "kind": "instant"},
    "revenue": {"tags": ["RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues", "SalesRevenueNet",
                         "SalesRevenueGoodsNet", "RevenueFromContractWithCustomerIncludingAssessedTax"],
                "kind": "duration"},
    "cogs": {"tags": ["CostOfGoodsAndServicesSold", "CostOfRevenue", "CostOfGoodsSold"], "kind": "duration"},
    "gross_profit": {"tags": ["GrossProfit"], "kind": "duration"},
    "assets": {"tags": ["Assets"], "kind": "instant"},
}


def next_business_day(d: date) -> date:
    d = d + timedelta(days=1)
    while d.weekday() >= 5:
        d += timedelta(days=1)
    return d


def availability_from_filing_date(d: date) -> datetime:
    nb = next_business_day(d)
    return datetime(nb.year, nb.month, nb.day, 21, 0, tzinfo=timezone.utc)


class _Throttle:
    def __init__(self, rps: float):
        self.min_interval = 1.0 / max(rps, 0.1)
        self.lock = threading.Lock()
        self.last = 0.0

    def wait(self) -> None:
        with self.lock:
            now = time.monotonic()
            delay = self.last + self.min_interval - now
            if delay > 0:
                time.sleep(delay)
            self.last = time.monotonic()


class EdgarProvider:
    BASE = "https://data.sec.gov"

    def __init__(self) -> None:
        self.info = ProviderInfo(
            name="sec_edgar", kinds=["fundamentals", "filings", "company_profile"],
            terms_status="verified-ok", terms_url="https://www.sec.gov/os/accessing-edgar-data",
            terms_checked_on="2026-11-27",
            terms_summary=("Free, no API key. Max 10 req/s. Must declare a User-Agent with a contact. "
                           "No commercial-use or redistribution restriction stated on the fair-access page."),
            requires_key=False, enabled=settings.allow_network, commercial_use="no restriction stated",
            rate_limit="10 req/s (we use SEC_MAX_RPS, default 5)",
            disabled_reason=None if settings.allow_network else "EPISTEMIC_ALLOW_NETWORK=false",
            notes=["Set SEC_USER_AGENT to '<Org or name> <contact e-mail>' as SEC requests.",
                   "companyfacts gives filing dates, not acceptance timestamps (see availability rule)."])
        self._throttle = _Throttle(settings.sec_max_rps)
        self.pending_artifacts: list[RawArtifact] = []
        self._client = httpx.Client(timeout=60, headers={"User-Agent": settings.sec_user_agent,
                                                         "Accept-Encoding": "gzip, deflate"})

    # ---------------------------------------------------------------- raw fetch
    def _get_json(self, path: str, max_age_hours: float = 24.0) -> dict:
        key = f"raw/sec_edgar{path}"
        meta_key = key + ".meta"
        meta = store.get_json(meta_key)
        if meta:
            age_h = (utcnow() - datetime.fromisoformat(meta["fetched_at"])).total_seconds() / 3600
            if age_h < max_age_hours or not settings.allow_network:
                raw = store.get_bytes(key)
                if raw is not None:
                    return json.loads(raw)
        if not settings.allow_network:
            raise ProviderUnavailable("Network disabled and no cached copy of " + path)
        url = self.BASE + path
        for attempt in range(4):
            self._throttle.wait()
            r = self._client.get(url)
            if r.status_code == 429 or r.status_code >= 500:
                time.sleep(2 ** attempt)
                continue
            if r.status_code == 404:
                raise ProviderUnavailable(f"EDGAR 404 for {path}")
            r.raise_for_status()
            break
        else:
            raise ProviderUnavailable(f"EDGAR failed repeatedly for {path}")
        data = r.content
        digest = store.put_bytes(key, data)
        fetched = utcnow()
        store.put_json(meta_key, {"url": url, "sha256": digest, "fetched_at": fetched.isoformat(), "nbytes": len(data)})
        # recorded by the caller's session (avoids a second writer on SQLite)
        self.pending_artifacts.append(RawArtifact(provider="sec_edgar", url=url, sha256=digest, path=key,
                                                  nbytes=len(data), fetched_at=fetched))
        log.info("edgar_fetch", extra={"url": url, "sha256": digest, "nbytes": len(data)})
        return json.loads(data)

    def raw_version(self, path: str) -> str | None:
        meta = store.get_json(f"raw/sec_edgar{path}.meta")
        return meta["sha256"] if meta else None

    # ---------------------------------------------------------------- API
    @staticmethod
    def cik10(cik: str | int) -> str:
        return str(int(str(cik).replace("cik:", ""))).zfill(10)

    def submissions(self, cik: str | int) -> dict:
        return self._get_json(f"/submissions/CIK{self.cik10(cik)}.json")

    def companyfacts(self, cik: str | int) -> dict:
        return self._get_json(f"/api/xbrl/companyfacts/CIK{self.cik10(cik)}.json")

    def company_profile(self, cik: str | int) -> dict:
        sub = self.submissions(cik)
        recent = sub.get("filings", {}).get("recent", {})
        filings = []
        for i in range(min(len(recent.get("form", [])), 400)):
            filings.append({k: recent[k][i] for k in ("accessionNumber", "filingDate", "acceptanceDateTime",
                                                       "reportDate", "form", "items", "primaryDocument",
                                                       "primaryDocDescription") if k in recent})
        return {
            "cik": self.cik10(cik), "name": sub.get("name"), "sic": sub.get("sic"),
            "sic_description": sub.get("sicDescription"), "tickers": sub.get("tickers", []),
            "exchanges": sub.get("exchanges", []), "entity_type": sub.get("entityType"),
            "state_of_incorporation": sub.get("stateOfIncorporation"),
            "former_names": sub.get("formerNames", []), "fiscal_year_end": sub.get("fiscalYearEnd"),
            "filings": filings,
            "source_version": self.raw_version(f"/submissions/CIK{self.cik10(cik)}.json"),
        }

    def fundamentals(self, cik: str | int) -> list[FactRecord]:
        facts = self.companyfacts(cik).get("facts", {}).get("us-gaap", {})
        out: list[FactRecord] = []
        for concept, spec in CONCEPTS.items():
            seen: set[tuple] = set()
            for prio, tag in enumerate(spec["tags"]):
                units = facts.get(tag, {}).get("units", {}).get("USD", [])
                for f in units:
                    if f.get("form") not in {"10-K", "10-Q", "10-K/A", "10-Q/A", "10-KT"}:
                        continue
                    try:
                        end = date.fromisoformat(f["end"])
                        start = date.fromisoformat(f["start"]) if "start" in f else None
                        filed = date.fromisoformat(f["filed"])
                    except (KeyError, ValueError):
                        continue
                    k = (start, end, f.get("accn"))
                    if k in seen:  # a higher-priority tag already supplied this period in this filing
                        continue
                    seen.add(k)
                    out.append(FactRecord(
                        concept=concept, value=float(f["val"]), unit="USD", period_start=start, period_end=end,
                        published_at=datetime(filed.year, filed.month, filed.day, tzinfo=timezone.utc),
                        available_at=availability_from_filing_date(filed), source="sec_edgar",
                        source_ref=f.get("accn", ""), form=f.get("form"),
                        fiscal_period=f"{f.get('fy')}{f.get('fp')}", tag=tag))
        return out


_edgar: EdgarProvider | None = None


def edgar() -> EdgarProvider:
    global _edgar
    if _edgar is None:
        _edgar = EdgarProvider()
    return _edgar
