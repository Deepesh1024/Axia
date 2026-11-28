"""Read-side views over the latest desk run. The same functions back the HTTP API and Gemini's tools,
so the UI and the responder always see identical numbers."""
from __future__ import annotations

import re
from collections import Counter

from ..config import settings
from ..objectstore import store
from . import data as nse_data
from . import gemini, news
from .desk import GEMINI_KEY, latest

NEWS_ANALYSIS_KEY = "nifty/news_analysis.json"

ACTION = {"PRESCRIBE": "add / hold (strong research signal)", "RECOMMEND": "hold / consider adding",
          "NOT_ADVISED": "consider reducing; do not add", "NEUTRAL": "hold; no edge after costs",
          "INSUFFICIENT_EVIDENCE": "no signal: the system has not proven skill in this sector"}


def _L(variant: str = "H1") -> dict:
    if variant not in ("H1", "H4"):
        raise LookupError("variant must be H1 or H4")
    L = latest(variant)
    if not L:
        raise LookupError(f"No {variant} desk run yet: POST /api/nifty/run?variant={variant}")
    return L


def _week(L, date):
    return [p for p in L["predictions"] if str(p["decision_date"]).startswith(date)]


def _r(x, n=4):
    return None if x is None else round(float(x), n)


def _live_closes(live_date: str) -> dict[str, float]:
    try:
        px = nse_data.load_prices(nse_data.raw_version())
        sub = px[px["date"] == live_date]
        if sub.empty:
            sub = px.sort_values("date").groupby("symbol").tail(1)
        return {r.symbol: float(r.close) for r in sub.itertuples()}
    except Exception:
        return {}


def overview(variant: str = "H1") -> dict:
    L = _L(variant)
    live = L["live_decision_date"]
    rows = _week(L, live)
    conf = L["confidence"].get(live, {})
    ctx = next((c for c in L["context"] if str(c["decision_date"]).startswith(live)), {})
    gem = store.get_json(GEMINI_KEY) or {}
    gem_res = (gem.get("weeks", {}).get(live) or {}).get("results", {})
    dec = store.get_json("nifty/gemini_decision_live.json") or {}
    dec_res = (dec.get("weeks", {}).get(live) or {}).get("results", {})
    na = store.get_json(NEWS_ANALYSIS_KEY) or {}
    na_sym = na.get("by_symbol") or {}
    closes = _live_closes(live)
    calls = []
    for p in sorted(rows, key=lambda r: -r["p_star"]):
        top = sorted((p.get("contrib") or {}).items(), key=lambda kv: -abs(kv[1]))[:3]
        feats = p.get("features") or {}
        gr = gem_res.get(p["symbol"]) or {}
        dr = dec_res.get(p["symbol"]) or {}
        ns = na_sym.get(p["symbol"])
        calls.append({"symbol": p["symbol"], "name": p["name"], "group": p["group"], "tier": p["tier"],
                      "close": _r(closes.get(p["symbol"]), 2),
                      "rev_1w": _r(feats.get("rev_1w"), 4), "mom_3m": _r(feats.get("mom_3m"), 4),
                      "trend_50": _r(feats.get("trend_50"), 4), "deliv_z": _r(feats.get("deliv_z"), 2),
                      "vol_20": _r(feats.get("vol_20"), 3),
                      "p_star": _r(p["p_star"]), "p_main": _r(p["p_main"]), "p_gemini": _r(p.get("p_gemini")),
                      "p_decision": _r((dec.get("weeks", {}).get(live, {}).get("p") or {}).get(p["symbol"])),
                      "red_flag_prob": _r(dr.get("red_flag_prob"), 3),
                      "juror_sd": _r(gr.get("p_sd"), 3),
                      "juror_mind_change": (gr.get("samples") or [{}])[0].get("what_would_change_my_mind"),
                      "news": ns,
                      "mu": _r(p["mu"], 5), "reasons": p.get("tier_reasons"),
                      "jurors": {k[2:]: _r(v) for k, v in p.items() if k.startswith("p_M")},
                      "top_drivers": [{"feature": f, "logit_contribution": _r(v)} for f, v in top],
                      "sector_C": _r(conf.get("sectors", {}).get(p["group"], {}).get("C")),
                      "call_plain": CALL_PLAIN.get(p["tier"], "No call"),
                      "view_plain": view_plain(p["p_star"], _horizon(L)),
                      "track_plain": track_plain(conf.get("sectors", {}).get(p["group"], {}).get("C")),
                      "drivers_plain": drivers_plain(p.get("contrib")),
                      "red_flag": bool((dr.get("red_flag_prob") or 0) >= 0.5 or (ns or {}).get("sentiment") == "bearish" and
                                       ((ns or {}).get("max_materiality") or 0) >= 0.6)})
    win = "next 5 trading sessions" if L.get("horizon_weeks", 1) == 1 else f"next {L['horizon_weeks']} weeks"
    return {"mode": "LIVE", "variant": variant, "variant_label": L.get("variant_label"), "decision_date": live,
            "outcome_window": f"{win} vs Nifty 50",
            "verdict": verdict(L, calls), "attention": attention_items(),
            "on_trial_note": ("Gemini juror and Decision-1 are on trial: their calls are recorded and will be scored, "
                              "but they have no track record yet, so they are not used in AXIA's view."
                              + (" They answer a 1-week question, so they are not shown for the 4-week view."
                                 if L.get("horizon_weeks", 1) != 1 else "")),
            "market_context": ctx, "tiers": dict(Counter(c["tier"] for c in calls)), "calls": calls,
            "gemini_juror": {"used": bool(gem.get("weeks", {}).get(live)), "configured": gemini.available(),
                             "model": gemini.model_name()},
            "decision_model": {"used": bool(dec.get("weeks", {}).get(live)), "configured": gemini.available(),
                               "model": settings.gemini_decision_model},
            "news_analysis": {"used": bool(na.get("brief")), "generated_at": na.get("generated_at"),
                              "counts": na.get("counts"), "brief": na.get("brief"), "models": na.get("models")},
            "skill_claim": L["scores"]["replay_52w"].get("skill_claim"), "disclaimer": L["disclaimer"],
            "data": L["data"], "generated_at": L["generated_at"]}



