| Case | Verified vector before → after (best .. worst) | Hub median / p95 / variance s² before → after | First feasible median s before → after | Primary LB/UB after |
|---|---|---|---|---|
| small_lex | [3, 45000] → [3, 45000] | 0.5669 / 0.5904 / 0.002185 → 0.5625 / 0.5845 / 0.000400 | 0.0006 → 0.0008 | 3/3 |
| remnant_tie | [100, 0, 1] → [100, 0, 1] | 0.4516 / 0.4724 / 0.000125 → 0.4517 / 0.4896 / 0.001278 | 0.0004 → 0.0005 | 100/100 |
| stress_1635_stock_count | [226] → [226] | 11.0175 / 11.1214 / 0.002655 → 10.8399 / 10.9028 / 0.003720 | 0.0058 → 0.0056 | 225/226 |
| stress_1635_stock_count_scrap_length | [227, 2266500] → [226, 1166500] .. [226, 1266500] | 10.8345 / 10.9626 / 0.004950 → 11.1471 / 11.5468 / 0.054404 | 0.0057 → 0.0056 | 224/226, 225/226 |
| medium_10 | [15, 208300] → [15, 108300] | 5.0414 / 5.1071 / 0.003455 → 4.6514 / 4.7483 / 0.003135 | 0.0014 → 0.0015 | 15/15 |
| finite_cost | [39800, 35] → [36000, 36] | 4.7646 / 4.8270 / 0.001257 → 4.9214 / 4.9729 / 0.002157 | 0.0026 → 0.0027 | 35312/36000, 35326/36000, 35329/36000 |
| equal_price_remnant | [76000, 462000] → [74000, 222900] | 0.8352 / 0.8482 / 0.000105 → 0.5209 / 0.5801 / 0.001199 | 0.0045 → 0.0048 | 73067/74000 |
| mixed_families | [48, 1070000] → [48, 870000] | 5.0054 / 5.0832 / 0.001364 → 5.0797 / 5.2241 / 0.004944 | 0.0054 → 0.0051 | 47/48 |
| repetitive_5200 | [714, 9496800] → [704, 3246800] | 4.7715 / 4.7793 / 0.001770 → 4.6546 / 4.7946 / 0.006005 | 0.0019 → 0.0019 | 704/704 |
| heterogeneous_200 | [356, 3185400] → [356, 3185400] | 4.9616 / 5.0561 / 0.002839 → 4.8098 / 4.8654 / 0.002091 | 0.0675 → 0.0787 | 353/356 |
| tight_finite | [17, 658300] → [17, 658300] | 4.5640 / 4.6881 / 0.003642 → 4.4772 / 4.5648 / 0.001929 | 0.0013 → 0.0016 | 17/17 |
| near_infeasible | no primal → no primal | 0.0003 / 0.0004 / 0.000000 → 0.0003 / 0.0004 / 0.000000 | — → — | — |
| adversarial_pairs | [50, 0] → [50, 0] | 0.4377 / 0.5055 / 0.001274 → 0.4659 / 0.5010 / 0.000769 | 0.0010 → 0.0013 | 50/50 |
| adversarial_decreasing_fit | [90, 0] → [90, 0] | 0.5595 / 0.5962 / 0.000783 → 0.5940 / 0.6037 / 0.000240 | 0.0011 → 0.0010 | 90/90 |

| Case | Worker / Hub / children / execution peak MiB before → after | Cgroup peak MiB before → after | Native CPU median s before → after |
|---|---|---|---|
| small_lex | 64.6 / 45.6 / 160.8 / 206.0 → 63.7 / 45.8 / 176.3 / 221.8 | 5889.0 → 5901.9 | 1.405 → 1.420 |
| remnant_tie | 64.6 / 45.6 / 67.0 / 112.3 → 63.7 / 45.6 / 70.8 / 116.0 | 5826.1 → 5828.9 | 0.436 → 0.426 |
| stress_1635_stock_count | 64.6 / 46.9 / 183.0 / 228.6 → 63.7 / 48.0 / 185.8 / 232.0 | 5915.8 → 5920.3 | 18.944 → 20.435 |
| stress_1635_stock_count_scrap_length | 64.6 / 46.9 / 182.1 / 227.8 → 63.7 / 48.2 / 184.0 / 230.1 | 5915.8 → 5916.7 | 10.830 → 18.785 |
| medium_10 | 64.6 / 45.9 / 174.9 / 220.2 → 63.7 / 46.8 / 178.4 / 224.0 | 5908.3 → 5911.6 | 7.561 → 6.080 |
| finite_cost | 64.6 / 46.4 / 179.3 / 224.6 → 63.7 / 47.6 / 184.7 / 230.4 | 5908.0 → 5944.0 | 4.835 → 8.430 |
| equal_price_remnant | 64.6 / 46.5 / 58.9 / 104.4 → 63.8 / 46.6 / 72.0 / 117.8 | 5821.6 → 5834.5 | 0.421 → 0.442 |
| mixed_families | 64.6 / 47.0 / 181.4 / 226.9 → 63.8 / 48.1 / 178.5 / 224.5 | 5923.1 → 5912.9 | 4.782 → 8.478 |
| repetitive_5200 | 64.6 / 46.1 / 181.1 / 226.5 → 64.0 / 47.1 / 180.0 / 225.8 | 5931.6 → 5917.0 | 4.940 → 5.392 |
| heterogeneous_200 | 65.1 / 52.0 / 210.4 / 257.8 → 64.6 / 54.2 / 215.4 / 264.9 | 5952.9 → 5962.6 | 5.008 → 7.336 |
| tight_finite | 65.3 / 45.7 / 176.5 / 221.9 → 66.0 / 46.6 / 178.0 / 223.5 | 5910.7 → 5916.5 | 4.814 → 5.451 |
| near_infeasible | 65.3 / 44.3 / 0.0 / 44.3 → 66.0 / 45.1 / 0.0 / 45.1 | 5780.1 → 5786.5 | 0.000 → 0.000 |
| adversarial_pairs | 65.3 / 45.5 / 144.2 / 189.4 → 65.2 / 46.2 / 143.7 / 189.5 | 5889.9 → 5890.4 | 0.412 → 0.408 |
| adversarial_decreasing_fit | 54.4 / 45.6 / 177.0 / 222.3 → 54.3 / 45.5 / 178.3 / 223.7 | 5899.8 → 5902.3 | 0.526 → 0.484 |

