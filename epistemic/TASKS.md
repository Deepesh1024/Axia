# EPISTEMIC: Tasks (prioritised)

## P0: data and validity
1. **Licensed prices for the real dataset.** Add a Tiingo key (personal research) or a commercial licence, then re-run H5 (stock returns) and enable the simulator on `edgar-semis`. Test the Tiingo adapter end to end.
2. **Survivorship-free universe.** Use EDGAR's SIC listing (`browse-edgar?SIC=3674`, which needs `SEC_USER_AGENT` with a real contact) or full-index files to replace the seed list. Then add a point-in-time industry classification.
3. **Fix the mechanical-relation design for H1/H2.** Use an outcome that does not share the revenue base (e.g. growth from q+1 to q+5), or instrument transitory revenue shocks. Then re-test with the ledger family adjustment.
4. **Acceptance-timestamp availability.** Join companyfacts accession numbers to submissions `acceptanceDateTime` to replace the next-business-day rule.
5. **Delisting returns** in the simulator and price outcomes (CRSP-style, or an explicit assumption grid).

## P1: platform
6. Run the Postgres + TimescaleDB + pgvector stack (`docker-compose.yml`, `infra/sql/postgres_init.sql`); add Alembic migrations.
7. Move objects to MinIO/S3 (`objectstore.py` interface); move jobs to Redis (RQ/Arq).
8. Wire the MLflow adapter (mirror run manifests, params and metrics).
9. Container-level sandbox for research workers (no network, read-only filesystem, cgroup limits).
10. Real auth (users, roles, per-user ledger authorship) to replace the bearer-token scaffold.

## P1: research capability
11. Run `evaluate_methods` automatically in investigations and show each analogue method's out-of-time skill next to its results.
12. Exercise the LLM path with a real key: hypothesis proposals, critique, and event extraction from 8-K text with quote verification.
13. Earnings-surprise events once an estimates provider with reviewed terms is configured.
14. ALFRED macro vintages (FRED key) for regime conditioning.
15. Calibrate the ledger similarity threshold on labelled duplicate and non-duplicate pairs; add BH adjustment across the whole ledger family to the decision rule.
16. Power analysis: use the synthetic generator to estimate the minimum detectable effect for each test at the current sample size.

## P2: UX
17. A graph visualisation for the world model (currently a table).
18. A spec builder form (currently a JSON editor plus validation).
19. Comparison view across experiment versions.
20. Frontend tests (Playwright) for the vertical slice.

## Done (milestone 1)
- End-to-end vertical slice on real EDGAR data, from the UI, recorded in the ledger
- Synthetic demo dataset with prices; backtest and forward paper book
- 11 backend tests passing
