# TASK 006D — Conditional Lexicographic Certification, Exact Pricing, Adaptive CG

**Status:** engineering design / implementation contract; not a claim of implementation or passing CI.  
**Base:** c75295f691e9e02b2dcb9d5f4ff7de7cbbeed614 (TASK 006C)  
**Branch:** feat/task-006d-conditional-lex  
**Invariant:** no unverified physical plan, unverified mathematical proof, or optimistic solver status is ever published as GLOBAL_OPTIMAL.

## 0. Grounding and exact baseline

Source examination (006C):
- backend/optimization/certification.py: certify() evaluates relaxation/v2, farley/v1–v3, Bellman/v1; evaluate_certificates() proves a consecutive prefix by equality of independently rechecked lower bounds with independently verified primal objective values. There is no general purpose conditional prefix certificate for industrial-sized problems. Small Bellman/v1 is already lexicographic.
- backend/optimization/bounds.py: separated Farley/v3 applies exact/rational material-wise fractional-cover lower bounds with limited stock supplies; knapsack pricing may return an upper bound with exact=False. Never treat that upper bound as an attained pattern.
- backend/optimization/adapter_cg.py: incremental HiGHS restricted LP (one simplex basis), cost-wise iterations, heuristic IP and repair, equivalence grouping for additive objectives. _price() currently returns z (possible safe upper bound) and a (incumbent pattern); the comparison in _cg uses z, so a non-improving column may be appended.
- backend/optimization/verifier.py and canonical model: exact 0.01mm units, integer cents; exact demand, material, kerf/trims, remnant classes, finite stock; lexicographic normalized keys; no overproduction.
- Existing 006C measurements: finite 600x100k/5s LB=UB=49760 stock bars but cost not proven; 600x100k/120s baseline/candidate verified UB=37051/35147 and LB=34941 (0.59% candidate primary gap). Repeated 300x50k/30s candidate regression. CPU and RSS increased in heavy CG. No claim that 006C is ready for production.

## 1. Immutable constraints

1. Canonical/physical semantics, public API field meanings, user-facing proof labels and numerical precision MUST NOT silently change.
2. Proof checker must be logically independent of HiGHS/OR-Tools/Exact/CG and candidate generators. It may use minimal, vetted exact combinatorial pricing primitives and canonical snapshot validation; neither solver reports nor untrusted LP 'optimal' status are proof authority.
3. Every published GLOBAL_OPTIMAL proves the **entire** configured lexicographic sequence, not merely the primary value. A consecutive prefix of proven levels may be reported with FEASIBLE_NOT_PROVEN for remaining levels. Never skip an unproven level.
4. Old farley/v1,v2,v3, relaxation/v1,v2, Bellman/v1 proofs remain replayable under their pinned exact versions. New capabilities use explicitly versioned certificates. Immutable historical receipts are not migrated or modified.
5. Finite availability, exact material compatibility, max-pieces-per-pattern, zero-cost stock, rmin>0, identical widths/different codes, zero/huge multiplicities, integer overflow/resource exhaustion, cancellation and invalid proofs have fail-closed behavior.
6. No mutable global proof state may authorize the result of a different canonical snapshot/versions/conditions; caches are bounded and contain only fully verified entries keyed by all proof inputs.
7. Frontend/tenant privacy: financial objective values, duals, patterns, bound witnesses and any sensitive information stay subject to current authorization/field redaction; don't leak through logs, trace, metrics, errors, downloadable evidence or CSV.
8. Existing full test and hosted CI gates are mandatory. Staging cgroup-v2, real Clerk, full hard soak, external alert routing and backup/KMS remain separate mandatory release gates.

## 2. Core new proof family: conditional/pattern-dual/v1

### 2.1 Formal statement

For a canonical problem, index original demanded part types by i, physical stock types by s, all legal nonempty patterns by a in P_s, and integer nonnegative usage by x_{s,a}. For stock s, sum_{a in P_s} x_{s,a} <= availability_s if supply is finite. Exact demand: sum_{s,a} a_i x_{s,a}=d_i.

