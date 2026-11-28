"""Provider registry: one place that says which sources exist, their terms
status, and whether they are enabled in this environment."""
from __future__ import annotations

from .edgar import edgar
from .keyed import AlphaVantagePriceProvider, FredProvider, TiingoPriceProvider, not_implemented_entries
from .synthetic import synthetic

_price_providers = None


def price_providers():
    global _price_providers
    if _price_providers is None:
        _price_providers = [TiingoPriceProvider(), AlphaVantagePriceProvider()]
    return _price_providers


def active_price_provider():
    """First enabled licensed price provider, or None. Never falls back to synthetic silently."""
    for p in price_providers():
        if p.info.enabled:
            return p
    return None


def all_providers() -> list[dict]:
    infos = [edgar().info, *(p.info for p in price_providers()), FredProvider().info, synthetic().info,
             *not_implemented_entries()]
    return [i.as_dict() for i in infos]
