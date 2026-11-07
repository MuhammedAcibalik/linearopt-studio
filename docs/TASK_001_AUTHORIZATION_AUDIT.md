# TASK 001: financial confidentiality and authorization audit

Baseline: `92483f0`. Scope: the existing FastAPI/React application, all eight
organization roles, its stored snapshots and actual frontend consumers. Solver
algorithms, objective definitions and physical cutting rules are unchanged.

## Findings and fixes

| Surface | Baseline vulnerability | Enforcement |
| --- | --- | --- |
| GET/POST/PUT materials | Catalog `stock_lengths.unit_cost` returned to every reader/editor; inventory updates could replace hidden prices, including with default zero | Explicit material projection; price input requires both material write and `cost:read`; nonfinancial edits preserve stored prices and use version CAS |
| POST jobs | Input stock prices, full result and error snapshots exposed on submission | Financial input/objectives require `cost:read`; common job projection for every response |
| Idempotency replay / duplicate-key recovery | Existing financial jobs returned without the GET-only KPI filter | Same job projection, including both replay branches |
| GET job / JSON response | Only one KPI was removed; input prices, pattern costs and other derived values remained | Typed-by-context allowlists for the full input/result/plan hierarchy |
| GET jobs / dashboard history | Raw stored result and internal bookkeeping returned | Common job projection after the list query; internal fields never public |
| POST cancel | Unfiltered existing job/result returned, including terminal jobs | Common job projection regardless of job state |
| Project detail/history and all project writes | History summaries returned financial KPIs; stored documents were implicit response schemas | Explicit project and job-summary projections |
| Solver/verifier details | Financial objective vectors, generic lower/LP bounds, objective values and cost-bearing pattern metrics disclosed prices | Named nonfinancial objectives/metrics are preserved; financial entries require permission |
| Events, errors, diagnostics, hashes | Generic arrays/strings could embed monetary values; canonical fingerprints allowed offline price guessing | Opaque solver text, unlabelled vectors and price-dependent hashes require `cost:read`; nonfinancial users get fixed progress/diagnostic text |
| CSV/print | CSV currently contains geometry only, but read the raw private snapshot; identifiers could be spreadsheet formulas | CSV reads the same projected plan and uses a fixed nonfinancial column list; formula cells escaped; browser print receives already protected JSON |
| Organization/team/profile | Raw records could expose future/private fields; unknown membership roles fell back to viewer | Explicit organization/member/invitation fields; unknown roles deny workspace access |
| Project relationships/filtering | Job list silently accepted foreign project identifiers | Tenant-scoped relationship validation before listing/submitting jobs |
| Role changes/removal | Check-then-write allowed stale authority and concurrent loss of every owner | Organization roster compare-and-swap; actor/target permissions and last-owner invariant rechecked against the version being written |
| Invitation redemption | An inviter's revoked/demoted grant remained redeemable; cached email verification could be stale | Current verified Clerk identity checked; invitation consumed once; inviter authority, capacity and recipient removal generation rechecked at CAS |
| Session handling/cache | Missing identity/expiry could reach application errors; issuer/party not bound explicitly; financial responses had no explicit role/tenant cache policy | Required signed `sub`/`exp`/`iss`, configured-instance issuer, authorized browser-party and optional audience checks; private/no-store responses varying by authorization, cookie and organization |
| Database authority readiness | Startup served traffic while unique indexes were still being attempted and ignored index errors | Required indexes must succeed before startup/worker execution; failures stop startup without logging record values |

## Server-side contract

`backend/presentation.py` is the single public data-classification policy. Every
material, job, project, organization and team response goes through its explicit
resource projection. Unknown stored fields are private by default, including
for financial readers, until deliberately added to the contract. Caller roles
are resolved from current server-owned membership data, never JWT org/role
claims, request bodies, filters or frontend state.

Without `cost:read`, responses omit stock unit costs, monetary KPIs, pattern
costs, financial objective values and verification totals, financial bounds,
currency metadata, anonymous solver vectors, LP values, model/error/proof text,
and price-dependent fingerprints. Physical objective entries, quantities,
geometry, utilization, cutting plans, solver outcomes and operational timing
remain available. Financial objective names/positions remain as redacted entries
without a value, so a conditional physical optimum is not misrepresented as
unconditional by silently removing higher-priority financial objectives.
A physical part named `cost` is preserved: classification is
based on its schema context rather than recursively deleting arbitrary names.