For every **additive** objective level j (e.g. normalized stock count, material cost, total stock length, exact pattern-derived scrap, negated reusable remnant), let t_j(s,a) be its exact per-bar normalized integer contribution. The target level is q. All previously established optimal levels j<q have exact totals K_j. The checker accepts:
- a signed rational coefficient y_i for each exact-demand row;
- a signed rational multiplier beta_j for each already proven additive preceding level;
- for each finite-stock type s, a nonnegative rational gamma_s (infinite supply requires gamma_s=0);
- an exact, independently recomputed **upper bound** U_s on
  max_{a in P_s} [sum_i y_i a_i + sum_{j<q} beta_j t_j(s,a) - t_q(s,a)]
  using only legal physical patterns. An exact upper bound is sufficient; an unattained upper bound is safe.
- all s must satisfy U_s <= gamma_s. Zero-availability types can be omitted but must be handled consistently.

Then for every feasible integer cutting plan whose preceding additive optimum totals are K_j:

    normalized_objective_q >=
      sum_i y_i*d_i + sum_{j<q} beta_j*K_j
      - sum_{s finite} gamma_s*availability_s.

The checker returns the ceiling of the exact rational RHS because the normalized target is integral.

Proof: per-bar inequality t_q(s,a) + gamma_s >= y·a + beta·t_prev(s,a); multiply by x, sum demand equalities and fixed additive preceding targets; bound sum gamma_s * usage_s <= sum gamma_s * availability_s. This never relies on a candidate LP basis, external solver optimality or an incomplete enumerated column pool.

For a primary target, the preceding-level set is empty; thus this general family may also provide an unconditional bound. For an additive target following a proven primary stock count K, beta_stock_count may be any signed rational: this is the critical conditional lever unavailable in v3. For multiple preceding additive targets, include all established equalities.

**Eligibility restrictions:** All preceding levels used as equalities MUST be independently proven, and must be additive under canonical semantics. Nonadditive distinct_patterns cannot be represented as a per-bar sum, since multiplicities share distinct pattern identity; if it appears before q, DO NOT assert this proof family applies. Use the existing exact Bellman path or an independently designed and proven nonadditive method. A target of distinct_patterns is also excluded from this v1 proof family. For reusable_remnant maximize objective, t_q is **negative** reusable-remnant length, not the published positive value. All coefficient and numerical handling must be exact. For scrap and reusable-remnant with rmin>0, pricing must respect genuine physical segmentation and retained/remnant thresholds; a width-only pricing oracle is insufficient to establish equality or a sound bound unless its relaxation is proved safe and verified.

### 2.2 Simplified practical specialization: count-fixed cost proof

If primary stock count K is already independently proven, target material_cost, choose y_i >= 0, alpha >=0 and beta any rational. Let z_s be an **independently certified upper bound** on max legal per-bar profit sum_i y_i a_i. For every stock s with finite availability A_s choose gamma_s >=0 such that

    cost_s + gamma_s >= alpha*z_s + beta.

Unlimited stock requires gamma_s=0. This implies the weaker but safe bound

    total_cost >= ceil(alpha*sum_i y_i*d_i + beta*K - sum_s gamma_s*A_s).

This specialization is optional; in the generic formulation set y'_i=alpha*y_i and beta_count=beta. A safe overly large upper bound z_s weakens proof but never invalidates it. Zero-cost stock is supported via gamma/beta rather than a division by cost. LP/MIP can **propose** rational multiplier candidates, but the checker independently reconstructs validity.

### 2.3 Trust boundary and certificate shape

New format "conditional/pattern-dual/v1" with at minimum:
- canonical_hash, canonical/policy/checker versions and target_level_index/target_objective;
- immutable *ordered* previously proven prefix (objective name + normalized integer optimum value), with no holes;
- rational coefficients encoded canonical signed numerator and strictly positive denominator (no floats, NaNs or -0);
- y_i in canonical part order, beta_j for permitted preceding additive levels, gamma_s in canonical stock order;
- optional proposer's pattern/pricing hints for diagnostics ONLY, never proof authority;
- checker-derived U_s, exact lower bound and proof conditions must be recomputed, not accepted on trust;
- bounded input sizes, rational bit lengths, certificate bytes, per-material work, node counts, per-result checking wall time, no unbounded exceptions.
- explicit fail-closed outcomes: INVALID_CERTIFICATE, UNSUPPORTED_CONDITIONAL_OBJECTIVE, PRICING_BUDGET_EXHAUSTED/UNCERTIFIED, PREFIX_NOT_PROVEN, CANONICAL_MISMATCH. Uncertified candidate cannot downgrade valid incumbent or block feasible output.

