# TASK 005.2 — transport diagnosis and workload certification

Baseline: `f3ce1eecae1ccf4e0c615d5ca8945ad64b5b46c4` on
`dev/phase-1-1-hardening`. No production deployment, main-branch change,
production identity or customer dataset is involved.

## Confirmed diagnosis

The TASK 005.1 report, failed 3,611-second profile, source manifest and all 81
historical frozen Python files were inspected. All 81 file hashes still match.
That historical profile recorded ten transport errors without exception classes
or per-request connection observations. They cannot be attributed individually
after the fact. It remains FAIL; no old error is erased or relabeled.

Current actual-library versions are HTTPX 0.28.1, httpcore 1.0.9 and Uvicorn
0.25.0 using H11Protocol. Both the previous HTTPX pool and Uvicorn defaulted to a
five-second idle lease. A client can check out an apparently live pooled socket
while the server's independent keep-alive timer closes it before new headers
arrive. This produces ReadError or RemoteProtocolError, with the API alive and
the database pool healthy. This is a demonstrated harness transport-policy
defect, not evidence that MongoDB, authorization or the cutting engines failed.

An initial unforced accelerated real-API comparison used a 40-ms server lease:
the old client had 332 HTTP 200 responses, ten RemoteProtocolError and eight
ReadError across 350 trials. A client lease of 10 ms returned 350/350 HTTP 200.
Server-side timer/connection events, API liveness and unchanged healthy pool
counters correlate with the failures. No exception text, headers, bodies, URLs,
credentials, tenant IDs, geometry or prices are serialized.

The committed reproducer also tests the unchanged real five-second server
default. A bounded pause after connection checkout crosses the server deadline:
the old client fails while the corrected client has already retired its idle
socket and uses a fresh connection. It also exercises two real APIs, two actual
Workers, three synthetic tenants, native independently verified optimization and
same-key replay. Complete sanitized per-failure context is in
`profiles/task0052-controlled-transport.json`.

Two other deliberate controls are distinguished from this race:

- Breaking only MongoDB transport must produce a real HTTP 503 from the still-live
  API, observed pool clearing/reconnection, then HTTP 200 after restoration. An
  HTTP disconnect in the ordinary soak is a failure even during this DB fault.
- Dropping a committed 201 response produces a real transport error with the API
  alive. Replaying the SAME key to the second API returns the one accepted job;
  its native result is independently verified. Deliberately killing an API instead
  produces ConnectError with a dead process; the ordinary soak rejects it as FAIL.

These controls distinguish the demonstrated failure categories. They do not invent
missing diagnostics for the historical ten errors. The fresh complete hour is
the required evidence for the corrected source.

## Corrections and observation boundaries

`soak_diagnostics.http_client()` retires idle connections after at most one second,
strictly before the default five-second server lease. Max connections (100),
keep-alive pool size (20), ten-second request timeout and automatic retries (zero)
are preserved. No transport failure is ignored, whitelisted or downgraded.
Uncertain job submissions retain the original key and still fail the strict
transport assertion if an error occurs.

The isolated API test executable optionally observes the actual existing Uvicorn
protocol, ASGI request start/completion, finite operational counters and PyMongo
CMAP pool events. It adds no production endpoint or authentication bypass. MongoDB
commands/documents and HTTP headers/body/exception text are never recorded.
Numeric attempt correlation and finite route/event categories are validated.

The workload records per-failure HTTP trace categories, exact transport class,
duration excluding diagnostic flush, API/Worker liveness, controlled restart
events, DB proxy state and pool timeouts/counters. A read-only 500-ms sampler
records RSS, finite cgroup memory/CPU limits, CPU consumption and pressure.
Request and completed-job latency use nearest-rank p50/p95/p99.

Assertions remain strict for every unexplained transport/status/job failure,
duplicate identity, leaked admission/resource entry, live orphan across observed
execution generations, invalid mathematical receipt, unplanned API/Worker exit
and changed source. A known infrastructure job failure is classified only when
its own job was observed in an explicitly injected DB/worker fault and its finite
failure code matches that fault; other job failures fail the gate.

Diagnostic directories now outlive API shutdown. Normal API/Worker cleanup must
exit zero; cleanup failure cannot leave a PASS result. Deliberate process-death
controls remain explicitly failed/negative scenarios.

No changes are made to application request handling, authentication, MongoDB
timeout settings, worker recovery/fencing or optimization algorithms: controlled
evidence did not demonstrate a defect in those production components.

