"""Google OR-Tools CP-SAT adapter — bar-indexed (Kantorovich) assignment model."""
import time
from collections import Counter
from math import ceil

from . import physical, sparse_plan
from .patterns import compatible_parts

SUPPORTED_OBJECTIVES = {"stock_count", "material_cost", "total_stock_length"}
SUPPORTED_CONSTRAINTS = {"max_pieces_per_pattern"}
MAX_BARS = 800  # keeps the bar-indexed model inside the solver memory budget


def version():
    import ortools
    return f"ortools-cpsat/{ortools.__version__}"


def _bar_bounds(cp, incumbent=None, *, verified_values=None):
    parts, stocks = cp["parts"], cp["stocks"]
    first = cp["objectives"][0]
    inc = verified_values
    if inc is None and incumbent:
        inc = (sparse_plan.objectives(cp, incumbent) if isinstance(incumbent, sparse_plan.SparsePlan)
               else physical.objective_values(cp, incumbent))
    nb = []
    for s_idx, s in enumerate(stocks):
        ub = sum(parts[i]["d"] for i in compatible_parts(cp, s_idx))
        if s["avail"] is not None:
            ub = min(ub, s["avail"])
        if inc:  # valid for every solution not worse than the verified incumbent on objective 1
            if first == "stock_count":
                ub = min(ub, inc["stock_count"])
            elif first == "total_stock_length":
                ub = min(ub, inc["total_stock_length"] // s["L"])
            elif first == "material_cost" and s["cost"] > 0:
                ub = min(ub, inc["material_cost"] // s["cost"])
        nb.append(ub)
    return nb


def solve(cp, time_limit, incumbent=None):
    t0 = time.monotonic()
    objs = cp["objectives"]
    if any(o not in SUPPORTED_OBJECTIVES for o in objs) or set(cp["constraints"]) - SUPPORTED_CONSTRAINTS:
        return {"status": "incompatible", "reason": "objective not supported by CP-SAT adapter"}
    nb = _bar_bounds(cp, incumbent)
    big = max([s["cost"] for s in cp["stocks"]] + [s["L"] for s in cp["stocks"]]) * max(1, sum(nb))
    if big >= 2**53 or any(p["d"] >= 2**31 for p in cp["parts"]):
        return {"status": "incompatible", "reason": "coefficients exceed safe integer range of the CP-SAT model"}
    if sum(nb) > MAX_BARS:
        return {"status": "incompatible", "reason": f"bar-indexed model too large ({sum(nb)} > {MAX_BARS} bars)"}
    # Reject unsupported models without loading the native solver. Admitted
    # models still run in the Hub's isolated process and pay import time.
    from ortools.sat.python import cp_model

    if isinstance(incumbent, sparse_plan.SparsePlan):
        incumbent = incumbent.dense()
    parts, stocks = cp["parts"], cp["stocks"]
    maxp = cp["constraints"].get("max_pieces_per_pattern")
    m = cp_model.CpModel()
    bars = []
    for s_idx, s in enumerate(stocks):
        comp = compatible_parts(cp, s_idx)
        prev = None
        for _ in range(nb[s_idx]):
            z = m.NewBoolVar("z")
            x = {i: m.NewIntVar(0, min(parts[i]["d"], s["C"] // parts[i]["w"]), "x") for i in comp}
            m.Add(sum(parts[i]["w"] * v for i, v in x.items()) <= s["C"] * z)
            m.Add(sum(x.values()) >= z)
            if maxp:
                m.Add(sum(x.values()) <= maxp)
            if prev is not None:
                m.Add(prev >= z)
            prev = z
            bars.append((s_idx, z, x))
    for i, p in enumerate(parts):
        m.Add(sum(x[i] for _, _, x in bars if i in x) == p["d"])
    expr = {"stock_count": sum(z for _, z, _ in bars),
            "material_cost": sum(stocks[s]["cost"] * z for s, z, _ in bars),
            "total_stock_length": sum(stocks[s]["L"] * z for s, z, _ in bars)}

    def hint(plan):
        m.ClearHints()
        queue = Counter()
        slots = {}
        for s, counts, reps in plan:
            slots.setdefault(s, []).extend([counts] * reps)
        for s_idx, z, x in bars:
            k = queue[s_idx]
            lst = slots.get(s_idx, [])
            counts = lst[k] if k < len(lst) else None
            queue[s_idx] += 1
            m.AddHint(z, 1 if counts else 0)
            for i, v in x.items():
                m.AddHint(v, counts[i] if counts else 0)

    if incumbent:
        hint(incumbent)
    solver = cp_model.CpSolver()
    solver.parameters.num_workers = 1
    solver.parameters.relative_gap_limit = 0.0
    solver.parameters.absolute_gap_limit = 0.5  # objectives are integral: OPTIMAL then implies a zero integer gap
    plan, levels, lbs, first_feasible = None, 0, [], None
    status = "unknown"
    for lvl, o in enumerate(objs):
        remaining = time_limit - (time.monotonic() - t0)
        if remaining <= 0.05:
            break
        m.Minimize(expr[o])
        solver.parameters.max_time_in_seconds = remaining
        st = solver.Solve(m)
        if st in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            used = Counter()
            for s_idx, z, x in bars:
                if solver.Value(z):
                    used[(s_idx, tuple(solver.Value(x[i]) if i in x else 0 for i in range(len(parts))))] += 1
            plan = [(s, c, r) for (s, c), r in used.items()]
            first_feasible = first_feasible or time.monotonic() - t0
            # CpSolver.Value returns an integer; ObjectiveValue is a double and
            # must not define exact objective fixations.
            val = solver.Value(expr[o])
            if st == cp_model.OPTIMAL:
                levels += 1
                lbs.append(val)
                m.Add(expr[o] == val)
                hint(plan)
                continue
            lbs.append(int(ceil(solver.BestObjectiveBound() - 1e-9)))
            break
        if st == cp_model.INFEASIBLE and lvl == 0:
            return {"status": "infeasible", "basis": "CP-SAT proved the bar-indexed model infeasible",
                    "duration_s": round(time.monotonic() - t0, 4)}
        break
    if plan is None:
        status = "unknown"
    else:
        status = "optimal" if levels == len(objs) else "feasible"
    return {"status": status, "plan": plan, "levels_proven": levels, "lower_bound": lbs,
            "basis": "CP-SAT OPTIMAL status per lexicographic level (sequential optimum fixation)" if levels else None,
            "first_feasible_s": first_feasible, "duration_s": round(time.monotonic() - t0, 4),
            "model": {"bars": len(bars)}}
