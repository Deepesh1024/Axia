"""Live news and disclosures (DESIGN.md §2b). Forward-only: never used in the replay.

Every item keeps source, reliability tier, published time, fetch time and link. Text is sanitised and
scanned for injection attempts. Items are matched to Nifty 50 companies by symbol or distinctive name words.
Corroboration = number of distinct sources reporting on the same company within 72 hours.
"""
from __future__ import annotations

import re
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import quote_plus

import httpx

from ..llm.interface import sanitize_untrusted
from .universe import constituents

UA = "EPISTEMIC-research-prototype/0.1"
FEEDS = [
    ("NSE announcements", "T1 official filing", "https://nsearchives.nseindia.com/content/RSS/Online_announcements.xml"),
    ("NSE financial results", "T1 official filing", "https://nsearchives.nseindia.com/content/RSS/Financial_Results.xml"),
    ("NSE insider trading (SEBI PIT)", "T1 official filing", "https://nsearchives.nseindia.com/content/RSS/Insider_Trading.xml"),
    ("RBI press releases", "T1 regulator", "https://www.rbi.org.in/pressreleases_rss.xml"),
    ("PIB (Government of India)", "T1 government", "https://pib.gov.in/RssMain.aspx?ModId=6&Lang=1&Regid=3"),
    ("Economic Times Markets", "T2 major publisher", "https://economictimes.indiatimes.com/markets/rssfeeds/1977021501.cms"),
]
RED_FLAG = re.compile(r"\b(SEBI order|show cause|penalt(y|ies)|fraud|forensic audit|auditor resign\w*|resignation of (the )?"
                      r"(statutory )?auditor|default(ed)?|insolvency|search and seizure|raid|downgrad\w*|pledge)\b", re.I)
_cache: dict = {}
STOP = {"ltd", "limited", "ltd.", "and", "of", "india", "the", "company", "corporation", "industries", "bank",
        "services", "enterprises", "finance", "financial", "insurance", "life"}

# Symbols whose ticker or short word collides with generic words, mutual funds, or other exchanges/entities
AMBIGUOUS_RULES = {
    # BSE Ltd. is also the exchange ("BSE Limited"), so count only news ABOUT the company: its own filings
    # ("BSE Limited: ..."), or its shares/results/dividend. Exchange actions (fines, "stock exchanges") are excluded.
    "BSE": (r"^bse limited:|\bbse(\s+ltd\.?|\s+limited)?\s+(share|shares|stock|q[1-4]|results?|profit|revenue|dividend|board|ipo)\b|\bbseindia\b",
            r"national stock exchange|stock exchanges|imposition of fine|fine (by|from|imposed by) bse|nse\s*(&|and)\s*bse|bse\s*(&|and)\s*(nse|national)|bse\s+sensex|listed on bse|bse\s+(500|100|200|smallcap|midcap)"),
    "RELIANCE": (r"\b(reliance\s+industries|ril)\b", r"\b(reliance\s+(mf|mutual\s+fund|interval|power|infra|infrastructure|home|capital|nippon))\b"),
    "TRENT": (r"\b(trent\s+(ltd|limited))\b", r"\b(rolls-?royce|trent\s+1000|trent\s+xwb|airbus|boeing)\b"),
    "BEL": (r"\b(bharat\s+electronics)\b", None),
    "TITAN": (r"\b(titan\s+(company|ltd|limited|watches|jewellery))\b", None),
    "ETERNAL": (r"\b(eternal\s+(ltd|limited)|zomato)\b", None),
}


def _aliases():
    out = {}
    for c in constituents():
        # full name without the legal suffix ("HDFC Bank", not "HDFC", which would also match HDFC Life / HDFC AMC)
        full = re.sub(r"\s+(ltd\.?|limited)$", "", c["name"].strip(), flags=re.I).lower()
        al = {full} if c["symbol"] in AMBIGUOUS_RULES else {c["symbol"].lower(), full}
        out[c["symbol"]] = (c["name"], al)
    return out


def _matches_symbol(sym: str, aliases: set[str], text: str) -> bool:
    rule = AMBIGUOUS_RULES.get(sym)
    if rule:
        inc, exc = rule
        if exc and re.search(exc, text, re.I):
            return False
        # Ambiguous names (e.g. BSE Ltd. vs the BSE exchange) match ONLY on their strict pattern; falling back to the
        # plain alias ("bse") tagged unrelated exchange news to BSE Ltd.
        return bool(re.search(inc, text, re.I))
    return any(re.search(rf"\b{re.escape(x)}\b", text) for x in aliases)


def nse_headline(title: str, desc: str, source: str) -> str:
    """NSE announcement titles are just the company name; the subject sits in the description, e.g.
    "<Co> has informed the Exchange about <subject> |SUBJECT: <category>" or
    "Disclosure under Regulation 30 ... - <subject> |SUBJECT: <category>"."""
    if not source.startswith("NSE") or ":" in title or not desc:
        return title
    body, _, category = desc.partition("|SUBJECT:")
    body = re.sub(r"^.*?informed the Exchange\s+(?:about|regarding|that|of)?\s*", "", body.strip(), flags=re.I)
    if re.match(r"disclosure under regulation", body, re.I) and " - " in body:
        body = body.rsplit(" - ", 1)[1]
    subject = (body.strip() or category.strip()).rstrip(".")
    return f"{title}: {subject[:180]}" if subject else title


def retag(item: dict) -> dict:
    """Re-apply the current headline and company-matching rules to a stored item (e.g. a cached analysis)."""
    it = dict(item)
    it["title"] = nse_headline(it.get("title") or "", it.get("summary") or "", it.get("source") or "")
    if not (it.get("source") or "").startswith("Google"):
        text = f"{it['title']} {it.get('summary') or ''}".lower()
        it["symbols"] = [sym for sym, (_, al) in _aliases().items() if _matches_symbol(sym, al, text)]
    return it


