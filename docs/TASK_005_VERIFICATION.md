# TASK 005 — executed verification and delivery

Historical TASK 005 evidence below is retained. TASK 005.1 commands, current
results and remaining gates are recorded separately in
[TASK_005_1_VERIFICATION.md](TASK_005_1_VERIFICATION.md) and
[STAGING_RELEASE_GATES.md](STAGING_RELEASE_GATES.md).

Production release is **BLOCKED** by unavailable safe cgroup delegation in the
managed cloud and missing positive app-level hard-containment staging evidence.
This report distinguishes implemented controls from measured enforcement.
No production deployment or customer-account/database access occurred.

## Local commands and actual results

Native tests used Python 3.11.17 and locked requirements, real isolated MongoDB
8.0.34, `OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1`.
The recovery suite used matching MongoDB Database Tools 100.20.0 on the dedicated
second standalone. The same binary was executed successfully in the pinned
CPython Bookworm container used by CI.

```bash
python -m pytest tests/test_authorization.py tests/test_data_integrity.py tests/test_optimization.py tests/test_worker_reliability.py tests/test_mathematical_oracle.py tests/test_proof_adversarial.py tests/test_performance_algorithms.py tests/test_operational_integrity.py tests/test_operational_security.py tests/test_disaster_recovery.py -q --tb=short --junitxml=backend-release.xml
```

**10,619 passed / 5,942 skipped / 0 failed / 0 errors**, 117.96 seconds.
The skip count is unchanged from TASK 004: 5,934 explicit oracle/adapter
incompatibilities and eight unavailable optional/commercial solver cases.

| Suite | PASS | SKIP |
|---|---:|---:|
| Authorization | 384 | 0 |
| Data integrity | 64 | 0 |
| Optimization | 77 | 8 |
| Worker reliability | 109 | 0 |
| Mathematical oracle | 9,426 | 5,934 |
| Proof adversarial | 77 | 0 |
| Performance algorithms | 413 | 0 |
| Operational integrity | 44 | 0 |
| Operational security at this full-suite checkpoint | 16 | 0 |
| Disaster recovery | 9 | 0 |

One additional Development-injection/live-configuration negative test was then
added. Actual final `pytest tests/test_authorization.py tests/test_operational_security.py`
execution: **401 passed / 0 skipped / 0 failed**, 30.13 seconds, including all
17 operational-security tests. This is additional executed evidence, not an invented
10,620-test full local run. After the rehearsal namespace guard correction, the
actual recovery-suite rerun was **9 passed / 0 skipped / 0 failed**, 9.77 seconds.
Hosted counts for the final committed catalog must be obtained from hosted JUnit.

The independent oracle actually exercised 3,072 deterministic instances and all
1,956 objective sequences: 1,540 feasible and 1,532 infeasible instances. Independent
checking and mathematical source remain unchanged.

From `frontend`:

```bash
yarn test --watchAll=false --runInBand --json --outputFile=frontend-tests-release.json
yarn build
```

**5 passed / 0 failed / 0 skipped**; production build **PASS** (18.54 seconds).
`actionlint .github/workflows/verification.yml`, `git diff --check` and exact
baseline comparison of `backend/optimization/` also passed.

## Real authenticated browser evidence

Pinned Playwright 1.58.2 and system Chromium, **sandbox enabled**, TLS validation
preserved. Local loopback bypass applies only to local application requests; the
managed proxy still handles external Clerk destinations. No request/response
mocking, captcha-response rewriting, synthetic bearer session, production account,
storageState, login screenshot/video or authentication trace was used.

The actual React production bundle, FastAPI, durable Worker, native solvers and
four task-owned Clerk Development users completed **17/17 scenarios**:
login and Development email verification; organization creation/invitations and
three role logins; project create/edit/duplicate/stale-version rejection; material
creation, hidden price preservation and forbidden price update; real independently
certified GLOBAL_OPTIMAL result; actual formula-safe CSV download; distinct
FEASIBLE_NOT_PROVEN display; invalid native result rejected with a verified
fallback; reload during optimization, progress/cancel/history; nonfinancial JSON/UI
and foreign-tenant access denial; existing-session role revocation and editor
clearing; **real JWT expiry** plus missing/invalid-session 401s; logout and protected
reload redirect.

An additional **4/4** real-browser scenarios passed after encrypted restore and
application restart: owner login, restored project/certified-job history and prices,
nonfinancial session/CSV access, and persistent role revocation/foreign-tenant denial.
See `profiles/task005_browser.json` and `profiles/task005_browser_restored.json`.
All four exact task-created Clerk Development users were deleted after testing;
only the three exact task-owned live-rehearsal databases were removed. Existing
application databases and customers were untouched. Private manifests/keys/archives
remain outside Git; no credential values are in these evidence files.

