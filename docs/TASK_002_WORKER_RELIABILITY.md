# TASK 002 — durable worker ownership and execution supervision

Baseline: `5cfcd36d29da64ba5fe886beb220a48198e604cc` on
`dev/phase-1-1-hardening`. This changes execution infrastructure, not cutting
rules, objectives, adapters, the Exact Engine, verifier or optimality criteria.
No production deployment or billing changes are part of this task.

## Confirmed baseline defects

- Submission counted QUEUED/RUNNING/VERIFYING documents before a separate insert.
  Multiple API instances could exceed the same organization's subscription limit.
- Claiming checked job ID/state but did not establish a fencing generation.
  Heartbeat matched only worker ID, ignored acknowledgement, and used worker wall
  time. Progress, result and failure writes matched only job ID. An old execution
  could overwrite a new owner, cancellation or a completed result.
- Recovery checked expiration with local ISO strings, without matching the exact
  execution generation/state being recovered. Cancellation used separate writes;
  completion did not condition its publication on cancellation/ownership.
- Every API process started a worker loop. Calculation ran in `asyncio.to_thread`;
  cancelling the task did not stop that thread or the Hub's spawned solver tree.
  Solver children had no parent-death protection; the multiprocessing queue was
  unbounded and cleanup/join did not cover all crash/shutdown paths.
- `_job_slots()` inferred RAM from CPU count for an unlimited cgroup, ignored CPU
  quota, assumed 900 MiB per job and forced at least one slot. The actual Hub can
  choose four solvers; the `MAX_PARALLEL_SOLVERS` constant was not an enforcement
  mechanism. Unchanged solver address-space caps total up to 4352 MiB, before Hub
  and spawn overhead. Independent API processes could reserve the same capacity.
- The browser generated a new idempotency key after each failed click. Its async
  session interceptor could also replace a request's intended tenant after a
  workspace switch while token retrieval was in progress.

## Storage and admission protocol

`backend/job_store.py` is the single job-control policy. All authority reads use
primary/majority semantics; writes require majority+journal acknowledgement with
bounded database timeouts. This works on the supported standalone MongoDB 8.0.34:
no multi-document transaction, expiring distributed lock or replica set is needed.

Admission is a recoverable protocol with one atomic commit point:

1. Persist an immutable prepared payload in private `job_submissions`, keyed by
   tenant/job ID. With an idempotency key, the job ID is deterministic per tenant.
   No worker executes a prepared payload simply because it exists.
2. Compare-and-swap the organization's `admission_revision` to add one small job
   reference to `job_admissions`. Recheck the current plan, time limit, roster
   permissions and financial classification; include `authorization_revision` and
   plan in the predicate. This atomic organization update is acceptance and quota
   reservation. It cannot exceed the current plan's active-job limit.
3. Materialize the public job idempotently from that immutable prepared payload.
   Reconciliation completes interrupted materializations. If a very fast worker
   already completed and released the reservation, return the stored terminal job.
4. Release an admission only after observing its immutable terminal job. A lost
   release acknowledgement is harmless: reconciliation retries. One admission is
   retained across infrastructure retries and lease recovery.

A failed reservation creates no executable job. Unadmitted prepared payloads
are private, retained for safe replay, and never automatically admitted. A cheap
full-capacity check avoids creating more payloads when the tenant is already full;
its result is not the authority for accepting work. Retention of unadmitted
payloads is an operational storage concern; this task does not delete them or
historical user data. Admission release is not billing/charging behavior.

Idempotency returns the immutable original request, including pending requests,
as existing public-job replay already did. It does not compare confidential price
fingerprints to a caller's guess. The original `financial_input` classification
controls fresh admission authorization, independently of whether the price was
zero or positive; an unknown classification requires financial permission. This
prevents a pending replay from becoming a price oracle or reauthorizing a
financial request after demotion. Unknown acknowledgements reuse the same job ID,
reservation and execution claim nonce rather than charging a second admission.

Plan downgrades grandfather accepted jobs; new admissions wait until usage fits
the new limit. No existing work is silently removed or its time budget altered.
The frontend retains the same key for an identical tenant/body retry, and freezes
that tenant before asynchronous Clerk token retrieval.

## Execution identity, clocks and state machine

Every claim atomically increments `execution_generation`, assigns a fresh
`execution_id` UUID and worker identity, increments the bounded attempt count,
and establishes a BSON-Date lease. Its predicate includes tenant/job identity,
QUEUED state, protocol, prior generation, non-cancellation and remaining attempts.
An uncertain claim acknowledgement is resolved by reading that exact claim nonce.

