# TASK 005.1 — operational remediation and release gates

Baseline `ddfcdfbfd0d308dc7e41e1dea62b35e6a1f386d4`; branch
`dev/phase-1-1-hardening`. No production deployment, production account, customer
database, main-branch mutation or mathematical-engine change is authorized or made.

## Decision

**NO-GO for production.** The local correctness and Development rehearsals below
do not establish delegated kernel containment, an authorized hosted Clerk gate,
hard-runtime endurance, staffed alert routing or production backup/KMS readiness.

## Final local verification

Verified implementation commit: `062daebe062d7b99aed529b8fc1a2a6bb9935042`.
The final full twelve-module local run actually returned **10,661 passed /
5,942 skipped / 0 failed / 0 errors**, **436.45 seconds**. JUnit confirms **100**
real organization race iterations. `profiles/task0051-local-results.json` preserves
module counts, oracle coverage and the original JUnit SHA-256. The skips remain
5,934 explicit oracle/adapter incompatibilities and eight optional solver cases;
no new skip or nonblocking correctness gate is introduced.

| Maintained module | PASS | SKIP |
|---|---:|---:|
| Authorization | 384 | 0 |
| Data integrity | 64 | 0 |
| Optimization | 77 | 8 |
| Worker reliability | 111 | 0 |
| Mathematical oracle | 9426 | 5934 |
| Adversarial proofs | 77 | 0 |
| Performance algorithms | 413 | 0 |
| Operational integrity | 44 | 0 |
| Operational security | 17 | 0 |
| Disaster recovery | 10 | 0 |
| Organization entitlements | 28 | 0 |
| Staging gates, including actual collector under two CPUs | 10 | 0 |

Frontend: **5 passed**, production build **PASS**. Live Clerk: **21/21 passed**,
4/4 test identities deleted, owned databases/processes cleaned and zero remaining
browser descendants. Matched benchmark: **12/12 completed**, no retries/orphans,
FEASIBLE_NOT_PROVEN on both industrial cases. The frozen interim long run remains
**FAIL**, and the corrected full workload hour and hard-runtime hour remain
**NOT EXECUTED**. Production recommendation stays **NO-GO**.

## Verified hosted source run

