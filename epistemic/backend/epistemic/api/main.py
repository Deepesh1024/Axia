"""EPISTEMIC HTTP API (FastAPI). Run: uvicorn epistemic.api.main:app --port 8000"""
from __future__ import annotations

import re
import warnings
from typing import Any

import numpy as np
import pandas as pd
from fastapi import Body, Depends, FastAPI, Header, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import func, select

from ..analogues.engine import METHODS as ANALOGUE_METHODS
from ..analogues.engine import evaluate_methods, find_analogues
from ..config import settings
from ..db import Entity, EventRow, Observation, PaperAccount, PaperOrder, Price, SessionLocal, as_utc, init_db
from ..events.extract import extract_from_text, fetch_filing_text, quantitative_events
from ..hypotheses import forge
from ..hypotheses.schema import Hypothesis
from ..lab.lifecycle import DECISION_RULE, STATES
from ..ledger import ledger
from ..llm.interface import llm
from ..objectstore import store
from ..providers.registry import all_providers
from ..pulse import service as pulse
from ..research.executor import get_panel
from ..research.investigate import investigate
from ..research.panel import FEATURES, OUTCOMES
from ..research.sandbox import run_isolated
from ..research.spec import METHODS, ROBUSTNESS, ExperimentSpec, validate_spec
from ..sim.simulator import PaperBook, StrategySpec, backtest
from ..tasks import queue
from ..util import jsonable
from ..world.graph import add_seed_edges, neighborhood

warnings.filterwarnings("ignore")
init_db()
app = FastAPI(title="EPISTEMIC", version="0.1.0",
              description="AI market-intelligence and quantitative research lab. Research and paper trading only.")
app.add_middleware(CORSMiddleware, allow_origins=list(settings.cors_origins), allow_methods=["*"], allow_headers=["*"])

PRINCIPLES = {
    "A": "Evidence before narrative: facts and interpretations are separate lists.",
    "B": "Competing hypotheses, not one explanation.",
    "C": "LLMs never compute: hypotheses become validated specs run by deterministic code.",
    "D": "Falsification over confirmation: confounders, robustness, leakage.",
    "E": "Temporal integrity: event/publication/availability/ingestion timestamps and revision history.",
    "F": "No invented confidence: every uncertainty figure names its method.",
    "G": "Reproducibility: data versions, parameters, code versions, timestamps.",
    "H": "Research and paper trading only: no brokerage connection, no real money.",
}


def auth(authorization: str | None = Header(default=None)) -> str:
    """Auth scaffolding: if EPISTEMIC_API_TOKEN is set, require 'Bearer <token>'."""
    if settings.api_token:
        if authorization != f"Bearer {settings.api_token}":
            raise HTTPException(401, "invalid or missing bearer token")
    return "local-researcher"


def ok(data: Any) -> JSONResponse:
    return JSONResponse(jsonable(data))


def _ds(dataset: str) -> dict:
    info = pulse.dataset_info(pulse.safe_key(dataset))
    if not info:
        raise HTTPException(404, f"dataset {dataset} not built")
    return info


# ------------------------------------------------------------------ system
@app.get("/api/health")
def health():
    return {"ok": True}


@app.get("/api/system")
def system(_: str = Depends(auth)):
    with SessionLocal() as s:
        counts = {k: v for k, v in s.execute(select(ledger.LedgerEntry.kind, func.count(func.distinct(ledger.LedgerEntry.entry_id)))
                                             .group_by(ledger.LedgerEntry.kind)).all()}
    return ok({"principles": PRINCIPLES, "llm": llm.describe(), "datasets": pulse.list_datasets(),
               "sandbox": {"isolated": settings.sandbox_isolated, "timeout_s": settings.sandbox_timeout_s},
               "auth_enabled": bool(settings.api_token), "ledger_counts": counts, "lifecycle": STATES,
               "decision_rule": DECISION_RULE, "brokerage": "none (paper trading only)",
               "fred_notice": "This product uses the FRED® API but is not endorsed or certified by the Federal Reserve Bank of St. Louis."})


@app.get("/api/providers")
def providers(_: str = Depends(auth)):
    return ok(all_providers())


@app.get("/api/registry")
def registry(_: str = Depends(auth)):
    return ok({"features": FEATURES, "outcomes": OUTCOMES, "methods": METHODS, "robustness": ROBUSTNESS,
               "analogue_methods": ANALOGUE_METHODS})


# ------------------------------------------------------------------ datasets & jobs
@app.get("/api/datasets")
def datasets(_: str = Depends(auth)):
    return ok(pulse.list_datasets())


@app.post("/api/datasets/{name}/build")
def build_dataset(name: str, _: str = Depends(auth)):
    if name == pulse.SYN_DATASET:
        fn = lambda progress: pulse.build_synthetic_dataset(progress)
    elif name == pulse.REAL_DATASET:
        def fn(progress):
            r = pulse.build_real_dataset(progress=progress)
            add_seed_edges(pulse.REAL_DATASET)
            return r
    else:
        raise HTTPException(404, "unknown dataset")
    return {"job_id": queue.submit(f"build:{name}", fn, {})}


