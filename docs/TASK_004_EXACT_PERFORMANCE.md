# TASK 004 — exact optimization performance and evidence

Baseline: `5d2269b7d13285665697146e83a5cdf550d8c7a4`, development branch
`dev/phase-1-1-hardening`. Synthetic inputs only; no production deployment,
customer data, account access, schema migration or change to cutting semantics.

## Source findings and algorithms

- The original multiplicity constructor chose bar utilization ahead of the
  canonical objective order. It is retained as a fast first proposal. A bounded
  deterministic multi-start best-fit procedure now proposes alternatives using
  capacity, short-stock and cost-density choices. Failed finite-stock attempts
  leave the incumbent intact. Sparse-bar evacuation rolls back unless the ENTIRE
  exact canonical lexicographic vector improves. This is a heuristic, never a
  dominance rule or infeasibility proof. The Hub independently verifies geometry
  and all objective totals before sharing any improved plan with solver children.
- Exact Engine repeatedly rebuilt material groups and Fractions at every search
  node and recomputed identical pattern coefficients. Material structure/ratios
  are compiled once; residual bounds and coefficients use bounded per-invocation
  caches (8192 / 4096 entries). Demand and finite stock identities stay in the
  dominance state. Memo remains disabled for distinct-pattern objectives.
- For capacity C, pieces with `(k+1)*weight > C` occur at most k times per bar.
  Their multiplicity divided by k, rounded up, is a valid bar-count bound.
  Taking a maximum over k=1..8, volume and maximum-pieces bounds is safe. These
  bounds are separately implemented in the independent certificate checker.
  Remaining finite-stock capacity below remaining padded weight is another
  necessary condition; it never implies feasibility. No new symmetry rule drops
  stock identities, finite availability, pattern identities or lexicographic ties.
- Pricing previously spent substantial Python time in fractional-knapsack
  branch-and-bound. Weight-proportional profits now admit exact bounded subset
  sum using gcd-scaled bitsets and immutable binary-group traceback. General
  integer profits use bounded-knapsack DP with monotone queues per residue and
  separate choice layers. A small branch-and-bound probe avoids unnecessary DP
  on easy instances. Work/storage gates apply before allocation; oversized
  pricing retains the safe exact-rational fractional upper-bound fallback.
  General DP is capped at 500,000 cells of work; proportional bitset history at
  32 million bits. An initial 2-million-cell DP gate caused a measured 200-type
  certification slowdown, so that intermediate setting was rejected.
- CG rebuilt a HiGHS model and its Python expressions in every iteration.
  It now appends sparse columns to one LP, retains the simplex basis, eliminates
  duplicate columns with a set and reuses the pool across objective proposals.
  Homogeneous unit columns and verified incumbent columns improve initialization
  and residual recovery. Returned candidates are compared on the full canonical
  vector, rather than only the first price kind. Restricted master optimality,
  convergence and LP values still confer no integer proof authority.
- A real profiled baseline CG run raised `IndexError` when the deadline followed
  column addition but preceded the next LP solve: x described fewer columns than
  the pool. New columns receive zero primal values until solved. The retained
  old primal is feasible for that relaxed master; it is not relabelled optimal.
  LP and integer recovery phases now share explicit wall deadlines.
- The Hub limits simultaneous live solver processes by actual CPU capacity and a
  four-process ceiling, queues later waves under one deadline, passes only checked
  incumbents to later waves and cleans up in `finally`. CP-SAT uses one native
  worker, consistent with the other adapters. Linux parent-death handling,
  worker admission/leases/fencing, caps, bounded queues and final verification
  are retained. Resource reservations remain conservative for all possible
  children; very small workers may defer a full requested portfolio.
- Adaptive pattern probing and complete HiGHS enumeration have explicit time
  limits. An incomplete pattern table is rejected, never solved as complete.

## Proof compatibility and trust