## Recovery and resource results

The automated recovery scenario restored memberships, material history/outboxes,
projects, a running job, submissions, admission/resource metadata, audit/retention
state and indexes, then started the real API and verified tenant projections.
Backup 0.2667 s, restore 0.7055 s, encrypted archive 30,449 bytes. It recovered the
interrupted running job to QUEUED with source authority invalidated and preserved
historical membership records. Fault cases include corrupted/truncated ciphertext,
wrong keys, failed dump/unlock recovery, unknown fsync ACK, partial restore quarantine,
future worker protocol and cross-tenant project relationships.

The separate actual Clerk E2E dataset rehearsal used 14 collections / 211 documents:
AES-256-GCM archive 297,444 bytes; backup **0.1651 s**, restore **0.5955 s**,
full clone/checkpoint/encryption/restore/offline-ready sequence **1.5831 s**.
Fourteen recognized terminal proof receipts were independently revalidated.
These small synthetic timings establish no production-size RPO/RTO. Targets and
unprovisioned scheduling/offsite/key prerequisites are in OPERATIONS_RUNBOOK.md.

Local cgroup delegation is **UNAVAILABLE** (read-only, no delegation). The normal
Docker kernel probe initially failed; diagnosis found an exposed 32-GiB outer
boundary rather than the requested 128-MiB boundary. The corrected preflight now
refuses allocation unless the exact kernel limit is visible and records
**UNVERIFIED**, with `allocation_started=false`. No local kernel OOM success is
claimed. Required-isolation missing-root/fake-filesystem/live-supervised negatives
pass without launching a solver. Positive app-level kernel OOM/delegation,
crash/cancellation/descendant cleanup requires supported delegated staging.

Hosted CI additionally runs the credential-free native-Docker kernel probe as a
blocking prerequisite. A hosted primitive PASS does not establish managed-cloud
or app-level delegated containment.

## Matched industrial non-regression evidence

Both sides used exactly canonical hash
`60b85d3b678ca48c10747d51677ed27e5a42adbd85fe4fc37f70f3602f754622`,
1,635 pieces / 30 types, stock_count objective, 10-second solver budget,
three repetitions, identical limited exact/cg portfolio, native thread caps,
affinity and observed parent limits. Baseline code was archived from
`207e3ef85324981cf96431fffe3893f762817668`; the same driver measured both backends.
Full synthetic records retain memory, queue/startup, timing, proof and crash data
in `profiles/task005_baseline.json` and `profiles/task005_current.json`.

| Metric | Baseline | TASK 005 candidate |
|---|---:|---:|
| Verified stock-count incumbent, all three runs | 226 | 226 |
| Independent lower bound | 225 | 225 |
| Relative gap | 0.4425% | 0.4425% |
| Globally proven | No | No |
| Median first feasible, s | 0.0053 | 0.0056 |
| Median Hub duration, s | 10.6844 | 10.6864 |
| Median total wall, s | 11.3316 | 11.3299 |
| Nearest-rank p95 wall, s (n=3) | 11.4157 | 11.4815 |
| Completed / retries / orphans | 3 / 0 / 0 | 3 / 0 / 0 |
| Maximum sampled execution-tree RSS, bytes | 192,061,440 | 192,438,272 |
| Maximum sampled parent-cgroup usage, bytes | 10,309,496,832 | 10,147,639,296 |

No material regression was detected in this matched fixture. Three samples do not
establish a universal speed/optimality/tail-latency guarantee. TASK 003/004 evidence
was retained unchanged. No mathematical/solver files changed.
RSS sampling can miss brief peaks or count shared pages twice; parent-cgroup usage
includes co-resident services/cache and is not a job hard-limit measurement.

## Development failures and remaining gates

Failed development attempts were not counted as PASS: the first broad run found
a startup test double lacking the new quarantine read; the corrected double still
forces required-index failure. Real concurrent project retries exposed stale
prepared snapshots returning 503, corrected by rereading the immutable receipt.
A streamed-body test exposed an exception escaping response disconnect handling;
body limiting was moved before dispatch. Initial browser harness failures involved
selectors/required fields/closed advanced UI; switching tenants from an old project
also exposed a real UI navigation issue, now corrected. First-sign-in audit fault
injection initially targeted PyMongo rather than Motor and did not fire; corrected
Motor injection verifies its hit and actual before/after-commit recovery. ESLint
cleanup-ref warnings were corrected and production build rerun successfully.

Release blockers: positive supported-runtime app hard-containment evidence;
production backup scheduling/offsite key management; protected metrics collector
and staffed alert routing; approved staging load and at least one-hour soak.
The account-level organization-creation convenience count limit remains race-prone;
project entitlements and compute admission are atomic, and user job throttles span
organizations. Immutable history/receipt storage deliberately has no destructive
TTL. See TASK_005_PRODUCTION_READINESS.md for full defect and risk policy.

