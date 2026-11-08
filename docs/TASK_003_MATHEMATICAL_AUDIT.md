# TASK 003 — independent mathematical certification

Baseline: `dcd351678dc69d3458b5e70895c304cf9a577b89`, development branch
`dev/phase-1-1-hardening`. No production deployment, account access, billing
change, historical-result rewrite or change to cutting/kerf/remnant rules.

## Confirmed defects and counterexamples

1. The Hub promoted a feasible adapter plan plus `levels_proven` into a global
   proof and terminated competing processes. Primal feasibility does not prove
   optimality. The baseline was actually executed with a forged report: two 5 mm
   pieces, unlimited 10 mm stock, a feasible two-bar plan and `levels_proven=1`.
   It returned GLOBAL_OPTIMAL with stock_count=2; one bar is a feasible optimum.
   `profiles/task003_false_proof_before.json` preserves that synthetic evidence.
   The new regression returns FEASIBLE_NOT_PROVEN for the same inferior plan and
   a delayed competing process is allowed to deliver the better solution.
2. Any adapter infeasibility report could become PROVEN_INFEASIBLE. Raw numerical
   lower bounds could also pollute published gaps, without an independent bound
   check. Neither source now has independent proof authority.
3. Contradictory claimed optima were considered only after a claim could already
   stop competitors. Matching a candidate prefix did not validate the model,
   objective fixations or completeness of the solver's reported proof.
4. The verifier accepted some bool/float fields through Python integer equality,
   did not check declared counts/metrics, and counted geometric ordering as part
   of a distinct pattern. Generators counted rows instead. This disagreed with
   the mathematical pattern-IP identity (stock type, piece-count vector).
5. Repeated max-pieces upper bounds were overwritten in input order; a later
   weaker bound silently dropped the stronger requirement. They now intersect
   by their minimum. Newly canonicalized inputs preserve both constraints.
6. CP-SAT fixations came from a double objective value. HiGHS checked a magnitude
   based on the largest single demand rather than total demand, rounded objective
   values to form fixations, and lacked the reverse pattern-activation link.
   Fixations now use exact integer primal values and equality. Activation is iff.
7. The independent oracle found real HiGHS crashes on an uncovered demanded part:
   an empty linear sum became Python False in addConstr. Zero-cost expressions
   could likewise become constants during fixation. Complete-enumeration
   uncovered rows now return model infeasibility; zero objectives retain a linear
   expression. CG avoids empty/uncovered masters and checks primal/dual status.
8. Bounded-knapsack pricing eagerly pushed every quantity choice, so a large
   multiplicity could exhaust RAM before its node limit. Siblings are now lazy;
   exhaustion still returns a safe exact-rational fractional upper bound.
9. Reading stored historical GLOBAL/INFEASIBLE labels would republish old solver
   claims under today's stronger guarantee. Public projections now downgrade
   certificate-less legacy global reports to FEASIBLE_NOT_PROVEN and legacy
   infeasibility reports to UNKNOWN. Independent flags/bounds are withheld, the
   original report is labelled separately, and the database record is unchanged.
10. The first hosted run exposed a pre-existing test race, not a failed solver
    proof: job COMPLETED is visible before its separate organization admission
    release write. The test incorrectly demanded cross-document atomic
    visibility on standalone MongoDB. It now requires release within a bounded
    healthy recovery interval; six controlled terminal/release interleavings and
    two lost-release-ack cases enforce actual release/recovery and terminal
    immutability. Production fencing/admission code is unchanged.
11. The diagnostic hosted run exposed a second test-order assumption: a fixed
    sleep did not guarantee that the forged solver report arrived first, and
    the test indexed an objective absent from a stopped/pending attempt. The
    negative proof test now gates the valid solver until the parent has actually
    observed the forged attempt, using a packing-gap instance whose initial
    relaxation cannot already establish a full proof. A separate real-process
    test proves that a genuinely independently certified first result MAY stop
    the pending solver (which then correctly has no objective). No legitimate
    early-stop behavior or production proof policy was weakened.

## Canonical formulation audit

All lengths remain integers in 0.01 mm, costs in cents; finer precision is
rejected. Duplicate part codes merge only with identical length/material.
Exact demand prohibits overproduction. Availability is per stock identity;
null is unlimited, zero is unusable. A bar is nonempty and material-homogeneous.

