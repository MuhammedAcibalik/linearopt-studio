"""HiGHS column-generation adapter (Gilmore–Gomory). Produces LP duals (certified exactly by bounds.py in the Hub)
and an LP-rounding incumbent. It never claims optimality itself; proof comes from certified-bound equality."""
import time
from math import floor

from . import exact_engine
from .bounds import DUAL_SCALE, bar_costs, knapsack_upper

SUPPORTED_OBJECTIVES = {"stock_count", "material_cost", "total_stock_length", "scrap_length"}
SUPPORTED_CONSTRAINTS = set()
MAX_ITER = 400


def version():
    import highspy
    h = highspy.Highs()
    return f"highs-cg/{h.versionMajor()}.{h.versionMinor()}.{h.versionPatch()}"


def _kinds(cp):
    kinds = []
    for o in cp["objectives"]:
        k = "total_stock_length" if o == "scrap_length" and cp["rules"]["rmin"] == 0 else o
        if k in ("stock_count", "material_cost", "total_stock_length") and k not in kinds:
            kinds.append(k)
    return kinds


def _price(cp, y, s_idx):
    parts, s = cp["parts"], cp["stocks"][s_idx]
    prof = [floor(max(0.0, y[i]) * DUAL_SCALE) if parts[i]["material"] == s["material"] else 0 for i in range(len(parts))]
    items = [i for i in range(len(parts)) if prof[i] > 0 and parts[i]["w"] <= s["C"]]
    if not items:
        return 0, None
    z, _, a = knapsack_upper(prof, [p["w"] for p in parts], [p["d"] for p in parts], s["C"], node_limit=20000)
    return z / DUAL_SCALE, a


