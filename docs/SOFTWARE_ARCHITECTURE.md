# Architecture & Decisions (Phase 1)

## Platform feasibility (verified 2026-11-06)
- Runtime: React 19 (CRA/craco) + FastAPI (Python 3.11.17) + supported MongoDB 8.0.34 standalone. Effective CPU/memory limits are measured from the runtime, not inferred from a historical pod size.
- Native solvers: `ortools 9.15` and `highspy 1.15` install and run; process isolation via `multiprocessing` spawn works.
- Long-running jobs: MongoDB durable admissions and generation/UUID fenced leases. Development permits an API worker; live configurations require a separate worker service with cgroup-v2 job containment.
- Secrets: platform-managed environment; Clerk JWT signature, issuer/audience/authorized-party checks remain server-side.

## ADR-001 MongoDB instead of PostgreSQL
Tenant isolation uses the mandatory scoped repository (`core.Repo`) and current organization roster. Supported standalone MongoDB workflows use single-document CAS and durable recoverable outboxes; they do not assume multi-document transactions.

## ADR-002 Next.js → CRA React
Template is CRA. Logical boundaries preserved; TypeScript migration deferred.

## ADR-003 Dedicated production worker
Jobs use worker protocol 2, server-time heartbeats, at most two attempts, bounded queue retention and conditional recovery. The API and worker are separate services in live mode. Each supported delegated Linux worker gates a fresh execution into an owned cgroup before solver import, measures kernel limits/peaks/OOM, and fences publication and cleanup. Managed-cloud delegation is unavailable and remains a release blocker; supervised Development fallback is explicitly not hard isolation.

## Modules
- `backend/optimization/` canonical, physical, patterns, verifier, exact_engine, adapter_cpsat, adapter_highs, hub
- `backend/core.py` identity, tenancy (Principal, Repo), RBAC (8 roles), entitlements, audit
- `backend/routes/` account, team, projects, materials, jobs, admin
- `backend/worker.py` durable job execution
- `backend/project_store.py` atomic project entitlements and recoverable mutation receipts
- `backend/storage_schema.py`, `policy.py` additive index contract and pure role/plan constants
- `backend/containment.py`, `execution_gate.py`, `execution_process.py`, `worker_resources.py` job resource admission, kernel containment and owned process cleanup
- `backend/disaster_recovery.py`, `recovery_integrity.py` synthetic encrypted backup/restore and quarantine recovery
- `backend/telemetry.py`, `throttling.py` bounded private operational signals and distributed job throttles
- State machine: CREATED → VALIDATING → QUEUED → RUNNING → VERIFYING → COMPLETED | FAILED | CANCELLED | EXPIRED

## Security controls implemented
Protected routes require Clerk-verified JWTs; explicitly public health/configuration routes do not grant tenant access. X-Org-Id is a selector validated against the authoritative roster. Foreign resources return 404. Role grants require both rank and permission-set containment; last-owner protection is atomic. Financial serialization is an explicit server allowlist. Stock economic identities and confidential prices require financial permission; physical quantity updates preserve hidden prices and atomic material history. Project and job mutations have durable identity/admission protocols. Streaming bodies are limited to 2 MiB; job throttles are shared across replicas and distinct from plan quotas. Structured failures omit private inputs. Production Clerk relay origins/proxy peers are explicit. Live readiness requires fresh verified hard-worker evidence. See OPERATIONS_RUNBOOK.md and TASK_005_PRODUCTION_READINESS.md for migration, rollback and release blockers.