def _parse(xml_bytes: bytes, source: str, tier: str) -> list[dict]:
    if len(xml_bytes) > 5_000_000 or b"<!ENTITY" in xml_bytes:  # refuse oversized or entity-expanding feeds
        return []
    root = ET.fromstring(xml_bytes)
    items = []
    fetched = datetime.now(timezone.utc)
    for it in root.iter("item"):
        title = sanitize_untrusted(it.findtext("title") or "", 500)
        desc = sanitize_untrusted(it.findtext("description") or "", 1500)
        pub = it.findtext("pubDate")
        try:
            published = parsedate_to_datetime(pub).astimezone(timezone.utc) if pub else None
        except (TypeError, ValueError):
            published = None
        headline = nse_headline(title["text"], desc["text"], source)
        items.append({"source": source, "tier": tier, "title": headline, "summary": desc["text"][:600],
                      "link": (it.findtext("link") or "").strip(), "published_at": published.isoformat() if published else None,
                      "fetched_at": fetched.isoformat(),
                      "injection_flags": sorted(set(title["injection_flags"]) | set(desc["injection_flags"]))})
    return items


def fetch_all(max_age_s: int = 900) -> list[dict]:
    now = time.time()
    if _cache.get("all") and now - _cache["all"][0] < max_age_s:
        return _cache["all"][1]
    items, errors = [], []
    for source, tier, url in FEEDS:
        try:
            r = httpx.get(url, headers={"User-Agent": UA}, timeout=25, follow_redirects=True)
            r.raise_for_status()
            items += _parse(r.content, source, tier)
        except Exception as e:
            errors.append({"source": source, "error": str(e)[:200]})
    al = _aliases()
    for it in items:
        text = f"{it['title']} {it['summary']}".lower()
        it["symbols"] = [s for s, (_, a) in al.items() if _matches_symbol(s, a, text)]
        it["red_flag_terms"] = sorted({m.group(0).lower() for m in RED_FLAG.finditer(f"{it['title']} {it['summary']}")})
    _cache["all"] = (now, items)
    _cache["errors"] = errors
    return items


def google_news(symbol: str, limit: int = 8) -> list[dict]:
    name, _ = _aliases()[symbol]
    clean_name = re.sub(r"\s+(Ltd\.?|Limited)$", "", name.strip(), flags=re.I)
    q = f'"{clean_name}" (stock OR share OR NSE OR earnings OR results)'
    url = f"https://news.google.com/rss/search?q={quote_plus(q)}&hl=en-IN&gl=IN&ceid=IN:en"
    try:
        r = httpx.get(url, headers={"User-Agent": UA}, timeout=25, follow_redirects=True)
        r.raise_for_status()
        out = _parse(r.content, "Google News (aggregator)", "T3 aggregator")[:limit]
    except Exception:
        return []
    for it in out:
        text = f"{it['title']} {it['summary']}".lower()
        rule = AMBIGUOUS_RULES.get(symbol)
        if rule and rule[1] and re.search(rule[1], text, re.I):
            continue
        if rule and not re.search(rule[0], text, re.I):
            continue  # ambiguous name (e.g. BSE): keep only items that are clearly about the company
        it["symbols"] = [symbol]
        it["red_flag_terms"] = sorted({m.group(0).lower() for m in RED_FLAG.finditer(it["title"])})
    return [it for it in out if it.get("symbols")]


def for_symbol(symbol: str, include_google: bool = True, hours: int = 168) -> list[dict]:
    cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
    items = [i for i in fetch_all() if symbol in i["symbols"]]
    if include_google:
        items += google_news(symbol)
    items = [i for i in items if not i["published_at"] or datetime.fromisoformat(i["published_at"]) >= cutoff]
    # Corroboration is per CLAIM, not per company: another item from a different publisher whose headline shares
    # >= 30% of its significant words (Jaccard). Google News titles end with " - Publisher".
    name, aliases = _aliases()[symbol]

    def publisher(i):
        return i["title"].rsplit(" - ", 1)[1].strip().lower() if i["source"].startswith("Google") and " - " in i["title"] \
            else i["source"].lower()

    def words(i):
        t = i["title"].rsplit(" - ", 1)[0] if i["source"].startswith("Google") else i["title"]
        return {w for w in re.findall(r"[a-z0-9]{4,}", t.lower()) if w not in STOP}
    ws = [words(i) for i in items]
    for k, i in enumerate(items):
        pubs = {publisher(i)}
        for m, j in enumerate(items):
            if m != k and publisher(j) not in pubs and ws[k] and ws[m] and \
                    len(ws[k] & ws[m]) / len(ws[k] | ws[m]) >= 0.30:
                pubs.add(publisher(j))
        i["corroboration"] = len(pubs)
        anon = i["title"]
        for a in sorted(aliases | {name.lower()}, key=len, reverse=True):
            anon = re.sub(re.escape(a), "the company", anon, flags=re.I)
        i["title_anonymised"] = anon
        official = i["tier"].startswith("T1")
        i["claim_status"] = ("officially confirmed" if official else
                             "corroborated" if len(pubs) >= 2 else "single-source")
    return sorted(items, key=lambda i: i["published_at"] or "", reverse=True)


def macro_feed() -> list[dict]:
    return [i for i in fetch_all() if i["source"].startswith(("RBI", "PIB"))][:30]


def errors() -> list[dict]:
    return _cache.get("errors", [])