@app.get("/api/jobs/{job_id}")
def job(job_id: str, _: str = Depends(auth)):
    j = queue.get(job_id)
    if not j:
        raise HTTPException(404, "job not found")
    return ok(j)


# ------------------------------------------------------------------ market pulse
@app.get("/api/pulse/{dataset}")
def pulse_overview(dataset: str, _: str = Depends(auth)):
    info = _ds(dataset)
    panel = get_panel(dataset, info["version"], False)
    with SessionLocal() as s:
        n_obs = s.execute(select(func.count()).select_from(Observation).where(Observation.dataset == dataset)).scalar()
        n_rev = s.execute(select(func.count()).select_from(Observation).where(Observation.dataset == dataset,
                                                                               Observation.revision_seq > 0)).scalar()
        n_der = s.execute(select(func.count()).select_from(Observation).where(Observation.dataset == dataset,
                                                                               Observation.is_derived)).scalar()
        evs = list(s.execute(select(EventRow).where(EventRow.dataset == dataset).order_by(EventRow.event_time.desc()).limit(40)).scalars())
        names = {e.key: e.name for e in s.execute(select(Entity).where(Entity.dataset == dataset)).scalars()}
        ev_counts = dict(s.execute(select(EventRow.event_type, func.count()).where(EventRow.dataset == dataset)
                                   .group_by(EventRow.event_type)).all())
    agg = panel.groupby("bucket").agg(median_signal=("inv_minus_rev_growth", "median"), median_rev_growth=("rev_growth", "median"),
                                      median_inv_growth=("inv_growth", "median"), n=("entity_key", "nunique")).reset_index()
    agg = agg[agg["n"] >= 5]
    latest = panel.sort_values("signal_date").groupby("entity_key").tail(1).sort_values("signal_date", ascending=False)
    return ok({
        "dataset": info, "is_synthetic": info["mode"] == "synthetic",
        "counts": {"observations": n_obs, "revised_observations": n_rev, "derived_q4": n_der, "firm_quarters": len(panel),
                   "firms": int(panel["entity_key"].nunique())},
        "industry_series": agg.to_dict("records"),
        "latest_filings": [{"entity_key": r.entity_key, "name": r.name, "period_end": r.period_end, "signal_date": r.signal_date,
                            "inv_growth": r.inv_growth, "rev_growth": r.rev_growth, "signal": r.inv_minus_rev_growth,
                            "gross_margin": r.gross_margin, "source_ref": r.source_ref} for r in latest.head(25).itertuples()],
        "recent_events": [{"entity_key": e.entity_key, "name": names.get(e.entity_key), "type": e.event_type, "title": e.title,
                           "event_time": as_utc(e.event_time), "available_at": as_utc(e.available_at), "citations": e.citations,
                           "method": e.extraction_method} for e in evs],
        "event_counts": ev_counts,
    })


@app.get("/api/companies")
def companies(dataset: str, _: str = Depends(auth)):
    _ds(dataset)
    with SessionLocal() as s:
        ents = list(s.execute(select(Entity).where(Entity.dataset == dataset, Entity.kind == "company").order_by(Entity.name)).scalars())
    return ok([{"key": e.key, "name": e.name, **(e.attrs or {}), "is_synthetic": e.is_synthetic} for e in ents])