Financial readers retain the explicitly supported monetary fields. Internal
canonical models, idempotency keys, leases and worker ownership never become
public response fields. Result redaction copies data and does not change stored
results or solver inputs. No cost is changed to a fake zero in a response.

| Role | Read prices/results | Edit material prices | Submit financial objectives/input |
| --- | --- | --- | --- |
| owner | yes | yes | yes |
| admin | yes | yes | yes |
| planning_manager | yes | yes | yes |
| planner | no | no | no |
| inventory_manager | no | no | no |
| operator | no | no | no |
| financial_viewer | yes | no | no |
| viewer | no | no | no |

Existing material/job write permissions still apply independently. Nonfinancial
clients must omit `unit_cost` entirely, including explicit zero or an unchanged
guess. Rejecting all explicit price submissions prevents equality probes.
Inventory staff can create zero-priced catalog rows, add new zero-priced rows,
and edit operational descriptions/status, quantities and ordering while preserving prices by
stable stock-row IDs. Legacy row IDs are derived only from public material
identity and original position, then persisted on edit. Legacy metadata-only
PUTs without IDs remain compatible when the row structure is unchanged. Existing lengths and material economic identity now require financial permission
(see TASK 001.1); PUTs must round-trip the loaded version. Clients
must round-trip the public row IDs for structural edits; unknown/duplicate IDs
are rejected. Removing existing rows requires financial permission because it
would delete their hidden prices (even if guessed as zero). The React clients
follow this contract; security does not rely on field hiding.

## Tenant membership storage and rollout

`backend/access.py` initializes each legacy organization's authoritative
`members` roster from the tenant-scoped `memberships` collection on first use.
Duplicate membership IDs/users fail closed. Existing records and history are
not deleted. New organizations store the owner and roster in their initial
document. The old collection is a read-only migration source; initialized
organizations never re-import it, so removed users cannot regain stale grants.

All membership mutations compare `authorization_revision` in one MongoDB
organization update and retry conflicts. The exact snapshot checked for actor
authority, target role and remaining owners is the snapshot that must commit.
This works on standalone MongoDB without expiring locks or cross-document
transaction requirements. Removing a member advances a recipient-specific
invitation generation, preventing already-claimed old invitations from
recreating access. Organization/profile responses exclude this private state.

Stop old API versions before rollout. Do not run legacy membership writers or
roll back to reading the old collection after roster mutations; use a compatible rollback build retaining
the authoritative roster and durable-history protocols; never rewrite legacy
membership history. See `TASK_001_1_DATA_INTEGRITY.md` for the full procedure. Back up the database
before deploying a storage-authority change. There is no production deployment
or destructive migration in this task.

TASK 001.1 replaces separate invitation claims with terminal invitation decisions
in the same organization CAS as roster changes. The invitation collection is a
recoverable display mirror; revocation and acceptance have one atomic winner.
Admission rechecks actual member capacity atomically, although concurrent pending
invitation counts are not a transactional billing reservation.


## Route/consumer coverage

All business API paths are audited: `/me`, `/orgs`, `/orgs/current`, `/team`
(list/invite/revoke/role/remove), `/materials` (list/create/update), `/projects`
(list/create/detail/patch/duplicate), `/solvers`, `/jobs`
(list/submit/detail/cancel/CSV), and `/admin/ops`. The regression suite inventories
protected routes so a new route needs an explicit missing-session test.

Public health/OpenAPI/docs, static material families and Clerk configuration
contain no tenant financial records. Clerk's frontend relay remains separate
from business data. Platform-admin operations expose operational aggregates;
platform status does not confer a tenant's `cost:read` permission.

Consumers inspected: Materials and catalog loading in Optimize; optimization
submission/objective selection; Jobs/Dashboard and ProjectDetail summaries;
JobDetail's KPIs, proofs, attempts, pattern metrics, progress and print/export;
workspace switching, Team, Settings and Admin. Shop-floor CSV remains usable for
every authorized job reader and contains no financial columns.

## Reproducible tests

Use a disposable local MongoDB on port 27018, separate from application data:

```sh
docker run -d --name linearopt-authz-test-mongo \
  -p 127.0.0.1:27018:27017 --memory=2g \
  mongo@sha256:b9924c330a8bbc5800fe9c69f04a84e221eca7b28fd049a0354147d9908fa142 \
  --bind_ip_all --wiredTigerCacheSizeGB 0.25
cd backend
.venv/bin/python -m pytest tests/test_authorization.py tests/test_optimization.py -q
cd ../frontend
yarn build
```