# ------------------------------------------------------------------ plain-language layer (what a daily user sees)
CALL_PLAIN = {"PRESCRIBE": "Strong research signal: consider adding", "RECOMMEND": "Worth a look: consider adding",
              "NOT_ADVISED": "Likely to lag: don't add, consider reducing", "NEUTRAL": "Hold: no edge after costs",
              "INSUFFICIENT_EVIDENCE": "No call this week"}
FEATURE_PLAIN = {
    "mom_6_1": "6-month price trend", "mom_3m": "3-month price trend", "rs_group_1m": "last month vs its sector",
    "trend_50": "price vs its 50-day average", "rev_1w": "last week's move", "vol_20": "recent volatility",
    "beta_60": "sensitivity to market swings", "ivol_60": "stock-specific volatility",
    "deliv_z": "delivery-based (long-term) buying", "deliv_x_ret": "conviction behind last week's move",
    "vol_shock": "unusual trading volume",
}


def view_plain(p: float | None, horizon: str) -> str:
    if p is None:
        return "No view"
    d = p - 0.5
    if abs(d) < 0.03:
        return f"About as likely as any other Nifty stock to beat the index over the {horizon}"
    side = "beat" if d > 0 else "lag"
    strength = "Slightly more" if abs(d) < 0.07 else "More"
    return f"{strength} likely than average to {side} the index over the {horizon}"


def track_plain(C: float | None) -> str:
    if C is None:
        return "No track record yet"
    if C >= 0.90:
        return "Proven in this sector"
    if C >= 0.75:
        return "Building a record in this sector"
    return "Not proven in this sector yet"


def drivers_plain(contrib: dict | None, n: int = 3) -> list[str]:
    out = []
    for f, v in sorted((contrib or {}).items(), key=lambda kv: -abs(kv[1] or 0))[:n]:
        if v is None or abs(v) < 0.005:
            continue
        out.append(f"{FEATURE_PLAIN.get(f, f)} {'helps' if v > 0 else 'hurts'}")
    return out


def _horizon(L: dict) -> str:
    return "next week" if L.get("horizon_weeks", 1) == 1 else f"next {L['horizon_weeks']} weeks"