## Reproduction and regression commands

Use locked dependencies and isolated MongoDB 8.0.34 standalone on loopback 27018;
recovery tests additionally require the dedicated standalone on 27019 and the
matching Database Tools. Set `OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
MKL_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1`. Automated tests clear Clerk keys and use
ephemeral signed test sessions; they do not claim real Clerk login coverage.

```bash
backend/.venv/bin/python backend/scripts/reproduce_soak_transport.py --trials 80 --output /private/reproduction.json
backend/.venv/bin/python -m pytest backend/tests/test_soak_reliability.py -q --tb=short --junitxml=/private/focused.xml
```

Executed focused module: **12 passed**, including real idle-close and lost-ACK
controls, real API-death rejection, privacy rejection, unchanged connection limits,
p99 calculations, and a real scratch-SCM test rejecting changed/untracked source.
The existing staging module also passed **10/10**. The final precommit focused
module plus actual 75-second workload test passed **13/13**, 84.32 seconds.
The whole maintained regression catalog and hosted CI results are recorded only
after actual execution.

## Exact-source full-hour contract

After verified implementation is committed, create a detached, read-only test
worktree from that exact development SHA. This is a frozen test checkout, not a
new application or a new development branch. Use the existing locked interpreter
to launch its script; put all reports and private diagnostics outside source.

```bash
/private/locked-python /private/frozen-source/backend/scripts/staging_soak.py --duration 3600 --interval 5 --tenants 3 --output /private/hour.json
```

Both actual APIs and both actual Workers must be ready BEFORE the 3,600-second
workload clock starts. Warmup and bounded final drain are separate. The script
records/compares clean committed SHA/tree and backend source digest before/after;
any source change, failed invariant or missing evidence prevents PASS. Short runs
are SMOKE_PASS only. The final row must include duration, p50/p95/p99, throughput,
expected fault categories, strict unexpected-error counts, restarts, fencing,
independent result verification, resources and cleanup.

One exploratory 90-second diagnostic run detected a concurrent source edit and
correctly returned FAIL despite zero transport errors. It is negative source-guard
evidence, never an hour or smoke PASS. The exact-source hour will not reuse it.

## Separate infrastructure gates

Supervised Development results establish neither application cgroup delegation
nor a hard-containment soak. Preserve the independent non-root
`staging_containment.py` gate. Missing safe delegation remains BLOCKED; no
privileged container, host-cgroup modification or production deployment is used.
Existing external backup/KMS/offsite, staffed alert routing and authorized hosted
real-Clerk staging prerequisites remain separate release blockers.

## Execution record

The first committed candidate `3480c8523e05725aefc25a649425136bba2b5b0d`
passed hosted verification: run `42888344288`, backend **10,673 passed / 5,942
skipped / zero failed**, frontend SUCCESS. This is CI evidence, not an hour PASS.

Its fresh hourly attempt was stopped after 709.640 seconds because it had already
recorded **eight ReadTimeout and one unexpected HTTP 503**. Its original status is
ABORTED; its certification result is FAIL. Both APIs and both Workers shut down
with exit zero. Unlike the idle-socket race, these timeout traces include fresh
TCP connections, completed request writes and live API/Worker processes. Pool
clears/reconnection and shared-cgroup CPU throttling overlapped the errors. The
full regression suite was running concurrently in that same resource domain;
it was interrupted and has no valid final JUnit count. Neither overlap is proof
of the individual timeout's cause. The failed candidate is preserved rather than
reclassified. A later isolated run must not erase this evidence.

A second controlled infrastructure defect was demonstrated in the DB fault
proxy: socketserver's default TCP listen backlog is only five. Thirty-two real
MongoDB clients connecting simultaneously generated **80 ListenOverflows / 80
ListenDrops / 55 TCPTimeouts**, with maximum ping duration 3.142 seconds. Repeating
the same workload with backlog 128 generated **zero** of those counters, with
maximum duration 0.290 seconds. All 32 pings eventually succeeded in both cases;
this comparison demonstrates unintended connection loss/delay, not attribution
of all eight HTTP timeouts to that queue. Only the rehearsal-owned listener is
changed; host TCP settings, MongoDB timeouts and production code are untouched.

