# LinearOpt Solver Hub — Solver Portfolio & Optimality Contract

## Adapters (each runs in its own spawned OS process)

Address-space caps: Exact 768 MiB, CP-SAT 1536 MiB, HiGHS 1024 MiB, CG 1024 MiB.
The Hub is an isolated credential-free process with a 512 MiB soft address-space
limit, watched/fenced by the TASK 002 durable worker.
| Key | Engine | Formulation | Objectives | Size guard |
|---|---|---|---|---|
| exact | LinearOpt Exact Engine (proprietary, no external solver) | Constructive multiplicity-aware heuristic + lexicographic DFS branch-and-bound over bar patterns, relaxation bounds, state-dominance memo | stock_count, material_cost, total_stock_length, scrap_length, distinct_patterns | time limit |
| ortools | Google OR-Tools CP-SAT 9.15 | Bar-indexed assignment model, symmetry breaking, incumbent hints, valid bar bounds from verified incumbent | stock_count, material_cost, total_stock_length | ≤800 bars |
| highs | HiGHS 1.15 MIP | Complete feasible-pattern integer program (exact) | all six | ≤20000 patterns |
| cg | HiGHS column generation | Relaxed/restricted master, independently repriced bounds | count/cost/length; scrap via length when no retained remnant | no max-pieces hard constraint |
| scip | — | not installed (Phase 2) | | |
| gurobi | — | requires commercial production licence | | |

OR-Tools and HiGHS bundle conflicting native symbols, which is a further reason they never share a process.

## Orchestration
1. Canonicalize → presolve (part fits no stock / capacity relaxation ⇒ PROVEN_INFEASIBLE with diagnostic).
2. Constructive incumbent (verified) = time to first feasible.
3. Capability filter; modes: fast (≤10 s budget), exact, portfolio (user-selected), adaptive (deterministic rules on pattern count & piece count, rationale recorded). Exact Engine always starts in parallel (early fallback).
4. Collect results from a bounded queue; crashed processes, exceptions and timeouts are recorded. Only an independently checked bound matching the full verified prefix can stop competitors. Adapter proof flags cannot stop the race.
5. Every solution is published to segment geometry and checked by the independent verifier; objective recomputation must match. Invalid outputs are rejected and never published.

## Proof rules
- A level k is proven only by independently checked exact relaxation/Farley certificates or a complete lexicographic Bellman certificate. Prior proven values are explicitly fixed in the prefix records. Solver OPTIMAL/levels_proven alone has no independent proof authority.
- Claims contradicted by a better verified solution are ignored and logged.
- GLOBAL_OPTIMAL ⇔ all lexicographic levels proven. Otherwise FEASIBLE_NOT_PROVEN with per-level proof flags, bounds and gap on level 1.
- Lexicographic optimisation is sequential with optimum fixation (no weights).
- HiGHS uses mip_abs_gap 0.999 on an integer objective for its own trusted-model claim. The independent checker does not infer global proof from that numerical status. CP-SAT and HiGHS fix exact integer primal objective values with equality.
- PROVEN_INFEASIBLE only from an independently checked necessary-condition or complete Bellman certificate. An unverified adapter infeasibility claim remains diagnostic.
- Statuses: GLOBAL_OPTIMAL, FEASIBLE_NOT_PROVEN, PROVEN_INFEASIBLE, UNKNOWN, INVALID_INPUT, UNSUPPORTED_CONSTRAINT, CANCELLED, FAILED.

## Failure injection (test environments only, `ALLOW_FAILURE_INJECTION=true`)
crash (os._exit), exception, timeout (sleep), invalid_output (corrupted plan claiming optimality). Covered by `backend/tests/test_optimization.py`.

Detailed proof formats, independent oracle, adversarial counterexamples,
numerical guards, coverage and limitations: `TASK_003_MATHEMATICAL_AUDIT.md`.
