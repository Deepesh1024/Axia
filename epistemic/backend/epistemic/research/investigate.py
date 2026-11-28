"""End-to-end investigation pipeline (the first vertical slice).

OBSERVE -> CONTEXTUALIZE -> RETRIEVE -> HYPOTHESIZE -> FORMALIZE -> TEST ->
FALSIFY -> SIMULATE (offered) -> UPDATE (ledger).

The report is assembled from computed numbers by deterministic code. No LLM
writes conclusions; facts and interpretations are kept in separate lists.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from ..analogues.engine import find_analogues, industry_episodes
from ..db import SessionLocal, utcnow
from ..hypotheses.forge import LITERATURE, critique, formalize, llm_hypotheses, parse_question, template_hypotheses
from ..hypotheses.schema import Evidence, Hypothesis
from ..ledger import ledger
from ..pulse.service import dataset_info
from .executor import get_panel
from .sandbox import run_isolated
from .spec import validate_spec


def _fmt(x, nd=3):
    return "n/a" if x is None or (isinstance(x, float) and not np.isfinite(x)) else f"{x:.{nd}f}"


def _prior_related(signal: str, outcome: str, exclude: set[str]) -> int:
    with SessionLocal() as s:
        n = 0
        for r in ledger.list_latest(s, "experiment", limit=1000):
            sp = (r.payload or {}).get("spec", {}).get("variables", {})
            if r.entry_id not in exclude and sp.get("signal") == signal and sp.get("outcome") == outcome:
                n += 1
        return n


def investigate(question: str, dataset: str, run_tests: bool = True, progress=lambda m: None) -> dict:
    question = question.strip()[:1000]
    info = dataset_info(dataset)
    if info is None:
        raise ValueError(f"dataset {dataset} not built; POST /api/datasets/{dataset}/build first")
    meta = {**info["meta"], "mode": info["mode"]}
    has_prices = bool(meta.get("has_prices"))
    stages = []
    src = f"computed:{dataset}@{info['version'][:12]}"

    # ---- 1. OBSERVE: identify companies
    progress("OBSERVE: identifying companies")
    parsed = parse_question(question)
    panel = get_panel(dataset, info["version"], has_prices)
    firms = (panel.groupby(["entity_key", "name", "status"]).agg(first=("period_end", "min"), last=("period_end", "max"),
                                                                 n=("period_end", "size")).reset_index())
    universe = {"definition": "SIC 3674 filers from the dataset's candidate list (current SIC code)"
                if info["mode"] == "real" else "SYNTHETIC firms (SIC 3674 label)",
                "n_firms": int(len(firms)), "by_status": firms["status"].value_counts().to_dict(),
                "excluded_at_build": meta.get("excluded", []),
                "firms": [{"key": r.entity_key, "name": r.name, "status": r.status, "first": str(r.first.date()),
                           "last": str(r.last.date()), "n_quarters": int(r.n)} for r in firms.itertuples()]}
    stages.append({"stage": "OBSERVE", "summary": f"{len(firms)} companies identified; parsed concepts "
                   f"{[k for k, v in parsed['concepts'].items() if v]}"})

    # ---- 2-3. CONTEXTUALIZE: data and metrics
    progress("CONTEXTUALIZE: building point-in-time metrics")
    n_rev = int((panel["signal_if_revised_data"] - panel["inv_minus_rev_growth"]).abs().gt(1e-9).sum())
    share_build = float((panel["inv_minus_rev_growth"] > 0).mean())
    facts = [
        Evidence(claim=f"{len(panel)} point-in-time firm-quarters from {panel['period_end'].min().date()} to "
                       f"{panel['period_end'].max().date()} across {panel['entity_key'].nunique()} firms.", kind="fact", source=src),
        Evidence(claim=f"In {share_build:.0%} of firm-quarters inventory grew faster than revenue (YoY).", kind="fact", source=src),
        Evidence(claim=f"{n_rev} firm-quarters ({n_rev / len(panel):.1%}) would show a different signal if later-revised "
                       "values were used; the analysis uses values as first known.", kind="fact", source=src),
        Evidence(claim=f"Median filing-to-availability lag: {(panel['signal_date'] - pd.to_datetime(panel['period_end']).dt.tz_localize('UTC')).dt.days.median():.0f} days.",
                 kind="fact", source=src),
    ]
    latest = panel.sort_values("signal_date").groupby("entity_key").tail(1)
    latest = latest.sort_values("inv_minus_rev_growth", ascending=False)
    current = [{"entity_key": r.entity_key, "name": r.name, "period_end": str(r.period_end.date()),
                "signal_date": str(r.signal_date.date()), "inv_growth": float(r.inv_growth), "rev_growth": float(r.rev_growth),
                "inv_minus_rev_growth": float(r.inv_minus_rev_growth), "gross_margin": None if pd.isna(r.gross_margin) else float(r.gross_margin),
                "source_ref": r.source_ref} for r in latest.itertuples()]
    stages.append({"stage": "CONTEXTUALIZE", "summary": f"signal computed for {len(panel)} firm-quarters; {n_rev} revision-sensitive rows"})

    # ---- 4. RETRIEVE: historical context
    progress("RETRIEVE: historical episodes, analogues, prior research")
    episodes = industry_episodes(panel)
    rho = episodes.get("time_series_spearman_signal_vs_fwd_growth")
    if rho is not None:
        facts.append(Evidence(claim=f"Industry level: across calendar quarters, the median inventory-minus-revenue growth "
                                    f"has Spearman {rho:+.2f} with the median subsequent 4-quarter revenue growth "
                                    "(overlapping outcomes; no p-value claimed).", kind="fact", source=src))
    top_now = current[0]["entity_key"] if current else None
    analog = find_analogues(panel, top_now, method="composite", k=8) if top_now else {"ok": False}
    with SessionLocal() as s:
        similar = ledger.find_similar(s, question, kinds=("investigation", "hypothesis", "experiment"))
    stages.append({"stage": "RETRIEVE", "summary": f"{len(episodes['episodes'])} high-inventory episodes; analogues for "
                   f"{current[0]['name'] if current else '-'}; {len(similar)} similar prior ledger entries"})

    # ---- 5. HYPOTHESIZE
    progress("HYPOTHESIZE: competing hypotheses")
    hyps: list[Hypothesis] = template_hypotheses(question, facts, has_prices)
    extra, llm_note = llm_hypotheses(question, facts)
    for i, h in enumerate(extra):
        h.id = f"H{len(hyps) + i + 1}"
    hyps += extra
    ep_top = episodes["episodes"][:3]
    for h in hyps:
        h.analogues = [{"kind": "industry_episode", "bucket": e["bucket"], "median_signal": e["median_signal"],
                        "median_fwd_rev_growth": e["median_fwd_rev_growth"]} for e in ep_top]
    stages.append({"stage": "HYPOTHESIZE", "summary": f"{len(hyps)} competing hypotheses ({llm_note or 'LLM proposals included'})"})

    # ---- 6. FORMALIZE + TEST + FALSIFY
    experiments, specs = [], {}
    testable = [h for h in hyps if h.status != "UNTESTABLE_WITH_CURRENT_DATA" and h.category in ("predictive",)]
    for h in hyps:
        if h.status == "UNTESTABLE_WITH_CURRENT_DATA" or h.category not in ("predictive",) or not (h.variables or {}).get("signal"):
            continue
        spec = formalize(h, dataset, has_prices)
        v = validate_spec(spec, meta)
        specs[h.id] = {"spec": spec.model_dump(mode="json"), "validation": v}
        h.status = "FORMALIZED" if v["ok"] else "DRAFT"
    stages.append({"stage": "FORMALIZE", "summary": f"{len(specs)} specs validated: "
                   + ", ".join(f"{k}={'ok' if s['validation']['ok'] else 'invalid'}" for k, s in specs.items())})
    results = {}
    if run_tests:
        for h in testable:
            if h.id not in specs or not specs[h.id]["validation"]["ok"]:
                continue
            progress(f"TEST/FALSIFY: {h.id}")
            from .spec import ExperimentSpec
            spec = ExperimentSpec.model_validate(specs[h.id]["spec"])
            prior = _prior_related(spec.variables.signal, spec.variables.outcome, set())
            res = run_isolated(spec, prior, h.confounders, progress)
            results[h.id] = res
            h.status = res.get("status", "INCONCLUSIVE")
            h.status_reason = "; ".join(res.get("decision", {}).get("reasons", []))[:600]
            fm = res.get("tests", {}).get("fama_macbeth", {})
            if fm.get("ok"):
                ev = Evidence(claim=f"Fama-MacBeth slope of {spec.variables.outcome} on {spec.variables.signal} = "
                                    f"{fm['mean_slope']:+.4f} (NW t = {fm['t']:.2f}, {fm['n_periods']} quarters).",
                              kind="fact", source=src, ref=None)
                sign = np.sign(fm["mean_slope"])
                want = {"negative": -1, "positive": 1}.get(h.expected_sign, 0)
                (h.supporting_evidence if want == 0 or sign == want else h.contradictory_evidence).append(ev)
            wf = res.get("tests", {}).get("walk_forward", {})
            if wf.get("ok"):
                ev = Evidence(claim=f"Walk-forward mean OOS rank IC = {wf['mean_oos_rank_ic']:+.3f} over {wf['n_oos_periods']} quarters.",
                              kind="fact", source=src)
                (h.supporting_evidence if wf["mean_oos_rank_ic"] > 0 else h.contradictory_evidence).append(ev)
    # The artefact hypothesis (explanatory) is assessed from the predictive experiments' robustness numbers.
    h1 = results.get("H1")
    for h in hyps:
        if h.category == "explanatory" and h1:
            rob = h1.get("robustness", {})
            base = h1.get("tests", {}).get("fama_macbeth", {})
            nc = rob.get("drop_controls", {})
            if base.get("ok") and nc.get("ok"):
                h.supporting_evidence.append(Evidence(
                    claim=f"H1 slope without controls {nc['mean_slope']:+.4f} vs with controls {base['mean_slope']:+.4f}.",
                    kind="fact", source=src, note="If controls shrink the slope toward 0, that is consistent with confounding."))
            regs = h1.get("tests", {}).get("regime_split", {}).get("regimes", {})
            if regs:
                h.supporting_evidence.append(Evidence(claim="H1 slope by regime: " + ", ".join(
                    f"{k} {v.get('mean_slope', float('nan')):+.4f} (t {v.get('t', float('nan')):.2f})" for k, v in regs.items() if v.get("ok")),
                    kind="fact", source=src))
            h.status = "INCONCLUSIVE"
            h.status_reason = ("Explanatory rival assessed from H1's robustness numbers only; a dedicated design "
                               "(e.g. instrumenting revenue shocks) is needed to accept or reject it.")
    stages.append({"stage": "TEST", "summary": f"{len(results)} experiments executed"})
    stages.append({"stage": "FALSIFY", "summary": "; ".join(f"{k}: {v.get('status')}" for k, v in results.items())})

    # ---- 7. SIMULATE (offered, not run automatically)
    strategy = None
    strat_h = next((h for h in hyps if h.category == "strategy"), None)
    if strat_h and has_prices:
        strategy = {"hypothesis_id": strat_h.id, "draft_spec": {"dataset": dataset, "signal": "inv_minus_rev_growth",
                    "direction": "long_short", "quantile": 0.8, "holding_days": 63},
                    "note": "Formalised strategy draft. Run it in the Strategy Simulator (backtest) - results are hypothetical."}
    elif not has_prices:
        strategy = {"note": "No licensed price data for this dataset, so no strategy can be simulated on it. "
                            "The synthetic dataset supports the full simulator as a labelled demo."}

    # ---- 8. REPORT
    headline = []
    for hid, r in results.items():
        fm = r.get("tests", {}).get("fama_macbeth", {})
        wf = r.get("tests", {}).get("walk_forward", {})
        h = next(x for x in hyps if x.id == hid)
        headline.append(f"{hid} ({h.expected_sign} expected, outcome {r['spec']['variables']['outcome']}): "
                        f"{r.get('status')} - FM slope {_fmt(fm.get('mean_slope'), 4)}, t {_fmt(fm.get('t'), 2)}, "
                        f"Holm p {_fmt(r.get('evaluation', {}).get('holm_adjusted_p', {}).get('fama_macbeth'), 3)}, "
                        f"OOS IC {_fmt(wf.get('mean_oos_rank_ic'), 3)}")
    limitations = [
        "Universe comes from a hand-made candidate list filtered by CURRENT SIC code: selection and survivorship risk.",
        "XBRL companyfacts begin around 2009; the 2001 and 2008 cycles are only partly covered.",
        "Availability uses filing date + 1 business day, not exact acceptance times.",
        "Q4 values are derived as FY minus 9M YTD; tag choices are merged by a fixed priority list.",
        "Fundamental outcomes measure business performance, not investor returns."
        + ("" if has_prices else " Stock-return outcomes are untestable here: no licensed price provider is configured."),
        "Predictive associations are not causal effects.",
    ]
    if info["mode"] == "synthetic":
        limitations.insert(0, "SYNTHETIC DATA: every number describes a documented generator, not real markets.")
    report = {
        "question": question, "generated_at": utcnow().isoformat(),
        "dataset": {"name": dataset, "mode": info["mode"], "version": info["version"], "label": meta.get("label")},
        "is_synthetic": info["mode"] == "synthetic", "parsed_question": parsed, "workflow": stages,
        "universe": universe, "facts": [f.model_dump() for f in facts],
        "interpretations": [e.model_dump() for e in LITERATURE],
        "current_signals": current[:15],
        "context": {"industry_episodes": episodes, "analogues": analog, "similar_prior_entries": similar},
        "hypotheses": [h.model_dump() for h in hyps],
        "critiques": {h.id: critique(h, has_prices) for h in hyps},
        "specs": specs,
        "experiments": {k: {kk: v.get(kk) for kk in ("status", "decision", "tests", "robustness", "falsification",
                                                      "audit_pre", "audit_post", "evaluation", "diagnostics", "manifest",
                                                      "lifecycle", "runtime_s", "is_synthetic")} for k, v in results.items()},
        "headline": headline, "strategy": strategy, "limitations": limitations,
        "next_steps": ["Configure a licensed price provider to test the stock-return hypothesis on real data.",
                       "Extend the universe with EDGAR's SIC listing (needs SEC_USER_AGENT with a contact).",
                       "Add M&A event flags as a control (acquired inventory).",
                       "Re-run after the next quarterly filings; the ledger will flag it as a repeated test."],
    }

    # ---- 9. UPDATE: ledger
    progress("UPDATE: recording to the epistemic ledger")
    with SessionLocal() as s:
        inv = ledger.record(s, "investigation", {"question": question, "dataset": dataset, "dataset_version": info["version"],
                                                 "statement": question}, title=question[:300], status="RUNNING")
        ids = {}
        for h in hyps:
            sim = ledger.find_similar(s, h.statement, {"spec": {"signal": h.variables.get("signal"),
                                                                "outcome": h.variables.get("outcome")}}, kinds=("hypothesis",))
            row = ledger.record(s, "hypothesis", {**h.model_dump(), "similar_prior": sim}, title=h.statement[:300],
                                status=h.status, parent_ids=[inv.entry_id])
            ids[h.id] = row.entry_id
        exp_ids = {}
        for hid, r in results.items():
            sp = ledger.record(s, "spec", specs[hid], title=f"Spec for {ids[hid]}", status="VALIDATED", parent_ids=[ids[hid]])
            ex = ledger.record(s, "experiment", {**{k: r.get(k) for k in r if k != "validation"},
                                                 "decision": r.get("decision"), "status_reason": r.get("decision", {}).get("reasons")},
                               title=f"{hid}: {r['spec']['title'][:200]}", status=r.get("status"),
                               parent_ids=[ids[hid], sp.entry_id])
            exp_ids[hid] = ex.entry_id
        report["ledger"] = {"investigation": inv.entry_id, "hypotheses": ids, "experiments": exp_ids}
        ledger.record(s, "investigation", {**report, "statement": question}, entry_id=inv.entry_id, title=question[:300],
                      status="COMPLETE", note="final report")
    stages.append({"stage": "UPDATE", "summary": f"recorded {inv.entry_id} with {len(ids)} hypotheses, {len(exp_ids)} experiments"})
    return report
