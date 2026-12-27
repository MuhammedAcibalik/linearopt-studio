"""HiGHS complete pattern MIP and a separate, primal-only recovery path."""
import time
from collections import Counter
from math import ceil

from . import divisor_fill, full_load, physical
from .exact_k_budget import Stop
from .patterns import PatternLimit, enumerate_patterns

SUPPORTED_OBJECTIVES = {"stock_count", "material_cost", "total_stock_length", "scrap_length",
                        "distinct_patterns", "reusable_remnant"}
SUPPORTED_CONSTRAINTS = {"max_pieces_per_pattern"}
PATTERN_LIMIT = 20000


def version():
    import highspy
    h = highspy.Highs()
    return f"highs/{h.versionMajor()}.{h.versionMinor()}.{h.versionPatch()}"


def solve(cp, time_limit, incumbent=None, *, pattern_limit=PATTERN_LIMIT, build_deadline=None):
    import highspy

    t0 = time.monotonic()
    objs = cp["objectives"]
    if set(objs) - SUPPORTED_OBJECTIVES or set(cp["constraints"]) - SUPPORTED_CONSTRAINTS:
        return {"status": "incompatible", "reason": "unsupported mathematical contract"}
    if not cp["parts"]:
        return {"status": "optimal", "plan": [], "levels_proven": len(objs), "lower_bound": [0] * len(objs),
                "basis": "empty demand", "duration_s": 0}
    # Bound the TOTAL integer objective domain, rather than one part type's demand.
    top = max([s["cost"] for s in cp["stocks"]] + [s["L"] for s in cp["stocks"]]) * sum(p["d"] for p in cp["parts"])
    if top >= 2**52:
        return {"status": "incompatible", "reason": "total objective magnitude exceeds safe double-precision range"}
    domain = full_load.scope(cp) if build_deadline is None else None
    pats = None
    if domain is None or not domain.exceeds(pattern_limit):
        enumeration_end = t0 + max(0, time_limit) * .25
        if build_deadline is not None:
            enumeration_end = min(enumeration_end, build_deadline)
        try:
            pats = enumerate_patterns(cp, pattern_limit, enumeration_end)
        except PatternLimit:
            pass
    if pats is None:
        plan = None
        if build_deadline is None:
            goal = divisor_fill.target(cp)
            if goal:
                end = t0 + min(4., time_limit * .35)
                plan = divisor_fill.propose(cp, goal, end)
        method = "divisor_recovery"
        if plan is None and domain:
            method = "full_load_recovery"
            try:
                plan = full_load.propose(cp, domain, t0 + time_limit - .1)
            except Stop:
                plan = None
        if plan is not None:
            elapsed = round(time.monotonic() - t0, 4)
            return {"status": "feasible", "plan": plan, "levels_proven": 0,
                    "model": {"method": method, "patterns": len(plan.rows)},
                    "first_feasible_s": elapsed, "duration_s": elapsed}
        return {"status": "incompatible", "reason": f"complete pattern set unavailable within {pattern_limit} patterns / enumeration budget"}
    parts, stocks = cp["parts"], cp["stocks"]
    h = highspy.Highs()
    h.setOptionValue("output_flag", False)
    h.setOptionValue("mip_rel_gap", 0.0)
    h.setOptionValue("mip_abs_gap", 0.999)  # all objective coefficients are integers
    h.setOptionValue("threads", 1)
    xs, coefs = [], []
    for s_idx, counts in pats:
        if build_deadline is not None and time.monotonic() >= build_deadline:
            return {"status": "unknown", "reason": "bounded master setup deadline"}
        ub = min(parts[i]["d"] // c for i, c in enumerate(counts) if c)
        if stocks[s_idx]["avail"] is not None:
            ub = min(ub, stocks[s_idx]["avail"])
        xs.append(h.addVariable(lb=0, ub=ub, type=highspy.HighsVarType.kInteger))
        coefs.append((physical.additive_coeffs(cp, s_idx, counts), ub))
    if not pats:
        return {"status": "infeasible", "basis": "no feasible pattern exists", "duration_s": 0}
    for i, p in enumerate(parts):
        if not any(c[i] for _, c in pats):
            return {"status": "infeasible", "basis": "complete pattern set cannot cover a demanded part", "duration_s": 0}
        h.addConstr(sum(c[i] * xs[j] for j, (_, c) in enumerate(pats) if c[i]) == p["d"])
    for s_idx, s in enumerate(stocks):
        cols = [xs[j] for j, (sp, _) in enumerate(pats) if sp == s_idx]
        if s["avail"] is not None and cols:
            h.addConstr(sum(cols) <= s["avail"])
    expr = {}
    for o in objs:
        if o == "distinct_patterns":
            ys = []
            for j, (_, ub) in enumerate(coefs):
                y = h.addVariable(lb=0, ub=1, type=highspy.HighsVarType.kInteger)
                h.addConstr(xs[j] - ub * y <= 0)
                h.addConstr(xs[j] >= y)
                ys.append(y)
            expr[o] = sum(ys)
        elif o == "reusable_remnant":
            expr[o] = sum(-c["reusable_remnant"] * xs[j] for j, (c, _) in enumerate(coefs) if c["reusable_remnant"]) + 0 * xs[0]
        else:
            expr[o] = sum(c[o] * xs[j] for j, (c, _) in enumerate(coefs)) + 0 * xs[0]
    warm_start = False
    # The regular adapter keeps its established entry point. The bounded
    # research caller offers a verified complete seed in the grouped model.
    if build_deadline is not None and incumbent:
        counts = Counter()
        for s_idx, pattern, repetitions in incumbent:
            counts[s_idx, pattern] += repetitions
        columns = {signature: j for j, signature in enumerate(pats)}
        if counts.keys() <= columns.keys():
            indexes = [columns[signature] for signature in counts]
            warm_start = h.setSolution(len(indexes), indexes, list(counts.values())) == highspy.HighsStatus.kOk
    plan, levels, lbs, first_feasible = None, 0, [], None
    MS = highspy.HighsModelStatus
    for lvl, o in enumerate(objs):
        remaining = time_limit - (time.monotonic() - t0)
        if remaining <= 0.05:
            break
        h.setOptionValue("time_limit", float(remaining))
        h.minimize(expr[o])
        st = h.getModelStatus()
        sol = h.getSolution()
        if st == MS.kInfeasible and lvl == 0:
            return {"status": "infeasible", "basis": "HiGHS proved the complete pattern IP infeasible",
                    "duration_s": round(time.monotonic() - t0, 4)}
        if not sol.value_valid:
            break
        candidate = [(pats[j][0], pats[j][1], int(round(h.val(x)))) for j, x in enumerate(xs) if round(h.val(x)) > 0]
        if any(sum(c[i] * r for _, c, r in candidate) != p["d"] for i, p in enumerate(parts)) or any(
                s["avail"] is not None and sum(r for si, _, r in candidate if si == k) > s["avail"] for k, s in enumerate(stocks)):
            break  # A floating-point point is not an integer primal certificate.
        plan = candidate
        first_feasible = first_feasible or time.monotonic() - t0
        values = physical.objective_values(cp, plan)
        val = -values[o] if o == "reusable_remnant" else values[o]
        if abs(h.getInfo().objective_function_value - val) > 1e-6:
            return {"status": "error", "reason": "non-integral objective reported"}
        if st == MS.kOptimal:
            levels += 1
            lbs.append(val)
            h.addConstr(expr[o] == val)
            continue
        lbs.append(int(ceil(h.getInfo().mip_dual_bound - 1e-6)))
        break
    status = "unknown" if plan is None else ("optimal" if levels == len(objs) else "feasible")
    return {"status": status, "plan": plan, "levels_proven": levels, "lower_bound": lbs,
            "basis": "HiGHS MIP optimal (gap < 1 on integer objective) per lexicographic level" if levels else None,
            "first_feasible_s": first_feasible, "duration_s": round(time.monotonic() - t0, 4),
            "model": {"patterns": len(pats), **({"warm_start": warm_start} if build_deadline is not None else {})}}
