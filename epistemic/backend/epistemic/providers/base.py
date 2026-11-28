"""Replaceable data-provider interface (Module 1: Market Pulse).

Every provider declares its terms status. The status values mean:
  verified-ok            terms read on the date shown; programmatic research use allowed
  key-required           terms allow use with a registered key; no key configured
  personal-use-only      free tier is limited to personal/internal use (not redistribution)
  prohibits-automation   terms forbid automated access; provider is NOT implemented
  unverified             terms not yet read; provider disabled until reviewed
  synthetic              generated data, never real market data
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import date, datetime
from typing import Protocol


@dataclass
class ProviderInfo:
    name: str
    kinds: list[str]
    terms_status: str
    terms_url: str | None
    terms_checked_on: str | None
    terms_summary: str
    requires_key: bool
    key_env: str | None = None
    enabled: bool = False
    disabled_reason: str | None = None
    commercial_use: str = "not verified"
    rate_limit: str | None = None
    notes: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return asdict(self)


@dataclass
class FactRecord:
    """One reported value as it appeared in one source document."""
    concept: str
    value: float
    unit: str
    period_start: date | None
    period_end: date
    published_at: datetime
    available_at: datetime
    source: str
    source_ref: str
    form: str | None = None
    fiscal_period: str | None = None
    tag: str | None = None
    is_derived: bool = False
    derivation: str | None = None


@dataclass
class PriceBar:
    date: date
    open: float | None
    high: float | None
    low: float | None
    close: float
    adj_close: float | None
    volume: float | None


class FundamentalsProvider(Protocol):
    info: ProviderInfo

    def company_profile(self, cik: str) -> dict: ...

    def fundamentals(self, cik: str) -> list[FactRecord]: ...


class PriceProvider(Protocol):
    info: ProviderInfo

    def daily_prices(self, ticker: str, start: date, end: date) -> list[PriceBar]: ...


class ProviderUnavailable(RuntimeError):
    pass
