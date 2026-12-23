# Independently auditable staging release gates

[TASK 007B preflight and future authorization](TASK_007B_RELEASE_PREFLIGHT.md) describes the separate synthetic provider probe. The protected staging gates below continue to govern release.

For the managed-cloud candidate and its additional provider acceptance tests, see [TASK 007 staging](TASK_007_MANAGED_CLOUD.md#staging-ve-geri-dönüş). The existing delegated-runtime gate and protected workflow remain authoritative until a reviewed equivalent contract has its own evidence.

No command below deploys the application. Use only this development branch and
isolated synthetic data. A passed correctness workflow is necessary but does not
grant production approval. Do not send credentials in chat or command arguments.

## Organization quota migration

Stop all legacy organization writers before initializing the new user protocol.
Create the complete additive `storage_schema.INDEXES`: creator/kind lookup, unique
`organization_operations(user_id,id)` and partial user pending-recovery index.
`OrganizationStore.initialize(user_id)` imports the existing organization IDs once
with a journaled CAS. Existing over-limit accounts retain every organization and
historical membership row; they receive no new organization capacity. Personal
workspaces do not consume this quota. The quota counts the original creator, as
the prior endpoint did; removing/changing membership does not refund a creation.

An accepted creation atomically appends its organization ID and bounded pending
intent to the user document before materializing the organization. The immutable
receipt binds the current authenticated user, POST scope and trimmed validated
name. A different body/key reuse returns 409. Identical retries at the quota ceiling
reuse the original receipt. A failed/unknown write never causes a guessed refund.
Recovery finishes the same accepted intent and only removes the exact outbox item
after the committed receipt. No historical organization or membership is rewritten.
Receipts do not expire or silently become reusable.

Clients must retain and resend `Idempotency-Key` for an uncertain HTTP outcome.
The React creation form retains it for retries of the same trimmed name. For
backward compatibility a request without a key creates a new request identity;
identical organization names alone do not deduplicate independent requests.

On rollback stop all writers first and retain a fresh authenticated checkpoint.
Do not restart a baseline writer that bypasses user organization accounting.
Prefer a compatible forward fix. Never unset authoritative protocol/counter fields
or delete accepted receipts to hide a backlog. Backup restore recovers pending user
creation intents before activating API/worker startup.

## Nonprivileged application containment gate

```bash
backend/.venv/bin/python backend/scripts/staging_containment.py --output /private/application-containment.json
```

Required runtime: non-root Linux cgroup v2; a service-manager-owned delegated
`LINEAROPT_CGROUP_ROOT` containing the worker in its control subgroup; writable
owned job children; memory/cpu/pids controllers enabled; visible finite ancestor
limits; at least two effective CPUs and four GiB of scheduler headroom (normally
at least six GiB total). The existing APIs run separately. The delegated owner
must provision these permissions through normal service-manager delegation, not
sudo inside the test, a privileged container or writable host-wide cgroups.

The harness first submits a signed request to a separate local API and starts
`python -m worker` with the default memory reservation. It reads back the
persisted MongoDB result, checks independent replay and verifies the kernel
receipt before starting the fault workers. The test identities use ephemeral
RSA signatures. This check contacts no identity provider.

The fault workers use the actual Worker/Execution/gate/domain/reaper code. An observational
hook verifies real kernel attachment before G releases the bootstrap and checks
every sampled native/fault descendant's real membership. It runs native independently
certified optimization alongside controlled real-process OOM, timeout, cancellation,
execution crash and supervisor crash cases; checks kernel limit/peak/OOM evidence,
API/unrelated-job health, no surviving descendants or leaked admission, and rejected
old-generation publication. A separate synthetic hold job gets a tighter
memory limit after attachment. The test requires a terminal isolation failure,
an exact failure record, no solver plan and complete release of all reservations.
Fault children are selected only by the isolated staging
executable; no application route can select them. It writes no cgroup outside the
explicitly delegated root. Positive-path claims require actual execution of every
scenario, not the source review or an empty-domain self-test.

Missing safe delegation returns exit 2 and **BLOCKED — staging infrastructure
required**, before creating a database or launching a solver. Native Docker OOM
success is separate evidence and cannot satisfy this application gate.

## Real protected collector and executable alert rules

```bash
PROMETHEUS_BIN=/private/tools/prometheus backend/.venv/bin/python backend/scripts/staging_observability.py --output /private/observability.json
/private/tools/promtool check rules ops/observability/alerts.yml
/private/tools/promtool test rules ops/observability/alerts.test.yml
```

CI extracts Prometheus/promtool 3.16.0 from the immutable image recorded in the
correctness workflow. The collector uses real authenticated API scrapes and isolated
RSA test sessions with the actual signature/MFA/admin dependencies; it is not a live
Clerk login claim. Credentials/config/TSDB are private temporary files, excluded
from artifacts. Scenarios validate real server-time queue age, a firing queue alert,
native proof distribution and latency, rejected fencing, actual execution crashes,
DB transport outage/scrape recovery and privacy. Kernel OOM alert evaluation is
covered by executable synthetic-series rule tests; actual application OOM remains
subject to the delegated containment gate. No external alert receiver is configured.

## Real Clerk Development 17+4 browser gate

```bash
backend/.venv/bin/python backend/scripts/staging_e2e.py --output /private/authenticated-staging.json
```

Prerequisites: matching platform-managed Clerk Development keys; allowed Clerk
BAPI/frontend API connectivity; locked Python/frontend dependencies and Node/pnpm;
sandbox-capable Chromium via `E2E_CHROMIUM` (default system Chromium); MongoDB
8.0.34 loopback test instances on 27018 and dedicated empty 27019; matching pinned
MongoDB Database Tools in PATH; free loopback ports 3005/8005. Keep enough worker
resource headroom for the native solver portfolio. No key value is written to source or artifact.

The command validates the real Development instance, creates four nonce-tagged
synthetic identities with strong random passwords, typechecks the React frontend and starts Vite,
starts actual FastAPI/native Worker, executes the existing 17 real-password/real-JWT
scenarios, quiesces its own database, encrypts/restores/reconciles it and runs the
four restored-application scenarios. It verifies exact owned database/account tags
before cleanup, including uncertain account-creation outcomes. Auth manifests,
passwords, session-bearing browser directories, plaintext dumps and encryption
keys exist only in an owned temporary directory and never become CI artifacts.
Chromium sandbox and TLS validation remain enabled. Only bounded sanitized reports
survive. Cleanup failure is a failed gate, even if browser scenarios passed.

Use `--signup` to add real browser registration with Clerk's Development testing
token limited to the sign-up request. Use `--large-input` to measure the authenticated
large-input editor and exact payloads. Use `--browser-only` when the dedicated
recovery prerequisite is unavailable. The receipt then records backup/restore as
`BLOCKED`.

Hosted execution requires the separately approved GitHub environment
`linearopt-staging-validation`, custom non-root self-hosted runner label
`linearopt-staging`, authorization variable `STAGING_VALIDATION_AUTHORIZED` equal
to `linearopt-development-only`, delegated root, installed dependencies/tools and
the two **Development-only** environment secrets named
`CLERK_DEVELOPMENT_SECRET_KEY` / `CLERK_DEVELOPMENT_PUBLISHABLE_KEY`.
Dispatch the existing correctness workflow on the development ref with `staging=true`
only after these prerequisites are independently confirmed. No production credentials
or deployment target is accepted. This task does not create/configure that environment,
install a self-hosted runner or copy Codex credentials into GitHub. Missing authorized
environment/credentials means hosted authenticated execution is **NOT EXECUTED**.

## One-hour actual topology soak

```bash
backend/.venv/bin/python backend/scripts/staging_soak.py --duration 3600 --interval 5 --tenants 3 --require-hard --output /private/soak.json
```

The harness starts two real API and two real native Worker processes, concurrent
synthetic tenants, actual MongoDB, safe per-rehearsal DB transport faults, retries,
worker kills/restarts, cancellations and authorized role changes/denials. It records
requests/latencies, expected 429 backpressure with stable-key retry, duplicates,
proof statuses/rechecks, worker RSS, cgroup usage, fencing rejection and resource
cleanup. It never pauses the shared MongoDB server or uses production identities.
Its API sessions use isolated ephemeral RSA, explicitly distinct from the Clerk
browser gate. Evidence is stored outside source and the fresh database is removed.
The duration starts after both API and Worker processes are ready; warmup,
workload duration and total elapsed time are reported separately. The source
digest must remain unchanged during a run; freeze the exact backend
source outside the repository if other engineering work is concurrent.

Short runs are labeled SMOKE_PASS, never a one-hour PASS. Development-only supervised
mode is available by omitting `--require-hard`; its report explicitly cannot establish
hard isolation or a production-shaped soak. Staging dispatch always requests hard
containment. An unexecuted/blocked hard-runtime soak remains a release blocker even
when a supervised one-hour reliability run succeeds.

## GO / NO-GO rule

GO requires exact-commit hosted correctness, at least 100 real organization race
iterations, successful delegated application containment, real authorized hosted
Clerk journeys with cleanup, a full hard-runtime hour soak, protected collector and
tested external alert routing, and provisioned/verified backup/KMS/offsite restore
contracts. Missing evidence is NO-GO. Do not infer production approval from local
pytest, a native Docker primitive, a smoke run or synthetic small-database recovery.


## TASK 017 protected candidate review (no automatic deployment)

The existing `linearopt-staging-validation` protected environment and its
independent owner authorization remain required. The engineering-program branch
is permitted by the workflow only when the environment owner sets
`STAGING_VALIDATION_CANDIDATE_SHA` to the exact approved 40-hex commit, in
addition to `STAGING_VALIDATION_AUTHORIZED=linearopt-development-only`.
Keep the environment's required reviewers and deployment-branch restriction
under owner control; source changes do not provision or authorize that environment.

Manual dispatch on the approved program branch with `staging=true` and
`staging_soak=false` can collect the delegated containment, real Clerk and
protected collector evidence separately. The explicit omission record is
`NOT_RUN`, not a soak PASS. The user's existing `g-soak` deferral remains a
non-PASS in the TASK 017 ledger. Only an explicitly authorized dispatch with
`staging_soak=true` can attempt the unchanged full 3600-second hard-runtime
contract. Do not do so while the deferral applies. A successful partial workflow
does not establish release readiness, external receiver delivery, offsite/KMS
restore, payment sandbox, or operator acceptance. None of these source changes
enables production deployment.
