# TASK 005 — operational integrity and release evidence

For subsequent organization-quota remediation and explicit operational blockers,
see [TASK_005_1_VERIFICATION.md](TASK_005_1_VERIFICATION.md). This document retains
the original TASK 005 findings and does not grant production approval.

Baseline: `207e3ef85324981cf96431fffe3893f762817668`; development branch only.
No production deployment, customer data, payment configuration or solver changes.

## Confirmed defects and corrections

| Actual implementation defect | Correction |
|---|---|
| Project creation, duplication and restore counted projects before writing, allowing replica races beyond the plan ceiling. | `ProjectStore` uses a journaled organization CAS, bounded accepted-operation outbox, immutable operation receipts, per-project serialization and versioned project writes. Capacity includes accepted writes until materialization completes. |
| Job replay returned the prior job without comparing the new request; prepared submissions also ignored their hash. | Atomic immutable `job_submissions` receipt, semantically normalized v3 identity and deterministic 409 for different requests. Legacy identity derives from the originally saved snapshot. Financial access is checked before comparing a confidential identity. |
| Decimal/default/order differences generated unnecessary distinct request identities. | Canonical geometry, meaningful defaults, ordered objectives, solver set, mode, project, time budget, name and failure-injection options participate in the normalized identity. |
| In-memory per-user throttles did not coordinate replicas. | MongoDB server-time buckets: 120 HTTP job submissions/minute and 20 distinct submission identities/minute, per user across organizations. Same-key retries do not consume another distinct-admission charge. |
| Content-Length-only body limits permitted chunked bypass; malformed lengths raised 500. | Validate declared length and bound streamed bytes to 2 MiB before calling the application. No exception is deferred into response-disconnect processing. |
| RSS monitoring and per-solver address-space caps did not enforce aggregate whole-job memory. | Optional required cgroup-v2 job domains, gate-before-solver-import, inherited process-tree membership, verified kernel controls, OOM/peak measurements, inode/UUID ownership and fenced cleanup. Live Clerk configuration requires hard isolation and a separate worker. Unsupported delegation fails closed. |
| Startup could strand a newly inserted user without a personal workspace. | Recover missing personal workspace with set-on-insert; retain an idempotent first-sign-in audit intent until its deterministic audit event exists. |
| Raw unhandled exception tracebacks could contain confidential inputs. | Generic 500/503 responses and structured allowlisted operational events; no exception text/body/raw resource path in ordinary application failure logs. |
| Production Clerk relay trusted attacker-controlled forwarded host/IP. | Explicit HTTPS `PUBLIC_APP_ORIGIN` matched to CORS, environment-matched key validation, real instance preflight, and explicit trusted-proxy CIDRs. |
| Role changes left an authenticated browser displaying cached privileged data; asynchronous refreshes could win out of order. | Sequenced workspace refresh, focus/visibility and 15-second refresh, fail-closed clearing, role/permission keyed remount, and tenant-frozen writes. Switching organizations returns to its dashboard. |
| Autosave timers could write after workspace/page unmount; project mutations lacked retry identity. | Cancel pending timers, serialize autosave versions, ignore stale completions and supply tenant-bound project idempotency keys. |
| No tested encrypted standalone backup/restore or restore-startup quarantine existed. | Synthetic-only, dedicated-server fsyncLock snapshot, AES-256-GCM envelope authenticated before any restore writes, fresh-target requirement, offline integrity/index/recovery checks and explicit ready marker. |

The public solver selector also now accepts the already implemented `cg` adapter.
Development failure injection remains forbidden with a live-key configuration even
if its development-only environment flag is accidentally enabled.
No cutting rules, objective semantics, solvers, pricing, proof limits or mathematical
certification source files change in this task.

## Project protocol and identity policy

`project_protocol=1` and monotone `project_revision` control
`active_project_count`, `project_pending`, `project_busy`, and
`project_pending_count` in the organization document. Pending operations are
bounded to 128; a 12-MiB guard stops growth before MongoDB's document limit.
`project_operations` stores immutable intent and terminal result, including actor.
`w=majority,j=true` and primary reads work on the supported standalone MongoDB.
No multi-document transaction or expiring lock is assumed.

