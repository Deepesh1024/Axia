"""Key-gated providers. Implemented against documented public APIs, enabled
only when the corresponding key is present in the environment.

None of these were exercised end to end in this build (no keys were
provided). Treat them as scaffolding until tested with a real key.
"""
from __future__ import annotations

import os
from datetime import date

import httpx

from ..config import settings
from .base import PriceBar, ProviderInfo, ProviderUnavailable


class TiingoPriceProvider:
    def __init__(self) -> None:
        key = settings.tiingo_api_key
        self.info = ProviderInfo(
            name="tiingo", kinds=["prices"], terms_status="personal-use-only",
            terms_url="https://www.tiingo.com/about/pricing", terms_checked_on="2026-11-27",
            terms_summary=("Free 'Starter' tier: 50 req/h, 1,000 req/day, 500 symbols/month; licence "
                           "'Internal Use Only' = personal use, no display/sharing. Commercial use is paid."),
            requires_key=True, key_env="TIINGO_API_KEY", enabled=bool(key) and settings.allow_network,
            disabled_reason=None if key else "TIINGO_API_KEY not set",
            commercial_use="paid plan required", rate_limit="50 req/h free tier",
            notes=["Untested in this build: no key was available."])
        self._key = key

    def daily_prices(self, ticker: str, start: date, end: date) -> list[PriceBar]:
        if not self.info.enabled:
            raise ProviderUnavailable(self.info.disabled_reason or "disabled")
        r = httpx.get(f"https://api.tiingo.com/tiingo/daily/{ticker}/prices",
                      params={"startDate": start.isoformat(), "endDate": end.isoformat(), "format": "json"},
                      headers={"Authorization": f"Token {self._key}"}, timeout=60)
        r.raise_for_status()
        return [PriceBar(date=date.fromisoformat(x["date"][:10]), open=x.get("open"), high=x.get("high"),
                         low=x.get("low"), close=x["close"], adj_close=x.get("adjClose"), volume=x.get("volume"))
                for x in r.json()]


class AlphaVantagePriceProvider:
    def __init__(self) -> None:
        key = settings.alphavantage_api_key
        accepted = os.environ.get("ALPHAVANTAGE_TERMS_REVIEWED", "").lower() in {"1", "true", "yes"}
        self.info = ProviderInfo(
            name="alpha_vantage", kinds=["prices", "fundamentals"], terms_status="unverified",
            terms_url="https://www.alphavantage.co/terms_of_service/", terms_checked_on=None,
            terms_summary=("Terms page is served as a PDF that could not be read automatically. "
                           "Disabled until a human reviews the terms and sets ALPHAVANTAGE_TERMS_REVIEWED=1."),
            requires_key=True, key_env="ALPHAVANTAGE_API_KEY", enabled=bool(key) and accepted and settings.allow_network,
            disabled_reason=None if (key and accepted) else "needs ALPHAVANTAGE_API_KEY and ALPHAVANTAGE_TERMS_REVIEWED=1")
        self._key = key

    def daily_prices(self, ticker: str, start: date, end: date) -> list[PriceBar]:
        if not self.info.enabled:
            raise ProviderUnavailable(self.info.disabled_reason or "disabled")
        r = httpx.get("https://www.alphavantage.co/query", params={
            "function": "TIME_SERIES_DAILY_ADJUSTED", "symbol": ticker, "outputsize": "full", "apikey": self._key}, timeout=60)
        r.raise_for_status()
        ts = r.json().get("Time Series (Daily)", {})
        out = []
        for d, x in ts.items():
            dd = date.fromisoformat(d)
            if start <= dd <= end:
                out.append(PriceBar(date=dd, open=float(x["1. open"]), high=float(x["2. high"]), low=float(x["3. low"]),
                                    close=float(x["4. close"]), adj_close=float(x.get("5. adjusted close", x["4. close"])),
                                    volume=float(x.get("6. volume", 0))))
        return sorted(out, key=lambda b: b.date)


class FredProvider:
    """Macro series via the FRED API. Third-party series can carry their own copyright."""

    def __init__(self) -> None:
        key = settings.fred_api_key
        self.info = ProviderInfo(
            name="fred", kinds=["macro"], terms_status="key-required" if not key else "verified-ok",
            terms_url="https://fred.stlouisfed.org/docs/api/terms_of_use.html", terms_checked_on="2026-11-27",
            terms_summary=("API key required. Must display: 'This product uses the FRED® API but is not endorsed "
                           "or certified by the Federal Reserve Bank of St. Louis.' Third-party (copyrighted) series "
                           "need the owner's permission beyond personal use. Use ALFRED vintages for point-in-time."),
            requires_key=True, key_env="FRED_API_KEY", enabled=bool(key) and settings.allow_network,
            disabled_reason=None if key else "FRED_API_KEY not set", commercial_use="depends on series copyright",
            notes=["Point-in-time macro needs ALFRED real-time periods (realtime_start/realtime_end)."])
        self._key = key

    def series_vintages(self, series_id: str) -> list[dict]:
        if not self.info.enabled:
            raise ProviderUnavailable(self.info.disabled_reason or "disabled")
        r = httpx.get("https://api.stlouisfed.org/fred/series/observations", params={
            "series_id": series_id, "api_key": self._key, "file_type": "json",
            "realtime_start": "1776-07-04", "realtime_end": "9999-12-31"}, timeout=60)
        r.raise_for_status()
        return r.json().get("observations", [])


def not_implemented_entries() -> list[ProviderInfo]:
    return [
        ProviderInfo(name="yahoo_finance / yfinance", kinds=["prices"], terms_status="prohibits-automation",
                     terms_url="https://legal.yahoo.com/us/en/yahoo/terms/otos/index.html", terms_checked_on="2026-11-27",
                     terms_summary=("Yahoo ToS 2(d)(9) forbids collecting data 'using any automated means' without "
                                    "prior permission; 2(e) forbids commercial reuse. Not implemented."),
                     requires_key=False, enabled=False, disabled_reason="terms prohibit automated access"),
        ProviderInfo(name="financial_modeling_prep", kinds=["fundamentals", "prices"], terms_status="unverified",
                     terms_url=None, terms_checked_on=None, terms_summary="Not reviewed. Not implemented.",
                     requires_key=True, key_env="FMP_API_KEY", enabled=False, disabled_reason="terms not reviewed"),
        ProviderInfo(name="polygon", kinds=["prices"], terms_status="unverified", terms_url=None, terms_checked_on=None,
                     terms_summary="Not reviewed. Not implemented.", requires_key=True, key_env="POLYGON_API_KEY",
                     enabled=False, disabled_reason="terms not reviewed"),
        ProviderInfo(name="finnhub", kinds=["prices", "news", "estimates"], terms_status="unverified", terms_url=None,
                     terms_checked_on=None, terms_summary="Not reviewed. Not implemented. Would supply consensus "
                     "estimates needed for earnings-surprise events.", requires_key=True, key_env="FINNHUB_API_KEY",
                     enabled=False, disabled_reason="terms not reviewed"),
        ProviderInfo(name="news_rss", kinds=["news"], terms_status="unverified", terms_url=None, terms_checked_on=None,
                     terms_summary="Per-feed terms vary; none reviewed. Text pipeline exists (events/extract.py) and "
                     "is exercised on SEC 8-K text only.", requires_key=False, enabled=False,
                     disabled_reason="no feed with reviewed terms"),
    ]