Do not derive a witness price from an optimistic upper bound as if it were realized. Pricing checker must return a certified max upper bound for all legal patterns, or reject the certificate. Branch-and-bound may return a safe conservative (rational) upper bound on unfinished subtrees; never return best explored feasible value as an upper bound when search is incomplete. Capture exact source of every bound.

### 2.4 Prefix evaluator sequence

1. Independently re-verify the selected plan; normalize objective_key values, including negative maximization.
2. Recompute/replay existing certificates without changing semantics; infer largest consecutively proven prefix.
3. For each next target q, accept only a conditional certificate explicitly bound to the *already proven* prefix; recompute it independently, check all resources and constraints, then compare its integer lower bound to verified primal key[q].
4. If equal, increment prefix; otherwise retain best bound, stop proving subsequent levels. Any invalid certificate is rejected without declaring optimality.
5. Report bounds per level explicitly with proof format, conditional dependency and checks. Do not conflate an unconditional bound with a conditional one. Keep the legacy public primary lower/upper fields unchanged.
6. Re-run verify_result entirely from immutable proof evidence and physical plan; never trust producer-written levels_proven, cached "checked" booleans or reported keys.
7. Verify zero-target/zero-cost edge cases; if an unsafe/unsupported special case appears, preserve FEASIBLE_NOT_PROVEN.

### 2.5 Material separation and exact resource considerations

Because demand/material partitions are independent but the preceding total stock count K may be global, do not claim each material's stock count K_m unless independently fixed. The general dual carries a *single global beta* for the global count equality; summing verified per-material inequalities is sound. Per-material independent knapsack oracles and finite-stock gamma terms can make pricing tractable. When stronger material-wise count allocations are suggested, they are not fixed equalities unless separately proven.

Potential performance techniques: exact integer scaling/gcd normalization; interval-safe rational bounds; cardinality-aware DP, bitset when guaranteed profit-proportional, conservative fractional knapsack UB; per-stock capacity/material memoization; dominance pruning only under proven physical equivalence; exact independent 3rd oracle on small datasets. Any work cap must fail closed and preserve a verified feasible plan.

## 3. Conditional cost, stock length, scrap and reusable-remnant stages

Stage A: q=material_cost and fixed independently proved stock_count K. Include zero cost, finite availability, multiple materials, prices that reverse stock-length preferences, equal/unequal stock lengths. Prove at least one industrial fixture's SECOND level; otherwise report conditional lower bound improvement and an explicitly open gap, not a fabricated proof.

Stage B: q=total_stock_length after an independently proven additive prefix. Exact per-stock length contribution. Extend same certificate checker, no new proof authority in the solver.

Stage C: q=scrap_length / negated reusable_remnant. Price exact per-pattern objective contributions, respecting kerf, trim, final separation, rmin equality/boundary and retained leftovers. Use conservative upper bounds if complete enumeration is unaffordable. Never infer scrap=stock_length-parts_length for rmin>0. For rmin=0, existing algebraic identities remain valid with independent checks.

Stage D: nonadditive distinct_patterns: specify a separate research track. No "linearization" claim unless a complete exact verifier proof of fixed-charge pattern existence/multiplicity is supplied. No release dependency on solving this speculative stage, but preserve current small Bellman exact results.

## 4. CG pricing correction and proof-safe solver boundary

