"""Orchestrates one full run of the Nifty 50 desk and stores the result (DESIGN.md §10-§11)."""
from __future__ import annotations

import pandas as pd

from ..db import SessionLocal
from ..ledger import ledger
from ..objectstore import sha256_json, store
from ..provenance import manifest
from ..util import jsonable
from . import engine
from .data import available_at, integrity_report
from .features import FEATURE_DOCS, JURORS, build
from .universe import INDEX_CHANGES, VERIFIED_FROM, constituents

LATEST_KEY = "nifty/latest.json"
VARIANTS = {"H1": {"horizon_weeks": 1, "key": "nifty/latest.json", "prefix": "WK", "label": "1-week horizon"},
            "H4": {"horizon_weeks": 4, "key": "nifty/latest_h4.json", "prefix": "M4", "label": "4-week horizon (PREREG-H4)"}}
GEMINI_KEY = "nifty/gemini_live.json"


def _commit_weeks(scored: pd.DataFrame, live_date, data_version: str, variant: str = "H1") -> dict:
    """Hash-chain each week's predictions into the ledger. v1 = predictions; v2 = outcome (REPLAY weeks get
    both at once and are labelled REPLAY; the LIVE week gets v1 only). Unchanged weeks are not re-recorded."""
    out = {"new": 0, "unchanged": 0}
    with SessionLocal() as s:
        for t, g in scored.groupby("decision_date"):
            eid = f"{VARIANTS[variant]['prefix']}-{t.date()}"
            mode = "LIVE" if t == live_date else "REPLAY"
            preds = sorted(({"symbol": r.symbol, "p_star": round(float(r.p_star), 4), "mu": round(float(r.mu), 5),
                             "tier": r.tier} for r in g.itertuples()), key=lambda x: x["symbol"])  # order-stable hash
            body = {"mode": mode, "variant": variant, "decision_date": str(t.date()), "available_at": available_at(t).isoformat(),
                    "data_version": data_version, "prereg": engine.PREREG["registered"], "predictions": preds}
            h = sha256_json(body)
            cur = ledger.latest(s, eid)
            if cur and (cur.payload or {}).get("predictions_hash") == h:
                out["unchanged"] += 1
                continue
            ledger.record(s, "prediction_week", {**body, "predictions_hash": h}, entry_id=eid,
                          title=f"{mode} {variant} Nifty 50 calls after {t.date()}", status=f"{mode}_COMMITTED")
            if mode == "REPLAY" and g["y"].notna().any():
                outcomes = sorted(({"symbol": r.symbol, "excess": round(float(r.excess), 5), "y": int(r.y)}
                                   for r in g.dropna(subset=["y"]).itertuples()), key=lambda x: x["symbol"])
                ledger.record(s, "prediction_week", {**body, "predictions_hash": h, "outcomes": outcomes},
                              entry_id=eid, title=f"{mode} week {t.date()} scored", status="SCORED",
                              note="outcome appended; predictions unchanged")
            out["new"] += 1
    return out