[GitHub Actions run 42689248626](https://github.com/MuhammedAcibalik/linearopt-studio/actions/runs/42689248626),
source commit `062daebe062d7b99aed529b8fc1a2a6bb9935042`: **SUCCESS**.
Backend: **10,661 passed / 5,942 skipped / 0 failed / 0 errors**; frontend: **5
passed**, actual production build **SUCCESS**. The GitHub API annotations confirm
100 organization race iterations, all 28 organization and all 10 staging tests,
and 3,072 independent oracle instances / 1,956 objective sequences. These are
actual hosted observations, not local results substituted for hosted execution.

Immutable source checkout and read-only mounts remained enforced. Runner kernel
was **6.8.0-1070-azure**. The separate 128-MiB Docker primitive passed with one
kernel OOM and no live descendants; it still does not satisfy the blocked actual
application-delegation gate.

GitHub preserved `synthetic-backend-results` (artifact **13707551087**,
463,023 bytes) and `frontend-proof-results` (artifact **13706865339**, 710 bytes),
both unexpired when inspected. Metadata/digests and API-derived counts are in
`profiles/task0051-hosted-results.json`; raw hosted JUnit was not downloaded
into this workspace. The two earlier failed hosted runs remain documented below.
The authenticated staging job was **SKIPPED / NOT EXECUTED** on this normal push;
its protected environment remains unverified. **NO-GO is unchanged.**

This final documentation/evidence delivery adds no implementation change to the
verified source commit. Its own exact-commit workflow must still be observed after
push; this report does not invent a result for an unobserved future run.

## Confirmed defects and changes

1. `POST /api/orgs` counted existing organizations and inserted separately. Two
   API replicas could exceed ten creator-owned organizations, and retries had no
   durable identity. `organization_store.py` introduces protocol 1: an indexed
   immutable user/request receipt, journaled primary/majority user-document CAS,
   accepted-ID set and bounded pending outbox. Materialization never guesses that
   a failed acknowledgement means a write did not happen. Terminal receipt precedes
   exact outbox cleanup. Reading the user snapshot before the terminal receipt and
   incrementing its revision on admission/cleanup prevents stale re-admission.
   Recovery completes accepted intents after API death. Malformed accounting or
   intent is a repair condition, not free quota. Old organizations, personal
   workspaces, ownership and historical memberships remain intact, including legacy
   accounts already above ten. New organizations keep the existing professional
   plan and authenticated owner; caller-supplied plan/members remain ineffective.
2. The protected exporter used `type(value) is int`. Actual MongoDB BSON `Int64`
   queue-age values were excluded and reported as zero. A real Prometheus rehearsal
   detected the defect. The exporter now accepts integer subclasses while rejecting
   booleans; the same correction covers large persisted counters and histogram
   counts. Regression tests use actual BSON values, including counters above 2^33.
3. The Docker memory primitive did not verify the actual application gate.
   `staging_containment.py`, `staging_worker.py` and `staging_fault_child.py` provide
   a non-root actual Worker/Execution cgroup gate, attachment-before-release
   observation, descendant membership sampling, kernel OOM/timeout/cancel/crash and
   old-generation rejection scenarios. They are separate staging executables;
   application requests cannot select their fault child. The current runtime
   cannot execute their positive path and is explicitly blocked.
4. Collector/alert checks, real-login journeys and the multi-tenant soak lacked
   standalone operational commands. New staging scripts use actual APIs, Worker,
   native optimization and isolated MongoDB. Their reports distinguish real Clerk
   login from ephemeral signed test sessions and supervised Development operation
   from kernel containment. Database interruptions affect only an owned TCP fault
   proxy, never the shared server. E2E identities are automatically deleted,
   including uncertain account-creation outcomes. Cleanup failure fails the gate.
5. Production backup prerequisites were not an executable readiness contract.
   The existing synthetic AES-256-GCM implementation is preserved. A separate
   topology-specific design specifies standalone snapshot quiescence, future
   replica-set requirements, offsite immutability, KMS/key rotation, separated
   operator permissions, failed/overdue notifications and RPO/RTO targets. It
   provisions nothing and keeps every missing external dependency as a blocker.

## Reproducible local commands

Python 3.11.17; locked backend/frontend dependencies; MongoDB 8.0.34 standalone
test instances on loopback 27018 and dedicated recovery 27019; Database Tools
100.20.0. Every native test sets `OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
MKL_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1`. Evidence paths below are outside source.
Prometheus/promtool 3.16.0 are extracted from immutable image
`prom/prometheus@sha256:e04987641b57704f408e31f6373ba4138ecf27cb4a165d24aabb6c38fddd0f06`.

From `backend`, with the test MongoDB URI and Prometheus/tool paths configured:

```bash
.venv/bin/python -m pytest tests/test_authorization.py tests/test_data_integrity.py tests/test_optimization.py tests/test_worker_reliability.py tests/test_mathematical_oracle.py tests/test_proof_adversarial.py tests/test_performance_algorithms.py tests/test_operational_integrity.py tests/test_operational_security.py tests/test_disaster_recovery.py tests/test_organization_entitlements.py tests/test_staging_gates.py -q --tb=short --junitxml=/private/backend-final.xml
```

The twelve maintained isolated modules above are the mandatory full regression
catalog. The three legacy `/app/...` deployment scripts (`test_api_e2e.py`,
`test_fixes_iter2.py`, `test_failure_injection_e2e.py`) require an old external
application fixture; they are not relabeled as executed. Actual real-login browser
coverage is the separate existing 17+4 journey gate below.

```bash
backend/.venv/bin/python -m pytest backend/tests/test_organization_entitlements.py -q --tb=short --junitxml=/private/organizations-final.xml
backend/.venv/bin/python -m pytest backend/tests/test_staging_gates.py -q --tb=short --junitxml=/private/staging-gates-full.xml
backend/.venv/bin/python -m pytest backend/tests/test_disaster_recovery.py -q --tb=short --junitxml=/private/recovery-new.xml
PROMETHEUS_BIN=/private/tools/prometheus backend/.venv/bin/python backend/scripts/staging_observability.py --output /private/observability.json
/private/tools/promtool check rules ops/observability/alerts.yml
/private/tools/promtool test rules ops/observability/alerts.test.yml
backend/.venv/bin/python backend/scripts/staging_e2e.py --output /private/staging-authenticated.json
backend/.venv/bin/python backend/scripts/staging_containment.py --output /private/application-containment.json
```

From `frontend`:

```bash
yarn test --watchAll=false --runInBand --json --outputFile=/private/frontend-tests.json
yarn build
```

Executed focused results at the first checkpoint: **27 organization tests passed**, including four cases
with 25 independently reset real-Mongo races each across two real API processes
and six simultaneous clients (**100 total iterations**). Cases cover distinct
requests at the ceiling, identical-key replay, conflicting-body identity and two
users. Twelve deterministic write-failure/unknown-ACK points cover initialize,
prepare, reserve, organization write, receipt and cleanup before/after commit.
Three additional API-process crash/restart points cover prepared, reserved and
materialized stages. Negative cases cover missing session, changed request,
normalized whitespace, legacy over-limit preservation, stale admission, malformed
accounting and damaged accepted intents retaining their reservation. Historical
membership rows are checked unchanged after every race iteration.

**6 staging-gate tests passed**, including both fail-closed cgroup preflights,
actual BSON exporter protection, privacy, a real collector/fault pipeline and a
75-second actual topology smoke run. **10 recovery tests passed**, including an
encrypted restore that recovers an accepted organization intent. Frontend unit
tests: **5 passed**, no failures/skips. Production frontend build: **PASS**.
Full-suite final counts are recorded after actual execution, below.

## Actual operational evidence and limitations

The protected real Prometheus collector passed **7/7** scenarios: real MFA/admin
scrape and unauthorized denial; server-time queue age and an actual firing alert;
native proof distribution/job latency; actual stale-generation publication
rejection; execution-process crash; owned DB-transport outage and scrape recovery;
and exported-data privacy. `promtool` validated **14 rules** and their positive
and negative series. OOM rule evaluation uses synthetic series. **Application
kernel OOM is not established**. External alert delivery is **NOT CONFIGURED**.
The first collector attempt found the BSON integer defect; a subsequent harness
correction refreshed the real worker heartbeat while waiting for the rule's
one-minute duration. Only the completed seven-scenario run is reported as PASS.

The reproducible real Clerk Development command executed all existing **17+4**
browser scenarios against the actual React production bundle, FastAPI, Worker,
MongoDB, native solvers and independent result checker. Chromium sandbox and TLS
validation stayed enabled; no mocked login, stored session, screenshot or auth
trace was used. Four task-owned Development identities were created and deleted.
The restored application used the same real Clerk sessions and retained role,
financial, tenant and proof protections. Sanitized evidence is in
`profiles/task0051-clerk-e2e.json`. This is local authenticated execution, **not
hosted authenticated execution**.

The E2E synthetic recovery measured 16 collections / 53 documents: encrypted
backup **0.2223 s**, authenticated restore **1.0315 s**, followed by successful
relational/index/intent recovery and four restored real-login journeys. These
small-fixture measurements do not establish production RPO/RTO. The separate
recovery regression suite also exercises accepted quota recovery.

Actual containment command: exit **2**, **BLOCKED — staging infrastructure
required**, reason `cgroup_delegation_missing`, zero scenarios and no solver
launched. Root/non-cgroup filesystems also fail before workload creation. Safe
prerequisites are specified in `STAGING_RELEASE_GATES.md`: non-root owned cgroup-v2
delegation, enabled memory/cpu/pids controllers, finite visible ancestors, adequate
capacity and API/worker separation. No privileged container, host-wide permission
change or fabricated successful domain is used. The positive cgroup scenarios
remain **NOT EXECUTED** until that infrastructure is supplied.

GitHub environment lookup for `linearopt-staging-validation` returned **404**.
Authorization/availability could not be established. No environment, self-hosted
runner or GitHub secret was created, and no Codex credential was copied into
GitHub. The hosted real-authenticated staging gate is **NOT EXECUTED**.

## CI policy

Existing mandatory backend/frontend jobs retain read-only repository permissions,
immutable action/runtime/image pins, exact checked-out commit verification,
kernel compatibility guard, isolated MongoDB databases and unchanged solver tests.
The backend now also extracts pinned Prometheus tools, evaluates alert rules,
executes both new test modules and asserts their JUnit presence/counts plus at
least 100 actual race iterations. It mounts the committed source read-only and
prints real per-suite counts rather than substituting local results.

Manual `staging=true` additionally requires the protected Development-only
environment, a separately provisioned `linearopt-staging` non-root runner and
delegated root. It runs actual containment, Clerk journeys/cleanup, real collector
and a full hour with `--require-hard`. Only explicitly named sanitized JSON reports
are artifact candidates; no credentials, manifests, browser profiles or database
archives are uploaded. This job is not a production deployment.

## Outstanding release blockers

- Actual delegated application containment and kernel OOM/cleanup evidence.
- A successful corrected full Development workload hour and diagnosis/recovery of
  the ten recorded transport failures; the frozen interim run FAILED.
- A full one-hour soak under the hard-runtime topology; supervised Development
  endurance is separate evidence.
- Authorized hosted real Clerk environment/runner/Development credentials and a
  successful real authenticated staging dispatch.
- Staffed external alert routing with tested delivery/acknowledgement.
- Provisioned consistent production snapshots, offsite immutable ciphertext,
  KMS/rotation/operator boundaries and a production-scale restore drill. Contract
  targets RPO ≤1 hour / RTO ≤30 minutes are assumptions, not achieved service levels.

See `STAGING_RELEASE_GATES.md`, `BACKUP_OPERATIONAL_CONTRACT.md` and
`ops/backup/production-contract.yml` for safe prerequisites and migration/rollback.

## Final execution record

The first full twelve-module run actually returned **10,653 passed / 5,942 skipped /
1 failed**, 484.94 seconds. The failure was the existing two-worker simultaneity
assertion: it read historical events from two separate snapshots and observed the
same worker ID. The test fixture now gates both real worker starts and requires
two distinct live owners with events matching their current execution IDs in the
same observation. Both cancellations and unchanged prior terminal results are
checked. The strengthened scenario passed once, then **3/3** fresh repetitions
passed. No production Worker, lease duration or solver was altered to make it pass.
The final complete rerun, matched benchmark, hour endurance and hosted results
are appended only after they actually finish.

The next focused checkpoint passed **32/32**: all **28** organization tests
(including 100 repeated real API/Mongo races), **3** independent live-worker
concurrency repetitions, and the identity-cleanup failure unit test. The missing
accounting-revision regression confirms accepted capacity cannot be reinitialized
as legacy state. Full accounts reject new unaccepted identities without creating
unbounded denied receipts.

One intermediate real-login repeat failed without a retained scenario diagnostic;
all four accounts and owned databases were cleaned. A subsequent attempt exited
before the old port preflight produced a report. The command now retains only
allowlisted scenario/status diagnostics (including browser deadlines), reports
occupied ports explicitly and accepts real TIME_WAIT without displacing a live
listener. An actual socket regression verifies both behaviors. Another full
real-login run passed **21/21** with verified account/database cleanup. The precise
root cause of the intermediate browser failure was not retained and remains
unconfirmed; it is not silently reclassified as a pass. Browser cleanup now uses
private sessions and the existing identity-safe execution reaper, including
detached descendants.

### Failed complete rerun and first hosted checkpoint

The second complete local run at `c6a2748` returned **10,658 passed / 5,942
skipped / 1 failed**, 487.87 seconds. Every maintained authorization, integrity,
worker, oracle and optimization test passed; the 75-second soak smoke failed its
required DB-interruption assertion because the iteration-10 injection had not
been reached under concurrent load. The corrected harness injects DB interruption
at iteration 2 and role changes at iteration 4; it retains the same coverage
assertions and strict failure behavior.

Hosted checkpoint [42683178262](https://github.com/MuhammedAcibalik/linearopt-studio/actions/runs/42683178262)
actually **FAILED**: frontend SUCCESS, backend **10,657 passed / 5,942 skipped /
2 failed / 0 errors**. All 28 organization tests, 111 worker tests and existing
correctness/security suites passed. Both failures were in the staging module.
Per-step annotation truncation hid their detailed messages; a separate bounded
failed-test diagnostic step now preserves them without printing sessions/keys.
This run is not claimed as a hosted success.

The strengthened browser reaper initially treated the existing cleanup-result
dictionary as a boolean instead of inspecting `orphans_remaining`. This incorrectly
failed a run that had no surviving browser process. It now reads the explicit
count, and a real detached-process regression checks actual reaping plus fail-closed
behavior for a reported survivor.

### Executed one-hour Development reliability run — FAIL

The frozen interim Development candidate ran **3,611.465 seconds**, 692 cycles,
three synthetic tenants, two actual APIs and two native Workers: **2,049 jobs**,
46 worker restarts, 46 owned DB-transport interruptions, 92 authorization changes
and 23 rejected old-generation publications. Results: 1,772 GLOBAL_OPTIMAL,
134 FEASIBLE_NOT_PROVEN, 132 CANCELLED and 11 FAILED. Recognized receipts were
independently rechecked. **0 duplicate jobs, 0 live orphan processes, 0 leaked
admissions, 0 unfinished resource entries**; 114 job retries were recorded.

The strict gate **FAILED** with 12 unexpected requests: 10 HTTP transport errors
and two false cross-tenant expectations caused by the harness selecting T1's
viewer when T1 became the first admitted tenant after T0 backpressure. The latter
selection defect is fixed by always choosing a different tenant, with regression
coverage; it is not an application authorization bypass. The root cause of the
10 transport failures is **unconfirmed**. Pipe metadata ruled out full stderr
channels (5,751 of 65,536 bytes on one API, zero on the others at the probe). No
raw logs or credentials were printed. Earlier failures are not erased or relabeled.

The completed-request latency sample was n=5,064: p50 0.07118 s, p95 0.36209 s,
max 8.15817 s. Transport-error latency was omitted by that interim harness, so
these are not all-request tail bounds. Peak sampled Worker RSS was 49,385,472 bytes;
shared parent cgroup usage peaked at 5,260,791,808 bytes. Maximum measured job
latency was 72.626 s; throughput 0.567882 jobs/s. This is synthetic low-rate
Development evidence under concurrent regression activity, not a production SLA.

The frozen backend SHA-256 matched before/after:
`6bc7b75a4e536c839b01ee499d31a2e36b20d2c1bbcdd235a3d75cd484a12de4`.
The manifest records the 81 frozen Python paths and their hashes plus files refined
later. This candidate is **not the exact final commit**. Raw sanitized results,
manifest and post-cleanup count are separate profile artifacts. A preliminary
attempt was deliberately aborted when valid 429 backpressure had been classified
as unexpected; that incomplete attempt is not one-hour PASS evidence.

The corrected harness retains the strict failure assertion, adds bounded finite
route/error-class diagnostics and failed-attempt latency, preserves an uncertain
POST's idempotency key for retry and never prints exception text, identifiers,
bodies or bearer values. A new **full corrected one-hour run has NOT EXECUTED**.
Fresh successful endurance and diagnosis of the recorded transport errors remain
release blockers alongside the unexecuted hard-runtime hour.

### Hosted resource-boundary diagnosis and correction

[Run 42686405682](https://github.com/MuhammedAcibalik/linearopt-studio/actions/runs/42686405682),
commit `e34db989ac8091bca350490ab41f8acdaaa53da1`, actually returned backend
**10,660 passed / 5,942 skipped / 1 failed**, frontend **SUCCESS**. The newly
retained diagnostic showed `execution_crash_metrics`, 2,000 CPU units, over
4.1 GiB available memory, 71 capacity deferrals and no crash-job claim. The
controlled crash request omitted `solvers`, requesting the default portfolio's
CPU budget on a two-CPU runner. It was correctly deferred by the real Worker.
The controlled fault now explicitly requests one `exact` solver, like the native
proof case. No worker reservation, memory limit, health check, timeout, correctness
assertion or mathematical solver policy is bypassed. The real collector regression
now restricts CPU affinity to two CPUs before importing unchanged application code,
so a larger local host cannot hide that mismatch.

The soak timer now starts only after both APIs and both Workers are ready and
records warmup and workload seconds separately. Startup no longer counts toward
the requested workload duration. The original failed frozen run used the earlier
wall-clock timer; it is not promoted to a successful full workload hour.

### Latest real authenticated and recovery evidence

The corrected committed browser command again passed **17+4** real Clerk
Development scenarios with **4/4 accounts deleted**, both owned process/database
cleanup checks true and **0** remaining browser descendants. The actual detached
process regression also passed; a nonzero reaper count still fails closed.
The updated profile records the latest 16-collection / 53-document encrypted
backup at **0.2223 s** and authenticated restore at **1.0315 s**.

### Matched industrial benchmark — executed

Both backends used the identical current measurement driver, archived baseline
`ddfcdfbfd0d308dc7e41e1dea62b35e6a1f386d4`, canonical inputs, two-CPU affinity
`0,1`, 32-GiB observed memory boundary, one native thread per solver, compatible
limited portfolio and **10-second solver budgets**. Both 1,635-piece cases were
run three times per backend. Actual command for each source, from repository root:

```bash
LINEAROPT_BENCHMARK_BACKEND=/private/source/backend taskset -c 0,1 backend/.venv/bin/python backend/scripts/benchmark_industrial.py --output /private/industrial.json --label TASK005.1 --repeat 3 --limited-portfolio --cases stress_1635_stock_count stress_1635_stock_count_scrap_length
```

Native-thread environment variables were all 1; Clerk keys were blank and no
customer data was used. **12/12 COMPLETED**, one attempt each, zero Worker retries
or orphan processes. Canonical hashes, budgets, affinity and resource boundaries
were programmatically compared and matched. Both sources returned independently
verified **FEASIBLE_NOT_PROVEN** results: 226 stocks, independent lower bound 225,
primary relative gap **0.4425%**, no time-to-proven-optimum claim.

| Case | Baseline median wall s | Candidate median wall s | First feasible median s, baseline → candidate | Peak execution RSS bytes, baseline → candidate |
|---|---:|---:|---|---|
| stock count | 11.6586 | 11.5239 | 0.0058 → 0.0088 | 192167936 → 191823872 |
| stock count then scrap | 11.8184 | 12.5627 | 0.0063 → 0.0067 | 185966592 → 185901056 |

The lexicographic raw canonical vectors were baseline `[226,1266500]` in all
three runs; candidate `[226,1266500]`, `[226,1166500]`, `[226,1266500]`. The second
case's wall median is about 6.3% slower; one candidate incumbent is better on
its secondary objective. With three time-limited samples and unchanged algorithm
source, these observations establish neither universal speedup nor a generalized
performance regression. Full timing/bound/proof/RSS records are preserved in the
two `task0051-industrial-*.json` profiles. `backend/optimization/` remains byte-for-byte
unchanged against the baseline.

The corrected actual collector test passed with two-CPU affinity, and the full
updated staging module returned **10 passed / 0 failed / 0 skipped**, 246.52 s.
The measured smoke workload now lasts at least 75 seconds after readiness, and
its required DB fault, worker restart and cleanup assertions remain enabled.

## Exact changed files against the baseline

```text
.github/actionlint.yaml
.github/workflows/verification.yml
backend/core.py
backend/organization_store.py
backend/recovery_integrity.py
backend/routes/account.py
backend/routes/admin.py
backend/scripts/ci_backend.sh
backend/scripts/staging_containment.py
backend/scripts/staging_e2e.py
backend/scripts/staging_fault_child.py
backend/scripts/staging_observability.py
backend/scripts/staging_soak.py
backend/scripts/staging_support.py
backend/scripts/staging_worker.py
backend/server.py
backend/storage_schema.py
backend/telemetry.py
backend/tests/test_disaster_recovery.py
backend/tests/test_organization_entitlements.py
backend/tests/test_staging_gates.py
backend/tests/test_worker_reliability.py
backend/tests/worker_process_tools.py
docs/BACKUP_OPERATIONAL_CONTRACT.md
docs/OPERATIONS_RUNBOOK.md
docs/STAGING_RELEASE_GATES.md
docs/TASK_005_1_VERIFICATION.md
docs/TASK_005_PRODUCTION_READINESS.md
docs/TASK_005_VERIFICATION.md
docs/profiles/task0051-application-containment.json
docs/profiles/task0051-clerk-e2e.json
docs/profiles/task0051-hosted-results.json
docs/profiles/task0051-industrial-baseline.json
docs/profiles/task0051-industrial-candidate.json
docs/profiles/task0051-local-results.json
docs/profiles/task0051-observability.json
docs/profiles/task0051-soak-hour.json
docs/profiles/task0051-soak-post-cleanup.json
docs/profiles/task0051-soak-source-manifest.json
frontend/src/pages/Settings.jsx
ops/backup/production-contract.yml
ops/observability/alerts.test.yml
ops/observability/alerts.yml
```