def _cg(cp, kind, deadline, stats, seed_columns=()):
    """Incremental restricted LP: append columns and retain the simplex basis.

    Availability is deliberately relaxed here (safe for dual proposals). Exact
    availability and demand are enforced in primal recovery and by the verifier.
    LP convergence is never an integer proof, including on a timeout.
    """
    import highspy
    import numpy as np
    parts, stocks = cp["parts"], cp["stocks"]
    costs = bar_costs(cp, kind)
    pool = set(seed_columns)
    for s_idx, s in enumerate(stocks):
        for i, p in enumerate(parts):
            if p["material"] == s["material"] and p["w"] <= s["C"] and s["avail"] != 0:
                for amount in {1, min(p["d"], s["C"] // p["w"])}:
                    a = [0] * len(parts)
                    a[i] = amount
                    pool.add((s_idx, tuple(a)))
    cols = sorted(pool)
    if not cols or any(not any(c[i] for _, c in cols) for i in range(len(parts))):
        return None, None, None, cols
    h = highspy.Highs()
    h.setOptionValue("output_flag", False)
    h.setOptionValue("threads", 1)
    empty_i, empty_v = np.array([], dtype=np.int32), np.array([], dtype=np.float64)
    for p in parts:
        h.addRow(p["d"], highspy.kHighsInf, 0, empty_i, empty_v)

    def append(column):
        si, counts = column
        indices = [i for i, c in enumerate(counts) if c]
        h.addCol(costs[si], 0, highspy.kHighsInf, len(indices),
                 np.array(indices, dtype=np.int32), np.array([counts[i] for i in indices], dtype=np.float64))
    for col in cols:
        append(col)
    seen = set(cols)
    y, x, obj = None, None, None
    for _ in range(MAX_ITER):
        remaining = deadline - time.monotonic()
        if remaining <= 0.001:
            break
        h.setOptionValue("time_limit", float(remaining))
        h.run()
        sol = h.getSolution()
        if h.getModelStatus() != highspy.HighsModelStatus.kOptimal or not sol.value_valid or not sol.dual_valid:
            break
        y, x, obj = list(sol.row_dual), list(sol.col_value), h.getInfo().objective_function_value
        stats["lp_solves"] += 1
        added = 0
        for s_idx, s in enumerate(stocks):
            if time.monotonic() >= deadline:
                break
            if s["avail"] == 0 or costs[s_idx] <= 0:
                continue
            val, col = _price(cp, y, s_idx)
            if col and val > costs[s_idx] * (1 + 1e-9) and (s_idx, col) not in seen:
                column = (s_idx, col)
                seen.add(column)
                cols.append(column)
                append(column)
                added += 1
        if not added:
            break
    stats["columns"] = len(cols)
    # A deadline may occur after adding columns but before another LP solve.
    # Zero-padding is a feasible old restricted-master primal, not a new optimum.
    if x is not None:
        x += [0.0] * (len(cols) - len(x))
    return y, x, obj, cols


def _round(cp, cols, x):
    parts, stocks = cp["parts"], cp["stocks"]
    R = [p["d"] for p in parts]
    avail = [s["avail"] for s in stocks]
    plan = {}
    for j in sorted(range(len(cols)), key=lambda j: -x[j]):
        s_idx, a = cols[j]
        r = floor(x[j] + 1e-9)
        r = min([r] + [R[i] // a[i] for i in range(len(parts)) if a[i]])
        if avail[s_idx] is not None:
            r = min(r, avail[s_idx])
        if r <= 0:
            continue
        for i in range(len(parts)):
            R[i] -= a[i] * r
        if avail[s_idx] is not None:
            avail[s_idx] -= r
        plan[(s_idx, a)] = plan.get((s_idx, a), 0) + r
    if any(R):
        sub = {**cp, "parts": [{**p, "d": R[i]} for i, p in enumerate(parts)],
               "stocks": [{**s, "avail": avail[k]} for k, s in enumerate(stocks)]}
        rest = exact_engine.construct(sub)
        if rest is None:
            return None
        for s_idx, a, r in rest:
            plan[(s_idx, a)] = plan.get((s_idx, a), 0) + r
    return [(s, a, r) for (s, a), r in plan.items()]


def _trim(cp, plan):
    """Remove over-produced pieces (removing a piece from a feasible bar keeps it feasible)."""
    parts = cp["parts"]
    plan = {(s, a): r for s, a, r in plan}
    for i, p in enumerate(parts):
        excess = sum(a[i] * r for (s, a), r in plan.items()) - p["d"]
        while excess > 0:
            (s, a), r = max(((k, v) for k, v in plan.items() if k[1][i]), key=lambda kv: kv[0][1][i])
            k = min(r, excess)
            na = list(a)
            na[i] -= 1
            plan[(s, a)] -= k
            if not plan[(s, a)]:
                del plan[(s, a)]
            if sum(na):
                plan[(s, tuple(na))] = plan.get((s, tuple(na)), 0) + k
            excess -= k
    return [(s, a, r) for (s, a), r in plan.items()]


def _restricted_ip(cp, kind, cols, time_limit):
    """Price-and-branch: integer master over generated columns (heuristic incumbent, no proof claimed)."""
    import highspy
    parts, stocks = cp["parts"], cp["stocks"]
    costs = bar_costs(cp, kind)
    h = highspy.Highs()
    h.setOptionValue("output_flag", False)
    if time_limit <= 0.01 or not cols:
        return None
    h.setOptionValue("time_limit", float(time_limit))
    h.setOptionValue("threads", 1)
    xs = [h.addVariable(lb=0, type=highspy.HighsVarType.kInteger) for _ in cols]
    for i, p in enumerate(parts):
        h.addConstr(sum(c[i] * xs[j] for j, (_, c) in enumerate(cols) if c[i]) >= p["d"])
    for s_idx, s in enumerate(stocks):
        js = [xs[j] for j, (sp, _) in enumerate(cols) if sp == s_idx]
        if s["avail"] is not None and js:
            h.addConstr(sum(js) <= s["avail"])
    h.minimize(sum(costs[s] * xs[j] for j, (s, _) in enumerate(cols)))
    if not h.getSolution().value_valid:
        return None
    plan = [(cols[j][0], cols[j][1], int(round(h.val(x)))) for j, x in enumerate(xs) if round(h.val(x)) > 0]
    return _trim(cp, plan)


def solve(cp, time_limit, incumbent=None):
    t0 = time.monotonic()
    if set(cp["objectives"]) - SUPPORTED_OBJECTIVES or set(cp["constraints"]) - SUPPORTED_CONSTRAINTS:
        return {"status": "incompatible", "reason": "column generation does not model this objective/constraint contract"}
    kinds = _kinds(cp)
    if not kinds:
        return {"status": "incompatible", "reason": "no objective with a column-generation bound"}
    stats = {"lp_solves": 0}
    duals, lp, plan = {}, {}, incumbent
    pool = [(s, a) for s, a, _ in (incumbent or [])]
    for n, kind in enumerate(kinds):
        deadline = t0 + time_limit * .95 * (n + .65) / len(kinds)
        y, x, obj, cols = _cg(cp, kind, deadline, stats, pool)
        if y is None:
            break
        duals[kind], lp[kind] = y, obj
        pool = cols
        if n == 0:
            # Full canonical lexicographic comparison, including lower levels.
            from .canonical import objective_key
            from .physical import objective_values
            cands = [c for c in (plan, _round(cp, cols, x),
                _restricted_ip(cp, kind, cols, t0 + time_limit * .95 * (n + 1) / len(kinds) - time.monotonic())) if c]
            if cands:
                plan = min(cands, key=lambda c: objective_key(cp["objectives"], objective_values(cp, c)))
    return {"status": "feasible" if plan else "unknown", "plan": plan, "levels_proven": 0, "duals": duals,
            "lp_bound": lp, "first_feasible_s": time.monotonic() - t0 if plan else None,
            "duration_s": round(time.monotonic() - t0, 4), "model": {"rows": len(cp["parts"]), **stats}}