Every heartbeat, event, stage and result publication matches tenant/job,
generation, execution UUID, worker identity, permitted state and an unexpired
lease. A normal write also requires no accepted cancellation. Cancellation
acknowledgement matches that exact execution and accepted user cancellation even
if cleanup outlasted its lease. Fixed infrastructure outcomes may likewise resolve
the exact still-current execution through a separately conditioned expired-lease
recovery write. Neither operation can affect N+1, renew an expired lease or publish
expired mathematical output. Events are bounded and record their execution identity privately.
Recovery matches the observed generation/UUID and active state with a genuinely
expired BSON-Date lease. A queued expiry matches its generation/state as well.

**Ownership proof:** recovery changes ACTIVE to QUEUED/terminal, so N can no
longer match an active-state predicate. A subsequent claim increments N to N+1
and changes the UUID; N cannot match either identity. Terminal states are never
reopened by these operations. Checking this only in Python is never sufficient.

| Current state | Transition | Atomic condition |
|---|---|---|
| Legacy VALIDATING | QUEUED, validation outcome COMPLETED, or FAILED | One-time protocol migration; retain/reconstruct canonical snapshot safely |
| QUEUED | RUNNING | Exact prior generation, accepted admission, server queue timestamp, not cancelled, attempts < 2 |
| RUNNING | VERIFYING | Current live execution; independently verified candidate/finalization stage |
| RUNNING / VERIFYING | COMPLETED | Current live execution, no accepted cancellation, finalized Hub result |
| RUNNING / VERIFYING | QUEUED | Owned infrastructure retry or exact expired lease, retry budget remains |
| RUNNING / VERIFYING | FAILED | Owned infrastructure failure or exhausted expired execution |
| QUEUED / VALIDATING | CANCELLED | Authorized tenant cancellation wins before claim |
| RUNNING / VERIFYING | cancellation requested | Authorized tenant cancellation atomically sets the flag |
| RUNNING / VERIFYING | CANCELLED | Owned acknowledgement after cleanup, or expired-lease recovery with cancellation set |
| QUEUED | EXPIRED | Server queue age exceeds 24 hours |
| Any terminal state | unchanged | Retry/cancel/recovery cannot rewrite the terminal result |

Lease creation/renewal, expiration, queue retention and cancellation latency use
MongoDB `$$NOW`, `$dateAdd`/`$dateDiff` on primary server time, not unsynchronized
worker clocks. Display-only original request timestamps are not lease authority.
Monotonic local time measures execution deadlines, watchdog silence and cleanup.
Defaults: 30-second lease, at most two claims, recovery sweep about every 2.5
seconds while the DB is healthy. Invalid/missing lease timestamps are not treated
as proof of expiration. Recovery after database loss waits for database access.

Cancellation and publication linearize at their conditional database writes. If
publication wins, cancel returns COMPLETED unchanged. If cancellation wins,
publication fails and the owner stops the tree before acknowledging CANCELLED.
A second acknowledgement check covers cancellation arriving between the first
check and publication. If ownership expired, recovery cancels rather than
reassigning a job with cancellation set. Requests are idempotent.

Solver-level `GLOBAL_OPTIMAL`, `FEASIBLE_NOT_PROVEN`, `PROVEN_INFEASIBLE`, `UNKNOWN`
and `FAILED` remain the unchanged Hub's outcomes. A completed Hub invocation can
have result_status FAILED; infrastructure failures use job state FAILED and a
fixed infrastructure failure code. Interrupted computations do not publish an
incumbent or acquire a stronger proof label. Final plans are checked again with
the unchanged independent verifier inside the execution boundary.

## Process and resource boundaries

Each execution is a new credential-free process session with private 0700
nonce-scoped temporary storage and 0600 input/result files. It receives canonical
input through that private file, bounded datagram progress, and an atomic result
file capped at 8 MiB. It receives no Clerk, GitHub or MongoDB credentials.
The same execution UUID cannot inherit a previous attempt's files or results.

The supervisor owns database writes. Losing an acknowledgement/lease, shutdown,
explicit cancellation, memory pressure or execution deadline stops computation.
The session leader arms Linux parent-death handling; native solver children arm
kernel SIGKILL on parent death. A separate watchdog kills the session if valid
heartbeat pulses stop (at most 10 seconds, shorter in fault tests). Shutdown uses
identity-bound Linux pidfds, checks the execution marker, and signals only owned
processes; numeric PID reuse cannot target unrelated work. The worker is a
subreaper and joins known children. The Hub queue is bounded by solver count and
its processes are joined/closed; no mathematical selection/proof logic changes.