New results use certifier 1.1 and new `relaxation/v2` / `farley/v2` artifacts.
V2 purchase relaxations respect finite availability by filling fractional stock
capacity in exact cost/length-density order. Ignoring integrality and packing
enlarges the feasible set, so these are lower bounds. V1 relaxation and Farley
artifacts remain replayable with their original algorithms; historical records
are not rewritten. Public receipt recognition accepts both versions, preserving
the existing financial projection policy.

Only previously independently checked Farley computations may be reused, in a
32-entry LRU keyed by the validated full snapshot hash, proof format, objective
and strict integer profits. No solver status, proposed value or mutable proof is
cached as authority. Every hit still validates the snapshot and claimed value;
bool/float aliases, altered geometry, a new hash and forged bounds are tested.

The checker imports no solver, primal generator or Exact Engine. Exact integer
arithmetic, snapshot/hash checks, independent primal checking, all-prefix proof
requirements and bounded Bellman limits remain mandatory. Solver statuses,
incomplete search, failed repairs and unverified numerical duals cannot produce
GLOBAL_OPTIMAL or PROVEN_INFEASIBLE.

## Reproduction and controls

Use the locked backend environment and standalone development MongoDB 8.0.34 on
loopback port 27018. The driver creates and drops ONLY fresh UUID-scoped
`linearopt_authz_test_benchmark_` databases. Every case traverses the real durable
Worker, supervised credential-free execution and spawned solver processes.

```sh
mkdir -p /tmp/linearopt-task004-baseline
git archive 5d2269b7d13285665697146e83a5cdf550d8c7a4 backend | tar -x -C /tmp/linearopt-task004-baseline
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1
LINEAROPT_BENCHMARK_BACKEND=/tmp/linearopt-task004-baseline/backend \
  backend/.venv/bin/python backend/scripts/benchmark_industrial.py \
  --repeat 3 --label 5d2269b7 --output /tmp/industrial-before.json
backend/.venv/bin/python backend/scripts/benchmark_industrial.py \
  --repeat 3 --label candidate --output /tmp/industrial-after.json
backend/.venv/bin/python backend/scripts/compare_industrial.py \
  /tmp/industrial-before.json /tmp/industrial-after.json --output /tmp/comparison.md
```

Run sequentially without competing tests/builds. The comparison refuses different
hashes, full canonical inputs, objective orders, budgets, selected solver
portfolios, CPU/memory limits, affinity or native thread controls. The fixed
comparison requests compatible Exact/CG/HiGHS adapters, all single-threaded in
both revisions; CP-SAT's changed thread count therefore cannot confound it.
CP-SAT remains covered by the complete mandatory independent oracle suite.

Fourteen fixtures span 3–2199 pieces plus the 5199-piece repetitive workload,
10–200 industrial part types, mixed materials, finite/unlimited supply, prices,
trims, kerf, remnant thresholds, infeasibility and adversarial exact pairs.
The two original 1635-piece hashes/inputs/objective orders are unchanged.
Raw JSON includes every hash, dimension, budget, portfolio, verified vector,
bound/gap, proof level, attempt, timing, RSS/cgroup measurement and repetition.
Median, nearest-rank p95 and population variance are descriptive; with n=3 the
p95 is simply the maximum, not a precise tail estimate.

## Verification and CI

The existing six suites remain mandatory, with a seventh performance-algorithm
correctness suite. No oracle case, objective sequence, failure injection or
incompatibility test is removed. Frontend proof tests and production build,
immutable checkout, read-only permissions, kernel/Mongo/Python pins, isolated DBs,
source-after-test checks, mandatory JUnit counts and artifacts remain in place.

Manual `verification.yml` input `performance=true` runs a separate three-repeat
performance lane AFTER correctness, using at most two compatible solvers for the
hosted 2-CPU / 5-GiB container. Its JSON is uploaded with backend artifacts. It
is descriptive performance evidence, not a waiver or substitute for correctness.
Compare hosted performance only against an identical hosted limited-portfolio
baseline, never directly against the local full portfolio.