def run(progress=lambda m: None, commit: bool = True, variant: str = "H1") -> dict:
    V = VARIANTS[variant]
    H = V["horizon_weeks"]
    progress(f"[{variant}] loading NSE files and building point-in-time features")
    b = build(horizon_weeks=H)
    panel, dates = b["panel"], b["decision_dates"]
    live_date = dates[-1]
    progress(f"[{variant}] walk-forward models over {len(dates)} weekly training starts")
    pred = engine.walk_forward(panel, dates)
    gem = store.get_json(GEMINI_KEY) or {}
    # the Gemini juror is asked about the 5-session window, so it only joins the H1 jury
    extra = {pd.Timestamp(k): v["p"] for k, v in gem.get("weeks", {}).items()} if variant == "H1" else {}
    pred, weights = engine.jury(pred, dates, extra)
    # scored decisions: every week for H1; every 4th week anchored on the LIVE date for H4 (no overlap)
    D = list(dates)[::-1][::H][::-1]
    pred = pred[pred["decision_date"].isin(D)].copy()
    progress(f"[{variant}] sector confidence and tiers for {len(D)} decisions")
    conf_by_week, tiers, reasons = {}, [], []
    for t in sorted(pred["decision_date"].unique()):
        conf = engine.sector_confidence(pred, t)
        conf_by_week[str(pd.Timestamp(t).date())] = conf
        m = pred["decision_date"] == t
        for i, r in pred[m].iterrows():
            tr, rs = engine.tier_row(r, conf)
            tiers.append((i, tr))
            reasons.append((i, rs))
    pred["tier"] = pd.Series(dict(tiers))
    pred["tier_reasons"] = pd.Series(dict(reasons))
    ev = pred[pred["decision_date"] >= pd.Timestamp(VERIFIED_FROM)]
    ev_weeks = sorted(ev.dropna(subset=["y"])["decision_date"].unique())
    n_year = 52 // H
    last52, last4 = ev_weeks[-n_year:], ev_weeks[-4:]
    progress(f"[{variant}] scoring against baselines")
    unit = "weeks" if H == 1 else "4-week decisions (~52 weeks)"
    scores = {"replay_52w": engine.score(ev[ev["decision_date"].isin(last52)], f"REPLAY {variant} · last {len(last52)} scored {unit}"),
              "replay_4w": engine.score(ev[ev["decision_date"].isin(last4)], f"REPLAY {variant} · last 4 decisions (headline)"),
              "live": {"label": "LIVE", "n_calls": 0, "note": "First LIVE week is pending its outcome."}}
    progress("paper portfolio")
    port52 = engine.portfolio(pred, b, last52[0]) if last52 else {}
    port4 = engine.portfolio(pred, b, last4[0]) if last4 else {}
    commits = _commit_weeks(pred, live_date, b["data_version"], variant) if commit else {}
    lookahead_viol = int((pred.merge(panel[["decision_date", "symbol", "features_asof"]], on=["decision_date", "symbol"])
                          .eval("features_asof > decision_date")).sum())
    checks = integrity_report(b["prices_raw"], b["corporate_actions"]) + [
        {"id": "lookahead_features", "status": "fail" if lookahead_viol else "pass",
         "detail": f"{lookahead_viol} predictions use features dated after the decision date.",
         "method": "features_asof <= decision_date for every prediction"},
        {"id": "training_labels", "status": "pass",
         "detail": "Models, Platt calibration and jury weights use only labels whose exit date <= the decision date.",
         "method": "walk_forward() filter exit_date <= t (by construction)"},
        {"id": "membership", "status": "pass",
         "detail": f"Point-in-time Nifty 50 membership from {VERIFIED_FROM}; changes applied: "
                   + "; ".join(f"{c['added']} in / {c['removed']} out on {c['effective']}" for c in INDEX_CHANGES)
                   + ". Earlier weeks are training warm-up only.",
         "method": "NSE Indices press releases"},
        {"id": "gemini_contamination", "status": "pass" if not extra else "human_review",
         "detail": "Gemini juror used only in LIVE weeks; replay weeks never count Gemini (training cutoff unknown).",
         "method": "DESIGN.md §6b"},
    ]
    weekly = []
    for t in sorted(pred["decision_date"].unique()):
        g = pred[pred["decision_date"] == t]
        lab = g.dropna(subset=["y"])
        weekly.append({"decision_date": str(pd.Timestamp(t).date()), "mode": "LIVE" if t == live_date else "REPLAY",
                       "evidence": bool(t >= pd.Timestamp(VERIFIED_FROM)),
                       "n": int(len(g)), "hit_rate": float(((lab["p_star"] > 0.5).astype(int) == lab["y"]).mean()) if len(lab) else None,
                       "relative_hit_rate": float(engine._relative_hits(lab).mean()) if len(lab) else None,
                       "brier": float(((lab["p_star"] - lab["y"]) ** 2).mean()) if len(lab) else None,
                       "tiers": g["tier"].value_counts().to_dict()})
    keep = ["decision_date", "symbol", "name", "group", "p_star", "p_main", "p_raw", "calibrated", "mu", "sigma",
            "base_rate", "tier", "tier_reasons", "contrib", "features", "y", "excess", "ret", "nifty_ret",
            "entry_date", "exit_date", *[f"p_{j}" for j in JURORS]] + (["p_gemini"] if "p_gemini" in pred else [])
    result = {
        "generated_at": pd.Timestamp.now(tz="Asia/Kolkata").isoformat(),
        "variant": variant, "variant_label": V["label"], "horizon_weeks": H,
        "live_decision_date": str(live_date.date()), "headline_weeks": [str(pd.Timestamp(t).date()) for t in last4],
        "data": {"version": b["data_version"], "first_session": str(b["trading_dates"][0].date()),
                 "last_session": str(b["trading_dates"][-1].date()), "sessions": len(b["trading_dates"]),
                 "corporate_actions": b["corporate_actions"], "source": "NSE public end-of-day archives"},
        "constituents": constituents(), "context": b["context"].to_dict("records"),
        "predictions": pred[keep].to_dict("records"), "weekly": weekly,
        "confidence": conf_by_week, "jury_weights": weights, "scores": scores,
        "portfolio": {"52w": port52, "4w": port4}, "integrity": checks, "ledger": commits,
        "prereg": engine.PREREG, "feature_docs": FEATURE_DOCS, "jurors": JURORS,
        "manifest": manifest(params=engine.PREREG, datasets={"nse_raw": b["data_version"]}, seeds={"bootstrap": 7}),
        "disclaimer": "Research demo, not investment advice. Paper portfolios only. Source data: NSE.",
    }
    result = jsonable(result)
    store.put_json(V["key"], result)
    progress("done")
    return {"variant": variant, "live_decision_date": result["live_decision_date"], "skill_claim": scores["replay_52w"].get("skill_claim"),
            "ledger": commits}


def latest(variant: str = "H1") -> dict | None:
    return store.get_json(VARIANTS[variant]["key"])