Observed current behavior: bounds.knapsack_upper() returns (upper_value, exact, witness_vector); adapter_cg._price returns upper_value and witness without checking exact; _cg compares upper_value against reduced-cost threshold when deciding to append witness. The upper bound is **not necessarily the achieved witness profit**. Fix:
- Return a structured record with exact boolean, *achieved* profit of the witness, conservative UB, stock/part IDs, work/stop reason and certified geometry.
- Add a priced column only if witness is physically feasible, material-compatible and has strictly improving **actual** reduced cost with reproducible numeric tolerance. The conservative upper bound can be used to prune, not to invent improving patterns.
- If UB indicates a possible improving column but witness does not attain it, either continue exact/bounded pricing or terminate the CG LP iteration as NOT_PRICING_PROVEN. Never assert full pricing convergence or LP optimality.
- The HiGHS LP basis and double precision prices are heuristic candidate sources. Independent proof does not accept floating-point reduced costs/LP objective as certified.
- Unit tests deliberately force node-limited pricing returning upper > achieved witness; confirm no false new column, and no false certificate.
- Keep original positive-remnant-threshold scrap ungrouped route, unless separately proved safe; restore original part codes exactly and independently verify all candidates.

## 5. Adaptive CG: resource-aware but deterministic, objective-safe

Implement an opt-in experimental scheduler isolated from certification:
- Features: #part types, #effective groups, #stocks, total physical demand (log-scaled), #materials, finite supplies, symmetry, incumbent/primal gap, observed LP iterations, improvement per CPU sec, available wall time, RSS, peak/allocated memory, rmin, objective family, timeout history.
- Assign bounded phase shares to seed columns, pricing, restricted LP, restricted IP, repair and original-code restoration. Minimize wasted final LP solve; guarantee a small time reserve for independent verification and cleanup. Never allow scheduler to overrun parent job deadline.
- Probe both grouped/ungrouped only within a bounded, predeclared cost envelope and only for combinations permitted by current objective/constraint semantics.
- Seed **best independently verified incumbent** at every stage; never replace it with worse lexicographic objective key; preserve exact demand/availability and deterministic tie ordering.
- Throttle based on measured *per-solver* RSS/CPU and global job resource capacity, not estimated memory alone. Parallel arbitration remains with Hub/Worker; no child can circumvent cgroup/rlimit/kill/fencing.
- No learned or stochastic policy in the proof boundary. Optional deterministic per-family policy can be learned offline, frozen/versioned, then evaluated by paired holdout; no live cross-tenant adaptive state.
- Objective vector and proof remain correct regardless of strategy chosen. If time exhausted, return last verified candidate and unproven status.

## 6. Research candidates (require independent empirical gates; none presupposed superior)

A. Certified conditional dual witness search: LP/MIP rational reconstruction, multi-start pricing profits, dual stabilization, material-specific pricing, safe multiplier clipping; checker must reconstruct exact inequalities.  
B. Richer primal recovery: sequence-independent, budgeted RMP MIP, fixing-and-repair, limited neighborhood search, pattern consolidation, relinking of independently verified candidates.  
C. Column pool management: dedup by (stock identity, original counts), guarded dominance (respect stock cost/remnant/objectives), limited active pool with reproducible eviction; never discard mandatory seed before candidate verification.  
D. Optional exact subproblem escalation: only if a separately sized knapsack/pattern oracle offers a material certificate or significant observed improvement under resource bounds.

Reject unsupported claims that column generation always reaches integer optimum or that 0% gap on only primary level proves all objectives.

## 7. Experiment protocol: correctness before performance

**Primary paired baseline:** pinned exact 006C commit vs 006D candidate. Same canonical problem hashes, Docker image, processor pinning, solver budgets, CPU limits, memory limits, no network, original workloads, start/termination semantics. Preserve initial/returned profiles untouched.

Workload matrix:
- all 006B/006C fixtures, small, medium, known-mixed, adversarial;
- 300x50k, 300x100k, 600x50k, 600x100k at 5/30/120s as relevant;
- mill-300x50k, mill-600x100k, mill-1200x150k, mill-varied-1200x150k, mill-1800x200k;
- mill-finite-600x100k with its two-objective prefix;
- new conditional-cost counterexamples and positive examples: finite/unlimited/free stock; 2+ materials; mixed widths/cost; 4mm kerf; physical rmin either side of boundary; 0/1 stock; max_pieces_per_pattern; equivalent lengths with distinct original code identity.
- fixed oracle-small exhaustive instances with 3rd independent algorithm and random-but-seeded generators, malicious mutated certificates (prefix mismatch, coefficient signs, availability, bad snapshot, integer/rational overflow, stale cache, incomplete pricing, negative max sign).

