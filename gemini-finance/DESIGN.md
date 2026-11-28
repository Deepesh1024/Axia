# Gemini Finance: NSE Nifty 50 Research Desk. Design v0.1

Status: design **approved** (v0.2, data assumptions verified; see §12). No product code yet. Date: 2026-11-28.
Scope: hackathon MVP (non-commercial research demo, not investment advice). NSE, Nifty 50 only.

---

## 0. One-paragraph summary

Each Friday after the close, deterministic **financial models** score every Nifty 50 stock. A **decision model** turns those scores into a calibrated probability that the stock beats the Nifty 50 over the next week, plus an expected excess return. A **track-record model** measures, per sector, whether these calls have actually been right, and expresses that as a probability that the system has skill in that sector. A **tiering rule** combines the stock's probability, the expected return net of Indian trading costs, and the sector's proven skill into *Prescribe / Recommend / Not advised / Insufficient evidence*. A **paper portfolio** follows the tiers. **Gemini** plays two roles. (1) A **decision juror**: it reads the same evidence, anonymised, and returns its own probability with cited reasons. It is scored like every other model and earns influence only through its track record (§6b). (2) The **final responder**: it explains and answers questions through function calls. Gemini never *computes* a number. Its own probability is its judgement, and every other number it shows comes from code. Every weekly prediction is hash-chained into a ledger *before* its outcome exists. Replayed history and live predictions are kept strictly apart.

---

## 1. What we predict (the target)

| Choice | Decision | Why |
|---|---|---|
| Event | Stock **outperforms the Nifty 50** over the next week | Beating the index is the useful question. Raw "up/down" lets a market-wide rally make every buy call look right |
| Window | Open of the first trading day after the Friday decision → close of the 5th trading day | The decision uses Friday's end-of-day data, so you cannot trade at Friday's close. The next open is the earliest honest entry |
| Outputs | `p` = P(outperform), calibrated; `mu` = expected excess return; `sigma` = its uncertainty | The probability drives tiers; the magnitude has to clear trading costs |
| Benchmark price | Nifty 50 index open/close (NSE index file) | Official, free, daily |
| Returns | Price returns adjusted for splits and bonuses using our own corporate-action table (§12). Dividends are ignored in v1 and ex-dividend weeks flagged | **Verified: NSE's `PREV_CLOSE` is NOT adjusted** (Kotak 5:1 split, Jan 2026; Trent ×2/3, Jun 2026). Adjustment is our job |

The weekly horizon is the user's design. Its consequence: four scored weeks are four independent, non-overlapping tests, which is cleaner than overlapping monthly calls.

---

## 2. Data layer (point-in-time)

