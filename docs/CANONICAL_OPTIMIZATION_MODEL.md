# Canonical 1D Optimization Model & Physical Cutting Specification (lo-canonical/1.0, lo-cut/1.0)

Implementation: `backend/optimization/canonical.py`, `physical.py`; independent checks in `verifier.py`.

## Precision
All lengths are converted to exact integers in units of 0.01 mm (`SCALE=100`). Inputs with finer precision are rejected (`INVALID_INPUT`). Costs are integer cents. No floating point participates in feasibility.

## Inputs
- Stock type s: code, material, length L_s, availability a_s (null = unlimited), unit cost c_s.
- Part type i: code, material, length l_i, demand d_i (exact fulfilment: produce exactly d_i, no over-production).
- Rules: kerf k, head trim h, tail trim t, min usable remnant r_min.
- Constraints (registered only): `max_pieces_per_pattern`. Any other type → `UNSUPPORTED_CONSTRAINT` (never silently ignored).
- Objectives (lexicographic list): stock_count, material_cost, total_stock_length, scrap_length, distinct_patterns (min); reusable_remnant (max).

Lossless presolve: lines with identical part code are merged (same length/material required); zero-quantity lines removed; deterministic ordering; SHA-256 problem hash.

## Physical semantics (lo-cut/1.0)
Bar layout: `[head_trim h][kerf k]  part (kerf part)*  [final kerf min(k, leftover)][leftover]  [kerf k][tail_trim t]`
- Head group exists iff h>0; tail group iff t>0.
- Usable W = L − (h>0 ? h+k : 0) − (t>0 ? t+k : 0); capacity C = W + k.
- Pattern feasible ⇔ Σ c_i (l_i + k) ≤ C and material-compatible.
- leftover = W − Σ c_i l_i − k(n−1). If leftover>0 a final separation cut consumes min(k, leftover).
- Remaining material is a reusable remnant iff r_min>0 and length ≥ r_min, otherwise scrap. r_min = 0 means remnants are not retained.
- Material balance: L = Σ parts + Σ kerf + h + t + leftover-after-final-cut (verified exactly).
- Non-recoverable scrap = trims + all kerf + sub-threshold leftovers.

Roll cutting and defect zones are NOT modelled in this release.
