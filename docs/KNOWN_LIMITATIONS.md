# Known Limitations (Phase 1)

- Database is MongoDB (platform constraint) — no PostgreSQL RLS; isolation via scoped repository.
- SCIP adapter not implemented; Gurobi requires a commercial licence (not configured).
- Exact Engine B&B is exponential in the worst case. Its completed search is a solver report, not an independently checked search proof. Large instances can remain FEASIBLE_NOT_PROVEN even when an adapter reports OPTIMAL.
- Independent certification currently supports exact relaxation/Farley certificates and bounded Bellman certificates (up to 6 part types, 12 pieces, 512 patterns, 5000 states and 1 MiB). Exceeding a limit yields no independent proof; it does not imply infeasibility. No external CP-SAT/HiGHS proof-log checker or arbitrary-size exact-engine search certificate is implemented.
- Column generation is implemented as an incumbent/bound provider. Restricted-master optimum and floating LP objective values are not complete canonical proofs. Arc-flow and branch-and-price are not implemented.
- CP-SAT adapter supports only bar-count/cost/length objectives and ≤800 bars; HiGHS needs ≤20000 patterns.
- Only constraint registered: max_pieces_per_pattern. Machine, lot, grouping, sequencing constraints are rejected as UNSUPPORTED_CONSTRAINT.
- No inventory reservations, remnant lifecycle, products, orders, imports (XLSX), PDF reports yet (Phase 3).
- Billing: Iyzico not configured; plans are assigned server-side, no checkout.
- Worker supervision runs in the API or a dedicated worker, with MongoDB generation/UUID fencing and resource admission. Calculations/solver children are isolated Linux processes; aggregate memory supervision is not a hard whole-job memory cgroup. No Redis queue or OpenTelemetry exporter is used.
- No backup/recovery tests performed; RPO/RTO undefined.
- Independent oracle: 3072 deterministic small instances, all 1956 nonempty objective orderings, all applicable adapters and Hub aggregation. Unsupported combinations are counted explicitly. This is finite coverage, not a proof about every input.
- Paired synthetic worker benchmarks, including separate 1635-piece stress cases, are recorded under docs/profiles/task003_*.json. One-run timings do not establish a universal performance improvement; the time-limited stress incumbent can vary.
- TASK 004 adds a deterministic 14-fixture repeated Worker portfolio and an optional hosted performance lane. The full local and two-solver hosted portfolios must not be compared as equivalent controls. Pricing/search/local improvement are bounded; neither a partial search nor an exhausted DP/Bellman limit proves infeasibility. Previously checked Farley computations have a bounded hash/profit/version-specific cache; no solver flag is a certificate. See TASK_004_EXACT_PERFORMANCE.md for measured quality and resource limits.
- JSON integer proof arithmetic is exact in the backend/offline Python checker. JavaScript number rendering of very large integers is not an exact proof checker; use the original canonical/result JSON and offline verification for audits.
