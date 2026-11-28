# LinearOpt Studio — Repository Agent Instructions

## Product and source of truth
- LinearOpt Studio is a commercial, multi-tenant 1D cutting optimization SaaS, separate from LemnixPRO.
- Preserve and extend the existing implementation; do not regenerate the project from scratch or replace real solvers with mocks.
- Current backend: FastAPI/Python, MongoDB, OR-Tools CP-SAT, HiGHS, proprietary LinearOpt Exact Engine and LinearOpt Solver Hub. Current frontend: React, Vite, TypeScript and pnpm. Use the pinned runtimes and dependencies in the verification workflows and lockfiles. Treat repository code, not historical completion reports, as the source of truth.
- Keep the premium accessible light-theme UI and Turkish/English localization.
- Consult docs/CANONICAL_OPTIMIZATION_MODEL.md for physical semantics and numerical precision when changing optimization; update contracts/tests together.

## Non-negotiable correctness and security
- Treat physical feasibility, proven infeasibility, a solver's optimality claim, and independently certified global optimality as distinct concepts. Never label a result GLOBAL_OPTIMAL without meeting the explicit canonical mathematical proof contract for every lexicographic objective level.
- Never silently drop a hard constraint or change cutting/kerf/remnant semantics. Keep exact integer-scaled quantities for feasibility; verify with an independent checker.
- Fail closed on cross-tenant authorization and privileged actions. Enforce cost:read for *all* cost-bearing fields, including input, result, summaries, exports and derived metrics.
- Verify JWT issuer/audience/authorized party against the configured identity provider. Require strong privileged-account authentication; never expose test-only injection in production.
- Ensure database uniqueness/index readiness, atomicity of identity/membership/entitlement workflows, and fenced worker ownership for job completion.
- No secrets, tokens, .env files, credentials, test authentication artifacts, customer datasets, or database dumps in commits or logs.

## Development workflow
- Work on the task's designated development branch. For the 015V–017 engineering program it is `codex/task-017-engineering-program`, based on the frozen 015U commit `15a0036b58176cf2461229ba83c7e4465df13327`. See `docs/PROGRAM_015V_017.md` and the acceptance registry in `docs/program/`. Stage-specific branches must preserve the prior accepted source and deployment guards. Leave main unchanged until changes are reviewed and tested via pull request.
- Make small, auditable changes and explain what each change fixes. Do not add new commercial modules until critical correctness, security and reliability defects are addressed.
- Run relevant tests and add negative/regression cases for each fix. Report actual command, pass/fail/skip counts, and environment limitations; do not imply tests ran when they did not.
- In performance work, compare the same canonical instance, objectives and resource budgets; record time to feasible solution, time to proven optimum, proof gap, peak memory and crash outcomes. Do not make universal speed or optimality claims.
- Where the working environment has GitHub write authorization, review repository deployment safeguards and workflows before committing and pushing verified checkpoints to the designated development branch. Follow the task's provider scope, report unverified provider settings and stop for any concrete automatic deployment risk. Provide the commit SHA and diff summary. A connected read-only GitHub tool is not proof of write/push capability. If push is unavailable, explain the exact blocker without claiming sync.
- Never force-push, rewrite main history, change billing credentials, deploy to production, or destroy existing data without explicit approval.

## Immediate Phase 1.1 priorities
1. Centralize cost-field authorization and add comprehensive tenant/role negative tests.
2. Harden Clerk JWT verification, privileged MFA and fail-closed database index startup.
3. Add worker fencing tokens, atomic lease-safe result updates and recovery/concurrency tests.
4. Audit solver optimality status, objective fixations, certified bound provenance and proof reporting; add independent small exhaustive/adversarial oracle tests.
5. Investigate the 1,635-piece benchmark and column-generation crash; profile cumulative cgroup memory, solver compatibility, bound quality and actual proof time.
6. Add CI for tests and update architecture/limitations documentation to match verified code.

Prefer validated engineering progress over UI-only demonstrations or unsupported completion claims.
