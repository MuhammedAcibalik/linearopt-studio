# LinearOpt Studio — PRD

## Original problem statement
"MASTER ENGINEERING PROMPT — UNIVERSAL 1D OPTIMIZATION PLATFORM": an enterprise-grade, secure, multi-tenant, subscription-based Universal 1D cutting optimization SaaS. It has a multi-solver exact portfolio (OR-Tools CP-SAT, SCIP, HiGHS, optional Gurobi), a proprietary LinearOpt Exact Engine, the LinearOpt Solver Hub orchestrator, independent verification with proof-aware statuses, lexicographic objectives, manufacturing data (materials, stock, remnants, products, orders), costing, imports/exports, RBAC, billing, observability, testing and documentation. The UI is premium and light-themed (#F8FAFC/#FFFFFF/#2563EB/#0F172A, Inter), Turkish + English. Branding: LinearOpt Studio — "Precision in Every Cut. Intelligence in Every Decision." The first deliverable is a real vertical slice: registration → workspace → material & demand → real optimization → independent validation → visual result → persistent history, with a proprietary baseline solver for fallback. (The full text was provided in the first message.)

User choices: Emergent-managed Clerk auth (Google + email/password); Phase 1 full working slice; Iyzico for payments; Turkish default UI with English available. Platform admin: acibalik70@gmail.com.

## Architecture
React (CRA) + FastAPI + MongoDB (ADR-001: MongoDB is a platform constraint). Durable Mongo-leased job worker. Solver Hub spawns each solver in its own OS process with memory caps. Docs are in /app/docs.

## Implemented (2026-11-06)
- Canonical model lo-canonical/1.0 (0.01 mm integers, lossless aggregation, SHA-256 hash). Physical cutting policy lo-cut/1.0 (kerf, head/tail trims, clipped final cut, remnant threshold).
- LinearOpt Exact Engine: constructive multiplicity-aware heuristic, plus lexicographic branch-and-bound with relaxation bounds and a bounded dominance memo.
- Adapters: OR-Tools CP-SAT (bar-indexed) and HiGHS (complete pattern IP). SCIP and Gurobi are marked unavailable.
- Solver Hub: fast/exact/adaptive/portfolio modes; capability filtering; parallel race; crash, timeout and exception containment; fallback flag; proof rules; bounds and gap; failure injection (env-gated).
- Independent verifier: segment walk, material balance, demand, availability, objective recomputation.
- Statuses: GLOBAL_OPTIMAL, FEASIBLE_NOT_PROVEN, PROVEN_INFEASIBLE, UNKNOWN, INVALID_INPUT, UNSUPPORTED_CONSTRAINT, CANCELLED, FAILED.
- Multi-tenant workspaces (personal + organizations), 8 roles, invitations, last-owner guard, grants up to your own rank, plan entitlements enforced, audit events, platform admin ops view.
- Projects (optimistic concurrency, autosave, archive/restore, duplicate, history), materials catalog with stock lengths and history.
- Jobs: idempotency keys, rate limit, cancel, CSV export, print layout, live progress events.
- UI: landing, Clerk sign-in/up, dashboard, quick optimization, job detail with proportional SVG cutting bars, history, projects, materials, team, settings/plan (Iyzico not configured), admin ops, help. TR/EN.
- Tests: tests/test_optimization.py (exhaustive oracle × 3 solvers, verifier negatives, failure injection; 77 pass). The testing agent's API e2e suite passes 21/21.

## Backlog
- P0: Iyzico subscription checkout and webhooks (needs merchant credentials); SCIP adapter; stronger Exact Engine (column generation / arc-flow lower bounds).
- P1: Inventory (warehouses, lots, reservations, remnant lifecycle), products/orders, XLSX import wizard, PDF reports, custom fields.
- P2: Separate worker deployment, OpenTelemetry, backup/recovery tests, benchmarks suite, full i18n of technical strings.

## Next tasks
Iyzico integration once credentials are available; inventory and remnant lifecycle; XLSX import.