For kerf k, trims h/t, usable W = L - (h+k if h>0) - (t+k if t>0).
A count vector a fits iff sum((length_i+k)*a_i) <= W+k. This is precisely
sum(length_i*a_i)+k*(pieces-1) <= W. The last separation consumes
min(k, remaining); mandatory trim cuts are separate. The verifier walks actual
segments, checks contiguity, conservation, exact cuts, material, quantities,
stock consumption, max pieces and classification. No float tolerance relaxes a
primal constraint. A minimum remnant is a retention threshold, not a minimum
required leftover. rmin=0 retains none; scrap = total stock length - part length
only when no remnant is retained. Reusable-remnant maximization is negated in
internal minimization keys, never silently converted to minimization of remnant.

stock_count, material_cost, total_stock_length, scrap_length and reusable_remnant
are additive per bar. distinct_patterns counts unique (stock code, count vector),
not bar repetitions, row splitting or permutations of the same pieces. This
definition matches the original pattern/IP/Exact-Engine model. Different stock
identities remain distinct, including otherwise identical stock specifications.

Unsupported constraints (defects, grain direction, sequencing, machine/lot rules)
remain explicit UNSUPPORTED_CONSTRAINT. No adapter silently omits a supplied
hard constraint. Availability/trim failures are not repaired by changing inputs.

## Proof trust boundary

The six independent evidence layers are:

| Evidence | Meaning / authority |
|---|---|
| adapter status / solver_reported_levels | Statement about the adapter model; no cross-model proof authority |
| independently checked primal | A feasible cutting plan; all six values recomputed from geometry |
| raw solver bound / LP objective | Diagnostic, untrusted, excluded from certified gaps |
| checked relaxation / Farley / Bellman certificate | Exact independently replayable bound or infeasibility evidence |
| proven prefix | Exact first k canonical objectives established, with prior optimum fixations recorded |
| GLOBAL_OPTIMAL | All canonical objectives proven by checked independent certificates and a verified primal |

CP-SAT, HiGHS and the Exact Engine can truthfully report their own model optimal.
Their correctness still depends on the model and implementation/numerical solver
being trusted. This task does not implement external solver proof-log checking or
an arbitrary-size independently checked Exact-Engine search trace. Such a report
alone produces FEASIBLE_NOT_PROVEN, even if it is in fact correct. The regression
with seven 6 mm and seven 5 mm parts on 10 mm stock has a genuine Exact Engine
optimum (distinct_patterns=2, stock_count=14), but no available independent full
certificate; the Hub publishes it unproven. No fake certificate replaces the
solver engines or strengthens an interrupted feasible incumbent's status.

The checker in `optimization/certification.py` imports no solver, physical
generator, pattern enumerator or Exact Engine. Its final gate uses the separate
primal verifier. `execution_child.py` rechecks the full result before storage;
it checks objective flags, exact values, KPIs, bounds, guarantee and fixations.
Assertions are not a security boundary: checks remain active under python -O.

## Independently replayable certificate formats

- `necessary/v1`: a demanded piece fits no available compatible stock, or finite
  aggregate capacity of a demanded material is insufficient. These are exact
  necessary conditions; failure to find such a witness is not feasibility proof.
- `relaxation/v1`: exact-rational material/length/cost relaxations, max-pieces
  cardinality bound, material-count pattern bound and safe remnant upper bound.
  Normalized unconditional objective bounds are recomputed by the checker.
- `farley/v1`: integer nonnegative piece profits and a declared bound, bound to
  the exact canonical hash/objective. The checker recomputes every stock's
  bounded-knapsack profit upper bound, including all stock types with availability
  nonzero. For cost c_s, ratio=max(z_s/c_s), LB=ceil(sum(d_i*p_i)/ratio).
  Demand bounds and exact fractions are used; ignored cardinality/availability
  only enlarge the relaxation. A free stock with positive profit makes that bound
  vacuous. Floored fractional knapsack upper bounds are safe because integer
  profit is integral. Untrusted LP duals are only proposed profit vectors; raw LP
  objective values and pricing convergence never prove an optimum. Certificate
  pricing uses a deterministic 4096-node budget, retaining a safe upper bound on
  exhaustion, not an unbounded proof computation.
