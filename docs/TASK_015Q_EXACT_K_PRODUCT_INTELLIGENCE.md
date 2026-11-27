# TASK 015Q — Exact K bounded product intelligence candidate

**Status: research candidate; isolated kernel validation PASS, full product qualification OPEN, production NO-GO.** Frozen base `792c38188740abe9f276ef991c392a01f2b70794`. No deployment, cloud resource, provider setting, production feature flag or certificate-authority change is authorized.

## ADR Q-01 — Nested-capacity purchase assignment

With cut contents and repetition counts fixed, the total bar count and total part length are fixed. For each material, a bar with load `sum(w_i*a_i)` fits precisely the offers whose integer capacity is at least that load. Eligibility sets are nested. Stock identity, finite availability, and material remain explicit. The active prefix is the leading stock-only lexicographic sequence: material cost and purchased length; bar count is constant. When `rmin=0`, scrap equals purchased length minus the fixed part length and reusable remnant is identically zero. Stop before any nonconstant remnant/scrap or distinct-pattern objective.

Process requirements in descending load and maintain a min-heap of eligible offers ranked by the exact per-bar objective tuple. Allocate repetitions in batches, exhausting finite offers. Exchange proof: an optimum for the remaining requirements either assigns the cheapest eligible offer to the largest remaining load, uses it for a smaller load (swap with the largest load's stock, which fits the smaller load), or leaves it unused (substitute without worsening the tuple). Induct over individual bars; batching identical assignments is equivalent. This establishes the optimum **only on the fixed-pattern purchase face**, not a lower bound on the original cutting problem. Tied purchase prefixes are deliberately not changed. The full objective ledger and independent product verifier remain authoritative.

The new method avoids a dense transport graph and per-bar expansion. Work is O(dense input cells + (R+S) log(R+S)) apart from output validation, where R is pattern rows and S is stock offers. Output splits are bounded by rows plus exhausted finite offers. Admission is capped at 2,000,000 input cells and the existing row/dense-cell and 100,000 coarse Hub geometry limits. Deadline or resource exhaustion abstains. Higher-priority nonadditive objectives are not silently changed. No product proof format changes.

## ADR Q-02 — Fractional sparse basis recovery

The previous sparse branch returned no plan if any basic value was fractional. The new explicitly opted-in path rounds real nonnegative exact rational multiplicities down, subtracts demand and finite supply in sparse coordinates, and invokes the existing constructive kernel on a private residual subproblem. It preserves original identities, dimensions, rules and cardinality. The residual is not a canonical proof snapshot. It uses a bounded deadline, rational bit and sparse entry admission, and the unchanged full compact guard. An incomplete or rejected repair returns no candidate; it never establishes infeasibility or LP/IP optimality. A fixed-count LP's rounded repair is not guaranteed to retain that count; the existing full lexicographic ledger judges the candidate. Integral sparse and legacy paths remain unchanged.

## ADR Q-03 — Explicit local-only activation

`LINEAROPT_EXACT_RESEARCH_MODE=k-q-v1` selects a separately versioned research adapter only under the existing local operator boundary. Unset, invalid, managed-role and live Clerk cases do not enable it. The credential-free child receives only an allowed operator mode. Existing `k-close-v1` retains the latency policy; normal product Exact remains unchanged. The Q purchase phase runs only when the adapter actually has at least five seconds and the baseline has completed with spare budget. It uses at most 0.20 s, 2.5% of the adapter budget, and never spends the reserved final-check time or the last 15% of the adapter budget. At least 20 ms must remain in its slice. Fractional sparse recovery is likewise explicit and excluded below five seconds. No additional solver process, environment credentials, or runtime dependency is introduced. The adapter continues to strip research proof claims. No rollout or general performance guarantee.

## Isolated evidence

The Linux Python 3.13.5 container could not clone the private repository (DNS failure) and did not contain the pinned product runtime or MongoDB/OR-Tools/HiGHS stack. The canonical, physical, verifier, compact guard, and K Budget files were reconstructed byte-for-byte from GitHub and checked against their Git blob SHA-1s. The existing `construct` and `shorten_stock` function excerpts were also checked against the retrieved source text. The full K/Worker/Hub runtime was not locally executed.

- 430/430 isolated tests passed, including 400 exhaustive fixed-pattern differential cases, adversarial/negative cases, compressed 10^12 repetitions, and the real existing constructive repair function. The full-checkout activation tests are separate and not counted in that result.
- Five deliberately synthetic stress/counterexample workloads, 12 AB/BA pairs each. Four also matched an independent SciPy 1.17.0 transportation LP with integral representative and physical verification. The 1000x200 case did not run the LP oracle; all returned plans underwent actual geometry verification.
- 80 types, 200 offers, 200,000 pieces: old bounded whole-row step abstained, new candidate+compact check median 0.827 ms. Fixed starting-plan cost 600,000,000 -> 20,000,000 canonical cents, same bar count; independent LP 13,147 edges and matching key. The incumbent is deliberately constructed, not a normal production output.
- 1000 types, 200 offers, 1,000,000 pieces: new candidate+compact check median 68.647 ms, same bar count and independently verified physical geometry. No universal speed, quality, or cost-saving claim.
- These numbers are **not** an end-to-end four-arm API benchmark, general cutting gap improvement, RSS comparison, or the 4 CPU / 9 GiB Python 3.11.17 production reference. The benchmark used one pinned logical CPU in a 4 GiB Linux cgroup. Detailed summary: `docs/profiles/task015q-kernel.json`.

## Required next qualification

On the full checkout, run the new activation tests, all Exact research tests, pinned backend/frontend CI, the historical 23 replays, 015N short-budget matrix and 015P source acceptance with unchanged limits. Then run paired A/B/C/D product measurements through actual API, Worker, Hub and MongoDB, preserving the existing K-close and Farley settings as controls. Verify the actual solver version and phase diagnostics, exact objective vectors and independent proof authority; exercise finite-stock, multi-material, remnant and publication limits, fault/cancel/fence/cleanup, and full portfolio. Reject Q activation if any real quality, latency, resource or proof regression occurs. The historical RSS cause and all external production release gates remain open. No deployment; keep `main` unchanged.

## Full-checkout instrumentation

The Q adapter forwards two bounded process diagnostics. `q_purchase_outcome` separately identifies an unentered phase, an abstention or a retained/rejected proposal. `q_sparse_recoveries` counts successful compact-guard checks of fractional sparse repairs, before ledger selection. A version tag identifies the selected route. Product proof and acceptance are independently measured from the persisted result. Raw research traces and witnesses stay inside the research boundary.

The real Worker portfolio regression exercises default Exact, K-close and Q against the same finite-stock input. It checks operator-only activation, independent result replay, tenant isolation and subprocess cleanup. The five-second job also checks that the Q adapter starts without a purchase or sparse refinement when its residual solver budget is shorter than the phase gate. A separate real API job verifies that the purchase stage can retain a physically checked improvement without changing the certified bounds. Frontend verification runs on Hub changes because the Hub publishes the result and diagnostics consumed by the UI.

## Hosted test isolation

The full backend gate runs the existing structural Exact module in a fresh Python process and merges its JUnit suite with all other backend suites. Two hosted attempts returned a feasible but incomplete result in the existing 1,800-type structural test while the standalone Exact research job passed. The test and solver limits are unchanged. Both backend pytest invocations must succeed and produce test receipts.
