"""Read-side views over the latest desk run. The same functions back the HTTP API and Gemini's tools,
so the UI and the responder always see identical numbers."""
from __future__ import annotations

import re
from collections import Counter

from ..config import settings
from ..objectstore import store
from . import gemini, news
from .desk import GEMINI_KEY, latest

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


def overview(variant: str = "H1") -> dict:
    L = _L(variant)
    live = L["live_decision_date"]
    rows = _week(L, live)
    conf = L["confidence"].get(live, {})
    ctx = next((c for c in L["context"] if str(c["decision_date"]).startswith(live)), {})
    gem = store.get_json(GEMINI_KEY) or {}
    dec = store.get_json("nifty/gemini_decision_live.json") or {}
    calls = []
    for p in sorted(rows, key=lambda r: -r["p_star"]):
        top = sorted((p.get("contrib") or {}).items(), key=lambda kv: -abs(kv[1]))[:3]
        calls.append({"symbol": p["symbol"], "name": p["name"], "group": p["group"], "tier": p["tier"],
                      "p_star": _r(p["p_star"]), "p_main": _r(p["p_main"]), "p_gemini": _r(p.get("p_gemini")),
                      "p_decision": _r((dec.get("weeks", {}).get(live, {}).get("p") or {}).get(p["symbol"])),
                      "mu": _r(p["mu"], 5), "reasons": p.get("tier_reasons"),
                      "jurors": {k[2:]: _r(v) for k, v in p.items() if k.startswith("p_M")},
                      "top_drivers": [{"feature": f, "logit_contribution": _r(v)} for f, v in top],
                      "sector_C": _r(conf.get("sectors", {}).get(p["group"], {}).get("C"))})
    win = "next 5 trading sessions" if L.get("horizon_weeks", 1) == 1 else f"next {L['horizon_weeks']} weeks"
    return {"mode": "LIVE", "variant": variant, "variant_label": L.get("variant_label"), "decision_date": live,
            "outcome_window": f"{win} vs Nifty 50",
            "market_context": ctx, "tiers": dict(Counter(c["tier"] for c in calls)), "calls": calls,
            "gemini_juror": {"used": bool(gem.get("weeks", {}).get(live)), "configured": gemini.available(),
                             "model": gemini.model_name()},
            "decision_model": {"used": bool(dec.get("weeks", {}).get(live)), "configured": gemini.available(),
                               "model": settings.gemini_decision_model},
            "skill_claim": L["scores"]["replay_52w"].get("skill_claim"), "disclaimer": L["disclaimer"],
            "data": L["data"], "generated_at": L["generated_at"]}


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
    dec = (store.get_json("nifty/gemini_decision_live.json") or {}).get("weeks", {}).get(L["live_decision_date"], {})
    dec_res = (dec.get("results") or {}).get(symbol)
    scored = [r for r in rows if r.get("y") is not None]
    last12 = scored[-12:]
    return {"symbol": symbol, "name": cur["name"], "group": cur["group"], "decision_date": cur["decision_date"],
            "tier": cur["tier"], "action": ACTION.get(cur["tier"]), "reasons": cur.get("tier_reasons"),
            "p_star": _r(cur["p_star"]), "p_main": _r(cur["p_main"]), "p_gemini": _r(cur.get("p_gemini")),
            "p_decision": _r((dec.get("p") or {}).get(symbol)),
            "decision_detail": dec_res,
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
def tool_impl() -> dict:
    def get_week_overview():
        o = overview()
        return {k: o[k] for k in ("decision_date", "tiers", "market_context", "skill_claim")} | {
            "calls": [{k: c[k] for k in ("symbol", "group", "tier", "p_star", "mu", "sector_C")} for c in o["calls"]]}

    def get_stock(symbol: str):
        try:
            s = stock(symbol)
            s.pop("history", None)
            return s
        except LookupError as e:
            return {"error": str(e)}

    def get_sector(group: str):
        sv = sectors()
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
        p = portfolio_view()
        return {"52w": p["52w"].get("metrics"), "4w": p["4w"].get("metrics"),
                "current_weights": (p["52w"].get("holdings") or [{}])[-1].get("weights")}
    return {"get_week_overview": get_week_overview, "get_stock": get_stock, "get_sector": get_sector,
            "get_track_record": get_track_record, "get_portfolio": get_portfolio}


def ask(question: str) -> dict:
    if gemini.available():
        return gemini.respond(question, tool_impl())
    # deterministic fallback: answer from computed results only
    L = _L()
    q = question.upper()
    syms = [c["symbol"] for c in L["constituents"] if re.search(rf"\b{re.escape(c['symbol'])}\b", q)
            or c["name"].upper().split()[0] in q.split()]
    if syms:
        s = stock(syms[0])
        sc = s["sector_confidence"]
        ans = (f"{s['name']} ({s['symbol']}, {s['group']}) is {s['tier'].replace('_', ' ')} for the week after "
               f"{s['decision_date'][:10]}: probability of beating the Nifty 50 = {s['p_star']}, expected excess "
               f"return = {s['mu']}. Sector confidence C = {sc.get('C') and round(sc['C'], 3)} (posterior hit rate "
               f"{sc.get('posterior_mean') and round(sc['posterior_mean'], 3)}). Reason: {'; '.join(s['reasons'] or [])}.")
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
    return {"items": items, "errors": news.errors(), "forward_only": True,
            "note": "Live feeds; not used in the replay. Headlines link to the source; full text is not republished."}