- `bellman/v1`: complete small-instance finite potential table. The producer
  independently enumerates demand-bounded count vectors with its own integer
  physics. States contain remaining exact demand, remaining finite stock and,
  for distinct_patterns, the used-pattern bitset. Every edge consumes a legal
  nonempty bar, strictly reducing demand. The checker regenerates ALL possible
  bars/edges; every reachable child must exist. A finite state's vector V must
  satisfy V <=lex bar_cost + V(child) for every feasible completion. Terminal
  demand has V=0. A None state is accepted only if all completions are impossible.
  Thus induction establishes the root as a lower bound on every full canonical
  objective vector. Equality to an independently feasible vector proves global
  optimality. Missing branches, changed objectives/hash, overstated potentials,
  fabricated infeasibility and boolean/floating values fail verification.

Bellman limits: 6 part types, 12 pieces, 512 patterns, 5000 states, 1 MiB proof;
bounded construction/check time. Exceeding a limit means no such certificate,
never infeasibility. Certificates contain private objective/price-dependent
information. The API returns full evidence only with cost:read; other roles get
only version, guarantee and prefix length. Opaque statuses are sanitized.

For objectives O1..On, a checked lexicographic potential proves a lower vector
under all original hard constraints. Equality through k proves precisely that
prefix; any disagreement stops prefix proof. Each record includes the exact
previous normalized optimum values in conditioned_on. An unconditional lower
bound may establish a later level only by equality after previous levels have
already been proven/fixed; it is explicitly labelled an unconditional relaxation
applied under that fixed prefix. It is not misrepresented as a stronger
conditional bound. No weighted objective, rounded fixation or unchecked solver
prefix is used. proven_by_s records a conservative time by which the checked
prefix exists; it does not invent separately instrumented earlier proof instants.

Offline audit (use securely stored private JSON; no keys are needed):

```sh
backend/.venv/bin/python backend/scripts/verify_optimization_certificate.py private-proof.json
```

The file has `{ "canonical": <snapshot>, "result": <stored result> }`. The CLI
prints only PASS/FAIL, never prices or the snapshot. Copy certificates across
processes through JSON and retain exact integers; JavaScript Number rendering of
very large values is not an exact proof checker.

## Adapter completeness and trust audit

| Adapter | Canonical equivalence / limitations |
|---|---|
| Exact Engine | DFS includes every feasible pattern containing a selected remaining piece; bar order can be permuted to such an order. Remaining demand + finite availability suffices for additive memo dominance; memo is disabled for distinct_patterns. Relaxation pruning is a lower bound; bounded time leaves unproven work. Reusable-remnant objective remains unsupported. No search completeness claim is independently promoted without a separate certificate. |
| CP-SAT | Nonempty optional bar variables, exact demand, positive padded piece weights, per-type availability, max pieces and valid verified-incumbent bar ceilings. Only count/cost/length objectives; <=800 bars and safe integer-domain guard. Each trusted optimum is fixed with integer Value(expr) equality. |
| HiGHS | Complete demand-bounded pattern set, exact demand and availability, integer repetitions; active pattern iff repetition>0; max remnant via negation. PatternLimit rejects completeness instead of using a truncated table. Total-domain coefficient guard; fixations recomputed exactly from the integer primal. Floating solver statuses remain trusted-model statements. |
| Column generation | Restricted master/rounding produces candidates only. LP may relax availability, integrality and exact demand; trimming is independently checked. It cannot omit registered hard constraints: max-pieces is incompatible. Bounds cover count/cost/length; scrap reduces to length only with no retained remnants. Restricted-IP optimality and column convergence alone are never global proofs. |

No changes were made to the Exact Engine's search/pruning/heuristic, mathematical
cutting rules, objective priority, worker fencing/leases, Clerk authentication,
organization roles, material history or financial edit policy. Exact Engine
changes only add explicit hard-constraint incompatibility. Solver-specific fixes
above address demonstrated representation, numeric or incomplete-model hazards.
The authorization suite's existing legacy-vector assertion is updated to require
unproven flags/no certified bounds while preserving financial redaction and the
original objective positions; no role/tenant denial test was removed or weakened.