The proxy now uses backlog 128. Its regression opens two real 32-client bursts
separated by an actual proxy cut. Additional finite diagnostics measure event-loop
wakeup delay and resource-sampler gaps, without adjusting request deadlines.
The isolated focused module with these corrections passed **14/14**, 56.13 seconds.
A concurrent diagnostic run had 13 PASS / one negative-test subprocess timeout;
that failed execution is retained, not described as a successful regression run.

The same proxy comparison was repeated AFTER all other test workloads stopped:
backlog five produced **86 ListenOverflows / 86 ListenDrops / 54 TCPTimeouts**,
maximum ping 2.286 seconds; backlog 128 produced **zero**, maximum ping 0.273
seconds. All 32 pings in each arm succeeded. Full individual sanitized timings and
counter deltas are preserved in `profiles/task0052-proxy-backlog.json`.

The three-minute queue diagnostic had zero HTTP errors but correctly returned
FAIL for an unassociated `database_unavailable` job failure. Its source also
changed during observation; it is not frozen-source certification. The harness
must preserve failures it cannot associate with an actual controlled fault.

The pre-cut active-job snapshot had a separate race: a Worker may claim a queued
job between that read and `gate.interrupt()`. The corrected harness observes active
rows immediately before AND after the actual cut using its independent control
connection. It never marks every queued job as affected. A real-Mongo regression
forces a claim exactly in that interval and also verifies that an unrelated queued
row is excluded. This demonstrates the association race; it does not prove the
cause of the already-cleaned-up job in the earlier diagnostic. Unexpected HTTP
errors still always fail. Explicit proxy cut/resume times and bounded sanitized
job-failure summaries are retained in the new evidence.

The isolated full maintained 13-module catalog with the queue and scheduling
diagnostics corrections actually completed: **10,675 PASS / 5,942 SKIP / zero
failures**, 456.02 seconds. Skips are explicit adapter objective/constraint
incompatibilities (5,934 oracle combinations and eight optimizer cases), not
authorization, integrity, worker or staging tests. The final cut-association change
is additionally exercised by its focused regression and committed-code hosted CI.

Final focused module plus actual smoke workload: **16/16 PASS**, 85.67 seconds
(15 focused cases plus the existing 75-second soak smoke). Frontend proof-contract
unit tests: **5/5 PASS**. Frontend production build: **PASS**, 49.36 seconds. No
frontend source changed after those local checks. `actionlint` and `git diff
--check` also passed. Application cgroup gate was actually run and remains BLOCKED
(`cgroup_delegation_missing`), exit 2, zero solvers launched.

Fresh complete-hour and final-commit verification results will be recorded after
execution. No full-hour PASS or production readiness is claimed at this checkpoint.

## Independent scheduling witness and hosted Development hour

The `659cefd511f53e826d1b4da243c59c2dead8c5c4` candidate also passed actual
GitHub verification, run `42893688539`: backend **10,676 PASS / 5,942 SKIP / zero
failures**, frontend **5/5 PASS** and production build SUCCESS. The backend JUnit
artifact is `synthetic-backend-results` (artifact `13800407345`).

Its isolated local hour candidate nevertheless encountered **three ReadTimeout**
outcomes. Both APIs remained alive, the proxy was enabled at backlog 128, and both
API event loops recorded a simultaneous delay exceeding **13 seconds**. A separate
shell/Python status-read command also stalled during this interval. The run was
aborted at workload 1,133.681 seconds with both APIs and both Workers exiting zero.
It is **FAIL**, never an hour PASS. Complete sanitized failure context is in
`profiles/task0052-second-failed-candidate.json`. The backlog correction is therefore
not presented as a demonstrated cure for these timeouts.

This is evidence of a shared scheduling/availability gap, but does not identify
the particular host/runtime component responsible. No production timeout,
authentication, worker fencing or mathematical implementation is changed on the
basis of that inference. The new independent stdlib-only scheduler witness records
wakeup delays, prior report-write duration and cgroup CPU/throttling deltas. Its
process inherits no identity credentials and imports neither application nor DB
code. These measurements are observational: **every HTTP timeout still fails**.

Focused regressions plus the real smoke: **18/18 PASS**, 85.93 seconds. New cases
actually suspend/resume the independent witness and verify credential exclusion;
another suspends a real API for 12 seconds and confirms real ReadTimeout outcomes
still produce ordinary-soak FAIL with clean process cleanup. The required hosted
focused count increases to 17; no maintained suite or assertion is removed.

The existing verification workflow now has an opt-in `development_soak` input:

```bash
gh workflow run verification.yml --ref dev/phase-1-1-hardening -f development_soak=true
```

The backend first executes ALL maintained tests, then the exact committed strict
3,600-second workload in the same read-only source container. Source checkout
verification, pinned Mongo/Python images, actual kernel compatibility/readiness
checks, isolated databases, frontend build, read-only repository permissions and
all blocking assertions are retained. Only this opt-in lane gets a 90-minute job
budget; ordinary checks retain 15 minutes. Separate concurrency groups prevent a
later evidence-only push from canceling the running hour. Finite progress messages
are emitted every 30 seconds. The full JSON is uploaded even on failure, and a
blocking post-step publishes bounded measurements through GitHub annotations and
checks actual duration, exact SHA/tree, zero unexplained failures and cleanup.

This hosted lane is explicitly **supervised Development**, not delegated
application cgroup evidence or a production deployment. The separate hard gate
remains BLOCKED. Actual execution results are recorded below; no incomplete or
superseded run is promoted to a certificate for later source.

## Complete local hour: FAIL, not release evidence

The frozen, read-only `0c4f29c20979cf00b22d72f3c35671419576ad37` checkout
completed **3,600.000 seconds AFTER the four process READY signals**, with 4.069
seconds warmup and 3,608.454 seconds including final drain/cleanup. Its original
unmodified report is `profiles/task0052-hour-0c4f29c.json`.

| Measured item | Actual local result |
| --- | --- |
| Certification | **FAIL: six unexplained ReadTimeout outcomes** |
| Jobs | 2,039 |
| Completed results independently checked | 1,895 |
| Requests | 5,112 |
| Request p50 / p95 / p99 / max | 0.067828 / 0.318588 / 3.268903 / 15.669158 s |
| Completed-job p50 / p95 / p99 / max | 2.576 / 8.401 / 44.216 / 80.781 s |
| Throughput including warmup/drain | 0.565546 accepted jobs/s |
| Controlled Worker restarts / DB cuts | 46 / 46 |
| Duplicate jobs / leaked admissions / remaining resource entries / live orphans | 0 / 0 / 0 / 0 |
| Normal cleanup | both APIs and both Workers exit 0 |
| Sampled shared-cgroup memory peak | 1,740,496,896 bytes (32-GiB boundary) |
| Average shared-cgroup CPU | 1.696850 cores (4-core boundary) |
| Largest parent resource-sampling gap | 11.400942 s |

The source Python digests match. A separate post-run Git check also verified the
exact frozen SHA and a clean complete checkout. The strict HTTP assertion fired
before the script's final Git assertion, so the missing `committed_source_end`
field is not invented or inserted into the original report.

The timeout requests were healthy-phase POST `/api/jobs` operations, with live
processes and an enabled DB proxy. The independent witness recorded multi-second
delays and rising throttling counters. A separate 42.89-second post-incident
observation measured API-main-thread runnable waits of 4.309/3.509 seconds versus
0.678/0.446 seconds actually running. MongoDB's lock queue was zero at inspection;
this is not proof that every earlier DB operation was fast. Unprivileged ptrace
profiling was rejected by the kernel; no privileged workaround was attempted.
Scheduling/availability problems are demonstrated, but the particular responsible
runtime/host component remains **unresolved**. No timeout is excused by the witness.

## Negative fault-attribution correction

Final source inspection found an additional concrete harness defect: planned
worker-kill attribution selected ALL rows carrying that worker ID, including
historical FAILED rows. Killing the same worker later could incorrectly relabel
an earlier unrelated infrastructure failure as an expected injected fault.

`active_worker_jobs()` now selects only that worker's **RUNNING/VERIFYING** rows
immediately before/after the actual kill. Historical failures, queued retries and
other owners are excluded. The real-Mongo negative regression creates all of those
states through JobStore and passed **1/1**, 3.91 seconds. CI now requires 18 focused
cases. Production Worker/JobStore/fencing and every mathematical implementation
remain unchanged.

The completed local report contains nine FAILED jobs previously labelled expected
by the older attribution policy (seven lease-retry exhaustion, one execution exit,
one database-unavailable outcome). Those labels are preserved as original data,
**not accepted as nine explained failures**. The six HTTP errors independently
establish FAIL. The older hosted `0c4f29c` hour cannot certify this stricter source;
a fresh exact-commit hosted hour is required after this correction.