Measures (record full JSONL receipts):
- per-level prefix proven and gap, primal UB (bar count/cents/mm), verified first feasible latency, verified best incumbent latency, completed wall time, CPU and RSS (per solver + process tree), max cgroup memory / oom and cleanup, LP iterations/columns/pricing exactness, cgroup/job containment, physical plan validity, source hash, tool versions, seed, repetition, host and container identity.
- At least 5 paired repetitions for controlled regressions and a wider final confirmation sample; separate cold/warm-start. Report distributions (median, p95, worst, paired deltas and confidence where justified), not one run as proof of a speedup. A given run's time variance alone does not explain causality.
- Test 5s/30s/120s with strict identical budget semantics. Record post-budget proof checking and process cleanup separately; never call total wall time "solver budget" or vice versa.
- Establish baseline rate of OOM/cleanup failures and insist on no verified plan regression caused by changed verifier semantics.

### Release quality thresholds (pre-register and document exceptions)

Correctness (hard): 0 invalid accepted plans, 0 false GLOBAL_OPTIMAL, 0 cross-tenant data leak, 0 survivor processes after cancellation/reaping; every old proof format replayed; historical proofs unchanged; all required CI gates successful.

Conditional certification (hard for Stage A): at least one nontrivial previously unproven secondary material_cost objective now certified *with a new independent conditional certificate* and a verified matching primal, on a fixture not trivially proved by a complete small-state Bellman certificate. If this fails, classify 006D as experimental/no milestone closure.

Performance (engineering target, not unconditional guarantee): target >=5% median improvement in verified bar count or cost on pre-selected hard workloads without >10% median regression elsewhere at same budget. Flag any >1% deterministic candidate quality regression or >20% statistically repeatable p95 latency/RSS regression; investigate and fix or ship behind disabled-by-default feature flag with regression evidence and explicit acceptance. Track absolute gap rather than forcing a universal zero-gap requirement for 200k pieces.

Resource/operational (hard): all paths bounded under declared limits; cancellation and timeout retain incumbent, no new child survival, privilege escalation, stale generation publication, cgroup escape, or unbounded cache. Existing production release gates are **still NO-GO** pending separate infrastructure validation.

## 8. Work packages and sequence

006D-00 BASELINE FREEZE
- Record source SHA and original profiles; add design and acceptance contract.
- Set up deterministic 006C-v-006D paired harness; ensure no secret data.

006D-01 PRICING CORRECTNESS
- Fix achieved-witness vs UB confusion; isolate tests and trace; do not change mathematical result formats.
- Test forced inexact pricing, invalid witness, zero/finite cost, deadline edge.

006D-02 PROOF SPEC & INDEPENDENT CHECKER
- Add exact rational conditional/pattern-dual/v1 in minimal separate module with robust snapshot+prefix binding.
- Enumerated exhaustive 3rd oracle and adversarial/mutation tests first.
- Return new certificates only after independent re-verification and successful replays of legacy proofs.

006D-03 DUAL WITNESS GENERATOR
- Candidate rational multipliers from HiGHS/CG RMP or a separate LP; generator never confers authority.
- Per-material independent pricing, finite availability credits, bounded memory/time.
- Prove nontrivial fixed-K secondary cost level in a seeded industrial-scale fixture.

006D-04 PHYSICAL SECONDARY OBJECTIVES
- Total stock length, scrap and remnant as eligible; normalize maximize/minimize.
- Explicit support matrix; unsupported distinct patterns do not produce false proof.

006D-05 ADAPTIVE CG / PRIMAL QUALITY
- Feature-gated deterministic scheduler and candidate preservation; grouped vs ungrouped guarded by objective semantics.
- Strict budget and process containment.