def attention_items(limit: int = 5) -> list[dict]:
    """News about Nifty 50 companies that deserves a read: likely red flags or material events, newest scoring first."""
    na = store.get_json(NEWS_ANALYSIS_KEY) or {}
    items = [news.retag(i) for i in (na.get("items") or [])]
    out = []
    for i in items:
        if not i.get("symbols"):
            continue
        rf, mat = i.get("red_flag_prob") or 0, i.get("materiality") or 0
        if rf < 0.5 and mat < 0.6:
            continue
        out.append({"verb": "Read", "symbols": i["symbols"], "headline": i.get("title"), "link": i.get("link"),
                    "source": i.get("source"), "tier": i.get("tier"), "published_at": i.get("published_at"),
                    "why": "possible legal or regulatory risk" if rf >= 0.5 else "significant company event",
                    "red_flag_prob": _r(rf, 2), "materiality": _r(mat, 2)})
    out.sort(key=lambda x: (-(x["red_flag_prob"] or 0), -(x["materiality"] or 0)))
    # one item per company: keep the strongest, report how many distinct publishers carried the story
    grouped: dict = {}
    for x in out:
        key = tuple(x["symbols"])
        pub = (x["headline"].rsplit(" - ", 1)[1] if x["source"].startswith("Google") and " - " in x["headline"]
               else x["source"])
        if key not in grouped:
            grouped[key] = {**x, "publishers": {pub}}
        else:
            grouped[key]["publishers"].add(pub)
    res = []
    for g in grouped.values():
        g["reported_by"] = len(g.pop("publishers"))
        res.append(g)
    return res[:limit]


def verdict(L: dict, calls: list[dict]) -> dict:
    act = [c for c in calls if c["tier"] in ("PRESCRIBE", "RECOMMEND", "NOT_ADVISED")]
    if not act:
        return {"headline": "Nothing to trade this week",
                "why": "AXIA hasn't proven it can pick winners in any sector yet, so it isn't suggesting changes. "
                       "Holding an index fund is the sensible default.",
                "actionable_calls": 0}
    return {"headline": f"{len(act)} call{'s' if len(act) > 1 else ''} worth a look",
            "why": "Only in sectors where AXIA's past calls have been checked and held up.", "actionable_calls": len(act)}