## Measurement limits

Time to best is the Hub's observation after independent validation, not an
unobservable internal solver discovery time. Baseline best-time lies between its
first feasible and final Hub times. Initial baseline bounds existed by presolve;
the new explicit bound timestamp is more precise. Per-level proof times are
verified-by times. A primary gap of zero does not prove later lexicographic levels.

Worker RSS includes a point sample and a separate driver-sampled peak; Hub,
children and execution peaks are sampled and may miss short peaks/double-count
shared pages. Cgroup usage includes co-resident services and cache. Native CPU
totals include only returned child rusage; errored/crashed/killed children can
have missing CPU accounting. Queue/DB/startup/final-boundary overhead is distinct from reported
Hub solver/verification/cleanup timing but must not be called pure solver time.
These measurements are not hard whole-job memory isolation or universal speed
guarantees. Large remaining gaps and unsupported independent proofs are reported
as unproven, without inventing an optimality claim.


## Executed profiles and repeated outcomes

Committed raw evidence: [before](profiles/task004_worker_before.json),
[after](profiles/task004_worker_after.json),
[full tables](profiles/task004_comparison.md), and
[source checksums](profiles/task004_source_provenance.json).
The fixed algorithm implementation is commit `4b55e704f68add0b5a336a1c3c0ca11aa5b60f80`.
The final documentation/measurement commit adds one adversarial fixture and
report formatting without changing those algorithm files. The original 39
observations and the three separately executed decreasing-fit observations are
aggregated with source-file checksums; no measured record or historical TASK 003
measurement was changed. There are **42 before + 42 after real Worker executions**,
all COMPLETED, one attempt each, zero retries/orphans. Local controls: Linux
6.18.57, Python 3.11.17, four effective CPU cores (five affinity CPUs), 32 GiB
cgroup limit, same process topology and single-threaded Exact/HiGHS/CG portfolio.

cProfile uses the same synthetic stress hash and 3 s component budget, separately
from uninstrumented Worker measurements:

| Profile | Baseline | Candidate |
|---|---:|---:|
| Exact search nodes | 81,408 | 134,849 |
| Exact bound_key cumulative s | 1.019 | 0.330 |
| Exact total profiled s | 3.008 | 3.003 |
| CG outcome | IndexError after 0.900 s | verified feasible after 2.433 s |
| New CG LP iterations / columns | — | 8 / 181 |

This is instrumented throughput evidence, not a universal speedup. The final
CG profile still spends 1.952 s of 2.433 s in pricing (1.714 s in ten DP calls):
pricing remains the dominant bottleneck on this workload. Baseline Fraction-based
pricing consumed 0.756 s of its prematurely failed 0.900 s execution. A faster
failed run is not credited as an optimization improvement. Exact search is now
dominated by DFS/branch generation; the profile does not establish global proof.

| Case | Verified vector before → after | Median Hub s before → after | Independent primary LB/UB after |
|---|---|---|---|
| 1635 count | [226] → [226] | 11.0175 → 10.8399 | 225 / 226 |
| 1635 count/scrap | [227, 2266500] → [226, 1166500..1266500] | 10.8345 → 11.1471 | 224..225 / 226 |
| 10-type medium | [15, 208300] → [15, 108300] | 5.0414 → 4.6514 | 15 / 15; scrap unproven |
| Finite-price supply | [39800, 35] → [36000, 36] | 4.7646 → 4.9214 | 35312..35329 / 36000 cents |
| Equal-price/remnant | [76000, 462000] → [74000, 222900] | 0.8352 → 0.5209 | 73067 / 74000 cents |
| Repetitive 5199 pieces | [714, 9496800] → [704, 3246800] | 4.7715 → 4.6546 | 704 / 704; scrap unproven |
| 200 types / 2199 pieces | [356, 3185400] → [356, 3185400] | 4.9616 → 4.8098 | 353 / 356 |
| Tight finite supply | [17, 658300] → [17, 658300] | 4.5640 → 4.4772 | 17 / 17; scrap unproven |