006D-06 REGRESSIONS, CI, SECURITY, OBSERVABILITY
- Repeated paired benchmarks, full backend/frontend CI, independent oracle, malformed certificate/solver response injection, role-redacted proof display, confidentiality tests.
- Include new checkable proof provenance in authorized UI only; no false guaranteed labels.

006D-07 TASK CLOSURE
- Deliver exact commit + passing hosted Actions URL, design/test methods, versioned proof spec, source hashes, reproducer commands, JSONL comparison receipts, all rejected experiments, bounded resource results, PR/branch and remaining risks.
- Clearly separate algorithmic milestone completion from production approval.
- No production deploy, main merge, schema migration, credential use, or bypass of staging release controls.

## 9. Detailed acceptance matrix

| Case | Must prove/check | If unachievable |
|---|---|---|
| Known 006C finite 600x100k | 49760 primary count remains certified; cost not magically proven | FEASIBLE_NOT_PROVEN with 1/2 levels |
| New finite mixed-cost case with proven K | independent new conditional cost LB equals verified UB | stop Stage A closure; report open gap |
| Prior proof formats | byte-equivalent semantics and replay | NO-GO |
| Mixed materials global K | global beta, independent per-stock pricing, no invented K_m | reject unsound certificate |
| Unlimited & free stock | gamma=0 for unlimited, integer-safe zero-cost | unproven rather than divide by zero |
| Retained scrap/rmin boundaries | exact physical pattern semantics | unsupported or conservative certified UB |
| Distinct patterns | no additive shortcut | Bellman or unproven |
| Incomplete knapsack search | valid upper bound only; not claimed exact/witness | reject if no safe upper |
| Incomplete CG pricing | LP not called converged, no false improving column | keep incumbent |
| Timeout/cancel/OOM | verified previous incumbent preserved, descendant cleanup | failure & no release |
| Unprivileged tenant | no financial proof data in UI, logs, CSV/artifacts | failure & no release |
| Production staging | delegated cgroup v2, real Clerk, one-hour hard soak, external alerts and backups | explicit Production NO-GO |

## 10. Essential implementation notes and traps

- Beware subtle sign inversion for maximized reusable_remnant; all inequalities use **normalized** minimization contributions.
- \`floor\` of fractional knapsack value can be an unsafe UB if the branch's true integer optimum exceeds that floor? Since the true optimum is integer and <= fractional rational UB, floor is safe **only** when the fractional upper bound corresponds to the exact same full feasible search state and all unexplored branches are bounded; do not use a root UB after special cases are silently excluded. Recheck the existing inexact pricing logic and add adversarial tests.
- A per-bar inequality may use relaxed pricing, but never use its *attained pattern* unless verified. Relaxed UB must dominate all physically legal patterns.
- Prefix K_j must refer to **the exact same canonical snapshot, stock capacities, objective ordering and full legal pattern family**. No stronger prefix assumption from a heuristic or from a previous user project.
- For nonadditive objectives or new constraints, fail closed and explicitly record unsupported proof semantics instead of claiming generality.
- Treat integer division/ceil of negative rational bounds correctly; use mathematical ceil in Python Fraction, not float conversion. Clamp only when mathematically justified.
- No generic high-level 'proof' based on rounding a floating point LP solution; rationalize candidate multipliers then price/check exact inequalities.
- Completion requires direct evidence, not only green CI. All new mathematical proof claims need positive and adversarial oracle witnesses.

## 11. Execution commands (after implementation)

Reference workflow: .github/workflows/verification.yml (backend/frontend required).  
Baseline test: python -m pytest -q -p no:cacheprovider tests/test_performance_algorithms.py tests/test_proof_adversarial.py tests/test_optimization.py.  
The precise new targeted tests and paired-profile command lines should be committed as scripts in backend/scripts and documented with pinned dependencies, and must be run before accepting TASK 006D.  
For production: docs/STAGING_RELEASE_GATES.md remains authoritative and is not waived by 006D.

**Explicit current state:** TASK 006D design only, no implementation evidence, no passed 006D CI yet.
