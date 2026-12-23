# Controlled staging, recovery and rollback

This runbook describes prerequisites and isolated rehearsals. It does not deploy
anything. Never aim the rehearsal commands at customer databases or live accounts.

## Forward migration checklist

1. Record the exact reviewed development SHA and existing deployment configuration.
   Verify mandatory hosted backend/frontend jobs for that SHA, not another branch
   head. Preserve JUnit and environment artifacts. Check the independent mathematical
   verifier and unchanged canonical model/solver source against the baseline.
2. Stop **all** legacy API, worker, maintenance and direct database writers before
   roster/admission/project/user-organization initialization. Disable external traffic in staging.
   Drain executions or record durable accepted jobs; verify their process trees
   have stopped. Never kill or reuse an unproven PID from a restored database.
3. Take and authenticate a consistent backup checkpoint. Standalone MongoDB cannot
   provide multi-document snapshot transactions; the rehearsal requires a dedicated
   server and server-wide fsyncLock while dumping. Unknown fsync ACK still requires
   unlock. An interrupted lock blocks further backup until operator recovery.
4. Validate legacy rosters using `scripts/migrate_organization_rosters.py` with the
   explicit staging database environment. Apply only after validation and writers
   have stopped. Organization members become authoritative; historical `memberships`
   rows remain unchanged. Never roll back to a writer that treats them as current.
5. Install the complete additive `storage_schema.INDEXES`: existing unique keys,
   `organizations.project_recovery` partial index, unique project-operation identity,
   unique throttle identity and TTL, unique audit identity, and hard-worker readiness
   lookup index; TASK 005.1 also requires `organization_creator`, unique
   `organization_operations(user_id,id)` and partial `users.organization_recovery`.
   Audit duplicate IDs
   before creating uniqueness; any failure blocks startup. Do not delete rows to
   make an index succeed.
6. Run `JobStore.reconcile()` and initialize `ProjectStore.initialize(org_id)` for
   each staging organization while writers remain stopped. Verify counters against
   indexed active-project counts and recover every pending operation. Initial
   counters must not be recomputed while current writers are running. Never reset
   an authoritative roster, counter, admission map or generation to legacy state.
   Initialize `OrganizationStore.initialize(user_id)` for existing users with all
   legacy organization writers still stopped. Verify imported creator-owned IDs,
   preserve over-limit accounts and recover accepted user intents. Never infer a
   reservation refund from a failed/unknown MongoDB acknowledgement. See
   [the staging gates](STAGING_RELEASE_GATES.md) for identity and rollback policy.
7. Start the API with `WORKER_ENABLED=false`. Production-shaped staging requires
   separate workers and `LINEAROPT_EXECUTION_MODE=cgroup`. Keep Clerk Development
   and live environments separate. Validate matching key types without printing
   values and verify the instance from Clerk BAPI. Store credentials in the platform
   secret manager; do not put them in shell arguments, repository files or artifacts.
8. Set exact HTTPS CORS/authorized-party origins and `PUBLIC_APP_ORIGIN`. Configure
   `TRUSTED_PROXY_CIDRS` only for actual controlled ingress peers. Reject arbitrary
   forwarded-host routing. Enforce TLS, ingress request deadlines, connection/body
   limits and anonymous/identity-provider abuse protection at that boundary.
9. Start the delegated worker, require its kernel self-test and fresh readiness
   telemetry, then run live Development E2E. Do not open traffic if hard isolation,
   credentials, database/indexes, backup authentication or proof checks are missing.

## Supported hard-isolation runtime

Use a Linux cgroup-v2 host with a service-manager-delegated subtree for a dedicated
unprivileged worker. The API must have a separate service/resource allocation.
The delegation owner prepares a `control` subgroup containing the worker; its
parent has memory, CPU and pids controllers enabled for children, finite effective
ancestor limits and sufficient reserved headroom. Enable this through normal
service-manager delegation (for example systemd `Delegate=memory cpu pids`), not a
privileged container or a writable host-wide cgroup mount.

`LINEAROPT_CGROUP_ROOT` must be an absolute real cgroup-v2 subtree containing that
worker's control subgroup. The worker must own its job children and be allowed to
write their controls and move its own descendants. Both `python -m worker` and
the embedded Development worker require kernel isolation, including in `auto`
mode. Use `WORKER_ENABLED=false` for a separate API. Configure the worker with
`LINEAROPT_EXECUTION_MODE=cgroup` and the delegated root. Missing delegation,
an unbounded parent hierarchy or a failed kernel probe blocks startup.
`LINEAROPT_JOB_MEMORY_MB` defaults to the scheduler reservation and can only
reduce it. CPU and memory admission respect visible effective parent limits
and affinity. Kernel CPU quota, swap=0,
pids limit and memory OOM-group controls apply to each job.