All lengths in these vectors are 0.01 mm; costs are cents. Remnant is maximized
only AFTER cost. Thus the lower remnant in the equal-price case and the higher
bar count in the finite-price case do not sacrifice an earlier objective: their
PRIMARY cost improved. No paired final objective vector worsened. This does not
promise that all future time-limited native runs will preserve every incumbent.

The original 226-versus-227 discrepancy was reproduced before edits, including
in the [initial all-compatible stress observations](profiles/task004_initial_stress_before.json).
In the fixed matched comparison the count/scrap incumbent is 226 in ALL three
new repetitions, versus 227 in all three baseline repetitions. Its primary gap
improves from 1.3216% to 0.4425% in two repetitions and 0.8850% in one; the count
case has 0.4425% in all three. Neither stress problem is globally proven.
The medium/tight/repetitive cases prove only their first level. Two additional
workload classes now have independently proven primary optima (tight stock=17,
repetitive stock=704); the number of complete globally proved workload classes
has not increased. The necessary-infeasibility case is independently rejected.

The new 300-piece decreasing-fit trap has optimum [90,0] in every old/new run;
51+27 strands capacity while 51+26+23 and 27+27+23+23 fill bars exactly. This
checks genuine decreasing-fit weakness rather than assuming every heuristic is
optimal. Its median Hub time slightly increases 0.5595 → 0.5940 s; adversarial
pairs similarly increase 0.4377 → 0.4659 s. Cost and mixed-family cases are also
slightly slower despite better vectors. These are disclosed regressions in wall
time, not hidden behind an average speed percentage.

Resource example (maximum across three repetitions): stress count/scrap Worker
sampled RSS 64.6 → 63.7 MiB, Hub 46.9 → 48.2 MiB, solver-child sum 182.1 → 184.0
MiB, total execution 227.8 → 230.1 MiB. Cgroup 5915.8 → 5916.7 MiB includes
cache/co-resident services and is not private solver memory. 200-type execution
peak increases 257.8 → 264.9 MiB. There is **no general RAM reduction claim**.
Returned native CPU median in count/scrap increases 10.830 → 18.785 s; baseline
CG errors lack rusage, so these totals do not measure all baseline CPU work.
CPU accounting and several memory/timing values worsen; useful extra valid
solver/proof work is distinct from lower total resource consumption. The raw
files retain per-child CPU, worker/driver CPU, startup/queue samples, verification,
Hub/worker cleanup, best-incumbent observation times and per-level proof times.
Baseline best-incumbent and detailed verification times are uninstrumented and
are reported as intervals/unknown, never fabricated. Startup is observed by the
first event (including polling delay), not an exact interpreter-start timestamp.

The rejected intermediate 200-type experiment had Hub times 10.9357 / 10.5554 s
with certification 4.3555 / 4.1313 s and final recheck 2.1340 / 2.0164 s. The final
bounded-pricing/cache design gives median Hub 4.8098 s, certifier 0.3292 s and
final recheck 0.0116 s on the paired final measurements. No solver-produced
value is admitted by that cache; its mutation and version-binding tests pass.

## Actual correctness results

```sh
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1 \
MATH_ORACLE_EVIDENCE_PATH=/tmp/task004-oracle.json WORKER_EVIDENCE_PATH=/tmp/task004-worker.json \
backend/.venv/bin/python -m pytest backend/tests/test_authorization.py \
  backend/tests/test_data_integrity.py backend/tests/test_optimization.py \
  backend/tests/test_worker_reliability.py backend/tests/test_mathematical_oracle.py \
  backend/tests/test_proof_adversarial.py backend/tests/test_performance_algorithms.py \
  -q --tb=short --junitxml=/tmp/task004.xml
```

The executed local full run returned **10543 PASS, 5942 SKIP, 0 FAIL/ERROR in
108.17 s**. Seven later-added cache mutation/reuse tests were then included in
`pytest backend/tests/test_performance_algorithms.py -q --tb=short`: **413 PASS
in 1.73 s**. These overlapping local results are not added together.

