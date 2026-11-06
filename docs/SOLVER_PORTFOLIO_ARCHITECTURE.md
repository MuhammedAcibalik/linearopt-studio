# LinearOpt Solver Hub — Solver Portfolio & Optimality Contract

## Adapters (each runs in its own spawned OS process, RLIMIT_AS 6 GB)
| Key | Engine | Formulation | Objectives | Size guard |
|---|---|---|---|---|
| exact | LinearOpt Exact Engine (proprietary, no external solver) | Constructive multiplicity-aware heuristic + lexicographic DFS branch-and-bound over bar patterns, relaxation bounds, state-dominance memo | stock_count, material_cost, total_stock_length, scrap_length, distinct_patterns | time limit |
| ortools | Google OR-Tools CP-SAT 9.15 | Bar-indexed assignment model, symmetry breaking, incumbent hints, valid bar bounds from verified incumbent | stock_count, material_cost, total_stock_length | ≤1500 bars |
| highs | HiGHS 1.15 MIP | Complete feasible-pattern integer program (exact) | all six | ≤20000 patterns |
| scip | — | not installed (Phase 2) | | |
| gurobi | — | requires commercial production licence | | |

OR-Tools and HiGHS bundle conflicting native symbols, which is a further reason they never share a process.

## Orchestration
1. Canonicalize → presolve (part fits no stock / capacity relaxation ⇒ PROVEN_INFEASIBLE with diagnostic).
2. Constructive incumbent (verified) = time to first feasible.
3. Capability filter; modes: fast (≤10 s budget), exact, portfolio (user-selected), adaptive (deterministic rules on pattern count & piece count, rationale recorded). Exact Engine always starts in parallel (early fallback).
4. Collect results from queue; crashed processes (non-zero exit), exceptions, timeouts recorded per attempt. A verified full proof terminates the others (race).
5. Every solution is published to segment geometry and checked by the independent verifier; objective recomputation must match. Invalid outputs are rejected and never published.

## Proof rules
- A level k is proven if a solver reported OPTIMAL for levels 1..k and its verified objective prefix equals the best verified prefix, or if the best verified prefix equals the Hub relaxation lower bounds.
- Claims contradicted by a better verified solution are ignored and logged.
- GLOBAL_OPTIMAL ⇔ all lexicographic levels proven. Otherwise FEASIBLE_NOT_PROVEN with per-level proof flags, bounds and gap on level 1.
- Lexicographic optimisation is sequential with optimum fixation (no weights).
- HiGHS uses mip_abs_gap 0.999 which is exact because all objective coefficients are integers.
- PROVEN_INFEASIBLE only from presolve conditions or a complete exact model proof with no verified solution.
- Statuses: GLOBAL_OPTIMAL, FEASIBLE_NOT_PROVEN, PROVEN_INFEASIBLE, UNKNOWN, INVALID_INPUT, UNSUPPORTED_CONSTRAINT, CANCELLED, FAILED.

## Failure injection (test environments only, `ALLOW_FAILURE_INJECTION=true`)
crash (os._exit), exception, timeout (sleep), invalid_output (corrupted plan claiming optimality). Covered by `backend/tests/test_optimization.py`.
