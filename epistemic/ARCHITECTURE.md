# EPISTEMIC: Architecture Decisions

Short ADRs. Status: Accepted unless noted.

## ADR-001 Modular monolith
One FastAPI process, with modules as Python packages and clear seams (providers, pulse, research, audit, sim, ledger). Splitting into services is premature before the research loop is proven. Job execution and sandboxing are already separated behind interfaces (`tasks/queue.py`, `research/sandbox.py`), so they can move out later.

## ADR-002 SQLite for dev, Postgres + TimescaleDB + pgvector as the target
Docker and Postgres were not available on the build machine, so the ORM targets both. `prices` becomes a Timescale hypertable. Embeddings go to a pgvector table. The ledger gets a database-level append-only trigger (`infra/sql/postgres_init.sql`). SQLite has one known issue: write contention (BUSY_SNAPSHOT). It is handled with bounded retries (`db.write_retry`) and is not a concern on Postgres. *Consequence:* the production path is specified but untested.

## ADR-003 Provider terms gate enablement
Each provider declares `terms_status`, and only `verified-ok` sources, or keyed ones the user enables, are used. Yahoo is deliberately not implemented because its ToS forbids automated collection. Alpha Vantage stays off until a human reviews its terms. *Consequence:* the real dataset has no prices. That is stated as a limitation, not worked around.

## ADR-004 Conservative availability timestamps
EDGAR companyfacts gives filing dates only, and acceptance can be as late as 22:00 ET. So `available_at` = next business day 21:00 UTC (after the US close), and price entries happen at the following session. This delays signals by up to a day, which is preferable to any look-ahead.

## ADR-005 Every published version is stored; features use as-of values
`observations` keeps each distinct (concept, period_end, value) publication with a `revision_seq`. Q4 is derived as FY − 9M YTD from the 9M version available at the 10-K date. The panel records the signal that revised data *would* have produced, for audit only. Rows whose outcome was public by the signal date (e.g. a quarter first reported as a comparative in the q+4 filing) are dropped and reported.

## ADR-006 LLMs never compute; specs are data
Hypotheses become `ExperimentSpec` objects (pydantic) that reference registry names only: features, outcomes, methods, robustness checks, bounded params. Execution is a dict dispatch. There is no `eval`/`exec`, and no code from users or LLMs runs. LLM output is JSON validated against schemas and retried once. Untrusted text is sanitised; injection patterns are scanned on the raw text, since they often hide in stripped markup, and the text is delimited as data.

## ADR-007 Sandboxed execution
Experiments run in a spawned worker process with a CPU rlimit and a wall-clock timeout, and receive only spec JSON. This is defence in depth on top of ADR-006, not a substitute for container isolation (TASKS.md).

## ADR-008 Explicit, documented decision rule
ACCEPTED / REJECTED / INCONCLUSIVE come from code (`lab/lifecycle.py::DECISION_RULE`) and are never chosen by a model. Acceptance needs the Holm-adjusted primary p, the expected sign, robustness-sign share ≥ 0.7, positive OOS IC, no falsification trigger, no audit failure and no unresolved confounding warning. The last condition was added after the first real run, where a mechanically induced slope would otherwise have been "accepted". "Accepted" is always worded as "survived these tests".

## ADR-009 Hash-chained, versioned ledger
Append-only rows have `content_hash = sha256(body incl. prev_hash)`, so a silent edit is detectable (`/ledger/verify`, covered by a test). Refinements are new versions. Similarity uses a documented score (0.6 × stemmed bag-of-words cosine + 0.4 × structured overlap). The 0.35 threshold is uncalibrated.

## ADR-010 Synthetic data as a ground-truth test bed
A documented generator with planted effects, revisions, delistings and EDGAR-like reporting provides (a) an offline demo and (b) a way to check that methods recover known effects. Synthetic rows are labelled in the database, the API and every UI screen.

## ADR-011 Backtest and forward paper trading are separate code paths
`backtest()` replays history. `PaperBook` orders fill only on bars dated after submission, so history can never be back-filled into "forward" results. There is no broker adapter anywhere.

## ADR-012 In-process job queue
A thread pool with job rows in the database gives progress polling with no new infrastructure. Its interface matches a Redis queue (RQ/Arq/Celery) for the production stack.