An accepted create/restore consumes capacity before its project write. Archiving
releases capacity only after the versioned transition and terminal receipt commit.
A failed/unknown write retains recoverable intent. Only an irreversible version
conflict refunds an admission. Terminal cleanup removes the exact pending identity
and changes the counter in one CAS. A stale contender cannot re-admit a completed
operation or return its earlier prepared snapshot. Recovery scans an indexed,
bounded batch of organizations with pending work every two seconds, round-robin.
Downgrades preserve already accepted work; new charged operations must satisfy the
current plan. Upgrades permit a previously denied prepared intent to retry.

Job keys are scoped by organization and the job-submission API. Project keys are
scoped by organization and create, duplicate-source or patch-target API operation.
Keys identify an immutable request, not permission to access its result. Every
HTTP retry rechecks the current session/tenant/role and uses the normal financial
projection. Reusing a confidential job key as a nonfinancial user returns a
uniform 403 before any equality comparison, including zero-price guesses.

Normalization uses exact canonical decimal geometry, merged compatible demand,
stock ordering, defaults, objective **sequence**, solver **set**, project association,
time limit and other execution-changing fields. Invalid problems retain the
validated request representation as their identity. Empty names normalize to the
application's default; no customer hash is returned publicly.

**Retention:** submission and project receipts do not expire automatically. A key
is never silently reused for another calculation. Immutable histories/receipts
must be retained with their organizations until a separately reviewed data-deletion
policy is implemented. No terminal jobs, audit history or historical membership
data are deleted here. Queue abandonment remains the existing 24-hour server-time
expiry; events remain bounded to 200. Throttle records expire after two inactive
windows; their TTL is unrelated to idempotency retention.

## Verification evidence

Evidence is generated by executed tests, never inferred from lint or local CI.
The final measured results and exact delivery revision are recorded in
`TASK_005_VERIFICATION.md` when verification completes.

Real MongoDB tests cover independent API processes racing create/duplicate/restore,
same-key project and changed-body job races, uncertain acknowledgements at each
project write stage, stale contender ordering, plan changes, actual API death and
restart after prepare/reserve, rate abuse and retry safety. Existing authorization,
membership concurrency, material history, fencing, mathematical and performance
correctness suites remain mandatory.

`frontend/e2e/production-readiness.cjs` uses the actual React application, FastAPI,
native Worker and real synthetic Clerk Development accounts. It never fulfills
network responses, installs fake sessions, replaces JWT verification or records
authentication artifacts. Development `+clerk_test` email verification uses
Clerk's documented Development code with a real password. The script stores only
scenario status, durations and bounded diagnostic categories outside the repository.
External identity availability is a separate gate from isolated-signature API tests.

## Release blockers and practical limits

1. **Managed-cloud hard isolation is unavailable.** Its cgroup-v2 mount is read-only
   and not delegated. A normal Docker probe also observed the outer 32-GiB boundary,
   rather than the requested 128-MiB boundary. The probe now checks the visible
   kernel limit before allocating and records UNVERIFIED without starting load on
   a mismatched boundary. This is not a successful OOM or app-isolation test.
   Hosted native-Docker evidence is tracked separately. A successful kernel
   primitive test still does not establish app delegation. Controlled staging must
   exercise the actual required cgroup job path before production approval.
2. Long-duration production load/soak, production backup scheduling/offsite storage,
   KMS rotation and staffed alert routing have not been deployed. Rehearsal timings
   on small synthetic databases do not establish production RPO/RTO or capacity.
3. Existing organization-creation count-then-insert limit (10 owned workspaces) is
   separate from the corrected project/compute entitlements and remains a race-prone
   account-level convenience limit. Job request limits are user-scoped across
   workspaces. Ingress-level anonymous/identity abuse controls remain a deployment
   prerequisite; no anonymous global limiter is implied by job throttling.
4. cgroup resource containment assumes trusted pinned native solvers, no arbitrary
   tenant code. It is not a hostile-code sandbox. Dedicated worker isolation, a
   minimal runtime identity and protected delegation remain required.
5. Historical receipt/audit storage grows deliberately; no destructive retention
   migration or historical-membership rewrite is included.

Production remains blocked. See `OPERATIONS_RUNBOOK.md` for controlled staging,
rollback, monitoring and recovery procedures. No production action is authorized
or performed by these documents.