## Independent oracle and adversarial tests

The test oracle takes RAW input, uses its own decimal-to-integer conversion,
assigns INDIVIDUAL pieces to physical bars, and exhausts stock choices and set
partitions. It calls no production canonicalizer, optimizer, pattern generator,
verifier, bounds or proof routine. All six objective totals are computed only at
completed assignments, without objective-bound pruning. This is a third
implementation, separate from generators and the certificate checker.

3072 deterministic instances include all 1956 nonempty permutations of the six
objectives, explicit boundary/tie families and an additional 1024 diverse
count/cost/length cases to give CP-SAT substantial compatible coverage. There are
1540 feasible and 1532 infeasible instances. All applicable adapters run in
separate real native processes; each case is also passed through the actual Hub
aggregation/checker used by run(). Process orchestration is additionally tested
by existing and new real spawned Hub/worker tests. The exhaustive matrix tests
the production aggregation function without starting 12,000 native interpreters.

An incompatible adapter is actually called and must return incompatible BEFORE
the test records an explicit SKIP. The final oracle matrix has 9426 PASS and 5934
explicit incompatibility SKIP cases. Adapter outcomes: Exact 651 optimal, 719
infeasible, 1702 incompatible; CP-SAT 504 optimal, 536 infeasible, 2032
incompatible; HiGHS 1540 optimal, 1532 infeasible; CG 419 feasible, 453 unknown,
2200 incompatible. CG is a heuristic/bound provider; its feasible vector may be
worse than the oracle, but an asserted optimum/infeasibility may never be false.
Hub vectors must match the oracle exactly for every feasible case, and every
Hub global/infeasible claim must have independently accepted evidence.

Adversarial coverage includes forged proof levels/statuses/objectives, invalid
primal geometry and metrics, contradictory optima, incomplete pattern IPs,
invalid/infinite/NaN duals, wrong Farley bounds, missing Bellman branches,
infeasibility without evidence, incorrect prefix fixations, large coefficients,
lazy large-multiplicity pricing, empty demand, cancellation/failure/timeouts,
financial projection and a real delayed solver surviving a fake proof claim.
The unchanged TASK 001/002 suites retain their concurrency/crash/network tests.

Reproduce all six backend suites against isolated development MongoDB:

```sh
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1 \
MATH_ORACLE_EVIDENCE_PATH=/tmp/math-oracle.json \
WORKER_EVIDENCE_PATH=/tmp/worker-measurements.json \
backend/.venv/bin/python -m pytest backend/tests/test_authorization.py \
  backend/tests/test_data_integrity.py backend/tests/test_optimization.py \
  backend/tests/test_worker_reliability.py backend/tests/test_mathematical_oracle.py \
  backend/tests/test_proof_adversarial.py -q --tb=short --junitxml=/tmp/task003.xml
```

Frontend: `CI=true yarn test --watchAll=false --runInBand`, then
`CI=true REACT_APP_BACKEND_URL=http://127.0.0.1:8000 yarn build`. Five negative/sign
regressions keep maximization bounds in physical order; solver reports and primal
checks are labelled separately in Turkish/English. No dependency changes.

## Benchmark comparison and limits

The exact baseline source was archived from dcd3516 into /tmp, with the same
new measurement driver selecting that source. Before/after runs use the ACTUAL
durable Worker, isolated fresh loopback MongoDB databases, same canonical hashes,
objectives, portfolio mode, solver budgets and process caps. No production data
or credentials enter the driver. All eight executions completed in one attempt,
without orphans or worker recovery; no crash was hidden as an optimum.

Full exact inputs, timings, worker/Hub/child/cgroup RSS and CPU are preserved in
`profiles/task003_worker_before.json` and `profiles/task003_worker_after.json`.
All values below are one measured local pair, not a universal speed claim.