@app.get("/api/companies/{key}")
def company(key: str, dataset: str, _: str = Depends(auth)):
    info = _ds(dataset)
    key = pulse.safe_key(key)
    with SessionLocal() as s:
        ent = s.execute(select(Entity).where(Entity.dataset == dataset, Entity.key == key)).scalar_one_or_none()
        if not ent:
            raise HTTPException(404, "company not found")
        obs = list(s.execute(select(Observation).where(Observation.dataset == dataset, Observation.entity_key == key)
                             .order_by(Observation.concept, Observation.period_end, Observation.revision_seq)).scalars())
        evs = list(s.execute(select(EventRow).where(EventRow.dataset == dataset, EventRow.entity_key == key)
                             .order_by(EventRow.event_time.desc()).limit(150)).scalars())
        px = s.execute(select(Price.date, Price.adj_close).where(Price.dataset == dataset, Price.entity_key == key)
                       .order_by(Price.date)).all()
    series: dict = {}
    for o in obs:
        if o.period_start is not None and o.concept in ("revenue", "cogs", "gross_profit") and (o.period_end - o.period_start).days > 110:
            continue
        rec = series.setdefault(o.concept, {}).setdefault(str(o.period_end), {"period_end": str(o.period_end), "versions": []})
        rec["versions"].append({"value": o.value, "published_at": as_utc(o.published_at), "available_at": as_utc(o.available_at),
                                "ingested_at": as_utc(o.ingested_at), "revision_seq": o.revision_seq, "source_ref": o.source_ref,
                                "form": o.form, "is_derived": o.is_derived, "derivation": o.derivation})
    panel = get_panel(dataset, info["version"], False)
    rows = panel[panel["entity_key"] == key]
    step = max(1, len(px) // 800)
    return ok({
        "entity": {"key": ent.key, "name": ent.name, **(ent.attrs or {}), "is_synthetic": ent.is_synthetic},
        "dataset": {"name": dataset, "mode": info["mode"], "version": info["version"]},
        "fundamentals": {c: list(v.values()) for c, v in series.items()},
        "metrics": rows[["period_end", "signal_date", "features_max_available_at", "inv_growth", "rev_growth", "inv_minus_rev_growth",
                         "gross_margin", "gm_change_yoy", "fwd_rev_growth_4q", "fwd_gm_change_4q", "signal_if_revised_data",
                         "q_is_derived", "source_ref"]].to_dict("records"),
        "events": [{"type": e.event_type, "title": e.title, "event_time": as_utc(e.event_time), "available_at": as_utc(e.available_at),
                    "details": e.details, "citations": e.citations, "method": e.extraction_method} for e in evs],
        "quant_events": quantitative_events(panel, key)[-40:],
        "prices": [{"date": d, "close": c} for d, c in px[::step]],
        "graph": neighborhood(dataset, key),
    })


@app.get("/api/companies/{key}/analogues")
def company_analogues(key: str, dataset: str, method: str = "composite", period_end: str | None = None,
                      k: int = Query(8, ge=3, le=30), _: str = Depends(auth)):
    info = _ds(dataset)
    if method not in ANALOGUE_METHODS:
        raise HTTPException(400, f"method must be one of {ANALOGUE_METHODS}")
    panel = get_panel(dataset, info["version"], bool(info["meta"].get("has_prices")))
    return ok(find_analogues(panel, pulse.safe_key(key), period_end, method=method, k=k))


@app.post("/api/analogues/evaluate")
def analogue_eval(dataset: str = Body(...), outcome: str = Body("fwd_rev_growth_4q"), _: str = Depends(auth)):
    info = _ds(dataset)
    if outcome not in ("fwd_rev_growth_4q", "fwd_gm_change_4q"):
        raise HTTPException(400, "outcome must be a fundamental outcome")

    def fn(progress):
        progress("evaluating analogue retrieval methods out of time")
        res = evaluate_methods(get_panel(dataset, info["version"], False), outcome)
        return jsonable(res)
    return {"job_id": queue.submit("analogue_eval", fn, {})}


# ------------------------------------------------------------------ events & graph
class TextIn(BaseModel):
    text: str = Field(..., max_length=500_000)
    source: str = Field("user-supplied", max_length=200)
    ref: str = Field("", max_length=300)


@app.post("/api/events/extract")
def events_extract(body: TextIn, _: str = Depends(auth)):
    return ok(extract_from_text(body.text, body.source, body.ref))


class FilingIn(BaseModel):
    cik: str = Field(..., pattern=r"^\d{1,10}$")
    accession: str = Field(..., pattern=r"^\d{10}-\d{2}-\d{6}$")
    primary_doc: str = Field(..., pattern=r"^[\w\-.]{1,120}$")


@app.post("/api/events/extract-filing")
def events_extract_filing(body: FilingIn, _: str = Depends(auth)):
    try:
        txt = fetch_filing_text(body.cik, body.accession, body.primary_doc)
    except Exception as e:
        raise HTTPException(502, str(e))
    return ok(extract_from_text(txt, "sec_edgar", body.accession))


@app.get("/api/graph/{key}")
def graph(key: str, dataset: str, _: str = Depends(auth)):
    _ds(dataset)
    return ok(neighborhood(dataset, pulse.safe_key(key)))


# ------------------------------------------------------------------ investigations
class InvestigationIn(BaseModel):
    question: str = Field(..., min_length=10, max_length=1000)
    dataset: str = pulse.REAL_DATASET
    run_tests: bool = True


@app.post("/api/investigations")
def start_investigation(body: InvestigationIn, _: str = Depends(auth)):
    _ds(body.dataset)
    return {"job_id": queue.submit("investigation", lambda progress, **kw: jsonable(investigate(progress=progress, **kw)),
                                   {"question": body.question, "dataset": body.dataset, "run_tests": body.run_tests})}


def _entry(entry_id: str):
    with SessionLocal() as s:
        r = ledger.latest(s, entry_id)
        if not r:
            raise HTTPException(404, "not found")
        hist = [ledger.to_dict(h, with_payload=False) for h in ledger.history(s, entry_id)]
        return {**ledger.to_dict(r), "history": hist}


@app.get("/api/ledger")
def ledger_list(kind: str | None = None, _: str = Depends(auth)):
    with SessionLocal() as s:
        return ok([ledger.to_dict(r, with_payload=False) for r in ledger.list_latest(s, kind)])


@app.get("/api/ledger/verify")
def ledger_verify(_: str = Depends(auth)):
    with SessionLocal() as s:
        return ledger.verify_chain(s)


@app.get("/api/ledger/{entry_id}")
def ledger_get(entry_id: str, version: int | None = None, _: str = Depends(auth)):
    if version is None:
        return ok(_entry(entry_id))
    with SessionLocal() as s:
        for r in ledger.history(s, entry_id):
            if r.version == version:
                return ok(ledger.to_dict(r))
    raise HTTPException(404, "version not found")


@app.post("/api/ledger/similar")
def ledger_similar(text: str = Body(..., embed=True), _: str = Depends(auth)):
    with SessionLocal() as s:
        return ok(ledger.find_similar(s, text[:2000]))


# ------------------------------------------------------------------ hypotheses
class GenerateIn(BaseModel):
    question: str = Field(..., min_length=10, max_length=1000)
    dataset: str = pulse.REAL_DATASET


@app.post("/api/hypotheses/generate")
def hyp_generate(body: GenerateIn, _: str = Depends(auth)):
    info = _ds(body.dataset)
    hs = forge.template_hypotheses(body.question, [], bool(info["meta"].get("has_prices")))
    extra, note = forge.llm_hypotheses(body.question, [])
    with SessionLocal() as s:
        sims = {h.id: ledger.find_similar(s, h.statement, {"spec": {"signal": h.variables.get("signal"),
                                                                    "outcome": h.variables.get("outcome")}}) for h in hs + extra}
    return ok({"hypotheses": [h.model_dump() for h in hs + extra], "llm_note": note, "similar_prior": sims,
               "parsed": forge.parse_question(body.question)})


class SaveHypIn(BaseModel):
    hypothesis: Hypothesis
    parent_ids: list[str] = []


@app.post("/api/hypotheses")
def hyp_save(body: SaveHypIn, _: str = Depends(auth)):
    h = body.hypothesis
    h.origin = "human" if h.origin == "template" and not h.id else h.origin
    with SessionLocal() as s:
        sim = ledger.find_similar(s, h.statement, {"spec": {"signal": (h.variables or {}).get("signal"),
                                                            "outcome": (h.variables or {}).get("outcome")}})
        row = ledger.record(s, "hypothesis", {**h.model_dump(), "similar_prior": sim}, title=h.statement[:300],
                            status=h.status, parent_ids=body.parent_ids)
        return ok({"entry": ledger.to_dict(row), "similar_prior": sim})


@app.put("/api/hypotheses/{entry_id}")
def hyp_refine(entry_id: str, body: SaveHypIn, note: str | None = None, _: str = Depends(auth)):
    with SessionLocal() as s:
        if not ledger.latest(s, entry_id):
            raise HTTPException(404, "not found")
        row = ledger.record(s, "hypothesis", body.hypothesis.model_dump(), entry_id=entry_id, title=body.hypothesis.statement[:300],
                            status=body.hypothesis.status, note=note or "refined")
        return ok(ledger.to_dict(row))


def _load_hyp(entry_id: str) -> Hypothesis:
    with SessionLocal() as s:
        r = ledger.latest(s, entry_id)
    if not r or r.kind != "hypothesis":
        raise HTTPException(404, "hypothesis not found")
    p = {k: v for k, v in r.payload.items() if k in Hypothesis.model_fields}
    return Hypothesis(**p)


@app.post("/api/hypotheses/{entry_id}/critique")
def hyp_critique(entry_id: str, dataset: str = pulse.REAL_DATASET, _: str = Depends(auth)):
    info = _ds(dataset)
    return ok(forge.critique(_load_hyp(entry_id), bool(info["meta"].get("has_prices"))))


@app.post("/api/hypotheses/{entry_id}/alternatives")
def hyp_alternatives(entry_id: str, _: str = Depends(auth)):
    return ok([h.model_dump() for h in forge.alternatives(_load_hyp(entry_id))])


@app.post("/api/hypotheses/{entry_id}/formalize")
def hyp_formalize(entry_id: str, dataset: str = pulse.REAL_DATASET, _: str = Depends(auth)):
    info = _ds(dataset)
    h = _load_hyp(entry_id)
    if not (h.variables or {}).get("signal") or not (h.variables or {}).get("outcome"):
        raise HTTPException(400, "hypothesis has no signal/outcome variables")
    try:
        spec = forge.formalize(h, dataset, bool(info["meta"].get("has_prices")))
    except (ValidationError, KeyError) as e:
        raise HTTPException(400, f"cannot formalise: {e}")
    spec.hypothesis_id = entry_id
    v = validate_spec(spec, {**info["meta"], "mode": info["mode"]})
    with SessionLocal() as s:
        row = ledger.record(s, "spec", {"spec": spec.model_dump(mode="json"), "validation": v},
                            title=f"Spec for {entry_id}", status="VALIDATED" if v["ok"] else "INVALID", parent_ids=[entry_id])
    return ok({"entry_id": row.entry_id, "spec": spec.model_dump(mode="json"), "validation": v})


# ------------------------------------------------------------------ specs & experiments
@app.post("/api/specs/validate")
def spec_validate(spec: dict = Body(...), _: str = Depends(auth)):
    try:
        sp = ExperimentSpec.model_validate(spec)
    except ValidationError as e:
        return ok({"ok": False, "errors": [f"{'.'.join(map(str, x['loc']))}: {x['msg']}" for x in e.errors()], "warnings": []})
    info = pulse.dataset_info(sp.sample.dataset)
    return ok(validate_spec(sp, {**info["meta"], "mode": info["mode"]} if info else None))


class ExperimentIn(BaseModel):
    spec: dict
    parent_ids: list[str] = []
    confounders: list[str] = []


@app.post("/api/experiments")
def run_exp(body: ExperimentIn, _: str = Depends(auth)):
    try:
        spec = ExperimentSpec.model_validate(body.spec)
    except ValidationError as e:
        raise HTTPException(422, [f"{'.'.join(map(str, x['loc']))}: {x['msg']}" for x in e.errors()])

    def fn(progress):
        with SessionLocal() as s:
            prior = sum(1 for r in ledger.list_latest(s, "experiment", 1000)
                        if (r.payload or {}).get("spec", {}).get("variables", {}).get("signal") == spec.variables.signal
                        and (r.payload or {}).get("spec", {}).get("variables", {}).get("outcome") == spec.variables.outcome)
        res = run_isolated(spec, prior, body.confounders, progress)
        with SessionLocal() as s:
            row = ledger.record(s, "experiment", {**res, "status_reason": res.get("decision", {}).get("reasons")},
                                title=spec.title[:300], status=res.get("status"), parent_ids=body.parent_ids)
        return {"entry_id": row.entry_id, "status": res.get("status")}
    return {"job_id": queue.submit("experiment", fn, {})}


# ------------------------------------------------------------------ simulator
@app.post("/api/simulations/backtest")
def run_backtest(spec: StrategySpec, parent_ids: list[str] = Body(default=[]), _: str = Depends(auth)):
    _ds(spec.dataset)

    def fn(progress):
        progress("running BACKTEST (historical, hypothetical)")
        res = backtest(spec)
        if not res.get("ok"):
            return res
        info = pulse.dataset_info(spec.dataset)
        res["is_synthetic"] = info["mode"] == "synthetic"
        res["dataset_version"] = info["version"]
        with SessionLocal() as s:
            row = ledger.record(s, "backtest", res, title=f"BACKTEST {spec.name} on {spec.dataset}", status="COMPLETE",
                                parent_ids=parent_ids)
        return {"entry_id": row.entry_id, "metrics": res["metrics"]}
    return {"job_id": queue.submit("backtest", fn, {})}


class AccountIn(BaseModel):
    name: str = Field(..., max_length=120)
    dataset: str
    cash: float = Field(1_000_000, gt=0, le=1e9)


@app.post("/api/paper/accounts")
def paper_create(body: AccountIn, _: str = Depends(auth)):
    info = _ds(body.dataset)
    with SessionLocal() as s:
        a = PaperBook(s).create(body.name, body.dataset, body.cash, info["mode"] == "synthetic")
        return ok({"id": a.id, "name": a.name, "mode": "FORWARD_PAPER"})


@app.get("/api/paper/accounts")
def paper_list(_: str = Depends(auth)):
    with SessionLocal() as s:
        accts = list(s.execute(select(PaperAccount)).scalars())
        return ok([{"id": a.id, "name": a.name, "dataset": a.dataset, "cash": a.cash, "positions": a.positions,
                    "created_at": as_utc(a.created_at), "is_synthetic": a.is_synthetic} for a in accts])


class OrderIn(BaseModel):
    entity_key: str
    side: str = Field(..., pattern="^(BUY|SELL)$")
    qty: float = Field(..., gt=0, le=1e7)
    order_type: str = Field("market", pattern="^(market|limit)$")
    limit_price: float | None = Field(None, gt=0)


@app.post("/api/paper/accounts/{account_id}/orders")
def paper_order(account_id: str, body: OrderIn, _: str = Depends(auth)):
    with SessionLocal() as s:
        if not s.get(PaperAccount, account_id):
            raise HTTPException(404, "account not found")
        try:
            o = PaperBook(s).submit(account_id, pulse.safe_key(body.entity_key), body.side, body.qty, body.order_type, body.limit_price)
        except ValueError as e:
            raise HTTPException(400, str(e))
        return ok({"order_id": o.id, "status": o.status, "note": o.note})


@app.post("/api/paper/accounts/{account_id}/process")
def paper_process(account_id: str, _: str = Depends(auth)):
    with SessionLocal() as s:
        if not s.get(PaperAccount, account_id):
            raise HTTPException(404, "account not found")
        return ok(PaperBook(s).process(account_id))


@app.get("/api/paper/accounts/{account_id}")
def paper_get(account_id: str, _: str = Depends(auth)):
    with SessionLocal() as s:
        a = s.get(PaperAccount, account_id)
        if not a:
            raise HTTPException(404, "account not found")
        orders = list(s.execute(select(PaperOrder).where(PaperOrder.account_id == account_id).order_by(PaperOrder.id.desc())).scalars())
        return ok({"id": a.id, "name": a.name, "dataset": a.dataset, "cash": a.cash, "starting_cash": a.starting_cash,
                   "positions": a.positions, "is_synthetic": a.is_synthetic, "mode": "FORWARD_PAPER",
                   "orders": [{"id": o.id, "entity_key": o.entity_key, "side": o.side, "qty": o.qty, "type": o.order_type,
                               "limit": o.limit_price, "status": o.status, "avg_price": o.avg_price, "fees": o.fees,
                               "submitted_at": as_utc(o.submitted_at), "eligible_from": o.eligible_from, "filled_at": o.filled_at,
                               "note": o.note} for o in orders]})


queue.start_scheduler()


# ================================================================== AXIA · Nifty 50 desk (gemini-finance/DESIGN.md)
from ..nse import desk as nse_desk  # noqa: E402
from ..nse import gemini as nse_gemini  # noqa: E402
from ..nse import news as nse_news  # noqa: E402
from ..nse import recap as nse_recap  # noqa: E402
from ..nse import service as nse  # noqa: E402


def _nse(fn, *a, **kw):
    try:
        return ok(fn(*a, **kw))
    except LookupError as e:
        raise HTTPException(404, str(e))


def _variant(v: str) -> str:
    if v not in ("H1", "H4"):
        raise HTTPException(400, "variant must be H1 or H4")
    return v


@app.post("/api/nifty/run")
def nifty_run(variant: str = "H1", _: str = Depends(auth)):
    v = _variant(variant)
    return {"job_id": queue.submit("nifty_run", lambda progress: nse_desk.run(progress=progress, variant=v), {})}


@app.get("/api/nifty/desk")
def nifty_desk(variant: str = "H1", _: str = Depends(auth)):
    return _nse(nse.overview, _variant(variant))


@app.get("/api/nifty/headline")
def nifty_headline(variant: str = "H1", _: str = Depends(auth)):
    return _nse(nse.headline, _variant(variant))


@app.get("/api/nifty/sectors")
def nifty_sectors(date: str | None = None, variant: str = "H1", _: str = Depends(auth)):
    return _nse(nse.sectors, date, _variant(variant))


@app.get("/api/nifty/stock/{symbol}")
def nifty_stock(symbol: str, variant: str = "H1", _: str = Depends(auth)):
    if not re.fullmatch(r"[A-Za-z0-9&\-]{1,20}", symbol):
        raise HTTPException(400, "invalid symbol")
    return _nse(nse.stock, symbol, _variant(variant))


@app.get("/api/nifty/track")
def nifty_track(variant: str = "H1", _: str = Depends(auth)):
    return _nse(nse.track, _variant(variant))


@app.get("/api/nifty/portfolio")
def nifty_portfolio(variant: str = "H1", _: str = Depends(auth)):
    return _nse(nse.portfolio_view, _variant(variant))


class HoldingsIn(BaseModel):
    holdings: list[dict] = Field(..., max_length=100)


@app.post("/api/nifty/portfolio/check")
def nifty_check(body: HoldingsIn, variant: str = "H1", _: str = Depends(auth)):
    return _nse(nse.check_holdings, body.holdings, _variant(variant))


class AskIn(BaseModel):
    question: str = Field(..., min_length=3, max_length=2000)


@app.post("/api/nifty/ask")
def nifty_ask(body: AskIn, variant: str = "H1", _: str = Depends(auth)):
    try:
        return _nse(nse.ask, body.question, _variant(variant))
    except RuntimeError as e:
        raise HTTPException(502, str(e))


@app.get("/api/nifty/news")
def nifty_news(symbol: str | None = None, _: str = Depends(auth)):
    if symbol and not re.fullmatch(r"[A-Za-z0-9&\-]{1,20}", symbol):
        raise HTTPException(400, "invalid symbol")
    return ok(nse.live_news(symbol))


@app.post("/api/nifty/gemini/jury")
def nifty_gemini_jury(samples: int = Query(3, ge=1, le=5), _: str = Depends(auth)):
    if not nse_gemini.available():
        raise HTTPException(400, "Gemini not configured: set GEMINI_API_KEY in epistemic/backend/.env and restart the API")

    def fn(progress):
        L = nse_desk.latest()
        live = L["live_decision_date"]
        progress("fetching live news for anonymised evidence packets")
        news_by = {}
        for c in L["constituents"]:
            try:
                news_by[c["symbol"]] = nse_news.for_symbol(c["symbol"], include_google=True)
            except Exception:
                news_by[c["symbol"]] = []
        res = nse_gemini.jury_live_week(L, news_by, samples=samples, progress=progress)
        g = store.get_json(nse_desk.GEMINI_KEY) or {"weeks": {}}
        g["weeks"][live] = res
        store.put_json(nse_desk.GEMINI_KEY, jsonable(g))
        progress("re-running the desk with the Gemini juror in the LIVE week")
        nse_desk.run(progress=progress, variant="H1")
        return {"decision_date": live, "jurors": len(res["p"]), "abstained": len(res["results"]) - len(res["p"])}
    return {"job_id": queue.submit("nifty_gemini_jury", fn, {})}


@app.post("/api/nifty/gemini/probe")
def nifty_gemini_probe(_: str = Depends(auth)):
    if not nse_gemini.available():
        raise HTTPException(400, "Gemini not configured: set GEMINI_API_KEY in epistemic/backend/.env and restart the API")

    def fn(progress):
        from ..nse.data import load_indices
        idx = load_indices()
        n = idx[idx["index"] == "Nifty 50"].set_index("date")["close"]
        me = n.groupby(n.index.to_period("M")).last()
        closes = {str(p): float(v) for p, v in me.items() if str(p) < "2026-11"}
        progress("asking Gemini for month-end Nifty 50 closes from memory")
        res = nse_gemini.contamination_probe(closes)
        store.put_json("nifty/gemini_probe.json", jsonable(res))
        return {"effective_knowledge_horizon": res["effective_knowledge_horizon"]}
    return {"job_id": queue.submit("nifty_gemini_probe", fn, {})}


@app.post("/api/nifty/gemini/decision")
def nifty_gemini_decision(_: str = Depends(auth)):
    if not nse_gemini.available():
        raise HTTPException(400, "Gemini not configured: set GEMINI_API_KEY in .env and restart the API")

    def fn(progress):
        L = nse_desk.latest()
        live = L["live_decision_date"]
        progress("fetching live news for anonymised decision packets")
        news_by = {}
        for c in L["constituents"]:
            try:
                news_by[c["symbol"]] = nse_news.for_symbol(c["symbol"], include_google=True)
            except Exception:
                news_by[c["symbol"]] = []
        res = nse_gemini.decision_live_week(L, news_by, progress=progress)
        d = store.get_json("nifty/gemini_decision_live.json") or {"weeks": {}}
        d["weeks"][live] = res
        store.put_json("nifty/gemini_decision_live.json", jsonable(d))
        return {"decision_date": live, "model": res["model"], "scored": len(res["p"]),
                "abstained": len(res["results"]) - len(res["p"])}
    return {"job_id": queue.submit("nifty_gemini_decision", fn, {})}


@app.post("/api/nifty/gemini/report")
def nifty_gemini_report(variant: str = "H1", _: str = Depends(auth)):
    if not nse_gemini.available():
        raise HTTPException(400, "Gemini not configured: set GEMINI_API_KEY in .env and restart the API")
    v = _variant(variant)
    try:
        res = nse_gemini.weekly_report(nse.overview(v), nse.track(v), nse.portfolio_view(v))
    except RuntimeError as e:
        raise HTTPException(502, str(e))
    store.put_json(f"nifty/weekly_report_{v}.json", jsonable(res))
    return ok(res)


@app.get("/api/nifty/gemini/report")
def nifty_gemini_report_get(variant: str = "H1", _: str = Depends(auth)):
    v = _variant(variant)
    return ok(store.get_json(f"nifty/weekly_report_{v}.json") or {})


@app.post("/api/nifty/news/claims")
def nifty_news_claims(symbol: str | None = None, limit: int = Query(20, ge=1, le=50), _: str = Depends(auth)):
    if not nse_gemini.available():
        raise HTTPException(400, "Gemini not configured: set GEMINI_API_KEY in .env and restart the API")
    if symbol and not re.fullmatch(r"[A-Za-z0-9&\-]{1,20}", symbol):
        raise HTTPException(400, "invalid symbol")
    items = nse.live_news(symbol)["items"]
    try:
        return ok(nse_gemini.extract_news_claims(items, limit=limit))
    except RuntimeError as e:
        raise HTTPException(502, str(e))


class ResearchIn(BaseModel):
    query: str = Field(..., min_length=5, max_length=2000)
    max_depth: bool = False


@app.post("/api/nifty/research")
def nifty_research(body: ResearchIn, _: str = Depends(auth)):
    if not nse_gemini.available():
        raise HTTPException(400, "Gemini not configured: set GEMINI_API_KEY in .env and restart the API")

    def fn(progress):
        res = nse_gemini.run_deep_research(body.query, max_depth=body.max_depth, progress=progress)
        saved = store.get_json("nifty/deep_research.json") or {"reports": []}
        saved["reports"] = [res, *saved.get("reports", [])[:19]]
        store.put_json("nifty/deep_research.json", jsonable(saved))
        return res
    return {"job_id": queue.submit("nifty_deep_research", fn, {})}


@app.get("/api/nifty/research")
def nifty_research_list(_: str = Depends(auth)):
    return ok(store.get_json("nifty/deep_research.json") or {"reports": []})


@app.post("/api/nifty/news/analyze")
def nifty_news_analyze(_: str = Depends(auth)):
    if not nse_gemini.available():
        raise HTTPException(400, "Gemini not configured: set GEMINI_API_KEY in .env and restart the API")

    def fn(progress):
        progress("fetching NSE announcements, insider PIT, RBI, PIB, and markets RSS feeds")
        nse_news._cache.clear()
        items = nse_news.fetch_all(max_age_s=60)
        # Also pull Google News headlines for top 18 Nifty 50 names by model conviction + index heavyweights
        L = nse_desk.latest()
        live = L["live_decision_date"]
        ctx = next((c for c in L["context"] if str(c["decision_date"]).startswith(live)), {})
        heavy = ["RELIANCE", "HDFCBANK", "ICICIBANK", "INFY", "TCS", "BHARTIARTL", "SBIN", "LT", "ITC", "HINDUNILVR"]
        conv = [r["symbol"] for r in sorted(
            [p for p in L["predictions"] if p["decision_date"].startswith(live)],
            key=lambda r: -abs(r["p_star"] - 0.5),
        )[:12]]
        top_syms = list(dict.fromkeys([*heavy, *conv]))
        seen = {(x.get("link") or x.get("title")) for x in items}
        for s in top_syms:
            try:
                for g in nse_news.for_symbol(s, include_google=True)[:4]:
                    k = g.get("link") or g.get("title")
                    if k not in seen:
                        seen.add(k)
                        items.append(g)
            except Exception:
                pass
        res = nse_gemini.analyze_live_news(items, market_context=ctx, max_items=50, progress=progress)
        store.put_json(nse.NEWS_ANALYSIS_KEY, jsonable(res))
        return {"analyzed": res["counts"]["analyzed"], "counts": res["counts"], "models": res["models"]}
    return {"job_id": queue.submit("nifty_news_analyze", fn, {})}


@app.get("/api/nifty/news/analyze")
def nifty_news_analyze_get(_: str = Depends(auth)):
    return ok(store.get_json(nse.NEWS_ANALYSIS_KEY) or {})


@app.post("/api/nifty/stock/{symbol}/analyze")
def nifty_stock_analyze(symbol: str, variant: str = "H1", _: str = Depends(auth)):
    if not nse_gemini.available():
        raise HTTPException(400, "Gemini not configured: set GEMINI_API_KEY in .env and restart the API")
    if not re.fullmatch(r"[A-Za-z0-9&\-]{1,20}", symbol):
        raise HTTPException(400, "invalid symbol")
    sym = symbol.upper().strip()
    sd = nse.stock(sym, _variant(variant))
    items = nse.live_news(sym)["items"]
    try:
        res = nse_gemini.stock_brief(sd, items)
    except RuntimeError as e:
        raise HTTPException(502, str(e))
    store.put_json(f"nifty/stock_memo_{sym}_{_variant(variant)}.json", jsonable(res))
    return ok(res)


@app.get("/api/nifty/recap")
def nifty_recap_status(_: str = Depends(auth)):
    return ok(nse_recap.recap_status())


@app.post("/api/nifty/recap/ensure")
def nifty_recap_ensure(force: bool = False, _: str = Depends(auth)):
    return ok(nse_recap.ensure_background(force=force))


@app.get("/api/nifty/recap/video.mp4")
def nifty_recap_video():
    if not nse_recap.RECAP_VIDEO_PATH.exists():
        raise HTTPException(404, "recap video not ready yet")
    return FileResponse(nse_recap.RECAP_VIDEO_PATH, media_type="video/mp4", filename="axia_weekly_recap.mp4")


@app.get("/api/nifty/recap/slide/{idx}.png")
def nifty_recap_slide(idx: int, download: int = 0):
    p = nse_recap.RECAP_DIR / f"slide_{idx}.png"
    if not p.exists():
        raise HTTPException(404, "slide not found")
    return FileResponse(p, media_type="image/png", filename=f"axia_recap_slide_{idx + 1}.png" if download else None)


@app.get("/api/nifty/recap/audio/{idx}.wav")
def nifty_recap_audio(idx: int):
    p = nse_recap.RECAP_DIR / f"seg_{idx}.wav"
    if not p.exists():
        raise HTTPException(404, "segment audio not found")
    return FileResponse(p, media_type="audio/wav")


@app.get("/api/nifty/recap/deck.pdf")
def nifty_recap_pdf():
    if not nse_recap.RECAP_PDF_PATH.exists():
        raise HTTPException(404, "recap PDF not ready yet")
    return FileResponse(nse_recap.RECAP_PDF_PATH, media_type="application/pdf", filename="axia_weekly_recap.pdf")


@app.get("/api/nifty/recap/deck.pptx")
def nifty_recap_pptx():
    if not nse_recap.RECAP_PPTX_PATH.exists():
        raise HTTPException(404, "recap PPTX not ready yet")
    return FileResponse(
        nse_recap.RECAP_PPTX_PATH,
        media_type="application/vnd.openxmlformats-officedocument.presentationml.presentation",
        filename="axia_weekly_recap.pptx",
    )


# ================================================================== "Hey Gemini" commands and simulations
from ..nse import commands as nse_commands  # noqa: E402
from ..nse import simulate as nse_simulate  # noqa: E402


class CommandIn(BaseModel):
    text: str = Field(..., min_length=2, max_length=600)
    variant: str = "H1"
    holdings: list[dict] = Field(default_factory=list, max_length=50)


@app.post("/api/axia/command")
def axia_command(body: CommandIn, _: str = Depends(auth)):
    return ok(nse_commands.run(body.text, _variant(body.variant), body.holdings))


class SimulateIn(BaseModel):
    holdings: list[dict] = Field(..., min_length=1, max_length=50)
    kind: str = Field("forward_range", pattern="^(forward_range|backtest|shock)$")
    horizon_weeks: int = Field(4, ge=1, le=26)
    months: int = Field(6, ge=1, le=24)
    nifty_move_pct: float = Field(-5, ge=-30, le=30)


@app.post("/api/nifty/simulate")
def nifty_simulate(body: SimulateIn, _: str = Depends(auth)):
    try:
        return ok(nse_simulate.run(body.holdings, body.kind, body.horizon_weeks, body.months, body.nifty_move_pct / 100))
    except nse_simulate.HoldingsError as e:
        raise HTTPException(400, str(e))
