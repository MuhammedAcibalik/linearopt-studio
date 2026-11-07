# TASK 001.1 — independent audit remediation

Baseline: `a7e418d`, development branch `dev/phase-1-1-hardening`.
No production deployment, historical membership rewrites or solver changes.

## Root causes and enforced policy

1. A stable stock ID preserved its hidden price but did not bind its physical
   length. Inventory users could change the economic meaning of that price.
   Material code/family/unit/supplier could similarly retarget a catalog record.
   The server now requires **material:write AND cost:read** to change existing
   lengths or material economic identity, or to remove/replace stock identities.
   This applies equally to priced and zero-priced rows, without a price oracle.
   Descriptions, status, quantities, row reordering with IDs, and adding a new
   zero-priced row remain inventory operations. A new row's default zero is
   explicit catalog policy; an existing hidden price is never replaced by zero.
   Even financial editors preserve an omitted price; replacement is explicit.
   A structural legacy edit without IDs must supply explicit replacement prices
   or reload and round-trip the original identities.
   Financially authorized physical/identity changes and before/after prices are
   recorded together with the actor. Splitting a priced row or changing its
   length therefore needs a financial editor; inventory staff adjust quantities
   or add a distinct row and request financial pricing separately.

2. Updating a material before inserting `material_history` allowed an archive
   outage/crash to leave a committed change without history. Server-only version
   reads also failed to reject a client editing an obsolete form. PUT now requires
   the loaded `version` (428 if absent, 409 if stale). One journaled, majority-
   acknowledged material CAS increments the version **and appends** an immutable
   audit event with actor, role, before, after, request fingerprint and event ID.
   Creation likewise inserts its initial audit event in the material document.
   No multi-document transactions or replica set are required.

   The outbox is the durable source until an idempotent archive upsert succeeds;
   only then is that event pulled from the material. A unique tenant/event index
   prevents duplicate history. Archive/cleanup failures return `history_status:
   pending`, retaining the committed history. Startup starts a recovery task
   which retries every five seconds. The operator recovery command can drain it
   with writers stopped. Snapshots exclude outbox/internal fields (no recursive
   history growth), and public DTOs never expose events/fingerprints/prices to
   inventory users. At 64 outstanding events or a projected document over 12 MiB,
   further changes fail closed with 503 until recovery. Existing history is
   neither overwritten nor deleted.

   PUT accepts `Idempotency-Key`, scoped to tenant/material/actor. The frontend
   retains the key for an identical save after a network error. A retry after an
   unknown commit outcome returns the original snapshot using current permission
   projection; a different payload with the same key gets 409. Without a key,
   stale-version retries get 409. POST does not promise idempotent creation: on
   an unknown outcome, reload the catalog first (unique tenant/code prevents
   duplicate codes). General material audit information now lives in these
   authoritative events rather than depending on a second `audit_events` write.

3. Invitation status/claim and organization admission were separate writes.
   Revocation could race admission; a crash after a claim could consume an invite
   without granting membership. Terminal acceptance/revocation decisions now
   commit in the **same organization CAS** as the roster and removal generation.
   If revocation wins, acceptance is denied; if acceptance wins, revocation returns
   409 and an explicit member removal is required. Replays cannot reinstate removed
   members or upgrade existing ones. The invitation collection is a recoverable
   display mirror. Pending mirrors are retried at sign-in/team listing and never
   override canonical terminal decisions. Duplicate concurrent invitations share
   one pending identity via a partial unique tenant/email index. Admission still
   rechecks inviter authority and capacity against the exact CAS snapshot.

4. Legacy migration previously checked duplicates but could copy malformed roles,
   incomplete identities or an ownerless roster. Shared validation now fails
   closed on those cases. Initialization is a one-time, journaled CAS; a losing
   initializer reads the winning roster without overwriting subsequent edits.
   A migration provenance marker records protocol/source/time. `memberships`
   remains a read-only historical source forever; initialized rosters never
   reimport it. New organizations already have canonical rosters.

5. There was no checked-in CI. `.github/workflows/verification.yml` adds backend
   authorization, integrity and unchanged optimization tests with a digest-pinned
   standalone MongoDB service, plus a frozen-lockfile frontend production build.
   Both jobs explicitly check out and verify the event's exact commit SHA before
   and after verification; pull requests use the head SHA. Dependencies, runtimes
   and action commits are pinned. No repository/production secret is referenced;
   local ephemeral RSA test identities replace only Clerk's external key/profile
   lookup, retaining actual JWT verification. Only synthetic JUnit results are
   uploaded. The workflow has read-only repository permission, no deploy steps.

## Forward deployment procedure (operator instructions; not executed in production)

1. Back up the complete database and verify restoration into an isolated database.
   Record the existing canonical roster revisions, outbox counts and index state
   securely; never print memberships, snapshots or secrets to shared logs.
2. Stop **all** old API/worker/administrative writers; use maintenance mode.
   Do not mix old/new binaries across the roster or material protocol transition.
3. From `backend`, with the deployment environment supplied securely, run:
   `.venv/bin/python scripts/migrate_organization_rosters.py` (read-only).
   Any malformed/duplicate/ownerless legacy roster blocks rollout. Review and
   repair through an explicitly approved, append-only migration decision; do not
   delete or rewrite historical membership rows to make validation pass.