The actual hosted core run on 4b55e704 is
[42475918953](https://github.com/MuhammedAcibalik/linearopt-studio/actions/runs/42475918953):
backend **10550 PASS / 5942 SKIP / 0 FAIL / 0 ERROR**, frontend SUCCESS, five frontend
proof tests PASS, production build SUCCESS. The diagnostic prior-evidence job
is skipped because it contains no tests and no prior-run input was requested.
Actual kernel 6.8.0-1070-azure, Python 3.11.17, backend container 5 GiB / 2 CPUs.

| Mandatory hosted suite | PASS | SKIP |
|---|---:|---:|
| Authorization | 384 | 0 |
| Data integrity | 64 | 0 |
| Existing optimization | 77 | 8 |
| Worker reliability | 109 | 0 |
| Independent mathematical oracle | 9426 | 5934 |
| Adversarial proof | 77 | 0 |
| Performance-algorithm correctness | 413 | 0 |

The 3072 raw-input oracle instances and all 1956 objective sequences remain
covered, with 1540 feasible / 1532 infeasible inputs. All incompatible adapters
are actually called before explicit skips. Native CG now produces 422 feasible /
450 unknown compatible outcomes; Exact/CP-SAT/HiGHS outcomes are unchanged.
New tests independently exhaust bounded-knapsack products (including traceback),
check multistart validity/full-priority comparisons and strengthened relaxations
against individual-piece assignments, reject changed cached proofs/snapshots,
exercise huge multiplicities and allocation gates, check legacy v1 replay,
force the append/deadline LP race, reject incomplete enumeration, and run real
resource-limited Hub cancellation. All previous worker fault tests remain.

Local frontend commands actually executed:
`CI=true yarn test --watchAll=false --runInBand --json` (5 PASS, 0.844 s Jest),
`CI=true REACT_APP_BACKEND_URL=http://127.0.0.1:8000 yarn build` (SUCCESS, 19.10 s).
`actionlint`, shell syntax, Python compilation, diff checks and changed-file
credential scans also passed. Ten existing FastAPI lifecycle deprecations remain.

## Operational limits and rollback

No production rollout was performed. No DB migration or historical-result rewrite
is needed. On any future approved rollout, ship checker/receipt support together
with the new writer, preserve immutable inputs/results, and run the mandatory
tests before enabling workers. An old v1-only binary cannot replay v2 receipts;
its conservative presentation downgrades unknown receipts rather than proving
them. Prefer a forward fix or retain the v2 reader during rollback; do not rewrite
old proof labels or permit an older unchecked writer to regain proof authority.

Large arbitrary-size solver search logs, conditional LP certificates, a complete
branch-and-price implementation and live incumbent broadcast to already-running
children remain unavailable. Later waves receive verified incumbents; active
native solvers are not restarted to chase them. Certification remains an audited
Python checker, not a formally verified theorem prover. Finite oracle coverage
and these synthetic workloads do not prove universal behavior. Full objective
proofs, resource savings and fixed-time optimality on all industrial inputs are
not claimed.


The optional hosted performance run on the same algorithm commit,
[42476480465](https://github.com/MuhammedAcibalik/linearopt-studio/actions/runs/42476480465),
also completed backend/frontend SUCCESS. Its seven correctness suites again
returned **10550 PASS / 5942 SKIP / 0 FAIL/ERROR**. The runner notice confirms
**39 completed Worker runs / 13 cases / zero retries / zero orphans** in the
limited portfolio. This was the pre-extra-fixture 4b55e704 driver; the final local
portfolio additionally includes the independently measured decreasing-fit case.
No cross-hardware speed comparison is inferred. JUnit, logs, oracle/resource
JSON, frontend test JSON and the hosted performance JSON are retained in the
GitHub artifacts; safe metadata/digests and exact notices are saved in
[hosted evidence](profiles/task004_hosted_core_evidence.json). Artifacts expire
after seven days; committed synthetic performance evidence remains available.

## Exact change map

| File | Purpose |
|---|---|
| `.github/workflows/verification.yml` | Mandatory seventh correctness suite, optional performance lane and retained artifacts |
| `backend/optimization/adapter_cg.py` | Incremental LP/basis, pool reuse, deadline dimension fix and exact candidate priority |
| `backend/optimization/adapter_cpsat.py` | One native solver worker within measured resource budget |
| `backend/optimization/adapter_highs.py` | Reject incomplete/time-limited enumeration |
| `backend/optimization/bounds.py` | Bounded hybrid exact knapsack pricing and legacy replay switch |
| `backend/optimization/certification.py` | Independent v2 bounds and mutation-safe checked-bound cache; v1 compatibility |
| `backend/optimization/exact_engine.py` | Compiled/cached bounds and coefficients, safe finite capacity/cardinality pruning and deadlines |
| `backend/optimization/hub.py` | Verified primal improvements, resource-limited waves, cleanup and separate measurements |
| `backend/optimization/patterns.py` | Explicit enumeration deadline with incomplete-table rejection |
| `backend/optimization/primal.py` | Deterministic best-fit, exact-priority multistart and reversible evacuation |
| `backend/presentation.py` | Recognize checked v1/v2 receipts under the existing cost projection |
| `backend/scripts/benchmark_industrial.py` | Reproducible profiling/comparison/Worker drivers or mandatory CI invocation |
| `backend/scripts/ci_backend.sh` | Reproducible profiling/comparison/Worker drivers or mandatory CI invocation |
| `backend/scripts/compare_industrial.py` | Reproducible profiling/comparison/Worker drivers or mandatory CI invocation |
| `backend/scripts/profile_industrial.py` | Reproducible profiling/comparison/Worker drivers or mandatory CI invocation |
| `backend/tests/test_performance_algorithms.py` | 413 exhaustive/oracle, cache mutation, deadline and real-process regression tests |
| `docs/CANONICAL_OPTIMIZATION_MODEL.md` | Physical/proof contract, algorithm rationale, evidence or residual limits |
| `docs/KNOWN_LIMITATIONS.md` | Physical/proof contract, algorithm rationale, evidence or residual limits |
| `docs/SOLVER_PORTFOLIO_ARCHITECTURE.md` | Physical/proof contract, algorithm rationale, evidence or residual limits |
| `docs/TASK_004_EXACT_PERFORMANCE.md` | Physical/proof contract, algorithm rationale, evidence or residual limits |
| `docs/profiles/task004_comparison.md` | Executed synthetic measurements, control/provenance checks, profiles or hosted evidence |
| `docs/profiles/task004_hosted_core_evidence.json` | Executed synthetic measurements, control/provenance checks, profiles or hosted evidence |
| `docs/profiles/task004_initial_stress_before.json` | Executed synthetic measurements, control/provenance checks, profiles or hosted evidence |
| `docs/profiles/task004_profile_cg_after.json` | Executed synthetic measurements, control/provenance checks, profiles or hosted evidence |
| `docs/profiles/task004_profile_cg_before.json` | Executed synthetic measurements, control/provenance checks, profiles or hosted evidence |
| `docs/profiles/task004_profile_exact_after.json` | Executed synthetic measurements, control/provenance checks, profiles or hosted evidence |
| `docs/profiles/task004_profile_exact_before.json` | Executed synthetic measurements, control/provenance checks, profiles or hosted evidence |
| `docs/profiles/task004_source_provenance.json` | Executed synthetic measurements, control/provenance checks, profiles or hosted evidence |
| `docs/profiles/task004_worker_after.json` | Executed synthetic measurements, control/provenance checks, profiles or hosted evidence |
| `docs/profiles/task004_worker_before.json` | Executed synthetic measurements, control/provenance checks, profiles or hosted evidence |