All data comes from NSE public download files, stored raw with a sha256 hash and timestamped (EPISTEMIC's Market Pulse pattern). Reachability was checked on 2026-11-28.

| Source (NSE archives) | Gives us | Available at (conservative) | Replayable? |
|---|---|---|---|
| `ind_nifty50list.csv` + one known change | Constituents, NSE industry, ISIN | snapshot | **Point-in-time reconstructed**: Wipro until 29 Sep 2026, BSE from 30 Sep 2026; Feb 2026 review had no change |
| `sec_bhavdata_full_DDMMYYYY.csv` | OHLC, volume, trades, turnover, **delivery qty and %**, NIFTYBEES | trade date 23:59 IST (file last modified 23:55 IST) | Yes, back to at least Nov 2024. **Trading date = internal `DATE1`**, not the filename (holiday files repeat the previous day) |
| `ind_close_all_DDMMYYYY.csv` | Nifty 50, **sector indices**, **India VIX**, index P/E, P/B, dividend yield | trade date 23:59 IST (last modified 23:20 IST) | Yes |
| `bulk.csv`, `block.csv` | Large deals with **named counterparties** | trade date 18:15 IST | Current day only. Historical API requires a browser session, so it is **not used**. Forward-only, or the user downloads the CSV manually from NSE's page |
| FII/DII provisional flows | Market-wide institutional flows | evening | API behind bot protection. Context only (see §3 evidence) |
| SEBI PIT insider disclosures | Insider buys and sells | per filing | Behind bot protection. **v2** (strongest literature support, hardest access) |
| News, announcements, politics | Text events | per item | **Forward-only** (see §6, look-ahead) |
| Event calendar | RBI policy dates, Union Budget, results dates | known in advance | Yes. Scheduled dates are legitimately known beforehand |

**Terms.** NSE's website terms forbid aggregating or copying content *unless it is available for download*. The archive files are downloads. Redistribution or commercial display falls under NSE Data & Analytics licensing. Attribute "Source: NSE". This is fine for a non-commercial demo; a commercial product needs a data licence. Separately, NSE's *research-oriented* data is restricted to accredited institutions; we do not use it.

**Trading calendar** = the unique internal `DATE1` values across bhavcopy files (see §12: holiday files repeat the previous day).

### 2b. News, disclosure and politics sources (reachability verified 2026-11-28)

Sources are ranked by **reliability tier**, which is stored on every item and used in claim corroboration (§5b).

| Tier | Source | What it gives | Access | Terms / use |
|---|---|---|---|---|
| T1 official filing | NSE RSS `Online_announcements.xml` | Company announcements (results, board meetings, M&A, orders) with PDF links | RSS, works | Exchange publication; link + extract, attribute NSE |
| T1 official filing | NSE RSS `Financial_Results.xml` | Results filings | RSS, works | same |
| T1 official filing | NSE RSS `Insider_Trading.xml` | **SEBI PIT insider/promoter trades**: the real large-cap "big player" feed | RSS, works (forward-only) | same |
| T1 regulator | RBI press releases RSS | Policy, bank actions, licences (banking/NBFC sector events) | RSS, works | Government publication |
| T1 government | PIB RSS | Government/cabinet decisions, ministries (the "politics" feed: policy, PLI, tariffs, PSU decisions) | RSS, works | Government publication |
| T1 regulator | SEBI | Orders and circulars | `sebirss.xml` **did not respond**; retry or use its website listing | Government publication |
| T2 major publisher | Economic Times Markets RSS (and similar Mint / Business Standard feeds) | Market news headlines + summaries | RSS, works | Personal/non-commercial feed use typical: **headline + link + Gemini-extracted facts only**, never full text |
| T3 aggregator | Google News RSS (per-company query, `hl=en-IN`) | Broad headline coverage across outlets | RSS, works | Feed use; link out; no republishing |
| T3 event database | GDELT DOC 2.0 API | Global and political event mentions, tone, India filter | Works but rate-limited (**1 request / 5 s**) | Open data with attribution |

What is **not** available, stated honestly:
- India has no US-style disclosure of politicians' stock trades. MP and MLA assets appear only in election affidavits, which are sporadic.
- So "big personalities" here means promoters and insiders (PIT feed), institutions (bulk/block deals, mutual-fund monthly portfolios in v2) and policymakers (RBI/PIB announcements as events), not politicians' personal trades.

Text handling (all sources): sanitise and scan raw text for injection attempts → Gemini extracts **atomic claims with exact quotes** → each claim gets `published_at` and `available_at` from the feed timestamp → claims are matched across independent sources (§5b). All news is **forward-only**. There is no point-in-time historical archive we can trust for the replay.

---

## 3. Financial models (deterministic, competing hypotheses)

Each signal is a hypothesis with its own track record, and evidence decides the weights (EPISTEMIC Forge principle). All signals are computed as of the Friday close, standardised across stocks each week, and winsorised at 2/98%.

| ID | Model | Signal(s) | Prior evidence (India) | Prior strength |
|---|---|---|---|---|
| M1 | Medium-term momentum | 12-1 month return; 3-month return; return relative to sector index | Strong: momentum profits documented across 1995–2013 samples, surviving size, value and liquidity controls | Medium-high |
| M2 | Short-term reversal | last-week return (expected negative) | Mixed. Daily reversal strongest; weekly India-specific evidence thin; partly bid-ask/liquidity | Low |
| M3 | Low volatility / risk | 20-day realised vol, idiosyncratic vol, 60-day beta | NSE runs a low-volatility index; weekly-horizon evidence not established | Low-medium |
| M4 | Conviction flow | delivery % z-score vs the stock's own 60-day history; delivery-z × weekly return | **Thin**: practitioner lore, one Granger-style banking study. Must earn its place | Low |
| M5 | Big-player flow | net bulk/block **buy** value (5-day) by counterparty class | Buys carry permanent price impact; sells revert. **But on 27 Nov 2026, 0 of 126 bulk/block deals were Nifty 50 names** (a bulk deal = ≥ 0.5% of shares, huge for large caps). Demoted to a **rare-event flag**, forward-only. Better large-cap "big player" sources for v2: SEBI PIT insider/promoter disclosures, monthly mutual-fund portfolio disclosures, quarterly shareholding patterns | Medium evidence, low coverage |
| M6 | Market regime (context, not a stock signal) | Nifty vs 200-day average; India VIX; FII/DII net flow | FII/DII flows show weak next-day predictive power | Context only |
| B0–B3 | **Baselines** | coin flip; sector base rate; "last week's winners continue"; "last week's losers rebound" | – | Must be beaten |

Design rules:
- No feature may use data with `available_at > decision_time`. This is an automated assertion, inherited from EPISTEMIC.
- A model that cannot be replayed historically (news, insider data via API) starts with **zero earned confidence** and gains it only from live, forward predictions.

---

## 4. Decision model (probabilities)

**Primary:** L2-regularised logistic regression on the standardised signals plus sector dummies. It is pooled across stocks and refit weekly in strict walk-forward fashion. For week *t* it trains only on weeks whose outcomes were known at decision time *t*, over a rolling 104-week window.
- Why logistic: about 50 stocks × 104 weeks ≈ 5,200 rows is small. Coefficients are interpretable (Gemini can say "momentum contributed +0.12 logit"), and it calibrates well.
- Calibration: Platt scaling fitted on the most recent 26 weeks of out-of-sample predictions, checked with a reliability diagram.
- Magnitude head: ridge regression on the same features → `mu`; `sigma` from residual dispersion of recent walk-forward errors.

**Challenger:** gradient boosting (e.g. LightGBM). It is promoted *only* if it beats the logistic model on walk-forward Brier score with a Diebold-Mariano test (HAC variance) at p < 0.05. It is never promoted on in-sample fit.

**Ensemble view:** M1–M5 are also scored individually, so the UI can show which models agree. Agreement count is a tiering input (§7).

---

## 5. Track-record ("confidence") model: the user's core idea made rigorous

Goal: a per-sector number meaning "how much should we trust this system's calls in banking right now?"

1. **Unit of evidence:** a scored call (stock, week): hit = 1 if `p > 0.5` matched the outcome.
2. **Correlation correction:** calls in the same sector-week move together, so 12 bank calls in one week are not 12 independent pieces of evidence. Effective count: `n_eff = n / (1 + (m−1)·ρ)`, where `m` = average calls per sector-week and `ρ` = within-sector-week correlation of hits (estimated, floored at 0).
3. **Empirical-Bayes beta-binomial shrinkage:** prior `Beta(κ·p̄, κ·(1−p̄))`, where `p̄` = pooled hit rate across sectors and `κ` is fitted by marginal likelihood (fallback κ = 20). Posterior = `Beta(α0 + hits_eff, β0 + misses_eff)`. Small sectors (insurance ≈ 2 stocks) are pulled toward the pooled rate instead of showing a lucky 7/8.
4. **Recency:** observations are weighted with a half-life of 13 weeks, so the score reflects the current regime without being dominated by 4 weeks of noise.
5. **The confidence score:** `C_s = P(sector hit rate > 0.5 | data) = 1 − BetaCDF(0.5; α, β)`. A real probability with a stated method (principle F).
6. **Shown alongside:**
   - posterior mean hit rate with a 90% credible interval;
   - Brier skill score against the sector base rate;
   - the raw last-4-week record (the headline story);
   - "insufficient evidence" when the 90% interval is wider than ±10 points.

Sector groups, fixed from the live constituent file (27 Nov 2026):

| Group | Members | n |
|---|---|---|
| Banking | HDFCBANK, ICICIBANK, SBIN, KOTAKBANK, AXISBANK | 5 |
| Financial Services | BAJFINANCE, BAJAJFINSV, SHRIRAMFIN, JIOFIN, BSE (WIPRO's slot before 30 Sep 2026) | 5 |
| Insurance | HDFCLIFE, SBILIFE | 2 |
| Energy | RELIANCE, ONGC, COALINDIA, NTPC, POWERGRID | 5 |
| Logistics & Transport | ADANIPORTS, INDIGO | 2 |
| Other groups | NSE industry labels as given (IT 4, FMCG 4, Auto 5, Healthcare 5, Metals 4, …) | 31 |

Insurance and Logistics have only 2 names each, so empirical-Bayes shrinkage matters most there; their rows are shown but stay gated until their intervals tighten.

---

## 6. LLM layer: Gemini as final responder (never a calculator)

| Role | Input | Output | Guard |
|---|---|---|---|
| Explainer | "Decision packet" JSON: features, contributions, `p`, `mu`, tier, `C_s` and interval, baselines, red flags, cited events | Structured JSON: summary, reasons (each citing a packet field), risks, "what would change this call", disclaimer | **Number verifier:** every number in the output must match a packet value after unit/rounding normalisation. Otherwise regenerate once, then strip. Follows the post-generation numeric verification pattern in the literature (VeriFin, FinGround) |
| Q&A agent | User question | Answer | Function calling only: `get_stock_packet`, `get_sector_confidence`, `get_track_record`, `get_portfolio`, `compare_models`. No free-form numbers |
| News reader (live only) | Sanitised headline or announcement text | Cited structured events (type, direction, quote) | Injection scan on raw text; untrusted-data delimiters; company-name masking when scoring tone (reduces the "distraction" effect Glasserman & Lin found); forward-only |
| Deep report | Week packet across all sectors | Weekly research note | Same verifier |

**Look-ahead rule.** LLMs have been shown to carry look-ahead bias in return prediction. Google does not publish a training cutoff for `gemini-3.8-flash` (last updated Sep 2026), so we must assume Gemini may "know" most of the replay year. Gemini's replay decisions are therefore **diagnostic only**: they are never counted in its track record. Its creditable record starts with LIVE weeks. Replay explanations are labelled "retrospective narration".

**Model choice (verified 2026-11-28 on aistudio.google.com/docs/models):** `gemini-3.8-flash` (stable; function calling and structured output supported) for the responder and Q&A; `gemini-3.1-pro-preview` (preview) for weekly reports. Avoid `gemini-2.5-*`, which is deprecated and re-routed from 1 Dec 2026. The model code is a config value, so it can be swapped without code changes.

**Known issue:** structured output combined with Search grounding can return empty grounding citations on Gemini 3 Flash. Use two steps: a grounded free-text call that keeps the citations, then a structuring call.

---

## 6b. Gemini as a decision juror, and how the jury is combined (the epistemic core)

The question is not "is Gemini right?" but "how much should Gemini's judgement count, and how do we know?" Gemini is treated as **one more forecaster on a jury** whose weight is earned, never assumed.

**Juror input: the anonymised evidence packet.** For each stock-week, Gemini receives:
- "Stock A, sector Banking";
- the signal values and their history percentiles;
- sector and market regime;
- cited claims from the past week (T1–T3, with tiers and corroboration status).

It does **not** receive the company name, ticker or calendar dates. This reduces the "distraction" bias Glasserman & Lin measured and blocks the most direct memorisation route.

**Juror output** (structured output, `gemini-3.8-flash`, temperature 0.2), schema-validated:
`{p_outperform, stance, key_evidence_ids[], counter_evidence_ids[], red_flags[{claim_id, type}], what_would_change_my_mind}`
- `p_outperform` must be in [0.05, 0.95].
- Every evidence id must exist in the packet. Otherwise the output is rejected and retried once, then the juror abstains (recorded).
- **Uncertainty method:** 5 independent samples. The juror's `p` is their mean and its "internal disagreement" is their standard deviation. A high standard deviation means low weight that week (documented method; no self-reported confidence).

**Two diagnostic jurors:**
- **Named juror**: the same prompt *with* company name and dates, run on replay weeks only.
- **Contamination probe**: ask Gemini for month-end Nifty 50 closes and a few large-cap facts month by month. Where accuracy collapses marks its *effective* knowledge horizon.

If the named juror beats the anonymised juror on replay weeks, that gap is **measured look-ahead**, and it is shown on the Track Record screen. It is a strong, honest demo point.

**Combining the jury** (quant models M1–M5, the logistic decision model, the anonymised Gemini juror):
- **Logarithmic opinion pool:** `logit(p*) = Σ w_k · logit(p_k)`.
- **Weights from proven skill:** weights are updated weekly with an exponentially weighted forecaster (Hedge) on each juror's Brier loss, learning rate set in pre-registration.
- **New jurors start small:** Gemini starts at weight 0.1, and its weight can grow only from scored LIVE weeks.
- Each juror also has its own empirical-Bayes sector confidence (§5), so Gemini may earn trust in Banking (news-driven) but not in Metals (commodity-driven).

**Disagreement is information:**
- If the quant model and the Gemini juror are on opposite sides of 0.5 by more than 0.15 each, the stock is marked **CONTESTED**: it can't be PRESCRIBE and both arguments are shown.
- **Red-flag veto:** a Gemini `red_flag` citing a T1 source (e.g. regulator action, auditor resignation, fraud allegation in an exchange filing) blocks PRESCRIBE/RECOMMEND for that week. Every veto is logged and later scored (did vetoed stocks underperform?).

**Claim corroboration (evidence quality, §2b):**
- each extracted claim is labelled *single-source*, *corroborated* (≥ 2 independent outlets or 1 T1 source), *contradicted*, or *officially confirmed* (T1);
- only corroborated or official claims can trigger a veto;
- single-source claims are shown as "unverified".

---

## 7. Tiering rule (decision layer)

Costs: India delivery round trip ≈ 0.20% STT (0.1% each side) + 0.015% stamp duty + exchange/SEBI fees + 18% GST on fees + ~0.05% assumed slippage ⇒ **c ≈ 0.30% per round trip**. Weekly full turnover would cost ~15%/year, so trading must clear costs.

| Tier | Rule (all must hold) |
|---|---|
| **PRESCRIBE** | `p* ≥ 0.60` (the jury probability, §6b), `mu > 2c`, `C_s ≥ 0.90`, ≥ 3 of M1–M5 agree in sign, not CONTESTED, no red flag (T1 veto, results inside the window, liquidity, ex-dividend) |
| **RECOMMEND** | `p ≥ 0.55`, `mu > c`, `C_s ≥ 0.75` |
| **NOT ADVISED** | `p ≤ 0.45` and `C_s ≥ 0.75`. Means "don't buy / consider reducing". Retail cash-market shorting is not part of the product |
| **INSUFFICIENT EVIDENCE** | `C_s < 0.75`, however strong `p` is. The honest gate |
| NEUTRAL | otherwise |

Thresholds are hyperparameters. They are chosen on the **first half** of the replay history and frozen (pre-registered, dated, hash-committed) **before** the evaluation weeks are scored. The 4 headline weeks are never used for tuning.

---

## 8. Paper portfolio ("maintaining their portfolio")

- **Model portfolio:** long-only. Benchmark holdings sit in **NIFTYBEES** (the Nifty 50 ETF, priced in the same bhavcopy), so the portfolio = index + active tilts.
- **Active names:** PRESCRIBE/RECOMMEND. Weight ∝ `mu / sigma²`, capped at 10% per stock and 30% per sector. If fewer than 6 names qualify, more stays in NIFTYBEES.
- **No-trade band:** trade only if the target weight changes by > 2 percentage points or the tier changes, so costs don't eat the edge.
- **User portfolio (paper):** the user enters holdings. Each holding gets its tier and a hold / trim / add *research signal* with the packet explanation. No real orders, no broker (EPISTEMIC principle H).
- **Metrics:** after-cost excess return vs Nifty 50, information ratio, max drawdown, turnover, cost drag, and hit rate of picks, all with block-bootstrap intervals.

---

## 9. Epistemic guarantees

1. **Commit before outcome.** Each week's predictions are hash-chained into the ledger before the outcome window opens. The weekly root hash can be published, so anyone can later check the record wasn't edited.
2. **Replay ≠ live.** Replayed weeks are labelled REPLAY (a backtest). Live weeks are labelled LIVE. The two are scored and displayed separately and never blended.
3. **Pre-registered success criteria** (written before the replay runs): claim skill only if 52-week Brier skill > 0, its 90% bootstrap interval excludes 0, and Diebold-Mariano vs the base-rate baseline gives p < 0.05. Otherwise the desk says "no demonstrated skill". That is a valid, displayed result.
4. **Look-ahead assertions** on every feature and training label (automated, as in EPISTEMIC's audit).
5. **Multiple-testing log:** every model, feature and threshold variant tried is recorded, and the count is shown next to results.
6. **Baselines are always on screen.**
7. **Known biases are stated:** current constituents replayed (survivorship); dividends ignored; corporate-action adjustment assumed; bulk/block history possibly forward-only.

**Realistic expectation:** weekly large-cap prediction is hard. Plausible honest outcomes are hit rates around 51–54% and rank correlations around 0.02–0.05. Showing that clearly, with intervals, is more credible to judges than a high number.

---

## 10. Architecture and stack (reuses EPISTEMIC)

```
NSE archives ──▶ Ingest (daily 20:30 IST) ──▶ Point-in-time store (raw + hash, available_at)
                                                   │
                         Friday 21:00 IST ─────────▼
   Features (M1–M6) ─▶ Decision model (logit + ridge, walk-forward, calibrated)
           │                     │
           │                     ▼
           │        Track record (EB beta-binomial per sector) ─▶ Tiering rule ─▶ Paper portfolio
           │                     │                                     │
           ▼                     ▼                                     ▼
      Ledger: hash-chained weekly commitment (REPLAY | LIVE) ◀── scoring after next Friday close
                                 │
                                 ▼
          Gemini responder (function calls over packets) ─▶ number verifier ─▶ UI
```

- **Backend:** FastAPI modular monolith (EPISTEMIC). New packages: `providers/nse.py`, `nse/features.py`, `nse/models.py`, `nse/confidence.py`, `nse/decision.py`, `nse/replay.py`, `nse/portfolio.py`, `llm/gemini_responder.py` (tools + verifier).
- **Reused as is:** ledger, jobs, provenance manifests, sandbox, sanitiser, structured logging.
- **Storage:** SQLite now, Postgres/Timescale later (schema unchanged). numpy/pandas/statsmodels/scikit-learn.
- **Frontend:** Next.js terminal UI. New screens:
  - **Desk** — this week's tiers;
  - **Sectors** — confidence board with intervals;
  - **Replay** — the 4-week story plus the 52-week record;
  - **Portfolio** — model and user paper portfolios;
  - **Stock**;
  - **Ask Gemini**;
  - **Track record** — LIVE vs REPLAY.
- **Cadence:** daily ingest after 00:30 IST (files land ~23:20–23:55 IST); weekly decision Saturday morning using Friday's files; scoring after the following Friday's files land. Entry is still Monday's open, so nothing is lost.

---

## 11. Demo narrative (for the submission)

1. "One month ago" — decisions on Fri 30 Oct, 6 Nov, 13 Nov and 20 Nov 2026 (REPLAY), each scored a week later. Show calls vs outcomes, sector confidence evolving week by week, and the portfolio vs Nifty.
2. The 52-week replay behind it: does the system beat the baselines, with intervals?
3. **First LIVE commitment:** predictions for the week of 30 Nov – 4 Dec, made after the 27 Nov close, hash published in the submission. Judges can verify it after 4 Dec.
4. "Ask Gemini: why is X not advised?" — a grounded answer, every number verified.

---

## 12. Verified findings (2026-11-28), replacing the assumption list

Checked against 286 downloaded bhavcopy files (24 Oct 2025 – 27 Nov 2026, cached in `data/raw/bhavcopy/`, 102 MB) and live NSE files.

| # | Assumption | Result | Design change |
|---|---|---|---|
| 1 | `PREV_CLOSE` is adjusted for splits/bonuses | **False.** KOTAKBANK 2,132.60 → 421.00 on 14 Jan 2026 (5:1 split); TRENT 4,257.60 → 2,837.60 on 4 Jun 2026 (×2/3) | Corporate-action table: detect one-day moves > 20% whose ratio matches a simple fraction (1/2, 1/5, 2/3, 1/10…) while the sector index did not move, then **confirm by human review** and store with provenance. Every price series is back-adjusted from this table |
| 1b | Filenames = trading dates | **False.** 17 holiday files repeat the previous day's data; the Budget Sunday session (1 Feb 2026) exists but weekends were skipped | Trading date = internal `DATE1`; deduplicate; also fetch weekend dates for special sessions; trading calendar = unique internal dates |
| 2 | Historical bulk/block deals downloadable | **No** (API needs a browser session; not circumvented) | M5 forward-only rare-event flag; optional manual CSV import with provenance |
| 2b | Bulk/block deals cover Nifty 50 | **Rarely** (0 of 126 on 27 Nov) | M5 demoted; v2 big-player sources listed in §3 |
| 3 | India VIX and sector indices in `ind_close_all` | **True**, plus index P/E, P/B, dividend yield | Regime features (M6) can include index valuation |
| 4 | Files available by 20:00 IST | **False:** bhavcopy ~23:55 IST, indices ~23:20 IST, bulk ~18:15 IST | `available_at` = 23:59 IST of the trade date; weekly run Saturday morning |
| 5 | Gemini model codes | `gemini-3.8-flash` stable with function calling and structured output; `gemini-3.1-pro-preview` | §6 updated |
| 6 | Constituent changes in the window | One: BSE replaced WIPRO effective 30 Sep 2026; none in Feb 2026 | Point-in-time membership, so the survivorship caveat is removed for the 52-week replay |
| 7 | NIFTYBEES in bhavcopy | **True** | Benchmark sleeve of the paper portfolio as designed |

**Integrity-audit additions** (automatic checks in the build):
- flag any daily |return| > 20% that has no matching corporate-action entry;
- flag duplicate internal dates;
- flag gaps where every symbol's `PREV_CLOSE` disagrees with the previous close (a missing file).

## 13. Out of scope for the hackathon (v2+)

Insider (PIT) disclosures, FII/DII API, point-in-time constituents, dividends and total return, fundamentals (XBRL from NSE), more indices, real broker read-only portfolio import, and SEBI Research Analyst registration before any public or commercial release. Under SEBI's Jan 2025 circular, unregistered educators may use stock prices only with a three-month lag, so a public product with named-stock tiers on live data requires registration.

---

## Sources (research for this design)

- Momentum in India: [Maheshwari & Dhankar / NSE research](https://nsearchives.nseindia.com/content/research/res_paperfinal223.pdf), [NSE RP 2 (2012)](https://nsearchives.nseindia.com/research/content/RP_2_Feb2012.pdf), [Ansari & Khan (2012)](https://emerald.com/insight/content/doi/10.1108/03074351211193730/full/html), [ISB](https://blogs.isb.edu/blog/2012/04/17/momentum-and-overreaction-in-indian-capital-markets/), [arXiv 2302.13245](https://arxiv.org/abs/2302.13245v1)
- Bulk/block deals: [Agarwalla & Pandey (NSE-IGIDR)](https://nsearchives.nseindia.com/research/content/NSE-IGIDR_CG_RPaper_2015-16_WP4.pdf), [Chaturvedula et al. (EMR 2015)](https://econpapers.repec.org/RePEc:eee:ememar:v:23:y:2015:i:c:p:26-45), [Bulk deals & front-running](https://rcca.ndl.gov.in/items/4fbafa21-3191-40dd-8288-8fa6019189c0), [What's hidden behind bulk deals?](https://emerald.com/insight/content/doi/10.1108/MF-08-2021-0374/full/pdf)
- Delivery %: [Delivery quantity vs returns (banking)](https://www.aminer.org/pub/61c754915244ab9dcb0da8bc/study-on-relationship-between-delivery-quantity-to-total-quantity-traded-and-stock), [Upstox explainer](https://upstox.com/learning-center/online-trading/trade-volume-vs-delivery-volume/article-1714/)
- Insider trades India: [NSE working paper](https://nsearchives.nseindia.com/research/content/1516_BS3.pdf), [Information content of insider trades (JMFM 2016)](https://ideas.repec.org/a/eee/mulfin/v34y2016icp65-79.html), [IIMB](https://www.iimb.ac.in/sites/default/files/inline-files/insider-trading-restrictions-informed-trading.pdf)
- FII/DII: [Chandy (2022)](https://doi.org/10.34293/management.v9is1.4863), [Groww digest](https://digest.groww.in/p/what-if-the-story-we-tell-about-fiis)
- Short-term reversal: [arXiv 2302.13245](https://www.arxiv.org/pdf/2302.13245), [Saji (2023)](https://ideas.repec.org/a/ids/afasfa/v13y2023i4p467-477.html)
- LLM look-ahead: [Glasserman & Lin (2023)](https://arxiv.org/abs/2309.17322), [A Test of Lookahead Bias in LLM Forecasts](https://arxiv.org/html/2512.23847v1)
- Numeric hallucination verification: [VeriFin](https://arxiv.org/pdf/2608.10213), [FAITH](https://arxiv.org/abs/2508.05201v1), [Long-form financial summarisation](https://arxiv.org/pdf/2404.06162)
- Evaluation: [Christoffersen et al., direction-of-change](https://www.econ.upenn.edu/sites/default/files/filevault/working-papers/06-016.pdf), [Base-rate-honest directional accuracy](https://arxiv.org/pdf/2607.12248), [Kalshibench (BSS)](https://arxiv.org/pdf/2512.16030)
- Empirical Bayes: [Robinson, EB with baseball](https://www.r-bloggers.com/2015/09/understanding-empirical-bayes-estimation-using-baseball-statistics/amp/), [Compound estimation for binomials](https://arxiv.org/pdf/2512.25042), [ebbr](https://rdrr.io/github/dgrtwo/ebbr/f/README.md)
- Costs: [NSE levies](https://www.nseindia.com/static/invest/first-time-investor-sebi-turnover-fees-stt-other-levies), [Zerodha txn charge revision](https://zerodha.com/marketintel/bulletin/391488/revision-in-transactions-charges-from-1st-october-2024), [Groww STT 2026](https://groww.in/blog/what-is-stt)
- NSE terms: [Terms of use](https://www.nseindia.com/static/nse-terms-of-use), [Data policy](https://www.nseindia.com/market-data/nse-data-policy), [Disclaimer](https://www.nseindia.com/nse-disclaimer)
- SEBI finfluencer rules: [Business Standard](https://www.business-standard.com/markets/news/sebi-finfluencer-circular-live-stock-data-market-education-rules-125013000571_1.html), [Legal500](https://www.legal500.com/developments/thought-leadership/securities-law-update-sebi-imposes-restrictions-on-intermediaries-and-finfluencers/)
- Nifty 50 changes: [NSE Indices press release 10 Aug 2026](https://niftyindices.com/Press_Release/ind_prs10082026.pdf), [BSE replaces Wipro (Angel One)](https://www.angelone.in/news/market-updates/bse-to-enter-nifty-50-replace-wipro-from-september-30-2026), [Feb 2026 review](https://niftyindices.com/Press_Release/ind_prs23022026.pdf)
- Gemini models (verified): [aistudio.google.com/docs/models](https://aistudio.google.com/docs/models)
- Gemini: [Structured outputs](https://ai.google.dev/gemini-api/docs/structured-output), [Gemini 3 guide](https://ai.google.dev/gemini-api/docs/generate-content/gemini-3), [Models](https://ai.google.dev/gemini-api/docs/models), [Grounding + schema issue](https://discuss.ai.google.dev/t/grounding-metadata-grounding-chunks-grounding-supports-empty-when-using-structured-output-with-google-search-tool/113240)

---

## 14. Build log: changes made after the first run (each logged, none tuned toward a result)

| # | Change | Why | Effect on results |
|---|---|---|---|
| 1 | Momentum signal is **6-1** (not 12-1) | Data starts Sep 2024; 12-1 would leave < 30 warm-up weeks | Decided before scoring |
| 2 | Corporate-action detector uses the **open gap** (open within 4% of a split/bonus ratio) and a restricted ratio set | A fraction grid flagged the Adani crash (21 Nov 2024) as a "7/9 split"; a 2% close tolerance missed BSE's bonus and Shriram's split (they moved ~5% on the ex-date) | 10 actions detected; only the genuine Adani crash remains flagged. All 10 still need human confirmation |
| 3 | Sector confidence uses **cross-sectional hits** (above-median p* vs above-median excess, same week) instead of `p > 0.5` vs outcome | The average Nifty stock lagged the cap-weighted index (base rate 49.4%), so the absolute definition rewarded guessing the majority outcome. Construct-validity fix, made after seeing the first run | Every sector fell below the gate; no recommendations in any week |
| 4 | Ledger hashes use **symbol-sorted** predictions | Row order varied between runs, so identical predictions re-committed | Re-runs are now idempotent (75 unchanged) |
| 5 | News corroboration is **per claim** (different publisher, headline word overlap ≥ 30%), and company matching uses the full company name | Company-level counting marked unrelated stories as "corroborated"; "HDFC" matched HDFC Life/AMC filings | Honest claim statuses |
| 6 | Gemini juror: **3 samples at temperature 0.7** by default (max 5) | Sampling spread is meaningless at temperature 0.2; 3 samples keep 50 stocks within free-tier rate limits | Not yet run (no key) |

**First result (pre-registered rule applied, 2026-11-28):**
- 52 replay weeks, 2,578 calls. Jury Brier skill −0.0008 (90% CI −0.0022 to +0.0006); Diebold-Mariano vs the base rate p = 0.32; cross-sectional hit rate 49.3%; rank IC −0.008.
- No sector reaches C ≥ 0.75. The desk withholds all recommendations, and the paper portfolio stays in NIFTYBEES.
- This is what the design promised to report if there was no skill.

---

## 15. Pre-registration: Variant H4 (4-week horizon). Written 2026-11-28, before any H4 code or result exists

**Why this variant:** momentum, the signal with the strongest Indian evidence (§3), is documented at 3–12-month horizons. A 1-week target may simply be too short for it. This is the one additional test we commit to. Any further variant must be logged here first and counted.

| Item | H4 specification |
|---|---|
| Target | Stock beats the Nifty 50 from the open of the first session after the decision to the close of the decision date **4 weeks later** |
| Decisions | Every 4th week, anchored on the LIVE date (27 Nov 2026) and counting back. Scored calls never overlap |
| Training rows | All weekly-start 4-week windows whose exit date ≤ the decision date (overlapping rows are allowed in *training* only) |
| Features, models, jury, tiers, costs | Identical to H1 (§3–§8). Cost hurdle = one round trip per 4-week hold |
| Label timing | Jury weights and Platt calibration use only labels whose exit date ≤ the decision date. This fixes a latent issue: H1 was safe only because its labels resolved exactly one week later |
| Sector confidence | Computed from non-overlapping H4 calls only |
| Evidence window | H4 decisions from 30 Sep 2025 (verified membership). The "52-week" view = last 13 scored decisions |
| Skill rule | Same as H1, but **family-wise: two variants tested ⇒ Diebold-Mariano p < 0.025 (Bonferroni)**, applied to H1 and H4 alike |
| Expectation, stated in advance | Low prior: 4 weeks is still short of the documented horizon, and there are only about 13 independent scored decisions, so power is low. If H4 also fails, both failures are reported and no recommendation is shown |

### 15b. H4 result (run 2026-11-28 after PREREG-H4; nothing was changed between registration and run)

| Variant | Scored decisions (calls) | Jury Brier skill (90% CI) | Cross-sectional hit | DM p vs base rate | Skill claim (α = 0.025) |
|---|---|---|---|---|---|
| H1 (1 week) | 52 (2,578) | −0.0008 (−0.0022, +0.0006) | 49.3% | 0.317 | not met |
| H4 (4 weeks) | 13 (644) | **−0.0054 (−0.0071, −0.0006)** | 46.6% | 0.059 | not met |

- H4 is not just "no skill". The jury's interval lies entirely **below zero**, and the main quant model is significantly *worse* than the base rate (Brier skill −0.022, DM p = 0.003, cross-sectional hit 43.8%). The relationships it learned from earlier data **reversed** over the last year.
- Flipping the sign now would be a third, post-hoc test. It is recorded as a hypothesis for a future pre-registration (regime reversal in Indian large-cap factor returns, 2025–26), not acted on.
- Label-timing fix (Platt calibration and jury weights use only resolved labels) verified: H1's 3,690 probabilities are unchanged.
- Both variants show the same honest output: no sector earns trust, so no recommendations.