Cleanup normally allows one second for SIGTERM plus 0.5 seconds for SIGKILL and
root reaping. Healthy cancellation polling is at most 0.25 seconds. Database RPC
latency can add the configured bounded timeout before observation; a prolonged
DB outage cannot promise immediate database acknowledgement. The child watchdog
still stops an unresponsive owner's computation. Execution wall deadline is the
requested solver budget plus 12 seconds for orchestration/verification, followed
by cleanup. Unkillable kernel I/O, an OS freeze or denied process-control syscalls
cannot be cured by Python; resource capacity is retained and an orphan alert is
raised instead of claiming successful cleanup or starting unsafe overlapping work.
Linux `/proc`, parent-death notifications, subreaper and pidfd support are required.

Resource admission resolves the process's cgroup-v2 leaf and measures its effective visible RAM limits/usage,
host available RAM, CPU quota and affinity, including visible ancestor limits.
Unknown or unsupported hierarchy/capacity is conservative and never inferred as CPU count times RAM. CPU ceilings are refreshed, so transient pressure at import cannot permanently disable an otherwise recovered worker.
Each job reserves the upper bound of the *possible unchanged* solver address-space
caps plus 512 MiB Hub and 512 MiB spawn/tracker overhead. Service headroom is at
least 1400 MiB and accounts conservatively for measured current usage. Native
thread libraries are limited to one thread as in the tested execution topology.

A durable per-resource-domain `worker_resources` CAS coordinates all participating
API/worker instances sharing that cgroup/boot identity. Sum of memory/CPU
reservations must fit measured capacity before launch. Slots are not freed merely
because a resource clock expired while an old process might still allocate RAM.
A dead root with a live/paused owner can retire its compute reservation to zero,
retaining that owner's result files. Dead owners are reaped only after marked
processes are gone; only their nonce-scoped private temporary directories are
removed. Foreign PID namespaces are not assumed dead from invisible PIDs.
Operators must preserve meaningful cgroup domains and OS process visibility.

Smaller workers defer jobs for capable nodes, rather than declaring a cluster
job failed solely because of local limits. A temporarily blocked fair-queue head
can drain active capacity instead of being starved by small-job backfill. Queued
work retains its tenant admission until execution, cancellation or the bounded
24-hour expiry. Queue age/capacity-deferred alerts reveal a deployment with no
suitable worker. Candidate scans load at most 200 metadata records, never 200
complete confidential input/result snapshots.

**Isolation limit:** per-solver address-space limits are enforced, with a Hub soft
address-space limit and aggregate reservation/sampled-RSS supervision. This is
not a delegated hard whole-job memory cgroup or a universal OOM guarantee against
unrelated co-resident processes. RSS samples may miss instantaneous peaks and
sum shared pages twice; cgroup usage includes co-resident services and is marked
unavailable when the runner does not expose it. Very large result outputs exceed
the explicit storage budget and fail safely; no plan is silently truncated.

## Observability and alerts

`/api/admin/ops` retains the existing provisioned platform-admin, verified-identity
and configured MFA checks. It exposes explicit allowlists of worker metrics,
active generations, queue depth/age and per-organization reserved-job counts.
Unknown/nested fields remain private, even to platform admins without cost:read.
Ordinary tenant owners cannot access platform-wide telemetry. No inputs, prices,
full plans, Clerk credentials or opaque solver error text is logged.

Alert on missing/stale worker last_seen with queued work; increasing lease-renewal
failures/recoveries; retry exhaustion; nonzero orphans; old queue age/capacity
deferrals; persistent pending materializations; or reservation counts that do
not fall after terminal completion. Compare worker RSS, Hub RSS, cumulative
solver-child RSS and cgroup memory separately. `execution_metrics` is token-fenced
and private; operational snapshots are advisory, never execution authority.

## Forward deployment and rollback (instructions; not a production deployment)

1. Verify a full database backup/restoration in isolation. Stop **all legacy API,
   worker and administrative job writers**; do not mix unfenced legacy binaries
   with this protocol. Stop/clean their solver processes before ownership import.
2. Run from `backend` using securely provided deployment settings:
   `.venv/bin/python scripts/recover_worker_jobs.py` (read-only counts).
   Inspect legacy active jobs and pending reservations securely, never by copying
   customer snapshots into shared logs. Keep existing memberships/history intact.