Use the managed runtime's explicit local Docker socket where required. The test
URI defaults to `mongodb://127.0.0.1:27018`; `AUTHZ_TEST_MONGO_URL` can override it
only with a loopback host. Each xdist worker owns a random prefixed database,
reuses its indexes, resets only that database's collections, and drops only its
own database. The application database and real identities are not used.

Authorization tests use ephemeral RSA keys and actual signature verification;
only the external JWKS/profile lookup is replaced. They exercise real API
dependencies, MongoDB queries/CAS, and serializers across all eight roles,
including stale-principal, concurrency, replay recovery, cookie, invalid session,
history/export and price-preservation negatives. Existing solver tests are
unchanged. Genuine Clerk Development browser/API verification is run separately
with temporary accounts, in-memory credentials and cleanup, never production
identities or stored test tokens.

## Scope boundaries

This task protects classified financial fields and generated solver details.
It cannot retract data already legitimately delivered before a permission
change, or stop an authorized human copying a price into a shared free-text
note. Cutting geometry is intentionally available to shop-floor readers.
Subsequent requests resolve the new role and are not served from shared caches.
JWT issuer comes from the configured Clerk publishable key. Browser `azp` must
match `CLERK_AUTHORIZED_PARTIES` (defaults to `CORS_ORIGINS`); backend-minted
sessions may omit `azp`. If an audience is configured in Clerk, configure
`CLERK_JWT_AUDIENCE` to match; an unconfigured audience is not implicitly trusted.
Deployment-specific audience/party settings, worker fencing and solver-proof
correctness still need their separate Phase 1.1
work; this task does not claim those broader audits are complete.

## Verification record (2026-11-07)

Executed from `backend/`:

```sh
.venv/bin/python -m pytest tests/test_authorization.py tests/test_optimization.py -q --maxfail=3 --tb=short --junitxml=/workspace/.linearopt/task001-regressions.xml
```

Result: **461 passed, 8 skipped, 0 failures/errors in 18.47 seconds**. Of these,
384 passing tests are authorization/API regressions; the unchanged optimization
suite has 77 passes and 8 intentional adapter/objective skips. The 10 warnings
are existing framework lifespan/BlockingPortal deprecations. The required-index
failure and success paths are included in the passing tests.

Executed from `frontend/`:

```sh
YARN_CACHE_FOLDER=/workspace/.cache/yarn /workspace/.tools/node_modules/.bin/yarn build
```

Result: **compiled successfully**, 8.95 seconds.

Live checks used temporary Clerk Development accounts and the running app, with
helper scripts outside the checkout (`clerk-validation.py` and `task001-live.py`
in `/workspace/.linearopt`). Password + Device Trust OTP sign-in, genuine JWT
acceptance, tampered-JWT rejection, workspace access, optimization/worker/CSV
flow all passed. The baseline browser check allowed inventory-manager length/quantity
edits with unchanged confidential prices; TASK 001.1 intentionally disallows existing-length changes and planner catalog-to-optimization
submission without prices. A planner also viewed a financial-objective job: monetary values were restricted while original objective priority was preserved in both JSON and the proof UI. Accounts, sessions and only their generated data
were cleaned up; no credentials or browser traces were committed.

The browser observed blocked ancillary requests to `cdn.protect.clerk.com` and
`img.clerk.com`; the tested password/OTP workflows completed successfully. No
additional network access or security bypass was introduced.

An initial test infrastructure run was interrupted by a MongoDB process exit
139 during rapid creation/deletion of test databases on the shared development
instance. The final harness uses a separate MongoDB process on port 27018 and
reuses one isolated database per worker. The application database was preserved,
its MongoDB recovered, and final checks passed.

### Changed files

- `backend/access.py`
- `backend/presentation.py`
- `backend/clerk_auth.py`
- `backend/core.py`
- `backend/routes/account.py`
- `backend/routes/jobs.py`
- `backend/routes/materials.py`
- `backend/routes/projects.py`
- `backend/routes/team.py`
- `backend/server.py`
- `backend/tests/test_authorization.py`
- `frontend/src/pages/JobDetail.jsx`
- `frontend/src/pages/Materials.jsx`
- `frontend/src/pages/Optimize.jsx`
- `docs/TASK_001_AUTHORIZATION_AUDIT.md`