def headline(variant: str = "H1") -> dict:
    """The 'one month ago' story: each of the last 4 scored decisions, calls vs outcomes."""
    L = _L(variant)
    weeks = []
    for d in L["headline_weeks"]:
        rows = _week(L, d)
        lab = [r for r in rows if r.get("y") is not None]
        hits = sum((r["p_star"] > 0.5) == bool(r["y"]) for r in lab)
        if lab:
            pm = sorted(r["p_star"] for r in lab)[len(lab) // 2]
            em = sorted(r["excess"] for r in lab)[len(lab) // 2]
            rel_hits = sum((r["p_star"] > pm) == (r["excess"] > em) for r in lab)
        else:
            rel_hits = 0
        conf = L["confidence"].get(d, {})
        weeks.append({"decision_date": d, "calls": len(lab), "hits": hits, "relative_hits": rel_hits,
                      "relative_hit_rate": _r(rel_hits / len(lab), 3) if lab else None,
                      "hit_rate": _r(hits / len(lab), 3) if lab else None,
                      "tiers": dict(Counter(r["tier"] for r in rows)),
                      "sector_C": {g: _r(v["C"], 3) for g, v in conf.get("sectors", {}).items()},
                      "rows": [{"symbol": r["symbol"], "group": r["group"], "p_star": _r(r["p_star"]), "tier": r["tier"],
                                "excess": _r(r.get("excess"), 4), "outperformed": None if r.get("y") is None else bool(r["y"])}
                               for r in sorted(rows, key=lambda r: -r["p_star"])]})
    return {"weeks": weeks, "portfolio_4w": L["portfolio"]["4w"], "score_4w": L["scores"]["replay_4w"],
            "note": "REPLAY: these weeks were reconstructed from data available at each Friday close. They are a "
                    "backtest, not live performance."}


def sectors(date: str | None = None, variant: str = "H1") -> dict:
    L = _L(variant)
    date = date or L["live_decision_date"]
    conf = L["confidence"].get(date, {})
    rows = _week(L, date)
    members = {}
    for r in rows:
        members.setdefault(r["group"], []).append({"symbol": r["symbol"], "tier": r["tier"], "p_star": _r(r["p_star"])})
    hist = {}
    for d, c in sorted(L["confidence"].items()):
        for g, v in c.get("sectors", {}).items():
            hist.setdefault(g, []).append({"date": d, "C": _r(v["C"], 3), "mean": _r(v["posterior_mean"], 3)})
    return {"asof": date, "sectors": conf.get("sectors", {}), "members": members, "history": hist,
            "pooled_hit_rate": conf.get("pooled_hit_rate"), "icc": conf.get("icc"), "kappa": conf.get("kappa"),
            "method": conf.get("method"), "gate": L["prereg"]["tiers"]}


def stock(symbol: str, variant: str = "H1") -> dict:
    L = _L(variant)
    symbol = symbol.upper().strip()
    rows = [p for p in L["predictions"] if p["symbol"] == symbol]
    if not rows:
        raise LookupError(f"{symbol} is not in the Nifty 50 desk")
    cur = rows[-1]
    conf = L["confidence"].get(L["live_decision_date"], {}).get("sectors", {}).get(cur["group"], {})
    gem = ((store.get_json(GEMINI_KEY) or {}).get("weeks", {}).get(L["live_decision_date"], {}).get("results") or {}).get(symbol)
    dec = (store.get_json("nifty/gemini_decision_live.json") or {}).get("weeks", {}).get(L["live_decision_date"], {})
    dec_res = (dec.get("results") or {}).get(symbol)
    closes = _live_closes(L["live_decision_date"])
    scored = [r for r in rows if r.get("y") is not None]
    last12 = scored[-12:]
    return {"symbol": symbol, "name": cur["name"], "group": cur["group"], "decision_date": cur["decision_date"],
            "close": _r(closes.get(symbol), 2),
            "tier": cur["tier"], "action": ACTION.get(cur["tier"]), "reasons": cur.get("tier_reasons"),
            "p_star": _r(cur["p_star"]), "p_main": _r(cur["p_main"]), "p_gemini": _r(cur.get("p_gemini")),
            "gemini_detail": gem,
            "p_decision": _r((dec.get("p") or {}).get(symbol)),
            "decision_detail": dec_res,
            "ai_memo": store.get_json(f"nifty/stock_memo_{symbol}_{variant}.json"),
            "horizon": _horizon(L), "variant": variant,
            "call_plain": CALL_PLAIN.get(cur["tier"], "No call"),
            "view_plain": view_plain(cur["p_star"], _horizon(L)), "track_plain": track_plain(conf.get("C")),
            "drivers_plain": drivers_plain(cur.get("contrib")),
            "on_trial_applies": L.get("horizon_weeks", 1) == 1,
            "mu": _r(cur["mu"], 5), "sigma": _r(cur["sigma"], 5),
            "jurors": {k[2:]: _r(v) for k, v in cur.items() if k.startswith("p_M")},
            "contributions": {k: _r(v) for k, v in (cur.get("contrib") or {}).items()},
            "features": cur.get("features"), "sector_confidence": {k: conf.get(k) for k in
                                                                    ("C", "posterior_mean", "ci90", "n_calls", "insufficient")},
            "recent_record": {"weeks": len(last12), "absolute_hits": sum((r["p_star"] > 0.5) == bool(r["y"]) for r in last12)},
            "history": [{"date": str(r["decision_date"])[:10], "p_star": _r(r["p_star"]), "tier": r["tier"],
                         "excess": _r(r.get("excess")), "y": r.get("y")} for r in rows]}


def track(variant: str = "H1") -> dict:
    L = _L(variant)
    other = latest("H4" if variant == "H1" else "H1")
    return {"variant": variant, "variant_label": L.get("variant_label"),
            "family": [{"variant": x["variant"], "label": x.get("variant_label"), **{k: x["scores"]["replay_52w"][k] for k in ("label", "n_calls", "n_weeks", "skill_claim")},
                        "jury": x["scores"]["replay_52w"]["models"][0]} for x in (L, other) if x],
            "scores": L["scores"], "integrity": L["integrity"], "prereg": L["prereg"], "jury_weights": L["jury_weights"][-12:],
            "weekly": L["weekly"], "manifest": L["manifest"], "data": L["data"],
            "gemini_probe": store.get_json("nifty/gemini_probe.json"), "ledger": L.get("ledger")}


def portfolio_view(variant: str = "H1") -> dict:
    L = _L(variant)
    return {"52w": L["portfolio"]["52w"], "4w": L["portfolio"]["4w"]}


def check_holdings(holdings: list[dict], variant: str = "H1") -> dict:
    L = _L(variant)
    live = {p["symbol"]: p for p in _week(L, L["live_decision_date"])}
    out, unknown = [], []
    for h in holdings:
        s = str(h.get("symbol", "")).upper().strip()
        if s not in live:
            unknown.append(s)
            continue
        p = live[s]
        out.append({"symbol": s, "name": p["name"], "qty": h.get("qty"), "tier": p["tier"], "action": ACTION[p["tier"]],
                    "p_star": _r(p["p_star"]), "reasons": p.get("tier_reasons")})
    return {"decision_date": L["live_decision_date"], "holdings": out, "not_in_nifty50": unknown,
            "note": "Research signals for a paper portfolio. Not investment advice; no orders are placed."}


# ------------------------------------------------------------------ Gemini tools + fallback responder
def tool_impl(variant: str = "H1") -> dict:
    def get_week_overview():
        o = overview(variant)
        return {k: o[k] for k in ("decision_date", "outcome_window", "verdict", "attention", "tiers", "market_context")} | {
            "calls": [{k: c[k] for k in ("symbol", "group", "call_plain", "view_plain", "track_plain", "p_star")} for c in o["calls"]]}

    def get_stock(symbol: str):
        try:
            s = stock(symbol, variant)
        except LookupError as e:
            return {"error": str(e)}
        news_items = [{"headline": n.get("title"), "source": n.get("source"), "claim_status": n.get("claim_status")}
                      for n in live_news(symbol)["items"][:5]]
        return {k: s[k] for k in ("symbol", "name", "group", "decision_date", "horizon", "close", "call_plain",
                                  "view_plain", "track_plain", "drivers_plain", "p_star")} | {"recent_news": news_items}

    def get_sector(group: str):
        sv = sectors(None, variant)
        g = next((k for k in sv["sectors"] if k.lower() == group.lower().strip()), None)
        return {"group": g, **(sv["sectors"].get(g) or {}), "members": sv["members"].get(g, [])} if g else \
            {"error": f"unknown group; options: {sorted(sv['sectors'])}"}

    def get_track_record():
        out = {}
        for v in ("H1", "H4"):
            L = latest(v)
            if not L:
                continue
            s = L["scores"]["replay_52w"]
            out[v] = {"horizon": L.get("variant_label"), "label": s["label"], "calls": s["n_calls"], "decisions": s["n_weeks"],
                      "skill_claim": s["skill_claim"], "rank_ic": s["rank_ic"],
                      "models": [{k: m[k] for k in ("model", "bss_vs_base_rate", "bss_ci90", "relative_hit_rate", "dm_p")} for m in s["models"]]}
        return out

    def get_portfolio():
        p = portfolio_view(variant)
        return {"52w": p["52w"].get("metrics"), "4w": p["4w"].get("metrics"),
                "current_weights": (p["52w"].get("holdings") or [{}])[-1].get("weights")}
    return {"get_week_overview": get_week_overview, "get_stock": get_stock, "get_sector": get_sector,
            "get_track_record": get_track_record, "get_portfolio": get_portfolio}


def ask(question: str, variant: str = "H1") -> dict:
    if gemini.available():
        return gemini.respond(question, tool_impl(variant))
    # deterministic fallback: answer from computed results only
    L = _L(variant)
    q = question.upper()
    syms = [c["symbol"] for c in L["constituents"] if re.search(rf"\b{re.escape(c['symbol'])}\b", q)
            or c["name"].upper().split()[0] in q.split()]
    if syms:
        s = stock(syms[0], variant)
        ans = (f"{s['name']}: {s['call_plain']}. {s['view_plain']}. {s['track_plain']}"
               + (f"; what's driving the view: {', '.join(s['drivers_plain'])}" if s['drivers_plain'] else "") + ".")
    else:
        parts = []
        for v, t in tool_impl()["get_track_record"]().items():
            j = t["models"][0]
            parts.append(f"{v} ({t['horizon']}): over {t['decisions']} scored decisions ({t['calls']} calls) the jury's Brier "
                         f"skill vs the base rate is {round(j['bss_vs_base_rate'], 4)} (90% interval "
                         f"{[round(x, 4) for x in j['bss_ci90']]}), so skill is "
                         f"{'demonstrated' if t['skill_claim']['met'] else 'not demonstrated'} under the pre-registered rule.")
        ans = " ".join(parts)
    return {"answer": ans + "\n\nResearch demo, not investment advice.", "verified": True, "tool_calls": [],
            "model": "deterministic template (set GEMINI_API_KEY to enable Gemini)", "unverified_numbers": []}


def live_news(symbol: str | None = None) -> dict:
    if symbol:
        items = news.for_symbol(symbol.upper())
    else:
        items = sorted(news.fetch_all(), key=lambda i: i["published_at"] or "", reverse=True)[:150]
    na = store.get_json(NEWS_ANALYSIS_KEY) or {}
    scored_map = {(x.get("link") or x.get("title")): x for x in na.get("items") or []}
    enriched = []
    for it in items:
        m = scored_map.get(it.get("link") or it.get("title"))
        enriched.append({**it, **{k: m[k] for k in ("sentiment", "bullish_prob", "materiality", "red_flag_prob") if m and k in m}})
    return {"items": enriched, "errors": news.errors(), "forward_only": True,
            "analysis": {"generated_at": na.get("generated_at"), "counts": na.get("counts"),
                         "brief": na.get("brief"), "claims": na.get("claims"), "models": na.get("models")} if not symbol and na else None,
            "note": "Live feeds; not used in the replay. Headlines link to the source; full text is not republished."}