| Workload / solver budget | Baseline Hub seconds | New Hub seconds | Baseline -> new primary UB/LB |
|---|---:|---:|---|
| Small count/scrap lex, 5 s | 0.3614 | 0.4832 | 3/3 -> 3/3 |
| Cost/remnant/pattern tie, 5 s | 0.4405 | 0.4473 | 100/100 -> 100/100 cents |
| Separate 1635-piece count stress, 10 s | 18.7206 | 11.2700 | 226/224 -> 226/224 |
| Separate 1635-piece count/scrap stress, 10 s | 20.6069 | 10.7863 | 226/224 -> 227/224 |

The small results now carry independent full proofs, established by Hub times
0.4832 / 0.4473 s. Their first independently feasible times were 0.0009 / 0.0006 s
(baseline 0.0003 / 0.0002 s). Baseline proof timings were solver-claim timings,
not independent proof measurements. Stress first feasible: 0.0040 -> 0.0051 s
and 0.0042 -> 0.0050 s; neither stress run has a full global proof. Count stress
gap remains 0.00885. Count/scrap stress gap worsens from 0.00885 to 0.013216:
the 227-bar time-limited incumbent is worse than the paired baseline's 226 bars.
This quality variation is disclosed; it is not a speed or optimality guarantee.

New stress execution RSS peaks were 524804096 / 234319872 bytes; worker RSS
56832000 / 57880576, Hub RSS 49016832 in both, child sums 476704768 / 186482688,
cgroup peaks 1379651584 / 1110962176 bytes. Sampled RSS may double-count shared
pages and miss short peaks; cgroup includes co-resident services. Native child
CPU totals were 37.214 / 10.783 s, versus 32.679 / 16.435 s before; the count
portfolio uses multiple CPU cores, so CPU time can exceed wall time. This is
not a per-core utilization trace or a hard whole-job memory-isolation claim.

## CI, rollout and residual risk

CI preserves immutable checkout/post-test source checks, read-only permissions,
Ubuntu 22.04 + digest-pinned MongoDB 8.0.34/kernel gate, isolated databases,
dependency pins and frontend production build. CPython remains exactly 3.11.17,
now supplied by the official supported Debian Bookworm Python image pinned at
`sha256:18d373e126e39c29c6d38e71e2f19ca66636568318fc95c7849c462b7f9d3d64`.
The explicit version check blocks a wrong interpreter. The test container runs
as the runner UID with a 5 GiB aggregate limit and four-CPU ceiling, mounts source
read-only, installs unchanged locked requirements into a disposable venv, and
shares ONLY the isolated MongoDB network namespace (server port 27018). MongoDB's
version/digest, standalone check, loopback publication and health checks remain
mandatory. This removes the failing setup-python runtime-download dependency;
it does not bypass backend verification or substitute an older interpreter.
All six backend modules are
mandatory. JUnit counts per module, actual oracle outcomes and Linux kernel are
published as notices/summary; JUnit/oracle/resource evidence and frontend test
JSON are retained seven days. No unsupported solver combination is hidden by
dropping its test. Final hosted completion requires both jobs green for the
actual pushed SHA; local results alone are not hosted success.

