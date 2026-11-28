# AXIA: Gemini, Proof Before Prediction

**The Bloomberg terminal India's investors never had, reimagined as a Gemini assistant you just talk to.**

AXIA is a market assistant for India's Nifty 50. You ask in plain words. *"Hey Gemini, simulate 40% Infosys, 30% ITC and 30% SBI for next month."* AXIA runs the simulation on live NSE data, shows what news actually matters for your stocks, and explains each company in everyday language. It only gives advice where its own published track record shows it has earned that right.

> **Disclaimer:** research demo with paper portfolios only. Not investment advice. No brokerage connection, no real-money execution. Market data: NSE public end-of-day archives (source: NSE).

---

## Contents

1. [Executive summary](#1-executive-summary)
2. [The problem](#2-the-problem)
3. [What AXIA does](#3-what-axia-does)
4. [Architecture](#4-architecture)
5. [Data layer: point-in-time NSE data](#5-data-layer-point-in-time-nse-data)
6. [Models and decision layer](#6-models-and-decision-layer)
7. [Epistemic guarantees](#7-epistemic-guarantees)
8. [Gemini integration](#8-gemini-integration)
9. [Portfolio simulations](#9-portfolio-simulations)
10. [Results](#10-results)
11. [Code map](#11-code-map)
12. [API reference](#12-api-reference)
13. [Setup, tests and deployment](#13-setup-tests-and-deployment)
14. [Limitations](#14-limitations)
15. [Roadmap](#15-roadmap)
16. [Other modules in this repository](#16-other-modules-in-this-repository)

---

## 1. Executive summary

| | |
|---|---|
| **What it is** | A conversational research desk for the Nifty 50: a "Hey Gemini" command bar, card-based daily view, portfolio simulations, news triage and a narrated weekly recap |
| **Core principle** | *Gemini decides what to do; AXIA's code computes every number.* LLM output is routed to whitelisted actions and checked against computed results |
| **Machine learning** | Point-in-time data, walk-forward factor models, a jury of models with skill-earned weights, empirical-Bayes sector confidence, pre-registered tests |
| **Honest result** | Across 52 replayed weeks (2,578 calls) and a pre-registered 4-week variant, no sector has yet proven skill, so AXIA **withholds advice** instead of guessing |
| **Stack** | FastAPI + pandas/NumPy/SciPy/statsmodels/scikit-learn backend; Next.js 15 + TypeScript + Tailwind + Recharts frontend; SQLite (dev); Gemini API |
| **Tests** | 14 backend tests (temporal integrity, spec whitelist, ledger chain, injection flags, simulator, command parser) |

---

## 2. The problem

Indian retail investors face two opposite failures:

- **Information overload.** Thousands of exchange filings, regulator notices and headlines every week, with no way to tell which matter for *their* holdings.
- **Unearned confidence.** Most "AI stock picks" never publish a verifiable track record. A model that is right 50% of the time looks identical to one that is right 60% of the time until real money is lost.

AXIA addresses both: it filters for relevance, and it refuses to advise until its record is proven, publicly and verifiably.

---

## 3. What AXIA does

### User-facing features

| Screen | What you see |
|---|---|
| **Today** (`/`) | Cards: this week's verdict ("Nothing to trade this week"), the market in plain words, *Worth reading* news, *Your mix* simulation, biggest moves, sectors, the weekly note |
| **"Hey Gemini" command bar** (every page) | Type or speak. Gemini picks an action (open page, simulate, compare stocks, show news, switch horizon) and AXIA executes it |
| **1-Week Recap** (`/nifty/recap`) | A narrated 2-minute video briefing in segments, exportable as MP4, PDF and PPTX |
| **News & Mood** (`/nifty/news`) | Live NSE filings, RBI/PIB releases and market news, scored and labelled *official filing / corroborated / single-source* |
| **All 50 Stocks** (`/nifty/stocks`) and stock pages | A bottom line in plain words, company news, then the numbers behind it (collapsed) |
| **Ask AXIA** (`/nifty/ask`) | Plain-language Q&A grounded in AXIA's tools, plus a Deep Research tab |
| **Portfolio, Sectors, Past Results, Track Record** | The evidence: paper portfolio vs NIFTYBEES, sector confidence, replayed weeks, model-vs-baseline scores and integrity checks |

### Example commands

| You say | AXIA does |
|---|---|
| "Simulate 40% Infosys, 30% ITC and 30% SBI for the next month" | Range of outcomes over 4 weeks; remembers the mix |
| "What if the Nifty falls 8%?" | Estimated move for the remembered mix, stock by stock |
| "How did my portfolio do over the last 3 months?" | Backtest vs the Nifty with a chart |
| "Compare Infosys and TCS" / "Should I buy Adani Ports?" | Plain-language stock cards (honest "No call this week" when unproven) |
| "Anything in the news I should read?" | Worth-reading cards, one per company |

---

## 4. Architecture

```mermaid
flowchart LR
    subgraph Data["Data layer (point-in-time)"]
        NSE[NSE bhavcopy + index files] --> PIT[Dedup by internal date<br/>split/bonus back-adjustment<br/>verified membership]
        RSS[NSE / RBI / PIB / news feeds] --> SAN[Sanitise + injection scan<br/>company matching]
    end
    subgraph Models["Deterministic models"]
        PIT --> FEAT[Weekly features<br/>M1–M4 signals]
        FEAT --> WF[Walk-forward logistic + ridge]
        WF --> JURY[Hedge-weighted jury]
        JURY --> EB[Empirical-Bayes sector confidence]
        EB --> TIER[Cost-aware tiers]
        TIER --> PORT[Paper portfolio vs NIFTYBEES]
        PIT --> SIM[Simulations<br/>bootstrap / backtest / beta shock]
    end
    subgraph Gemini["Gemini roles"]
        CMD[Command router] --> SIM
        JUROR[Anonymised juror<br/>LIVE weeks only] --> JURY
        RESP[Responder + numeric verifier]
        NOTE[Weekly note / stock notes / recap script]
        TTS[Recap narration]
    end
    TIER --> LEDGER[(Hash-chained ledger<br/>REPLAY vs LIVE)]
    SAN --> NEWSAI[News scoring + claim extraction] --> UI
    TIER --> UI[Next.js UI: cards + command bar]
    SIM --> UI
    RESP --> UI
    NOTE --> UI
```

**Weekly cadence:** files land around 23:20–23:55 IST. The decision runs on Friday's data (Saturday morning), entries are assumed at Monday's open, and outcomes are scored after the following Friday's files land.

---

## 5. Data layer: point-in-time NSE data

Source code: `epistemic/backend/epistemic/nse/data.py`, `universe.py`

| Source | Gives | Notes |
|---|---|---|
| `sec_bhavdata_full_DDMMYYYY.csv` | OHLC, volume, delivery %, NIFTYBEES | about 680 daily files, Sep 2024 – 27 Nov 2026 |
| `ind_close_all_DDMMYYYY.csv` | Nifty 50, sector indices, India VIX, index P/E, P/B | benchmark and market context |
| `ind_nifty50list.csv` | Constituents and NSE industry | membership reconstructed point-in-time (BSE replaced WIPRO on 30 Sep 2026) |
| NSE RSS (announcements, results, insider trading), RBI, PIB, ET Markets, Google News | Live news and disclosures | **forward-only**; never used in the replay |

Problems found by verifying assumptions against real files, and how they're handled:

| Finding | Handling |
|---|---|
| NSE `PREV_CLOSE` is **not** adjusted for splits/bonuses (e.g. Kotak 5:1 split, Jan 2026) | Corporate actions are auto-detected from the **open gap** (a true ex-date opens within ~2.5% of prev close × factor; a crash does not). 10 events detected and back-adjusted, flagged for human confirmation |
| Files dated on holidays repeat the previous session | The trading date is the file's internal `DATE1`; 6,973 duplicate symbol-days are dropped |
| Bulk/block deals almost never involve Nifty 50 names | Treated as a rare-event flag only |
| An ambiguous name (BSE Ltd. vs the BSE exchange) mis-tagged news | Strict company-specific matching rules |

Every row carries `available_at` = 23:59 IST on its trade date. Features may only use rows with `available_at ≤ decision time`; this is asserted in the integrity checks.

---

## 6. Models and decision layer

Source code: `nse/features.py`, `nse/engine.py`, `nse/desk.py`

**Target.** Does a stock beat the Nifty 50 from the next session's open to the close of the next decision date? Two pre-registered horizons: **H1** (1 week) and **H4** (4 weeks, non-overlapping decisions).

**Signals** (standardised across stocks each week, winsorised):

| Juror | Features | Evidence prior |
|---|---|---|
| M1 momentum | 6-1 month return, 3-month return, 1-month vs sector, price vs 50-day average | strongest in Indian literature |
| M2 reversal | last-week return | mixed |
| M3 risk | 20-day volatility, 60-day beta, idiosyncratic volatility | low–medium |
| M4 conviction | delivery-% z-score, delivery × return, volume shock | thin, must earn its place |

**Pipeline**
1. **Walk-forward models:** L2 logistic regression (probability) and ridge regression (expected excess return), refit every week on labels already resolved, with Platt calibration on recent out-of-sample predictions only.
2. **Jury:** a logarithmic opinion pool of the main model and M1–M4, with weights updated by an exponentially weighted (Hedge) rule on each juror's Brier loss. The Gemini juror can join **only in LIVE weeks**.
3. **Sector confidence:** an empirical-Bayes beta-binomial on **cross-sectional hits** (above-median probability vs above-median outcome, so guessing the majority outcome earns nothing). Recency-weighted, and deflated by a design effect for correlated calls within a sector-week. Output: *C = P(sector hit rate > 50%)*.
4. **Tiers:** PRESCRIBE / RECOMMEND / NOT ADVISED / NEUTRAL / INSUFFICIENT EVIDENCE, gated by probability, expected return net of Indian delivery costs (~0.30% round trip), sector confidence and juror agreement.
5. **Paper portfolio:** long-only; recommended names tilted in by μ/σ² and capped at 10% per stock and 30% per sector; the rest sits in NIFTYBEES; a 2-point no-trade band.

---

## 7. Epistemic guarantees

| Guarantee | Implementation |
|---|---|
| **No look-ahead** | `available_at` on every row; training, calibration and jury updates use only labels resolved by the decision date |
| **Commit before outcome** | Each week's predictions are hash-chained into an append-only ledger before the outcome exists; re-runs are idempotent |
| **Replay ≠ live** | REPLAY (backtest) and LIVE weeks are recorded and scored separately |
| **Pre-registration** | The skill rule and the H4 variant were written and hash-committed (`PREREG-H4`) before any H4 code ran; Bonferroni α = 0.025 across the two variants |
| **Baselines always shown** | Coin flip, base rate, "winners continue", "losers rebound" |
| **LLM contamination control** | Gemini sees anonymised evidence; its replay-period calls never count; a probe measures what it remembers of past Nifty levels |
| **Numbers from code, not the model** | Command results are built by code; responder answers are checked number-by-number against tool outputs, with unverifiable sentences removed |
| **Prompt-injection defence** | Untrusted text is sanitised, scanned on raw text and wrapped as data; commands map only to a whitelist |

The full design, verified assumptions and the post-run change log are in [`gemini-finance/DESIGN.md`](gemini-finance/DESIGN.md).

---

## 8. Gemini integration

Configured in `epistemic/backend/epistemic/config.py`; every model is an environment variable.

| Role | Default model | Where | Guard |
|---|---|---|---|
| Command router ("Hey Gemini") | `gemini-3.8-flash` (`GEMINI_FAST_MODEL`) | `nse/commands.py` → `POST /api/axia/command` | Function calling over a fixed action menu; code executes |
| Voice commands | `gemini-3.8-flash` (audio input) | `POST /api/axia/voice` | Same action menu |
| Anonymised decision juror | `gemini-3.8-flash` | `nse/gemini.py` → `POST /api/nifty/gemini/jury` | No names or dates; LIVE weeks only; schema-validated; sampled for uncertainty |
| Q&A responder | `gemini-3.8-flash` | `POST /api/nifty/ask` | Tool calls only; numeric verification |
| Calibrated probabilities (on trial) | `gemini-decision-1` | `POST /api/nifty/gemini/decision` | Recorded and shown as "on trial, not yet scored" |
| Weekly note, stock notes, recap script | `gemini-3.1-pro-preview` | `/api/nifty/gemini/report`, `/api/nifty/stock/{symbol}/analyze`, `nse/recap.py` | Plain-language prompts; numbers verified against the packet |
| News scoring and claim extraction | `gemini-decision-1`, `gemini-3.8-flash`, `gemini-3.1-pro-preview` | `POST /api/nifty/news/analyze`, `/api/nifty/news/claims` | Quote-verified claims; forward-only |
| Recap narration | `gemini-3.8-flash-tts` | `nse/recap.py` | Script generated first, then voiced |
| Deep research | `deep-research-preview-04-2026` / `-max-` | `POST /api/nifty/research` | Forward-only, marked as such |
| Embeddings | `gemini-embedding-001` / `gemini-embedding-2` | `ledger/ledger.py`, `analogues/engine.py` | Cached, with an offline deterministic fallback |

Without a `GEMINI_API_KEY`, the app still works: commands fall back to a rule-based parser and answers to deterministic templates.

---

## 9. Portfolio simulations

Source code: `nse/simulate.py`, served by `POST /api/nifty/simulate` and the command bar.

| Simulation | Method |
|---|---|
| **Range of outcomes** (next N weeks) | Moving-block bootstrap (5-day blocks) of the last ~500 trading days of *joint* daily returns for the holdings and NIFTYBEES, 3,000 paths. Reports 5/25/50/75/95th percentiles, P(beat Nifty), P(loss > 5%) |
| **Backtest** (past N months) | Buy and hold from the start date (weights drift), split-adjusted closes, vs NIFTYBEES; return, excess and max drawdown |
| **Market shock** | Each holding's 250-day beta to the Nifty × the shock; per-stock and portfolio estimate |

Holdings can be weights or share quantities (valued at the last close). Common renamed tickers are mapped (ZOMATO → ETERNAL, TATAMOTORS → TMPV). Every result carries its method and a not-advice disclaimer.

---

## 10. Results

Replay results with the pre-registered rule (`gemini-finance/DESIGN.md` §14–§15b):

| Variant | Scored decisions (calls) | Jury Brier skill (90% CI) | Cross-sectional hit | Diebold-Mariano p | Skill claim (α = 0.025) |
|---|---|---|---|---|---|
| H1 · 1 week | 52 (2,578) | −0.0008 (−0.0022, +0.0006) | 49.3% | 0.317 | not met |
| H4 · 4 weeks | 13 (644) | −0.0054 (−0.0071, −0.0006) | 46.6% | 0.059 | not met |

- Neither horizon beats the base rate. At 4 weeks, the main quant model is significantly *worse* than the base rate (Brier skill −0.022, p = 0.003): relationships learned on earlier data **reversed** over the last year. This is recorded as a hypothesis for a future pre-registered test, not acted on.
- No sector reaches the confidence gate, so the LIVE desk issues **no recommendations** and the paper portfolio stays in NIFTYBEES. That is the decision rule working as designed.
- The first LIVE week (decided on 27 Nov 2026) is hash-committed and will be scored after its outcome window.

---

## 11. Code map

```text
axia/
├── epistemic/
│   ├── backend/
│   │   ├── epistemic/
│   │   │   ├── api/main.py          # FastAPI app (port 8411): all HTTP routes
│   │   │   ├── nse/                 # AXIA Nifty 50 desk
│   │   │   │   ├── universe.py      #   constituents, sector groups, point-in-time membership
│   │   │   │   ├── data.py          #   NSE file loading, dedup, corporate-action detection, integrity checks
│   │   │   │   ├── features.py      #   weekly point-in-time features and labels (H1/H4)
│   │   │   │   ├── engine.py        #   walk-forward models, jury, EB confidence, tiers, scoring, portfolio
│   │   │   │   ├── desk.py          #   orchestration, ledger commits, stored results per variant
│   │   │   │   ├── service.py       #   read-side views, plain-language layer, Gemini tool implementations
│   │   │   │   ├── simulate.py      #   bootstrap / backtest / beta-shock simulations
│   │   │   │   ├── commands.py      #   "Hey Gemini" router (function calling + rule fallback, voice)
│   │   │   │   ├── gemini.py        #   juror, responder + numeric verifier, notes, news scoring, research
│   │   │   │   ├── news.py          #   live feeds, company matching, corroboration, red-flag terms
│   │   │   │   └── recap.py         #   weekly recap script, TTS, video/PDF/PPTX rendering
│   │   │   ├── llm/interface.py     # model-agnostic LLM client, sanitiser, Decisions & Embeddings
│   │   │   ├── ledger/ledger.py     # append-only hash-chained ledger + similarity search
│   │   │   ├── research/ audit/ lab/ sim/ analogues/ ...   # EPISTEMIC research lab modules
│   │   │   └── config.py            # environment and Gemini model roles
│   │   └── tests/                   # pytest suite (14 tests)
│   ├── frontend/                    # Next.js 15 + TypeScript + Tailwind + Recharts (port 3412)
│   │   ├── app/page.tsx             #   Today (cards)
│   │   ├── app/nifty/*              #   recap, news, stocks, stock/[symbol], portfolio, ask, sectors, replay, track
│   │   └── components/              #   Shell, CommandBar, cards, charts, ui
│   ├── ARCHITECTURE.md, DEVELOPMENT.md, TASKS.md   # EPISTEMIC lab documentation
├── gemini-finance/
│   ├── DESIGN.md                    # design spec, verified assumptions, pre-registration, results log
│   └── assets/                      # submission card (560×280)
├── finance_engine/, demo.py, test_engine.py   # CreditLens prototype
└── Dockerfile, cloudbuild.yaml, scripts/       # Google Cloud deployment
```

---

## 12. API reference

All routes are under `/api`. Desk routes accept `variant=H1|H4`.

| Group | Routes |
|---|---|
| **System** | `GET /health`, `GET /system` |
| **Desk** | `POST /nifty/run`, `GET /nifty/desk`, `GET /nifty/headline`, `GET /nifty/sectors`, `GET /nifty/stock/{symbol}`, `GET /nifty/track`, `GET /nifty/portfolio`, `POST /nifty/portfolio/check` |
| **Commands & simulation** | `POST /axia/command`, `POST /axia/voice`, `POST /nifty/simulate` |
| **Gemini** | `POST /nifty/ask`, `POST /nifty/gemini/jury`, `POST /nifty/gemini/decision`, `GET\|POST /nifty/gemini/report`, `POST /nifty/gemini/probe`, `POST /nifty/stock/{symbol}/analyze`, `GET\|POST /nifty/research` |
| **News** | `GET /nifty/news`, `GET\|POST /nifty/news/analyze`, `POST /nifty/news/claims` |
| **Recap** | `GET /nifty/recap`, `POST /nifty/recap/ensure`, `GET /nifty/recap/video.mp4`, `GET /nifty/recap/slide/{idx}.png`, `GET /nifty/recap/audio/{idx}.wav`, `GET /nifty/recap/deck.pdf`, `GET /nifty/recap/deck.pptx` |
| **Ledger** | `GET /ledger`, `GET /ledger/{entry_id}`, `GET /ledger/verify`, `POST /ledger/similar` |

---

## 13. Setup, tests and deployment

**Prerequisites:** Python ≥ 3.11, Node.js ≥ 20.

```bash
# 1. Configure (repository root .env or epistemic/backend/.env)
echo "GEMINI_API_KEY=your_key" > .env

# 2. Backend (port 8411)
cd epistemic/backend
python3 -m pip install -r requirements.txt
python3 -m uvicorn epistemic.api.main:app --host 127.0.0.1 --port 8411

# 3. Frontend (port 3412)
cd epistemic/frontend
npm install && npm run build && npx next start -p 3412
```

Open http://localhost:3412. The frontend proxies `/api/*` to `EPISTEMIC_API_URL` (default `http://127.0.0.1:8411`). The NSE data cache lives in `gemini-finance/data/raw/` (not in git). Click **re-run desk**, or call `POST /api/nifty/run`, to rebuild results.

**Model overrides:** `GEMINI_MODEL`, `GEMINI_PRO_MODEL`, `GEMINI_FAST_MODEL`, `GEMINI_DECISION_MODEL`, `GEMINI_TTS_MODEL`, `GEMINI_RESEARCH_MODEL`, `GEMINI_RESEARCH_MAX_MODEL`, `GEMINI_EMBEDDING_MODEL`, `GEMINI_EMBEDDING_TEXT_MODEL`.

**Tests**

```bash
cd epistemic/backend && python3 -m pytest -q tests        # 14 tests
cd epistemic/frontend && npm run typecheck && npm run build
python3 -m unittest test_engine.py                         # CreditLens
```

**Deployment (Google Cloud).** A single container serves both the Next.js frontend and the FastAPI backend (`Dockerfile`, port 8080, started by `scripts/start_container.sh`). `cloudbuild.yaml` builds the image. `scripts/deploy_gcp.sh` deploys to Cloud Run (default region `asia-south1`), and `scripts/deploy_gcp_vm.sh` deploys to a Compute Engine VM. The Gemini key is read from the environment or `.env` and never echoed.

---

## 14. Limitations

- **No proven predictive skill yet** on weekly or 4-weekly Nifty 50 moves; the desk correctly withholds advice.
- Nifty 50 stocks are the most heavily analysed in India, the hardest place to find an edge.
- Price returns only (dividends not included); corporate actions are auto-detected and still need human confirmation.
- News is forward-only, so news-based signals have no history yet. Politicians' personal trades are not disclosed in India.
- Simulations assume the coming weeks resemble the last ~2 years; they show ranges, not forecasts.
- SQLite for development; the Postgres/TimescaleDB stack is specified but not deployed.
- Commercial use would need an NSE data licence and SEBI Research Analyst registration.

---

## 15. Roadmap

Three-month MVP:

1. **Gemini as a data manufacturer, not a narrator.** Read thousands of filings and earnings-call transcripts into datasets no one maintains:
   - a management-accountability ledger (guidance vs delivery);
   - quiet red flags (auditor notes, promoter pledges, related-party transactions);
   - base rates for every corporate event type.
2. **Nifty 500 and mid-caps**, where unread information lives and analyst coverage is thin.
3. **Real portfolios:** import holdings from a CAS statement or broker screenshot with Gemini's multimodal reading, with privacy-first handling.
4. **Live track record:** score each committed LIVE week publicly; Gemini models graduate from "on trial" only on evidence.
5. **WhatsApp weekly digest and red-flag alerts.**

---

## 16. Other modules in this repository

- **EPISTEMIC research lab** (`epistemic/backend/epistemic/`): the general research platform AXIA is built on. It runs a full `OBSERVE → … → UPDATE` workflow over SEC EDGAR XBRL filings and a labelled synthetic dataset, with sandboxed whitelisted experiment specs, integrity audits, a hypothesis forge and a strategy simulator. See `epistemic/DEVELOPMENT.md` and `epistemic/ARCHITECTURE.md`.
- **CreditLens** (`finance_engine/`, `demo.py`, `test_engine.py`): a deterministic Indian MSME underwriting rubric with GSTIN/PAN/IFSC validation, GST checks, balance-break detection and EMI maths.

---

*Research demo. Paper portfolios only. Not investment advice. Data source: NSE.*