## GitHub evidence

Implementation commit **`69f603f097f3572c5124f898ba96400aafcc5f9d`** was pushed to
`dev/phase-1-1-hardening`. Actual hosted run:
[42510889865](https://github.com/MuhammedAcibalik/linearopt-studio/actions/runs/42510889865).

- Backend: **SUCCESS**, **10,620 passed / 5,942 skipped / 0 failed / 0 errors**,
  obtained from the actual GitHub check-run JUnit annotation.
- Frontend: **SUCCESS**, production build successful and **5 passed / 0 failed / 0 skipped**.
- Blocking native-Docker kernel OOM/process-tree test: **SUCCESS**, proving its
  asserted 128-MiB kernel boundary, at least one kernel OOM kill, zero remaining
  descendants and a healthy unrelated container. This does not establish application
  cgroup delegation in the managed environment.
- Exact commit checkout and unchanged-tested-source checks: **SUCCESS**.
- Backend artifact `synthetic-backend-results`: **13630000411** (368,375 bytes).
  Frontend artifact `frontend-proof-results`: **13628614357** (711 bytes).
  Both were present and unexpired when queried. Their standard GitHub download
  links remain in the run; no additional network permissions were requested.
- `main` still resolves to `46460de9d438674f3b7d16b2c969b85a0a12a093`.

See `profiles/task005_hosted.json` for the API-derived metadata. GitHub limits
annotations emitted by one step, so a follow-up CI evidence change publishes
kernel, operational/recovery and oracle notices separately without altering test
commands or weakening a gate. The final delivery response records that subsequent
commit's actual run as well. The existing diagnostic-only `prior-evidence` job is
skipped on push by its existing workflow-dispatch condition; no backend/frontend
verification job or new operational test was skipped.

GitHub emitted a nonblocking maintenance warning about pinned actions whose
metadata targets Node 20; GitHub ran them on Node 24. Runtime/image/action pins
remain unchanged. This warning does not substitute for test evidence.
The workflow preserves exact-SHA checkout, source immutability checks, read-only
repository permissions, kernel compatibility gate, immutable MongoDB/Python images,
healthy isolated MongoDBs, all existing suites and the frontend production build.
New operational/recovery suites are mandatory; missing database tools or recovery
infrastructure fails rather than skips. JUnit, kernel and environment artifacts
are retained for seven days. Hosted evidence records actual execution; local
pytest or actionlint alone is never treated as hosted success.

## Exact changed files

- `.github/workflows/verification.yml`
- `backend/clerk_auth.py`
- `backend/containment.py`
- `backend/core.py`
- `backend/disaster_recovery.py`
- `backend/execution_gate.py`
- `backend/execution_process.py`
- `backend/job_store.py`
- `backend/material_history.py`
- `backend/policy.py`
- `backend/project_store.py`
- `backend/recovery_integrity.py`
- `backend/routes/account.py`
- `backend/routes/admin.py`
- `backend/routes/jobs.py`
- `backend/routes/projects.py`
- `backend/scripts/ci_backend.sh`
- `backend/scripts/rehearse_kernel_oom.py`
- `backend/scripts/rehearse_recovery.py`
- `backend/server.py`
- `backend/storage_schema.py`
- `backend/telemetry.py`
- `backend/tests/test_authorization.py`
- `backend/tests/test_disaster_recovery.py`
- `backend/tests/test_operational_integrity.py`
- `backend/tests/test_operational_security.py`
- `backend/tests/test_worker_reliability.py`
- `backend/tests/worker_process_tools.py`
- `backend/throttling.py`
- `backend/worker.py`
- `backend/worker_resources.py`
- `docs/KNOWN_LIMITATIONS.md`
- `docs/OPERATIONS_RUNBOOK.md`
- `docs/SOFTWARE_ARCHITECTURE.md`
- `docs/TASK_005_PRODUCTION_READINESS.md`
- `docs/TASK_005_VERIFICATION.md`
- `docs/profiles/task005_baseline.json`
- `docs/profiles/task005_browser.json`
- `docs/profiles/task005_browser_restored.json`
- `docs/profiles/task005_current.json`
- `docs/profiles/task005_local_kernel.json`
- `docs/profiles/task005_hosted.json`
- `docs/profiles/task005_recovery.json`
- `frontend/e2e/production-readiness.cjs`
- `frontend/package.json`
- `frontend/src/components/AppShell.jsx`
- `frontend/src/lib/workspace.jsx`
- `frontend/src/pages/ProjectDetail.jsx`
- `frontend/src/pages/Projects.jsx`
- `frontend/yarn.lock`
