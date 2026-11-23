# Architecture & Decisions (Phase 1)

## Platform feasibility (updated 2026-11-15 — TASK 006)
- Runtime: Vite 8.3.8 + React 19.3.1 + strict TypeScript 6.0.3 + Tailwind CSS 4.3.5 + TanStack Query 5.107.1 + Zod 4.6.7 (managed by pnpm 11.18.0) paired with FastAPI 0.163.1 (`lifespan` lifecycle, Starlette 1.10.0, Pydantic 2.14.3, Python 3.11.17) and supported MongoDB 8.0.34 standalone. Effective CPU/memory limits are measured from the runtime, not inferred from a historical pod size.
- Native solvers: `ortools 9.15.6755` and `highspy 1.15.1` install and run; process isolation via `multiprocessing` spawn works.
- Long-running jobs: MongoDB durable admissions and generation/UUID fenced leases. Development permits an API worker; live configurations require a separate worker service with cgroup-v2 job containment.
- Secrets: platform-managed environment; Clerk JWT signature, issuer/audience/authorized-party checks remain server-side.

## ADR-001 MongoDB instead of PostgreSQL
Tenant isolation uses the mandatory scoped repository (`core.Repo`) and current organization roster. Supported standalone MongoDB workflows use single-document CAS and durable recoverable outboxes; they do not assume multi-document transactions.

## ADR-002 CRA/CRACO → Vite 8 + Strict TypeScript 6 SPA (Vercel Static Hosting Compatible)
Migrated from CRA (`react-scripts` / CRACO / Yarn Classic) to Vite 8.3.8 (Rolldown), React 19.3.1, TypeScript 6.0.3 (strict mode, discriminated solver/job states, OpenAPI-derived DTO types via `openapi-typescript`), Tailwind CSS 4.3.5, TanStack Query 5.107.1, native `fetch`, and Zod 4.6.7. Frontend deploys as a Vite static SPA (`frontend/vercel.json`) while backend API, Clerk token verification, MongoDB persistence, and cgroup-v2 worker execution remain outside serverless Vercel runtimes due to long-running CPU-bound MILP/CP-SAT optimization processes.

## ADR-003 Dedicated production worker
Jobs use worker protocol 2, server-time heartbeats, at most two attempts, bounded queue retention and conditional recovery. The API and worker are separate services in live mode. Each supported delegated Linux worker gates a fresh execution into an owned cgroup before solver import, measures kernel limits/peaks/OOM, and fences publication and cleanup. Managed-cloud delegation is unavailable and remains a release blocker; supervised Development fallback is explicitly not hard isolation.

## ADR-004 Managed deployment boundary

Use the Vercel static Vite SPA, a Cloud Run HTTP service for FastAPI and a private MongoDB Atlas deployment. The verified buffered job subject exceeded the Vercel Functions 4.5 MB response limit; the application also starts its recovery loops with the API lifespan. Evaluate Cloud Run Jobs with one isolated provider task per optimization attempt. Keep MongoDB JobStore authoritative and require independent containment, fencing, cleanup and cancellation receipts before accepting this alternative. The current OCI Worker requires the existing delegated cgroup contract. [TASK 007 decision, evidence and staging gates](TASK_007_MANAGED_CLOUD.md)

ADR-004 implementation adds a MongoDB-backed single-flight launch intent and one-shot worker that keeps the delegated Linux gate. Provider-safe recovery holds admissions across lost responses and provider execution termination. Large results use bounded pattern slices over immutable job results. [TASK 007A implementation and acceptance boundary](TASK_007A_MANAGED_EXECUTION.md)

TASK 007B requires a bound execution UID and unambiguous provider termination evidence. Commercial concurrency is a future MongoDB transactional admission design with per-attempt reconciliation and explicit regional quotas. [Preflight and release decision](TASK_007B_RELEASE_PREFLIGHT.md)

## ADR-005 Database clients and runtime qualification

HTTP istekleri PyMongo `AsyncMongoClient` kullanır. JobStore, Worker ve senkron kurtarma işlemleri açık bir `MongoClient` üzerinden aynı veritabanına ulaşır. Her iki bağlantıyı süreç kapanışında kapat. İş durumunda, sayfalı desende, tam CSV'de ve operasyon özetinde async aggregation cursor'larını açıkça bekle ve kapat. Şema, tenant kapsamı ve finansal görünürlük aynı sözleşmeyi kullanır.

`e0fa7cc` ile eşlenmiş Docker koşuları 4 CPU ve 9 GiB, 5/30/120 saniye bütçeleri ve aynı kanonik girdi özetleriyle alındı. `600x100k` tabanında 30 saniyede 35.310 çubuk, 34.941 alt sınır ve %1,04 açık ölçüldü. İlk doğrulanmış plan 0,18 saniyede geldi. Solver bekleme 23,72 saniye, CG CPU 22,63 saniye, sertifikalandırma 0,10 saniye ve son doğrulama 0,02 saniye sürdü. Sonlu stok koruma vakası 49.760 çubuk ve 542.624.000 sent ile iki hedefi de kanıtladı.

| Deney | Eşlenmiş plan iyileşmesi | Açıkta medyan göreli azalma | Karar |
| --- | ---: | ---: | --- |
| Sınırlı yeniden paketleme | 1/15 | -%0,25 | Deney kodu çıkarıldı |
| Sonlu stoklu LP | 1/9 | %0,00 | Deney kodu çıkarıldı |
| Birleşik deney | 6/24 | %0,00 | %25 açık azaltma ve en az yarısında plan iyileşmesi hedefleri karşılanmadı |
| HiGHS 1.16.0, Python 3.14 üzerinde | 5/24 | %0,00 | Maliyet öncelikli koruma vakası geriledi. 1.15.1 korunuyor |

Python 3.14.10 Linux OCI kontrolleri ve Windows 3.14.6 yerel solver denemesi geçti. Aynı CPU çekirdeklerinde dönüşümlü üçer koşuda `600x100k` / 30 s medyanı 35.310'dan 35.476 çubuğa çıktı. Alt sınır 34.941 olarak kaldı. Kalite gerilemesi nedeniyle Worker çalışma zamanı 3.11.17 olarak korunuyor. Yeni bir runtime denemesinde önce CG arama süresini ve zaman bütçesinde üretilen sütun sayısını karşılaştır.

Kanıt dizini `linearopt-next-evidence`. `baseline-*`, `repack-only-*`, `finite-*`, `combined-*` ve `held-baseline-*` deney kayıtlarıdır. `highs115-*` ile `highs116-*` HiGHS karşılaştırması, `isolated-*` aynı çekirdeklerde Python karşılaştırmasıdır. Ek sentetik vakalar `profile_certified_gap.py --case held-stock-300 --case held-remnant-1200 --case held-cost-1800` ile seçilebilir. `chromium/check` ve `firefox/check` makbuzları test verisi kullanır. `clerk-development` gerçek Development giriş ekranını oturum öncesinde doğrular. Korumalı staging için ayrı yayın koşulları geçerlidir. [Staging kabulü](STAGING_RELEASE_GATES.md)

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
