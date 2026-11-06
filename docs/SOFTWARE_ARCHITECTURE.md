# Architecture & Decisions (Phase 1)

## Platform feasibility (verified 2026-11-06)
- Runtime: React 19 (CRA/craco) + FastAPI (Python 3.11) + MongoDB, supervisor-managed, 16 vCPU / 62 GB pod.
- Native solvers: `ortools 9.15` and `highspy 1.15` install and run; process isolation via `multiprocessing` spawn works.
- Long-running jobs: in-process durable worker loop leasing jobs from MongoDB (no external queue available).
- Secrets: platform-managed env; Clerk auth is Emergent-managed.

## ADR-001 MongoDB instead of PostgreSQL
The Emergent runtime provides MongoDB only. Tenant isolation is enforced by a mandatory tenant-scoped repository (`core.Repo`) instead of RLS; inventory transactions (Phase 3) will use MongoDB multi-document transactions/atomic conditional updates. Revisit for production if a managed PostgreSQL is attached.

## ADR-002 Next.js → CRA React
Template is CRA. Logical boundaries preserved; TypeScript migration deferred.

## ADR-003 Worker inside API process
Jobs are durable (MongoDB, leases, heartbeats, retry ≤3, recovery on lease expiry), solvers run in separate processes so native crashes do not affect the API. For production scale the worker module should run as an independently deployed service (same code, `worker_loop`).

## Modules
- `backend/optimization/` canonical, physical, patterns, verifier, exact_engine, adapter_cpsat, adapter_highs, hub
- `backend/core.py` identity, tenancy (Principal, Repo), RBAC (8 roles), entitlements, audit
- `backend/routes/` account, team, projects, materials, jobs, admin
- `backend/worker.py` durable job execution
- State machine: CREATED → VALIDATING → QUEUED → RUNNING → VERIFYING → COMPLETED | FAILED | CANCELLED | EXPIRED

## Security controls implemented
Clerk-verified JWT on every route; server-derived org context validated against membership (X-Org-Id is only a selector); 404 for foreign resources; role grants ≤ own rank; last-owner protection; platform admin sees only operational aggregates; request-size limit 2 MB; per-user submission rate limit; security headers; standardized error envelope with request id; audit events for writes and denials; failure injection disabled unless env flag set.
