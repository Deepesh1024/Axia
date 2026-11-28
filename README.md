# AXIA

**AI-assisted Quantitative Research Lab & Nifty 50 Research Desk** — built on the **EPISTEMIC** point-in-time research architecture with multi-role **Gemini** integration.

> **Disclaimer:** Research demo and paper portfolios only. Not investment advice. No brokerage connection and no real-money execution. Market data source: NSE public archives.

---

## Overview

This repository combines three tightly scoped modules:

1. **AXIA · Nifty 50 Research Desk (`epistemic/backend/epistemic/nse/`, `epistemic/frontend/app/`, `gemini-finance/`)**
   - Evaluates Nifty 50 equities weekly on point-in-time NSE end-of-day data (session dates from internal `DATE1`, holiday duplicates dropped, splits/bonuses back-adjusted from open-gap detection, and verified index membership).
   - Combines walk-forward L2 logistic/ridge models and deterministic signal jurors (`M1_momentum`, `M2_reversal`, `M3_risk`, `M4_conviction`) with Empirical-Bayes sector confidence, cost-aware tiering (`PRESCRIBE`, `RECOMMEND`, `NEUTRAL`, `NOT_ADVISED`, `INSUFFICIENT_EVIDENCE`), a NIFTYBEES-benchmarked paper portfolio, and a hash-chained prediction ledger (`REPLAY` vs `LIVE`).
2. **EPISTEMIC · Quantitative Research Lab (`epistemic/backend/epistemic/`)**
   - End-to-end research pipeline (`OBSERVE → CONTEXTUALIZE → RETRIEVE → HYPOTHESIZE → FORMALIZE → TEST → FALSIFY → SIMULATE → UPDATE`) over SEC EDGAR XBRL filings (`edgar-semis`) and a labelled synthetic generator (`synthetic-semis-v1`).
   - Enforces strict temporal integrity (`available_at`), sandboxed whitelisted statistical specs, integrity audits, and an append-only hash-chained research ledger.
3. **CreditLens Prototype (`finance_engine/`, `demo.py`, `test_engine.py`)**
   - Deterministic Indian MSME underwriting rubric and validation utilities (GSTIN, PAN, IFSC, GST slab/split checks, balance-break detection, EMI math).

---

## Gemini Model Placement

AXIA separates deterministic computation from LLM/agent reasoning and assigns each Gemini model to a specific role configured in `epistemic/backend/epistemic/config.py`:

| Category | Model Endpoint | Role in AXIA / EPISTEMIC |
|---|---|---|
| **Primary LLM** | `gemini-3.8-flash` | Anonymised Nifty 50 decision juror (`POST /api/nifty/gemini/jury`), tool-calling Q&A responder with post-generation numeric verification (`POST /api/nifty/ask`), contamination probe (`POST /api/nifty/gemini/probe`), and Hypothesis Forge proposals |
| **Pro LLM** | `gemini-3.1-pro-preview` | Weekly verified research note synthesis (`POST /api/nifty/gemini/report`) |
| **Fast-Lite LLM** | `gemini-3.5-flash-lite` | Quote-verified atomic claim extraction from sanitised live news feeds (`POST /api/nifty/news/claims`) |
| **Decision Model** | `gemini-decision-1` | Zero-output-token calibrated probabilistic scoring (`outperform`, `stance`, `red_flag`) via the Decisions API (`POST /api/nifty/gemini/decision`) |
| **Research Agent** | `deep-research-preview-04-2026` / `deep-research-max-preview-04-2026` | Asynchronous multi-step web research via the Interactions API (`POST /api/nifty/research`), strictly marked forward-only |
| **Embeddings** | `gemini-embedding-2` & `gemini-embedding-001` | Semantic similarity in the Research Memory ledger (`find_similar`) and historical state analogue retrieval (`analogues/engine.py`), sha256-cached with offline deterministic fallback |

---

## Repository Structure

