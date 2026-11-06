# Known Limitations (Phase 1)

- Database is MongoDB (platform constraint) — no PostgreSQL RLS; isolation via scoped repository.
- SCIP adapter not implemented; Gurobi requires a commercial licence (not configured).
- Exact Engine B&B is exponential in the worst case; large instances typically end FEASIBLE_NOT_PROVEN within the time limit. Column generation / arc-flow / branch-and-price not yet implemented.
- CP-SAT adapter supports only bar-count/cost/length objectives and ≤1500 bars; HiGHS needs ≤20000 patterns.
- Only constraint registered: max_pieces_per_pattern. Machine, lot, grouping, sequencing constraints are rejected as UNSUPPORTED_CONSTRAINT.
- No inventory reservations, remnant lifecycle, products, orders, imports (XLSX), PDF reports yet (Phase 3).
- Billing: Iyzico not configured; plans are assigned server-side, no checkout.
- Worker runs inside the API process (2 concurrent jobs); no Redis/queue, no OpenTelemetry export yet.
- No backup/recovery tests performed; RPO/RTO undefined.
- Benchmarks: only correctness tests (exhaustive oracle on 25 random tiny instances × 3 solvers); no performance claims are made.