3. Run `.venv/bin/python scripts/recover_worker_jobs.py --apply` in maintenance.
   Required indexes must succeed. One-time additive organization admission import
   retains accepted legacy active work, even if above today's lowered plan limit.
   Active legacy leases become expired for token-safe recovery. VALIDATING jobs
   resume from the original canonical snapshot, canonicalize a stored valid input,
   or fail explicitly without losing input. Terminal documents are untouched.
4. Re-run preflight/apply: both are resumable. Require no legacy active jobs and
   investigate any reserved job missing both its materialized job and prepared
   payload. Such corruption fails closed; do not erase reservations to hide it.
5. Start only compatible API/workers (`python -m worker` for a dedicated worker;
   the API retains embedded-worker startup). Ensure Linux process-control and
   cgroup visibility, current indexes, healthy MongoDB and live telemetry. Test
   claim, cancellation, failover, duplicate admission and financial projections
   with isolated development accounts/data before opening traffic.

New indexes: `(state, lease_until)` and `(state, queued_at_server)` on jobs;
unique `(org_id,id)` on job_submissions; unique resource-domain ID and worker ID
on worker_resources/worker_telemetry. Existing uniqueness/security indexes remain
required. Original memberships, material history and terminal job results are not
deleted or rewritten. Prepared receipts are retained; do not remove accepted
payloads before materialization or independently recycle idempotency identities.

Rollback must keep this admission, generation/UUID fencing, server-time lease and
process-supervision protocol, or remain in maintenance and forward-fix. Plain
`5cfcd36` has unfenced writers and is **not** a safe active-writer rollback.
Backport the protocol into a compatible rollback binary and rerun the suite.
Never reset generations, unset protocol markers, reopen terminal jobs, clear
admissions blindly or roll database state back under live workers. To retry a
terminal job, submit a new authorized job with a new idempotency key, preserving
its history. Backup restoration is a separate approved recovery operation.

## Reproducible verification and evidence

From `backend`, with the isolated loopback MongoDB test instance on port 27018:

```sh
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1 \
WORKER_EVIDENCE_PATH=/tmp/worker-measurements.json \
.venv/bin/python -m pytest tests/test_authorization.py tests/test_data_integrity.py \
  tests/test_optimization.py tests/test_worker_reliability.py -q --tb=short \
  --junitxml=/tmp/task002-results.xml
```

From `frontend`: `yarn install --frozen-lockfile --non-interactive`, then
`CI=true REACT_APP_BACKEND_URL=http://127.0.0.1:8000 yarn build`.

Worker tests use real standalone MongoDB, independent worker/API processes,
actual Linux signals, real Hub execution/independent verification, and a local
TCP proxy that interrupts only a test worker's connection. Unknown-ack tests
supplement those with failure injection immediately before/after real writes.
No production identity, credentials, database or test-only HTTP session injection
is introduced. Ephemeral RSA sessions retain real JWT verification; only external
Clerk key/profile retrieval is replaced in the isolated test driver.

Repeated controlled races: 10 claim races, 6 concurrent expiry recoveries,
10 cancellation/publication races and 6 cancellation/recovery/reassignment races,
plus independent-process claim/stale-owner/SIGSTOP/SIGTERM/SIGKILL/restart cases.
Additional coverage includes all cancellation stages, actual MemoryError,
execution timeout, network loss/recovery, unknown claim/heartbeat/terminal/admission
acknowledgements, duplicate submissions across two real API instances, all four
subscription limits, resource-pool contention, price-oracle negatives, fresh role
revocation, migration/preflight retry, terminal immutability and financial/tenant
projection after recovery. Existing optimization/auth/material tests remain.

The synthetic measurement probe is one 1000 mm stock and two 400 mm parts, exact
mode, exact adapter, stock_count objective, five-second solver budget. It records
wall time, time to first feasible solution, proof status, worker/Hub/solver-child
sampled peak RSS, solver CPU, cgroup peak and orphan outcome. It is evidence for
that workload only, not a universal throughput or optimality benchmark.

CI preserves the validated Ubuntu 22.04/MongoDB 8.0.34 digest/kernel gate,
least-privilege permission, pinned dependencies/actions, exact commit verification
and frontend build. It runs all four suites and preserves JUnit, environment and
synthetic resource measurements in `synthetic-backend-results` for seven days.
A blocking evidence step requires all four suites in JUnit and publishes actual
counts plus kernel as notices/summary, so the GitHub API can expose evidence even
when signed artifact storage is not allowlisted. Missing tests/artifacts do not
become a green backend job. Final completion reports hosted and local results
separately with the exact commit/run; local tests/actionlint are not hosted proof.