```text
axia/
├── epistemic/
│   ├── backend/
│   │   ├── epistemic/
│   │   │   ├── api/main.py          # FastAPI application (port 8411)
│   │   │   ├── nse/                 # Nifty 50 data, features, engine, desk, news, gemini
│   │   │   ├── llm/interface.py     # LLM, Decisions API, and Embeddings client
│   │   │   ├── research/            # Experiment spec, executor, sandbox, methods
│   │   │   ├── ledger/              # Append-only hash-chained memory + semantic similarity
│   │   │   ├── analogues/           # Historical state retrieval
│   │   │   └── config.py            # Environment & model-role configuration
│   │   ├── tests/                   # Backend pytest suite
│   │   └── requirements.txt
│   ├── frontend/                    # Next.js 15 + Tailwind + Recharts terminal UI (port 3412)
│   ├── ARCHITECTURE.md
│   └── DEVELOPMENT.md
├── gemini-finance/
│   └── DESIGN.md                    # Full Nifty 50 desk design spec, pre-registrations, and replay log
├── finance_engine/                  # CreditLens deterministic MSME underwriting utilities
├── demo.py                          # CreditLens synthetic demo script
└── test_engine.py                   # CreditLens unit tests
```

---

## Setup & Running Locally

### Prerequisites
- Python ≥ 3.11
- Node.js ≥ 20

### 1. Environment Variables
Create a `.env` file at the repository root (or in `epistemic/backend/.env`, see `epistemic/backend/.env.example`):

```env
GEMINI_API_KEY=your_api_key_here
```

Optional overrides:
- `GEMINI_MODEL` (default `gemini-3.8-flash`)
- `GEMINI_PRO_MODEL` (default `gemini-3.1-pro-preview`)
- `GEMINI_FAST_MODEL` (default `gemini-3.5-flash-lite`)
- `GEMINI_DECISION_MODEL` (default `gemini-decision-1`)
- `GEMINI_RESEARCH_MODEL` (default `deep-research-preview-04-2026`)
- `GEMINI_RESEARCH_MAX_MODEL` (default `deep-research-max-preview-04-2026`)
- `GEMINI_EMBEDDING_MODEL` (default `gemini-embedding-2`)
- `GEMINI_EMBEDDING_TEXT_MODEL` (default `gemini-embedding-001`)

### 2. Install & Run Backend (Port `8411`)

```bash
cd epistemic/backend
python3 -m pip install -r requirements.txt
python3 -m uvicorn epistemic.api.main:app --host 127.0.0.1 --port 8411
```

### 3. Install & Run Frontend (Port `3412`)

```bash
cd epistemic/frontend
npm install
npm run build
npx next start -p 3412
```

Open **http://localhost:3412** in your browser. The frontend proxies `/api/*` requests to `EPISTEMIC_API_URL` (default `http://127.0.0.1:8411`).

---

## Running Tests

```bash
# Backend tests (12 tests, offline-enforced)
cd epistemic/backend && python3 -m pytest -q tests

# Frontend typecheck & production build
cd epistemic/frontend && npm run typecheck && npm run build

# CreditLens engine tests
python3 -m unittest test_engine.py
```

---

## Key API Endpoints (`/api`)

- `GET /api/health`, `GET /api/system` — Health status, principles, and active Gemini model stack
- `POST /api/nifty/run?variant=H1|H4` — Run the walk-forward Nifty 50 desk and hash-commit predictions
- `GET /api/nifty/desk`, `GET /api/nifty/headline`, `GET /api/nifty/sectors`, `GET /api/nifty/track`, `GET /api/nifty/portfolio`
- `POST /api/nifty/gemini/jury`, `POST /api/nifty/gemini/decision`, `GET|POST /api/nifty/gemini/report`, `POST /api/nifty/gemini/probe`
- `POST /api/nifty/ask`, `GET /api/nifty/news`, `POST /api/nifty/news/claims`, `GET|POST /api/nifty/research`
- `GET /api/ledger`, `GET /api/ledger/verify`, `POST /api/ledger/similar`

---

## Empirical Discipline & Current Replay Status

- **Pre-registered skill bar:** Requires 52-week Brier skill > 0 (90% block-bootstrap CI excluding 0) and Diebold-Mariano `p < 0.025` (Bonferroni across `H1` 1-week and `H4` 4-week variants).
- **Honest reporting:** In the 52-week `H1` and 13-decision `H4` replays (`gemini-finance/DESIGN.md` §14–§15b), neither variant beats the base-rate baseline, so no sector passes the trust gate and the LIVE desk withholds recommendations (`INSUFFICIENT_EVIDENCE`), keeping the model portfolio in `NIFTYBEES`.
- **Look-ahead protection:** Gemini jurors, Decisions API, news feeds, and Deep Research outputs are strictly restricted to `LIVE` / forward-only use and are never mixed into historical replay scoring.