The bootstrap waits on an inherited pipe before reading the job or importing
solvers. The parent verifies membership and the configured controls before release.
Each sample, including the last one before cleanup, checks the same inode and
control values. Missing enforcement evidence blocks solver result publication.
Forked descendants inherit the same group. Each UUID gets a new directory. Kernel peak,
OOM events and memory limit are recorded. Cleanup uses the owned inode, cgroup.kill,
empty-group verification and existing process ownership/fencing. Capacity cannot
be reused while owned descendants remain. Startup's empty-domain kernel test is
necessary but does not replace real oversized-job, timeout, cancellation, supervisor
death and stale-generation tests in this deployment.

Only isolated development test drivers can explicitly select `supervised`
for queue tests without delegation. They report hard enforcement as false.
Live credentials, managed roles and configured cgroup or job memory settings
forbid that override. Standalone solver profilers remain separate from queue workers.
`/api/ready` returns 503 for a live configuration without recent hard-worker
evidence. Development retains `production_ready=false` even with a healthy
isolated worker. See the [local receipt](program/AMI_WORKER_CONTAINMENT.md)
and the [protected deployment checks](STAGING_RELEASE_GATES.md).

## Encrypted synthetic backup/restore rehearsal

Provision a **dedicated empty** supported MongoDB 8.0.34 standalone on loopback
27019, using the immutable image pin in CI. Do not freeze a shared database server.
Use the matching `mongodump`/`mongorestore` extracted from that image and record
their versions. The tool only accepts synthetic database prefixes and loopback
ports 27018/27019/27028; it has no production override.

Create a 32-byte random AES key in an owned 0600 file outside the repository using
`disaster_recovery.create_key(path)` and store it separately from archives. Set
`RECOVERY_TEST_MONGO_URL` through secure environment configuration. With writers
stopped, run from `backend` using its locked Python environment:

```bash
python scripts/rehearse_recovery.py backup --database linearopt_task005_source --archive /private/snapshot.enc --key-file /private/recovery.key
python scripts/rehearse_recovery.py restore --database linearopt_task005_restored --archive /private/snapshot.enc --key-file /private/recovery.key
python scripts/rehearse_recovery.py recover --database linearopt_task005_restored
```

The `/private` paths are operator-supplied private storage, not repository paths.
The URI is passed to MongoDB tools through private temporary configuration, not
command-line credentials. Temporary plaintext files are private and removed on
exit; archives are AES-256-GCM with authenticated manifest/schema/digest/counts.
Authentication finishes **before any target database write**. Wrong keys, modified
ciphertext, truncated files and incompatible schema cannot activate a restore.

Restore into a fresh database; never use `--drop` on an existing namespace. The
reserved `_linearopt_recovery` marker is excluded from source archives and created
out of band. Partial restores stay quarantined and are preserved for investigation.
Use a new target for another restore attempt. Do not manually mark partial data
ready. The API and worker refuse non-ready restore markers.

Offline recovery checks organizations/users/authoritative rosters, tenant foreign
keys, project/job references, submission identity, recognized canonical snapshots
and proof receipts, material outbox ownership and supported protocols. It recreates
required indexes, invalidates source active leases, reconciles durable submissions,
recovers pending project operations and material audit outboxes, then verifies
project counters. Historical terminal jobs/memberships remain intact. Old worker
telemetry is quarantined; resource pools include a new restore generation, so
restored numeric PIDs cannot authorize killing current processes. Only then is
the marker ready. Retry interrupted offline recovery while writers remain stopped.

**Targets, not demonstrated production guarantees:** RPO ≤1 hour with an hourly
authenticated offsite checkpoint; RTO ≤30 minutes from a selected authenticated
checkpoint with tools/capacity/keys available. A quiesced synthetic snapshot has
zero loss of acknowledged pre-lock writes. Measured rehearsal duration covers its
actual small dataset, not backup scheduling, production volume or an hourly RPO.
Production scheduling, offsite retention, KMS rotation, access review and restore
drills require separate operational provisioning before release.

## Operational signals, SLOs and alerts

`/api/admin/metrics` retains the platform administrator grant, allowlist, verified
identity and configured MFA checks. Scrape through an approved protected collector;
do not publish it anonymously or place session tokens in dashboard URLs. No new
machine credential bypass is added. A production collector credential and alert
destination remain operational prerequisites.