4. Check duplicate pending invitations by tenant/email and duplicate existing
   history IDs before indexes are added. If any exist, stop rollout for an
   approved preservation/remediation procedure. Index creation fails closed;
   do not silently delete records or remove uniqueness. Ensure MongoDB journaling
   is enabled and the deployment supports majority/journal write acknowledgement.
5. Run `.venv/bin/python scripts/migrate_organization_rosters.py --apply`.
   This verifies required indexes before initializing any roster.
   Re-run the dry run: zero remaining legacy organizations is expected. The command
   is resumable: initialized organizations are skipped, and original memberships
   are unchanged. Only additive canonical fields/provenance are written.
6. Run `.venv/bin/python scripts/recover_material_history.py`. It verifies required
   indexes before draining and reports counts only. Require zero pending material
   outboxes and check terminal invitation mirrors through a team listing. Retain
   all archived history and canonical invitation decisions.
7. Start only compatible API/frontend/worker versions. Verify required indexes,
   health, current-version material edits, nonfinancial length denial, role and
   organization switching, invitation terminal status, and recovery observability
   with isolated development accounts first. Monitor pending outbox counts and
   generic recovery warnings. Reopen traffic only after those checks.

## Rollback procedure

Stop writers and retain/backup the current database, including canonical rosters,
`invitation_decisions`, recipient generations, material versions/outboxes and
archived history. Drain outboxes if possible before switching binaries.

A safe application rollback must **retain this storage/authorization protocol**:
use a rollback build with the roster authority, invitation decisions, mandatory
material versions, price association guard and durable-history writer/drainer
backported. Re-run the regression suite against that candidate before service.
`a7e418d` alone is **not** a compatible writer rollback: it can consume invitations
outside the canonical decision and update materials without a durable event.
Pre-TASK-001 builds that read/write `memberships` are also incompatible.

Never unset authorization revisions, reimport legacy memberships, copy canonical
memberships back into old history, erase decisions/outboxes, or reset versions.
If no compatible rollback binary is available, remain in maintenance/read-only
mode and forward-fix. A backup restore is a separate approved disaster-recovery
operation; test it in isolation and account for every subsequent acknowledged
change. Do not restore stale grants into live service. No rollback procedure in
this task deletes or rewrites historical membership data.

## Verification and limits

Reproduce from `backend` with a separate loopback MongoDB on port 27018:

```sh
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1 \
  .venv/bin/python -m pytest tests/test_authorization.py tests/test_data_integrity.py \
  tests/test_optimization.py -q --tb=short --junitxml=/tmp/linearopt-task0011-results.xml
```

From `frontend`:

```sh
yarn install --frozen-lockfile --non-interactive
CI=true REACT_APP_BACKEND_URL=http://127.0.0.1:8000 yarn build
```

Negative/fault tests cover all roles and zero/priced lengths, economic identity,
stock identities/reordering, stale versions, simultaneous quantities, concurrent
repricing (existing authorization suite), history archive and cleanup failures,
archive/material acknowledgement loss, retry mismatch, bounded backlogs, immutable
legacy history, privilege demotion, concurrent invite acceptance/revocation,
duplicate acceptance/invitation, removal replay and CAS grant revalidation,
concurrent one-time migration, malformed legacy rosters and migration write failure.
The existing session/tenant/export tests and solver suite remain in the run.

Limits: invitation display mirrors and material archive placement are eventually
consistent; the authoritative decision/event is atomic. Pending invitation count
is not an atomic billing reservation, but admission capacity is checked in CAS.
Canonical decision tombstones must be retained to prevent replay; organizations
approaching the document budget fail closed and require a compatible future
storage migration. Full database outage prevents writes/recovery; durable data
still requires operational backups. Historical history gaps predating this fix
cannot be reconstructed automatically. Real Clerk Development browser login was
not rerun for this task; JWT integration is exercised with isolated signed test
sessions and the Clerk verifier is unchanged. Hosted GitHub CI status must be
reported separately from local execution if API/network access is unavailable.

## Executed local verification (2026-11-07)

- Full selected suite: **525 passed, 8 skipped, 0 failed**, 32.02 seconds.
  Breakdown: 384 authorization passes, 64 integrity passes, 77 optimization
  passes and the optimization suite's 8 existing adapter/objective skips.
  Ten existing framework/BlockingPortal deprecation warnings remain.
- Frozen Yarn installation: successful; dependency resolution warnings remain.
- Production frontend with `CI=true`: **compiled successfully**, 16.82 seconds.
- Workflow: **actionlint 1.7.7 passed**; YAML parsed successfully. Action SHAs
  were checked against their upstream Git tags.
- Solver modules, worker, optimization test source and Clerk verifier are
  unchanged from `a7e418d`. Configured credential scan found no values in changes;
  no database dumps, authentication traces or test artifacts are tracked.
- Hosted CI observation is **blocked** in this managed environment:
  `api.github.com` received an outbound proxy CONNECT **403 Forbidden**. Local
  results and workflow lint are not a claim that a GitHub-hosted run passed.
  The pushed workflow triggers on the development branch; inspect that exact
  commit's Actions run when GitHub API/UI access is available.

The final completion report also records verification from a clean worktree of
exactly the committed revision, the resulting SHA and remote branch verification.