Hosted run [42402350776](https://github.com/MuhammedAcibalik/linearopt-studio/actions/runs/42402350776)
on 248f237 actually returned backend 10127 PASS, 5942 SKIP, one FAIL; frontend
was SUCCESS. All mathematical oracle/adversarial tests passed. The failing case
was test_real_worker_process_runs_existing_hub_and_independent_verifier at its
immediate organization-reservation assertion. It is preserved as a failed run,
not relabelled successful. A read-only manual prior-evidence job recovered its
original JUnit failure through GitHub check annotations without expanding this
environment's network allowlist. Normal verification jobs remain mandatory;
the optional diagnostic reader contains no tests and grants only actions:read.
Current JUnit reporting also identifies failed synthetic cases with session/key
redaction, rather than requiring signed blob downloads to identify a failure.
Diagnostic run [42468040201](https://github.com/MuhammedAcibalik/linearopt-studio/actions/runs/42468040201)
reported 10127 PASS, 5942 SKIP, one FAIL (KeyError: objective in the fixed-sleep
adversarial process test); frontend and prior-evidence succeeded. The two explicit
process-order branches replace that timing assumption, rather than rerunning
until an unsupported test expectation happens to pass.
Run [42468502355](https://github.com/MuhammedAcibalik/linearopt-studio/actions/runs/42468502355)
on b38f561 failed before backend tests: the pinned setup-python action received
HTTP 504. No backend test count is inferred for that run; the mandatory missing
JUnit check also failed as designed. Python/action pins and verification gates
were preserved for subsequent verification.
The same setup-stage HTTP 504 also occurred in run 42469070782 before tests.
Optional pip caching was removed from critical runtime setup, without changing
Python 3.11.17, dependency/action pins, test commands or verification gates.
A safe pre-setup runtime notice records whether the exact pinned interpreter is
already present. This reduces the cache-service dependency; the 504 is not
attributed to that service without supporting runner context. The manual reader
can also report bounded, credential/URL-redacted prerequisite log context.
Run 42469809818 still received setup-python HTTP 504 with pip cache disabled;
its runtime notice established that Python 3.11.17 was NOT preinstalled. The
official immutable-image path above was therefore exercised locally with all
six suites before pushing. No new environment network grants were requested.
Its first hosted image check verified Python 3.11.17, but run 42471190959 then
exited 125 while starting the test container, before JUnit existed. The launcher
now caps requested CPUs at the minimum of four, process affinity and actual
Docker-daemon CPU count, instead of assuming four CPUs on every runner. A
controlled local request for six CPUs on a five-CPU daemon reproduced Docker
exit 125. The current launcher emits its actual limits, and bootstrap stdout/
stderr is retained with bounded redacted annotation context; missing JUnit still
fails verification. No test is inferred to have passed after a bootstrap error.
Run 42471920610 executed all suites but reported one worker-concurrency failure
with the launcher's CPU notice at one. GNU nproc was honoring the job's
OMP_NUM_THREADS=1 instead of measuring hardware affinity independently. The
probe now clears OpenMP hints only for nproc, still caps by Docker-daemon CPU
count, and retains OMP_NUM_THREADS=1 in every solver process. A local controlled
probe reproduced nproc=1 with that variable and nproc=5 without it. Resource
scheduling and the two-worker test remain unchanged; no oversubscription or
nonblocking test waiver was introduced.

No database/index migration is required. New results carry Hub 0.2.0 and a
versioned certification receipt. Historical results retain their original data
and proof provenance in storage. Detail/list/project projections distinguish
legacy solver reports from current checked receipts and downgrade unsupported
proof labels without rewriting history. Platform ops counters describe raw
recorded historical statuses, not independently recertified optimum counts.
The storage/current-writer path is trusted: new receipts are admitted only after
the final exact check. A receipt marker is not a cryptographic signature against
an attacker who can modify the database or application binaries.
Audit historical results against their saved canonical snapshot
offline, and resubmit to obtain current guarantees. For legacy pending inputs
with duplicate upper constraints, review the original request and resubmit under
the corrected canonicalization rather than silently changing an immutable job's
snapshot. Do not downgrade to an older writer if independent proof labels are
required; maintenance/forward-fix is safer than reintroducing false claims.

Residual limits: the independent checker is audited/tested Python, not a formally
verified theorem prover; exhaustive test coverage is finite. Arbitrary-size
solver proof logs, conditional LP certificates and large search-tree certificates
are not implemented. Resource/time exhaustion leaves honest unproven/unknown
outcomes. The original physical model excludes defect zones, roll cutting and
machine sequencing. The larger stress incumbent can vary with native scheduling.

## Executed local verification and exact change map

The final six-suite command above, including the hosted-release regression,
returned **10137 passed, 5942 skipped, zero failed/errors in 100.33 s**, with ten
existing FastAPI lifecycle deprecations.
No test marked a false optimum/infeasibility as acceptable.

| Suite | PASS | SKIP |
|---|---:|---:|
| Authorization | 384 | 0 |
| Data integrity | 64 | 0 |
| Existing optimization | 77 | 8 |
| Worker reliability | 109 | 0 |
| Independent mathematical oracle | 9426 | 5934 |
| Adversarial proof/certificate/history | 77 | 0 |

The eight old skips are `objective outside adapter capability`; the 5934 new
skips follow actual incompatible adapter responses. Every one of the 3072
oracle instances is fully checked against Hub outcomes. Frontend: five tests
passed (0.849 s Jest), production build compiled successfully (12.83 s).
actionlint, shell syntax checks, diff checks and changed-file credential scans
passed. Local and hosted evidence are distinct; hosted results are attached to
the pushed revision in Actions notices, JUnit/JSON artifacts and the final report.
The nine focused tests (original real worker case, six controlled visibility
windows and two release-ack failures) also passed in 3.51 s. On environment
resume, the isolated test MongoDB had stopped; it was restarted and its 8.0.34
health checked before these successful runs. No application/user database was
used for the recovery tests.
The corrected adversarial module, including gated invalid-first and certified-
first real-process branches, separately returned 77 PASS in 4.86 s.
The actual CI container script then independently returned **10137 PASS, 5942
SKIP, zero FAIL/ERROR in 119.15 s** with the same exact Python version, locked
dependencies, read-only checkout, UID/resource limits and isolated MongoDB
network layout. This is local container evidence, not a hosted CI success claim.

| Changed file | Role |
|---|---|
| `backend/optimization/certification.py` | Independent exact proof producer/checker and final result gate |
| `backend/optimization/hub.py` | Separate solver reports/primal evidence; checked aggregation and safe early stopping |
| `backend/optimization/verifier.py` | Strict geometry, declared values and canonical pattern identity |
| `backend/optimization/physical.py` | Consistent count-vector identity; reject invalid counts |
| `backend/optimization/canonical.py` | Intersect repeated upper constraints |
| `backend/optimization/bounds.py` | Lazy bounded pricing, exact dual scaling and strict dimensions/kinds |
| `backend/optimization/adapter_cpsat.py` | Integer equality fixations and constraint capability |
| `backend/optimization/adapter_highs.py` | Integer fixations, total-domain guard, activation and empty-expression corrections |
| `backend/optimization/adapter_cg.py` | Hard-constraint capability, safe master status and empty-row handling |
| `backend/optimization/exact_engine.py` | Explicit hard-constraint incompatibility only |
| `backend/execution_child.py` | Verify the complete result guarantee before storage |
| `backend/presentation.py` | Protected proof receipts and truthful legacy/detail/list/project projections |
| `backend/scripts/verify_optimization_certificate.py` | Offline audit without private-data output |
| `backend/scripts/benchmark_certification.py` | Reproducible synthetic execution/worker measurement driver |
| `backend/scripts/ci_backend.sh` | Immutable exact-runtime container, read-only source and complete locked backend verification |
| `backend/tests/independent_cutting_oracle.py` | Independent piece-partition oracle and deterministic case generation |
| `backend/tests/mathematical_solver_process.py` | Credential-free isolated native adapter test processes |
| `backend/tests/test_mathematical_oracle.py` | Complete objective-sequence/oracle matrix and outcome evidence |
| `backend/tests/test_proof_adversarial.py` | False evidence, process, numerical, projection and history regressions |
| `backend/tests/test_authorization.py` | Legacy proof-flag expectation; financial protection retained |
| `backend/tests/test_worker_reliability.py` | Bounded durable admission-release observation, six controlled visibility races and two lost-release-ack recovery cases |
| `frontend/src/lib/proof.js` | Convert normalized maximization bounds to physical order |
| `frontend/src/lib/proof.test.js` | Five bound/sign/legacy regression cases |
| `frontend/src/pages/JobDetail.jsx` | Honest solver/primal labels and scaled physical bound presentation |
| `.github/workflows/verification.yml` | Mandatory six suites/frontend tests, per-module counts and artifacts |
| `docs/CANONICAL_OPTIMIZATION_MODEL.md` | Precise pattern identity, constraints and proof contract |
| `docs/SOLVER_PORTFOLIO_ARCHITECTURE.md` | Current solver guarantees/caps and independent trust boundary |
| `docs/KNOWN_LIMITATIONS.md` | Actual finite proof/solver/runtime limitations |
| `docs/TASK_003_MATHEMATICAL_AUDIT.md` | Mathematical audit, evidence, rollout and limits |
| `docs/profiles/task003_false_proof_before.json` | Executed baseline false-optimum counterexample |
| `docs/profiles/task003_worker_before.json` | Exact synthetic baseline worker measurements |
| `docs/profiles/task003_worker_after.json` | Matched candidate worker measurements |