| Case | Queue/claim median s before → after | Startup first-event by s before → after | Best independently observed by s after | Initial bound by s before → after | After cert / final check / Hub cleanup median s | Proven levels by median s after |
|---|---|---|---|---|---|---|
| small_lex | 0.0304 → 0.0318 | 0.4241 → 0.4239 | 0.0008 | ≤0.0003 → 0.0004 | 0.0043 / 0.0008 / 0.0083 | L1≤0.4425, L2≤0.5625 |
| remnant_tie | 0.0263 → 0.0273 | 0.4140 → 0.4147 | 0.0005 | ≤0.0003 → 0.0003 | 0.0026 / 0.0005 / 0.0042 | L1≤0.4440, L2≤0.4517, L3≤0.4517 |
| stress_1635_stock_count | 0.0274 → 0.0349 | 0.4196 → 0.4171 | 9.9753 | ≤0.0005 → 0.0005 | 0.3276 / 0.0016 / 0.0036 | none |
| stress_1635_stock_count_scrap_length | 0.0255 → 0.0299 | 0.4177 → 0.5204 | 8.3933 | ≤0.0004 → 0.0006 | 0.6857 / 0.0021 / 0.0030 | none |
| medium_10 | 0.0318 → 0.0257 | 0.5197 → 0.4168 | 1.2674 | ≤0.0004 → 0.0004 | 0.2483 / 0.0008 / 0.0033 | L1≤1.2677 |
| finite_cost | 0.0300 → 0.0300 | 0.4163 → 0.4179 | 0.0245 | ≤0.0005 → 0.0004 | 0.4469 / 0.0014 / 0.0025 | none |
| equal_price_remnant | 0.0259 → 0.0271 | 0.4180 → 0.4140 | 0.0665 | ≤0.0005 → 0.0005 | 0.0024 / 0.0016 / 0.0031 | none |
| mixed_families | 0.0266 → 0.0342 | 0.5167 → 0.5180 | 3.6868 | ≤0.0006 → 0.0006 | 0.6710 / 0.0021 / 0.0029 | none |
| repetitive_5200 | 0.0261 → 0.0266 | 0.4211 → 0.5207 | 1.4343 | ≤0.0004 → 0.0004 | 0.2449 / 0.0010 / 0.0028 | L1≤4.6546 |
| heterogeneous_200 | 0.0303 → 0.0282 | 0.4186 → 0.4179 | 0.4313 | ≤0.0016 → 0.0015 | 0.3292 / 0.0116 / 0.0032 | none |
| tight_finite | 0.0329 → 0.0264 | 0.4163 → 0.5194 | 0.0016 | ≤0.0003 → 0.0004 | 0.1179 / 0.0009 / 0.0029 | L1≤4.4772 |
| near_infeasible | 0.0268 → 0.0289 | — → — | — | ≤— → 0.0002 | — / 0.0001 / — | none |
| adversarial_pairs | 0.0253 → 0.0255 | 0.5199 → 0.4159 | 0.0013 | ≤0.0004 → 0.0005 | 0.0014 / 0.0006 / 0.0065 | L1≤0.4569, L2≤0.4569 |
| adversarial_decreasing_fit | 0.0277 → 0.0268 | 0.4167 → 0.4144 | 0.5675 | ≤0.0003 → 0.0004 | 0.0169 / 0.0005 / 0.0078 | L1≤0.5678, L2≤0.5678 |

Timing bounds refer to independent Hub observations; first bound is the initial relaxation, stronger final bounds are verified by total Hub time. Baseline time to best is only bounded by first-feasible .. total. No primal means no upper bound/gap. A zero primary gap does not prove remaining levels. Native CPU excludes missing rusage from errored/crashed/stopped children; RSS/cgroup figures are sampled, not isolated job limits.

Before/after outcomes:

```json
[
  {
    "jobs": {
      "COMPLETED": 42
    },
    "guarantees": {
      "independent_global": 12,
      "unproven": 24,
      "independent_prefix": 3,
      "independent_infeasibility": 3
    },
    "attempt_outcomes": {
      "optimal": 15,
      "feasible": 33,
      "incompatible": 27,
      "error": 18,
      "stopped": 12
    },
    "retries": 0,
    "orphans": 0
  },
  {
    "jobs": {
      "COMPLETED": 42
    },
    "guarantees": {
      "independent_global": 12,
      "unproven": 18,
      "independent_prefix": 9,
      "independent_infeasibility": 3
    },
    "attempt_outcomes": {
      "feasible": 53,
      "optimal": 13,
      "incompatible": 27,
      "stopped": 12
    },
    "retries": 0,
    "orphans": 0
  }
]
```
