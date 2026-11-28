# EPISTEMIC: Development Guide

AI market-intelligence and quantitative research lab. **Research and paper trading only. There is no brokerage connection and no real money.**

Status: **Milestone 1 (first vertical slice) is working end to end** on real SEC EDGAR data, plus a clearly labelled synthetic demo dataset. See [Progress](#progress) and [Limitations](#limitations).

---

## 1. Architecture (summary)

A modular monolith with a Python FastAPI backend (`backend/epistemic/`) and a Next.js/TypeScript/Tailwind/Recharts frontend (`frontend/`). Decisions and their rationale are in [ARCHITECTURE.md](ARCHITECTURE.md).

```
Question ─▶ OBSERVE ─▶ CONTEXTUALIZE ─▶ RETRIEVE ─▶ HYPOTHESIZE ─▶ FORMALIZE ─▶ TEST ─▶ FALSIFY ─▶ SIMULATE ─▶ UPDATE
            universe   point-in-time    episodes,     competing     validated     whitelisted   decision   paper      append-only
            (EDGAR)    panel            analogues,    hypotheses    ExperimentSpec methods in   rule +     backtest / hash-chained
                                        ledger        (18 fields)                  sandbox      audit      forward    ledger
```

| Module | Code |
|---|---|
| 1 Market Pulse (providers, temporal metadata) | `providers/`, `pulse/` |
| 2 Event Intelligence | `events/extract.py`, 8-K mapping in `pulse/service.py` |
| 3 Market World Model | `world/graph.py` (`edges` table with provenance labels) |
| 4 Historical Analogue Engine | `analogues/engine.py` |
| 5 Hypothesis Forge | `hypotheses/` |
| 6 Formal research engine | `research/spec.py`, `research/methods.py`, `research/executor.py`, `research/sandbox.py` |
| 7 Quant Lab lifecycle | `lab/lifecycle.py` |
| 8 Integrity audit | `audit/integrity.py` |
| 9 Strategy simulator | `sim/simulator.py` |
| 10 Epistemic Ledger | `ledger/ledger.py` |
| Vertical slice orchestrator | `research/investigate.py` |
| LLM interface + injection defences | `llm/interface.py` |
| Jobs / scheduler | `tasks/queue.py` |
| Reproducibility manifests | `provenance.py` |

## 2. Install and run

Prerequisites: Python ≥ 3.11 with the packages in `backend/requirements.txt`, and Node ≥ 20.

```bash
cd epistemic/backend
python -m pip install -r requirements.txt
cp .env.example .env          # then set SEC_USER_AGENT to "<your org or name> <contact e-mail>"
python -c "from epistemic.db import init_db; init_db(); from epistemic.pulse.service import build_synthetic_dataset as b; print(b())"
python -c "from epistemic.pulse.service import build_real_dataset as b; from epistemic.world.graph import add_seed_edges as e; print(b()); e('edgar-semis')"
python -m uvicorn epistemic.api.main:app --host 127.0.0.1 --port 8411
```

```bash
cd epistemic/frontend
npm install
npm run build && npm start      # http://localhost:3411 (dev: npm run dev)
```

The frontend proxies `/api/*` to `EPISTEMIC_API_URL` (default `http://127.0.0.1:8411`). Datasets can also be rebuilt from the Overview screen.

Tests: `cd backend && python -m pytest -q tests` (11 tests: temporal integrity, spec whitelist, ledger chain, lifecycle, injection flags, end-to-end executor, simulator).

Default storage is SQLite (`data/epistemic.db`) plus a local content-addressed object store (`data/objects/`). The Postgres/TimescaleDB/pgvector/MinIO/Redis/MLflow target is described in `docker-compose.yml` and `infra/sql/postgres_init.sql`. It has **not** been run yet because Docker was not available.

## 3. Environment variables

| Variable | Default | Purpose |
|---|---|---|
| `EPISTEMIC_DATABASE_URL` | `sqlite:///…/data/epistemic.db` | SQLAlchemy URL (Postgres in production) |
| `EPISTEMIC_OBJECT_STORE_DIR` | `data/objects` | raw provider responses, gzip, sha256-addressed |
| `SEC_USER_AGENT` | generic client string | **Set this.** SEC asks for a name and a contact e-mail. `data.sec.gov` accepts the generic string; `www.sec.gov` (filing text, SIC browse) refuses it |
| `SEC_MAX_RPS` | 5 | throttle (SEC maximum is 10/s) |
| `TIINGO_API_KEY` | – | enables licensed daily prices (free tier = personal use only) |
| `ALPHAVANTAGE_API_KEY`, `ALPHAVANTAGE_TERMS_REVIEWED` | – / 0 | both needed; terms are unreviewed |
| `FRED_API_KEY` | – | macro series (ALFRED vintages for point-in-time) |
| `EPISTEMIC_ALLOW_NETWORK` | true | false = cache-only |
| `EPISTEMIC_LLM_PROVIDER` / `_MODEL` / `_API_KEY` | none | `anthropic`, `openai` or `gemini`; none = deterministic templates |
| `EPISTEMIC_API_TOKEN` | – | if set, every API call needs `Authorization: Bearer <token>` (the UI reads it from `localStorage['epistemic.token']`) |
| `EPISTEMIC_CORS_ORIGINS` | localhost:3000 | comma-separated |
| `EPISTEMIC_SANDBOX_ISOLATED` / `_TIMEOUT_S` | true / 600 | experiments in a spawned process with CPU rlimit and timeout |
| `EPISTEMIC_SCHEDULER`, `EPISTEMIC_REFRESH_HOURS` | 0 / 24 | periodic EDGAR refresh |
| `MLFLOW_TRACKING_URI` | – | reserved; the adapter is not wired yet |

## 4. Data providers (terms checked 2026-11-27)

| Provider | Status | Used? | Notes |
|---|---|---|---|
| SEC EDGAR (submissions, XBRL companyfacts) | verified-ok | **yes** | no key; ≤10 req/s; declare a User-Agent with a contact; no commercial or redistribution limit stated |
| Tiingo | personal-use-only | only with key | free tier is "Internal Use Only"; commercial use is paid. Adapter untested (no key) |
| Alpha Vantage | unverified | off | the terms PDF could not be read automatically; a human must review |
| FRED | key-required | only with key | must display the FRED notice; third-party series can be copyrighted |
| Yahoo Finance / yfinance | prohibits-automation | **not implemented** | Yahoo ToS 2(d)(9) forbids automated collection without permission |
| FMP, Polygon, Finnhub, news RSS | unverified | not implemented | listed so the gap is visible |
| Synthetic | synthetic | yes | labelled everywhere, `is_synthetic=True`, entity names `SYN-*` |

**Consequence:** the real dataset has fundamentals but **no prices**. Price-outcome hypotheses are marked `UNTESTABLE_WITH_CURRENT_DATA`, and the simulator refuses that dataset. Every price-dependent feature runs on the synthetic dataset, labelled as such.

## 5. API endpoints (prefix `/api`)

| Method & path | Purpose |
|---|---|
| GET `/health`, `/system`, `/providers`, `/registry` | status, principles, LLM, provider terms, feature/outcome/method registries |
| GET `/datasets`; POST `/datasets/{name}/build` | list; rebuild (job) |
| GET `/jobs/{id}` | job status, progress, result |
| GET `/pulse/{dataset}` | coverage, revisions, industry series, latest filings, events |
| GET `/companies?dataset=`; GET `/companies/{key}?dataset=` | universe; fundamentals with all versions, metrics, events, prices, graph |
| GET `/companies/{key}/analogues?dataset=&method=&period_end=&k=` | historical analogues |
| POST `/analogues/evaluate` | out-of-time evaluation of the retrieval methods (job) |
| POST `/events/extract`, `/events/extract-filing` | text → cited events (sanitised) |
| GET `/graph/{key}?dataset=` | world-model neighbourhood |
| POST `/investigations` | run the vertical slice (job) |
| POST `/hypotheses/generate`; POST `/hypotheses`; PUT `/hypotheses/{id}` | generate, save, refine (new version) |
| POST `/hypotheses/{id}/critique`, `/alternatives`, `/formalize?dataset=` | forge operations |
| POST `/specs/validate`; POST `/experiments` | validate; run in sandbox (job) |
| POST `/simulations/backtest` | backtest (job) |
| POST/GET `/paper/accounts`, POST `/paper/accounts/{id}/orders`, `/process`, GET `/paper/accounts/{id}` | forward paper trading |
| GET `/ledger?kind=`, `/ledger/{id}?version=`, `/ledger/verify`; POST `/ledger/similar` | research memory |

## 6. Schema (main tables, `backend/epistemic/db.py`)

* `observations`: one row per *published version* of a value: `period_start/end`, `event_time`, `published_at`, `available_at`, `ingested_at`, `source`, `source_ref` (accession), `form`, `revision_seq`, `is_derived`, `derivation`, `is_synthetic`.
* `prices`: daily bars with `available_at` (21:00 UTC on the bar date).
* `events`: typed events with `citations` (accession + URL) and `extraction_method`.
* `entities`, `edges`: world model. `edges.provenance` ∈ verified / source-reported / model-inferred / uncertain.
* `ledger_entries`: `(entry_id, version)` unique, `content_hash`, `prev_hash` (hash chain), `parent_ids`, payload JSON.
* `datasets` (version = hash of raw artifact hashes + code), `raw_artifacts`, `jobs`, `paper_accounts`, `paper_orders`.

## 7. Modules: what is real now

* **Point-in-time rules.** `available_at` = next business day after the EDGAR filing date, at 21:00 UTC. Q4 = FY − 9M YTD, using the 9M version known at the 10-K date. Features use as-of values. Revised values are kept and shown, never used. Rows whose outcome was public by the signal date are excluded and reported (3 Synaptics quarters in the real data).
* **Tests** (whitelisted): Fama-MacBeth (NW SE), pooled OLS with quarter FE and two-way clustered SE, tercile spread with block bootstrap, within-quarter permutation, walk-forward OOS rank IC (training rows must have *observable outcomes* before the test quarter), regime split, CUSUM change-points, event study (prices), Holm and BH.
* **Robustness:** sub-periods, alternative signal, 5% winsorisation, excluding the largest firms, excluding derived Q4s, no controls, survivors-only contrast.
* **Decision rule** (`lab/lifecycle.py`): ACCEPTED requires all seven conditions, including no unresolved confounding warning. REJECTED if any falsification rule fires. Otherwise INCONCLUSIVE.
* **Simulator:** event-driven entries with trailing-window thresholds (no within-quarter look-ahead), market and limit orders at the open, slippage, fees, borrow cost, participation-capped partial fills, risk limits, delisting handling, full metrics with a bootstrap Sharpe CI. Forward paper trading fills only on bars dated after submission.

## 8. First vertical slice: current real-data result (edgar-semis @ 5bac0a91…)

Question: *“Does rising inventory relative to revenue growth predict weaker subsequent performance in semiconductor companies?”* 46 SIC-3674 filers, 1,949 usable firm-quarters, 66 quarters.

* H1 (inventory build → weaker 4Q-ahead revenue growth): **REJECTED**. The FM slope is +0.060 (NW t 2.77, Holm p 0.037), the *opposite* sign, in 8/8 robustness variants.
* H2 (anticipatory build → stronger growth): **INCONCLUSIVE**. The positive slope appears only with a `rev_growth` control (no controls: +0.014, t 0.34). The audit flags a mechanical revenue-mean-reversion link, which blocks acceptance.
* H3 (→ gross-margin compression): **INCONCLUSIVE** (slope −0.006, t −0.50).
* At the industry level, quarters with broader inventory build were followed by weaker median revenue growth (Spearman −0.57; overlapping outcomes, no p-value claimed). This is consistent with a cycle effect rather than a firm-level signal.
* The stock-return hypothesis is **untestable here** without licensed prices.

This is a research finding *with* stated limitations, not a conclusion.

## Limitations

* The universe is a hand-made seed list filtered by **current** SIC code. That is a selection and survivorship risk, flagged for human review; 15 firms that stopped filing are included.
* XBRL companyfacts begin around 2009. Tag choice follows a fixed priority list. Availability uses filing dates, not acceptance timestamps.
* No licensed price data, so no real-data return tests or strategies. Delisting returns are not modelled in the simulator.
* Earnings surprises need consensus estimates; none are available, so none are fabricated.
* The world-model supplier/commodity seed edges are labelled model-inferred/uncertain, not sourced.
* The LLM path (Anthropic/OpenAI/Gemini adapters) has not been exercised; there were no keys.
* SQLite is the dev store; the Postgres/Timescale/pgvector/MinIO/Redis/MLflow stack is specified but untested.
* The text event extractor is a regex rule set (candidates for review). News/RSS is not connected.
* The analogue embedding method is a hashed bag-of-tokens stand-in, not learned embeddings.
* Analogue-method evaluation exists (`POST /analogues/evaluate`) but is not run automatically in the investigation.

## Progress

- [x] Provider abstraction, EDGAR provider (throttled, cached, versioned), key-gated Tiingo/Alpha Vantage/FRED, synthetic generator
- [x] Point-in-time normalisation (Q4 derivation, revision versioning), panel builder, leakage exclusions
- [x] Statistical methods, spec schema + validation, sandboxed executor, lifecycle, integrity audit
- [x] Hypothesis Forge (18 fields, templates, critique, alternatives, formalise, refine), optional LLM proposals
- [x] Analogue engine (6 methods + evaluation), industry episodes
- [x] Events (8-K items, quantitative, text extraction with sanitiser), world graph
- [x] Strategy simulator (backtest) + forward paper book
- [x] Epistemic ledger (versioned, hash-chained, similarity)
- [x] FastAPI, 8 UI screens, end-to-end investigation from the UI
- [x] Backend tests (11)
- [ ] See TASKS.md for what is next
