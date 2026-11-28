# AXIA: Nifty 50 research desk (Gemini Finance)

Hackathon prototype. Research demo, not investment advice. Paper portfolios only; no broker.
Design and verified assumptions: [DESIGN.md](DESIGN.md). Code: `epistemic/backend/epistemic/nse/`; UI: `epistemic/frontend/app/` (`/` and `/nifty/*`).

## Run
```bash
cd epistemic/backend && cp .env.example .env   # add GEMINI_API_KEY to enable the Gemini juror and responder
python -m uvicorn epistemic.api.main:app --host 127.0.0.1 --port 8411
```
```bash
cd epistemic/frontend && npm install && npm run build && npx next start -p 3412   # open http://localhost:3412
```
On first use, click **re-run desk** (or `POST /api/nifty/run`). It reads the cached NSE files in `gemini-finance/data/raw/`
(not in git). To refresh the data, re-download the bhavcopy and index files (see DESIGN.md §2).

## What happens on a run
1. NSE end-of-day files → point-in-time prices (internal dates, holiday duplicates dropped, splits/bonuses back-adjusted).
2. Weekly features (momentum, reversal, risk, delivery/volume conviction) → walk-forward logistic and ridge models.
3. Jury: quant models (+ the Gemini juror in LIVE weeks) combined with skill-earned weights.
4. Empirical-Bayes sector confidence → tiers (Prescribe / Recommend / Not advised / Neutral / Insufficient evidence).
5. Paper portfolio vs NIFTYBEES with Indian delivery costs.
6. Every week hash-committed to the ledger (REPLAY / LIVE).

## Gemini endpoints (need GEMINI_API_KEY)
- `POST /api/nifty/gemini/jury`: anonymised juror for the LIVE week, then re-runs the desk.
- `POST /api/nifty/gemini/probe`: contamination probe (what Gemini remembers about past Nifty levels).
- `POST /api/nifty/ask`: function-calling responder with numeric verification (template fallback without a key).
