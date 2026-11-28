"""Event Intelligence (Module 2).

Three extraction paths, each recording its method and citations:
1. Structured: EDGAR 8-K item codes -> event types (see pulse/service.py ITEM_EVENT).
2. Quantitative: events derived from point-in-time fundamentals (inventory build,
   revenue decline, margin compression), citing the filing accession.
3. Text: filing/news text -> events. Text is UNTRUSTED: it is sanitised, injection
   patterns are flagged, and the deterministic rule extractor below quotes the exact
   sentence for every claim. With an LLM configured the same schema is used and the
   output must cite a sentence that literally appears in the source.
Earnings *surprises* need consensus estimates, which no configured provider supplies;
they are reported as unavailable rather than guessed.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone

import httpx
import pandas as pd
from pydantic import BaseModel

from ..config import settings
from ..llm.interface import sanitize_untrusted

EVENT_TYPES = ["earnings_release", "earnings_surprise", "guidance_change", "m_and_a", "inventory_build",
               "revenue_decline", "margin_compression", "supply_chain_disruption", "regulatory_action",
               "restructuring", "impairment", "restatement", "executive_change", "delisting_notice", "macro"]


class TextEvent(BaseModel):
    event_type: str
    direction: str | None = None
    quote: str
    char_start: int
    confidence_method: str = "rule match (no probability is claimed)"


RULES = [
    ("guidance_change", r"\b(rais(e|es|ed|ing)|lower(s|ed|ing)?|reduc(e|es|ed|ing)|cut(s|ting)?|withdr[ae]w[sn]?|reaffirm(s|ed)?|updat(e|es|ed))\b[^.]{0,80}\b(guidance|outlook|forecast)\b"),
    ("m_and_a", r"\b(acqui(re|res|red|sition)|merger|merge[sd]?|definitive agreement to (acquire|be acquired))\b"),
    ("inventory_build", r"\b(excess|elevated|higher|build[- ]?up of|correction in)\b[^.]{0,40}\binventor(y|ies)\b"),
    ("supply_chain_disruption", r"\b(supply (chain )?(constraint|disruption|shortage)s?|shortage of|capacity constraint)s?\b"),
    ("regulatory_action", r"\b(export (control|restriction)s?|entity list|antitrust|sanction(s|ed)?|investigation by)\b"),
    ("restructuring", r"\b(restructuring|workforce reduction|layoffs?|plant closure)\b"),
    ("impairment", r"\bimpairment\b"),
]
DIRECTION = [("up", r"\b(rais|increas|higher|above)"), ("down", r"\b(lower|reduc|cut|below|withdr|decreas)")]


def extract_from_text(raw_text: str, source: str, ref: str) -> dict:
    clean = sanitize_untrusted(raw_text)
    text = clean["text"]
    sentences = [(m.start(), m.group(0)) for m in re.finditer(r"[^.!?]{20,600}[.!?]", text)]
    events = []
    for start, sent in sentences:
        for etype, pat in RULES:
            if re.search(pat, sent, re.IGNORECASE):
                direction = next((d for d, p in DIRECTION if re.search(p, sent, re.IGNORECASE)), None) \
                    if etype == "guidance_change" else None
                events.append(TextEvent(event_type=etype, direction=direction, quote=sent.strip()[:400],
                                        char_start=start).model_dump())
                break
    return {"events": events[:50], "n_sentences": len(sentences), "injection_flags": clean["injection_flags"],
            "truncated": clean["truncated"], "citation": {"source": source, "ref": ref},
            "method": "Deterministic regex rules over sanitised sentences; each event quotes its source sentence. "
                      "Rule hits are candidates for human review, not verified facts.",
            "fact_vs_interpretation": "The quote is a fact about what the document says; the event type is an "
                                      "interpretation by the rule set."}


def fetch_filing_text(cik: str, accession: str, primary_doc: str) -> str:
    """Fetch an EDGAR filing document (www.sec.gov). SEC asks for a User-Agent with a contact; set SEC_USER_AGENT."""
    if not settings.allow_network:
        raise RuntimeError("network disabled")
    url = f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{accession.replace('-', '')}/{primary_doc}"
    r = httpx.get(url, headers={"User-Agent": settings.sec_user_agent}, timeout=60)
    if r.status_code == 403:
        raise RuntimeError("SEC refused the request (403). www.sec.gov requires SEC_USER_AGENT with a real contact e-mail.")
    r.raise_for_status()
    return r.text


def quantitative_events(panel: pd.DataFrame, entity_key: str | None = None) -> list[dict]:
    d = panel if entity_key is None else panel[panel["entity_key"] == entity_key]
    out = []
    for _, r in d.iterrows():
        cite = [{"source": "computed from filing", "ref": r["source_ref"]}]
        base = {"entity_key": r["entity_key"], "period_end": str(r["period_end"].date()),
                "available_at": r["signal_date"].isoformat(), "citations": cite}
        if r["inv_minus_rev_growth"] > 0.25:
            out.append({**base, "event_type": "inventory_build", "value": float(r["inv_minus_rev_growth"]),
                        "title": f"Inventory grew {r['inv_growth']:+.0%} YoY vs revenue {r['rev_growth']:+.0%}",
                        "rule": "inv_growth - rev_growth > 25pp"})
        if r["rev_growth"] < -0.15:
            out.append({**base, "event_type": "revenue_decline", "value": float(r["rev_growth"]),
                        "title": f"Revenue {r['rev_growth']:+.0%} YoY", "rule": "YoY revenue growth < -15%"})
        if pd.notna(r.get("gm_change_yoy")) and r["gm_change_yoy"] < -0.05:
            out.append({**base, "event_type": "margin_compression", "value": float(r["gm_change_yoy"]),
                        "title": f"Gross margin {r['gm_change_yoy'] * 100:+.1f}pp YoY", "rule": "gross margin change < -5pp"})
    return out


def now() -> datetime:
    return datetime.now(timezone.utc)