API metrics are per process; scrape each replica. Worker signals are bounded
snapshots persisted with worker telemetry and aggregated without raw worker,
organization, user or job labels. Quarantined restore snapshots are excluded.
Counters are observational, not business/accounting authority; scrape/restart/restore
gaps can reset or miss signals. Request labels use registered route templates,
finite methods and status classes. Job statuses and histogram buckets are fixed.
CPU/memory PSI gauges are kernel measurements; missing PSI files remain absent.
Ordinary logs contain only allowlisted event/category/numeric fields. Never enable
request bodies, Authorization/Cookie headers, URLs containing tokens, database
documents, native solver output or financial/geometry diagnostics in shared logs.

| Signal / SLO target | Alert threshold / action |
|---|---|
| API availability ≥99.9% monthly; request p95 <500 ms over 15 min excluding deliberate long downloads | 5xx >1% for 5 min with ≥100 requests, or p95 >1 s for 10 min: investigate API/database. |
| Readiness/DB health stable; hard-worker evidence <30 s old | Probe failure >60 s or stale/missing required worker: stop admission/rollout; page operator. |
| Authentication errors | >10% and ≥30 failures/5 min: review identity availability/abuse; never log rejected JWTs. |
| Queue p95 <30 s in the approved staging load; oldest queued <120 s | p95 >30 s/10 min or oldest >120 s: investigate capacity, leases and plan admission separately. |
| Completion latency measured from original server submission through retries | Alert p95 >3600 s/15 min; inspect budget mix separately. Fixed ≤30-s staging jobs target p95 ≤60 s including queue. No universal arbitrary-input solver SLO is claimed. |
| OOM/timeouts/worker crashes | Any kernel OOM or orphan: page; >3 crashes or timeouts/5 min: halt new rollout and inspect limits. |
| CPU/memory `some avg10` PSI | >20% for 5 min: reduce admission/investigate pressure; missing PSI is missing evidence. |
| Lost leases/stale fencing/recovery | >5 lost leases/5 min or increasing stale-fence rejection: inspect DB latency and worker churn. Rejected attempts must never publish. |
| Quota/rate conflicts | >50%/10 min: review plan/capacity or abuse; do not disable gates. |
| Independent proof outcomes | Dashboard GLOBAL_OPTIMAL / completed and FEASIBLE_NOT_PROVEN separately. Any published invalid proof is a release incident; unproven is not a correctness failure. |
| Audit/outbox/retention failures | Any audit or retention failure, or persistent outbox recovery failure >60 s: investigate durable backlog; never clear it to suppress alarms. |

PromQL request p95: `histogram_quantile(0.95, sum by (le) (rate(linearopt_request_duration_seconds_bucket[15m])))`.
Job and queue equivalents use `linearopt_worker_job_duration_seconds_bucket` and
`linearopt_worker_queue_duration_seconds_bucket`. Event counters use finite `event`
labels. Monitor readiness/oldest-queue gauges alongside completion histograms:
completed-only samples cannot reveal a permanently stuck queue.

## Browser gate, load/soak and rollback

Run the pinned `@playwright/test` Chromium executable against the actual React build
and isolated FastAPI/Worker, using private `E2E_IDENTITIES` and `E2E_REPORT` files
outside the repository. The manifest contains only synthetic Clerk Development
users provisioned for this rehearsal. Set loopback frontend/backend URLs and
`E2E_CHROMIUM` if needed, then execute `node e2e/production-readiness.cjs` from
`frontend`. Keep Chromium sandbox and TLS validation enabled. Never commit state,
traces, videos, screenshots of login, password/token files or dumps. Isolated RSA
API tests are additional evidence and do not replace this live identity gate.

Before staging release, run the same-key/different-body/project-quota multi-process
tests, real encrypted restore/startup and actual delegated-worker fault tests.
Run the matched industrial workload on an otherwise idle system with identical
canonical hash, objective order, budget, solver portfolio, affinity and thread caps.
Preserve TASK 003/004 baseline evidence. A three-repeat microbenchmark does not
replace a ≥1-hour approved staging soak: mixed roles/tenants, expected burst load,
retries, cancellation, DB interruption and worker restarts. Require no leaked
reservations/orphans, bounded queue/outboxes, intact audit/receipt histories and
SLO compliance. Do not send synthetic load to production/customer identities.

For rollback, stop all writers/traffic first and authenticate a new checkpoint.
Current roster, worker protocol 2, job identity v3 and project protocol 1 remain
authoritative. Prefer a compatible forward fix or a reviewed rollback build that
understands these protocols. **Do not restart the baseline writer**: it bypasses
project accounting/strict identity and may read stale legacy memberships. Restoring
the pre-migration checkpoint is an explicit data-loss decision for writes since
that checkpoint; preserve the newer encrypted checkpoint and obtain a separate
operator decision. Never delete/rewrite historical membership rows, reset leases,
reuse job keys, force-push or change `main` as a rollback shortcut.