### Executed local results

The final full local command above, against standalone MongoDB 8.0.34, returned
**626 passed, 8 skipped, 0 failed in 64.80 seconds**. Breakdown:

| Suite | Passed | Skipped |
|---|---:|---:|
| Authorization | 384 | 0 |
| Data integrity | 64 | 0 |
| Existing optimization | 77 | 8 |
| Worker reliability | 101 | 0 |

The eight existing optimization skips state `objective outside adapter capability`;
no worker failure test is skipped. Ten existing FastAPI lifecycle deprecation
warnings remain. Frontend frozen installation passed in 0.56 seconds and the
production build compiled successfully in 15.82 seconds. `actionlint`, shell
syntax validation, `git diff --check` and changed-file credential scanning passed.
The Exact Engine, adapters, canonical model, physical rules, bounds, verifier,
Clerk verifier, dependency locks and existing test configuration are unchanged.

Fault-test development exposed a transient `/proc/<pid>/environ` read error during
pidfd cleanup, and cancellation/failure cleanup that could outlast a short test
lease. Cleanup now retries verified process identities without abandoning the
tree; only exact-current control-plane cancellation/recovery can resolve after
expiry. Expired mathematical publication remains forbidden. The controlled
identity-read failure, all cancellation stages and execution timeout regressions
passed, followed by the full suite. Invalid/absent cgroup limits with available
host memory and explicitly unlimited cgroups also have separate negative tests.

Measured environment: Linux 6.18.57, visible 32 GiB cgroup RAM, effective four CPU
cores. The final synthetic probe returned independently verified GLOBAL_OPTIMAL,
upper/lower stock_count bounds both 1 and gap 0. Its Hub first feasible time was
0.0002 s and proof returned by 0.3384 s (Hub total, not a separately instrumented
instant of proof); supervised execution including spawn/cleanup took 0.8550 s.
Sampled worker RSS was 48,132,096 bytes, Hub RSS 47,443,968 bytes, cumulative
solver-child RSS 56,025,088 bytes, simultaneous execution RSS 103,337,984 bytes
and co-resident cgroup usage 1,138,135,040 bytes. Solver CPU was 0.329 s; cleanup
0.0027 s, with zero remaining orphans. Measurements are workload-specific and
subject to the sampling/shared-page qualifications above. This task makes no
before/after solver-speed claim. Hosted runs independently generate their own
measurements, JUnit counts and verified source revision.

### Exact change map

| File | Purpose |
|---|---|
| `backend/job_store.py` | Durable admission, state machine, server clocks, fencing, migration/recovery |
| `backend/worker.py` | Checked ownership, isolated execution supervision and scheduling/telemetry |
| `backend/worker_resources.py` | cgroup/CPU measurement, cross-process resource CAS, identity-safe cleanup |
| `backend/execution_process.py` | Private session, bounded IPC/files, pidfd cleanup and memory sampling |
| `backend/execution_child.py` | Credential-free Hub/verifier boundary and parent/watchdog protection |
| `backend/optimization/hub.py` | Parent-death protection, bounded queue and child joining only |
| `backend/routes/jobs.py` | Atomic admission/cancellation integration; existing audit records retained |
| `backend/core.py` | Bounded MongoDB connection/operation timeouts |
| `backend/server.py` | Required indexes and fail-closed additive storage readiness |
| `backend/presentation.py` | Explicit operational metric projection |
| `backend/routes/admin.py` | Existing privileged-admin checks plus projected fleet/quota telemetry |
| `backend/scripts/recover_worker_jobs.py` | Read-only preflight and resumable maintenance recovery |
| `backend/tests/test_worker_reliability.py` | 101 real database/process and supplemental fault regression cases |
| `backend/tests/worker_process_tools.py` | Isolated independent worker/API test process driver |
| `backend/tests/worker_test_child.py` | Controlled real calculation-process crash/memory/cancellation fixture |
| `backend/tests/mongo_fault_proxy.py` | Test-only TCP interruption of a real MongoDB connection |
| `frontend/src/lib/api.js` | Preserve intended tenant across asynchronous token retrieval |
| `frontend/src/pages/Optimize.jsx` | Stable idempotency identity for same-tenant submission retry |
| `.github/workflows/verification.yml` | Required worker suite, actual JUnit notices and resource artifacts |
| `docs/TASK_002_WORKER_RELIABILITY.md` | Architecture, rollout/rollback, limits and verification evidence |
