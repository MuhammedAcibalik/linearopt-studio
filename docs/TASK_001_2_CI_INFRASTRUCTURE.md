# TASK 001.2 — GitHub CI infrastructure remediation

Baseline: `9b2a70d42611cafa7a1fd8c8b2e8a43992a30da0`.
Scope: CI infrastructure and this evidence/procedure document only.

## Confirmed failure

GitHub run [42371361748](https://github.com/MuhammedAcibalik/linearopt-studio/actions/runs/42371361748)
completed with frontend **success** and backend **failure**. The backend failed
in **Initialize containers**, before checkout, dependency installation or tests.
The API confirms that the backend test step was skipped; the local test result
from TASK 001.1 is not a hosted result.

The retrieved backend failure log at `2026-11-07T12:11:47.0307804Z` contains
MongoDB fatal CONTROL event `12257600`:

> MongoDB cannot start: Linux kernel versions 6.19 and newer has a known
> incompatibility with this version of MongoDB. See
> https://jira.mongodb.org/browse/SERVER-121912 for more information.

The next error identifies the same digest used locally:
`mongo@sha256:b9924c330a8bbc5800fe9c69f04a84e221eca7b28fd049a0354147d9908fa142`.
This is the MongoDB/TCMalloc kernel startup incompatibility, rather than an
application or pytest failure. A container shares its host's kernel: changing
only container userspace would not establish a compatible host kernel.

## CI-only correction

- Backend uses `ubuntu-22.04`; frontend remains `ubuntu-24.04`, with its entire
  job unchanged. The official runner-image inventory observed on 2026-11-07 lists
  Ubuntu 22.04 image `20261101.347.1` with kernel `6.8.0-1070-azure`, versus
  Ubuntu 24.04 image `20261101.360.1` with `7.0.0-1017-azure`.
  Source: [Ubuntu 22.04 inventory](https://github.com/actions/runner-images/blob/main/images/ubuntu/Ubuntu2204-Readme.md)
  and [Ubuntu 24.04 inventory](https://github.com/actions/runner-images/blob/main/images/ubuntu/Ubuntu2404-Readme.md).
  These inventories characterize the candidate, not the kernel of every future
  assigned VM. Actual kernel validation remains mandatory.
- Keep **MongoDB 8.0.34 and the identical immutable image digest**. No downgrade,
  allocator workaround, disabled MongoDB safeguard, privileged container,
  modified kernel, or nonblocking job is introduced.
- Manage this job's disposable MongoDB in explicit steps after exact-commit
  checkout, rather than a service initialized before diagnostics can run.
  Record OS, kernel, architecture, glibc, Docker versions, runner image version
  and public image digest. Never dump the environment or full Docker config.
- Reject an unknown kernel version or kernel **6.19+** for this pinned build.
  A future runner-label change cannot silently remove that compatibility gate.
  Re-evaluate both this gate and the image pin when a supported upstream fix is
  intentionally adopted and verified.
- Keep Docker's health command, 5-second interval, 5-second timeout and 12 retries.
  Require healthy state within a bounded wait, then independently require
  successful MongoDB ping, standalone topology and version exactly `8.0.34`.
  Explicit Bash shell selection enables `-e -o pipefail`, so failed validation
  cannot be hidden by `tee`. Every failed gate blocks backend tests and fails
  the job; test failures remain blocking as well.
- Bind only `127.0.0.1:27018`, with a 2 GiB container limit and 0.25 GiB WiredTiger
  cache. Existing tests still create/reset/drop only their own randomly prefixed
  development databases and reject non-loopback MongoDB URIs.
- Preserve the full authorization, data-integrity and optimization test command,
  exact commit checkout and pre/post verification, pinned actions/dependencies,
  read-only `contents: read` workflow permission and isolated signed test sessions.
- Always preserve startup logs and selected container state, host diagnostics,
  MongoDB validation and JUnit XML in `synthetic-backend-results` for seven days,
  including on failure. No test database, credentials or container environment
  is uploaded. Clean up only this job's named disposable container and its
  anonymous volumes after evidence collection.

## Executed local checks

These are local results, not substitutes for GitHub-hosted execution:

- `actionlint 1.7.7`: PASS; every embedded Bash script passed `bash -n`.
- Structural comparison: frontend job, workflow permissions/triggers, commit
  selection and complete backend pytest command are unchanged from baseline.
- Six kernel-policy cases passed: accept `6.8.0-1070-azure` and `6.18.57`; reject
  `6.19.0`, `6.19.3-azure`, `7.0.0-1017-azure` and an unrecognized release string.
- Four readiness negatives passed: unhealthy container, exited container,
  unsuccessful direct ping/validation and readiness timeout all exit nonzero.
- Extracted workflow startup steps successfully pulled the exact digest, started
  a new disposable container on port **27019** (separate from both application
  MongoDB and existing test MongoDB), waited for Docker health, and verified
  `{"version":"8.0.34","ping":1,"standalone":true}`. Local host kernel: `6.18.57`.
- Against that new instance, from `backend`:

  ```sh
  AUTHZ_TEST_MONGO_URL=mongodb://127.0.0.1:27019 \
  OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1 \
    .venv/bin/python -m pytest tests/test_authorization.py tests/test_data_integrity.py \
    tests/test_optimization.py -q --tb=short \
    --junitxml=/tmp/linearopt-task0012-local/evidence/backend-results.xml
  ```

  **525 passed, 8 skipped, 0 failed in 31.99 seconds**; ten existing framework
  deprecation warnings. Breakdown: 384 authorization, 64 integrity, 77
  optimization passes, plus eight existing optimization skips.

## Hosted evidence procedure

The final task report must identify the pushed commit's actual workflow run URL,
backend/frontend conclusions and hosted counts separately from the local record.
Use `gh run list --commit <full-sha>` and `gh run view <run-id> --json jobs,headSha,url`;
require the reported `headSha` to equal the pushed commit. Inspect both source
verification steps, environment/kernel gate, healthy MongoDB validation and the
actual backend test step. Read the pytest summary or JUnit artifact for counts;
never infer counts from a green job alone.

Download/preserve the run logs or `synthetic-backend-results` artifact before its
retention expires. The artifact includes the actual runner kernel and MongoDB
validation, allowing a future kernel-image regression to be diagnosed. Keep
logs/artifacts outside the source repository. GitHub log/artifact delivery may
require additional allowlisted storage hosts; report any access failure without
printing signed download URLs or credentials. If access fails, report the exact
run URL and observable statuses and leave unavailable counts explicitly
unverified. Never infer hosted success from local pytest or workflow lint.
