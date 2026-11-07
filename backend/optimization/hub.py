"""LinearOpt Solver Hub — intelligent multi-solver orchestrator with process isolation and independent verification."""
import hashlib
import importlib
import json
import multiprocessing as mp
import os
import queue
import resource
import time

from . import bounds, exact_engine, physical, verifier
from .canonical import objective_key
from .patterns import PatternLimit, enumerate_patterns

HUB_VERSION = "lo-solver-hub/0.1.0"
SOLVER_MEMORY_MB = {"exact": 768, "highs": 1024, "ortools": 1536, "cg": 1024}  # virtual-memory caps per solver process
MAX_PARALLEL_SOLVERS = 3
SOLVERS = {
    "exact": {"name": "LinearOpt Exact Engine", "module": "optimization.exact_engine",
              "objectives": exact_engine.SUPPORTED_OBJECTIVES, "constraints": {"max_pieces_per_pattern"}},
    "ortools": {"name": "Google OR-Tools CP-SAT", "module": "optimization.adapter_cpsat",
                "objectives": {"stock_count", "material_cost", "total_stock_length"}, "constraints": {"max_pieces_per_pattern"}},
    "highs": {"name": "HiGHS MIP", "module": "optimization.adapter_highs",
              "objectives": {"stock_count", "material_cost", "total_stock_length", "scrap_length", "distinct_patterns",
                             "reusable_remnant"}, "constraints": {"max_pieces_per_pattern"}},
    "cg": {"name": "HiGHS column generation (LP dual bound)", "module": "optimization.adapter_cg",
           "objectives": {"stock_count", "material_cost", "total_stock_length", "scrap_length", "distinct_patterns",
                          "reusable_remnant"}, "constraints": set(), "bound_provider": True},
}
UNAVAILABLE = {"scip": "SCIP adapter not installed in this runtime (planned, Phase 2)",
               "gurobi": "Requires a valid commercial Gurobi production license (not configured)"}
INJECTIONS = {"crash", "exception", "timeout", "invalid_output"}


def capabilities():
    out = [{"key": k, "name": v["name"], "objectives": sorted(v["objectives"]), "constraints": sorted(v["constraints"]),
            "available": True} for k, v in SOLVERS.items()]
    out += [{"key": k, "name": k.upper(), "available": False, "reason": r} for k, r in UNAVAILABLE.items()]
    return out


def _child(key, cp, budget, incumbent, inject, q, mem_mb=None, parent_pid=None):
    try:
        if parent_pid is not None:
            from execution_process import arm_parent_death
            arm_parent_death(parent_pid)
        mem = (mem_mb or SOLVER_MEMORY_MB[key]) * 1024 * 1024
        resource.setrlimit(resource.RLIMIT_AS, (mem, mem))
        if inject == "crash":
            os._exit(3)
        if inject == "exception":
            raise RuntimeError("injected solver exception")
        if inject == "timeout":
            time.sleep(budget + 120)
        mod = importlib.import_module(SOLVERS[key]["module"])
        res = mod.solve(cp, budget, incumbent)
        res["version"] = mod.version() if hasattr(mod, "version") else exact_engine.ENGINE_VERSION
        ru = resource.getrusage(resource.RUSAGE_SELF)
        res["peak_rss_mb"] = round(ru.ru_maxrss / 1024, 1)
        res["cpu_s"] = round(ru.ru_utime + ru.ru_stime, 3)
        if inject == "invalid_output" and res.get("plan"):
            s, c, r = res["plan"][0]
            c = list(c)
            c[next(i for i, v in enumerate(c) if v)] -= 1
            res["plan"][0] = (s, tuple(c), r)
            res["status"], res["levels_proven"] = "optimal", len(cp["objectives"])
        q.put((key, "ok", res))
    except BaseException as e:  # report everything, including MemoryError
        q.put((key, "error", f"{type(e).__name__}: {e}"))


def publish(cp, plan):
    pats = []
    for idx, (s, counts, reps) in enumerate(sorted(plan, key=lambda x: (-x[2], x[0], x[1]))):
        st = cp["stocks"][s]
        pats.append({"id": f"P{idx + 1:03d}", "stock": st["code"], "material": st["material"], "stock_length": st["L"],
                     "repetitions": reps,
                     "counts": {cp["parts"][i]["code"]: c for i, c in enumerate(counts) if c},
                     "segments": physical.layout(cp, s, counts), "metrics": physical.metrics(cp, s, counts)})
    return {"units": "0.01mm", "patterns": pats}


def _evaluate(cp, plan):
    """Publish + independently verify. Returns (published, report, key) or (None, report, None)."""
    pub = publish(cp, plan)
    rep = verifier.verify_plan(cp, pub)
    if rep["valid"] and rep["objective_values"] != physical.objective_values(cp, plan):
        rep["valid"] = False
        rep["errors"].append("objective recomputation mismatch between generator and verifier")
    key = objective_key(cp["objectives"], rep["objective_values"]) if rep["valid"] else None
    return pub, rep, key


def presolve(cp):
    diags = []
    for p in cp["parts"]:
        ok = [s for s in cp["stocks"] if s["material"] == p["material"] and s["avail"] != 0 and p["w"] <= s["C"]]
        if not ok:
            diags.append(f"Part {p['code']} ({p['l'] / 100:g} mm, {p['material']}) fits no available compatible stock "
                         f"after trims and kerf")
    mats = {p["material"] for p in cp["parts"]}
    for m in mats:
        stocks = [s for s in cp["stocks"] if s["material"] == m]
        if all(s["avail"] is not None for s in stocks):
            cap = sum(s["avail"] * s["C"] for s in stocks)
            need = sum(p["w"] * p["d"] for p in cp["parts"] if p["material"] == m)
            if need > cap:
                diags.append(f"Material {m}: total demanded length incl. kerf exceeds total available stock capacity")
    return diags


def select(cp, mode, requested):
    objs, cons = set(cp["objectives"]), set(cp["constraints"])
    compat, incompatible = [], []
    for k, v in SOLVERS.items():
        missing = sorted((objs - v["objectives"]) | (cons - v["constraints"]))
        (incompatible.append({"solver": k, "reason": f"unsupported: {missing}"}) if missing else compat.append(k))
    rationale = f"mode={mode}; capability-compatible: {compat}"
    if mode == "adaptive":
        pieces = sum(p["d"] for p in cp["parts"])
        try:
            n_pat = len(enumerate_patterns(cp, 20000))
        except PatternLimit:
            n_pat = None
        chosen = ["exact", "cg"] + (["highs"] if n_pat is not None else []) + (["ortools"] if pieces <= 600 else [])
        chosen = [c for c in chosen if c in compat]
        rationale += f"; patterns={n_pat if n_pat is not None else '>20000'}, pieces={pieces} -> {chosen}"
    else:
        chosen = [c for c in compat if not requested or c in requested]
        if "exact" in compat and "exact" not in chosen:
            chosen.append("exact")
            rationale += "; Exact Engine added as mandatory parallel fallback"
    return chosen, incompatible, rationale


def _solution_hash(plan):
    body = sorted([[s, list(c), r] for s, c, r in plan])
    return hashlib.sha256(json.dumps(body).encode()).hexdigest()


def run(cp, mode="exact", requested=None, time_limit=30, inject=None, on_event=None, is_cancelled=None):
    on_event = on_event or (lambda e: None)
    is_cancelled = is_cancelled or (lambda: False)
    inject = inject or {}
    t0 = time.monotonic()
    objs = cp["objectives"]
    res = {"hub": HUB_VERSION, "problem_hash": cp["hash"], "schema_version": cp["schema"], "cut_policy": cp["policy"],
           "mode": mode, "objectives": objs, "attempts": [], "diagnostics": [], "limitations": [],
           "fallback_activated": False, "timings": {}}

    def finish(status, best=None, levels=0, basis=None, lb1=None):
        res["status"] = status
        res["timings"]["total_s"] = round(time.monotonic() - t0, 4)
        if best:
            vals = best["report"]["objective_values"]
            res.update({"best_solver": best["solver"], "plan": best["published"], "verification": best["report"],
                        "solution_hash": _solution_hash(best["plan"])})
            res["objective_vector"] = [{"key": o, "value": vals[o], "proven": i < levels} for i, o in enumerate(objs)]
            ub1 = best["key"][0]
            if lb1 is not None:
                res["bounds"] = {"objective": objs[0], "upper": ub1, "lower": lb1,
                                 "gap": 0.0 if ub1 == lb1 else round((ub1 - lb1) / abs(ub1), 6) if ub1 else None}
            res["kpis"] = _kpis(cp, vals)
        res["proof_basis"] = basis
        return res

    if not cp["parts"]:
        res["kpis"] = _kpis(cp, physical.objective_values(cp, []))
        res["plan"] = {"units": "0.01mm", "patterns": []}
        res["objective_vector"] = [{"key": o, "value": 0, "proven": True} for o in objs]
        return finish("GLOBAL_OPTIMAL", basis="zero demand: the empty plan is trivially optimal")
    on_event({"stage": "PRESOLVE", "message": "Lossless aggregation and infeasibility screening"})
    diags = presolve(cp)
    res["timings"]["presolve_s"] = round(time.monotonic() - t0, 4)
    if diags:
        res["diagnostics"] = diags
        return finish("PROVEN_INFEASIBLE", basis="presolve: necessary feasibility conditions violated")

    candidates = []
    inc = exact_engine.construct(cp, deadline=t0 + min(5, time_limit))
    if inc:
        pub, rep, key = _evaluate(cp, inc)
        if key is not None:
            candidates.append({"solver": "constructive", "plan": inc, "published": pub, "report": rep, "key": key,
                               "levels": 0})
            res["timings"]["first_feasible_s"] = round(time.monotonic() - t0, 4)
            on_event({"stage": "INCUMBENT", "message": "Verified constructive incumbent", "objective": list(key)})
    root = exact_engine._lower_bounds(cp, [p["d"] for p in cp["parts"]], [o for o in objs if o in exact_engine.ADDITIVE])
    hub_lb = [root.get(o, 0) if o != "reusable_remnant" else None for o in objs] if root else None

    chosen, incompatible, rationale = select(cp, mode, requested or [])
    res["strategy"] = {"selected": chosen, "incompatible": incompatible, "rationale": rationale,
                       "unavailable": [{"solver": k, "reason": r} for k, r in UNAVAILABLE.items()]}
    budget = min(time_limit, 10) if mode == "fast" else time_limit
    budget = max(0.5, budget - (time.monotonic() - t0))
    ctx = mp.get_context("spawn")
    q = ctx.Queue(maxsize=max(1, len(chosen)))
    procs, started = {}, {}
    for key in chosen:
        inj = inject.get(key) if inject.get(key) in INJECTIONS else None
        p = ctx.Process(target=_child, args=(key, cp, budget, inc, inj, q, None, os.getpid()), daemon=True)
        p.start()
        procs[key], started[key] = p, time.monotonic()
        on_event({"stage": "RUNNING", "solver": key, "message": f"{SOLVERS[key]['name']} started"})
    pending = set(procs)
    hard_deadline = time.monotonic() + budget + 8
    cancelled = False
    full_proof = False
    duals = {}

    def record(key, outcome, payload):
        nonlocal full_proof
        att = {"solver": key, "name": SOLVERS[key]["name"],
               "version": payload.get("version") if isinstance(payload, dict) else None,
               "duration_s": round(time.monotonic() - started[key], 3), "injected": inject.get(key)}
        if outcome != "ok":
            att.update({"outcome": outcome, "error": payload})
        else:
            st = payload.get("status")
            att.update({"outcome": st, "levels_proven": payload.get("levels_proven", 0),
                        "lower_bound": payload.get("lower_bound"), "basis": payload.get("basis"),
                        "reason": payload.get("reason"), "model": payload.get("model"), "nodes": payload.get("nodes"),
                        "peak_rss_mb": payload.get("peak_rss_mb"), "cpu_s": payload.get("cpu_s"),
                        "memory_cap_mb": SOLVER_MEMORY_MB[key], "lp_bound": payload.get("lp_bound"),
                        "first_feasible_s": payload.get("first_feasible_s")})
            if payload.get("duals"):
                duals[key] = payload["duals"]
            if payload.get("plan"):
                pub, rep, okey = _evaluate(cp, payload["plan"])
                att["verified"] = okey is not None
                att["objective"] = list(okey) if okey else None
                if okey is None:
                    att["verification_errors"] = rep["errors"][:5]
                    res["diagnostics"].append(f"{key}: solution rejected by independent verifier")
                else:
                    candidates.append({"solver": key, "plan": payload["plan"], "published": pub, "report": rep,
                                       "key": okey, "levels": payload.get("levels_proven", 0)})
                    if payload.get("levels_proven", 0) == len(objs):
                        full_proof = True
        res["attempts"].append(att)
        on_event({"stage": "ATTEMPT", "solver": key, "message": f"{att['name']}: {att['outcome']}"})

    while pending:
        if is_cancelled():
            cancelled = True
            break
        try:
            key, outcome, payload = q.get(timeout=0.25)
            if key in pending:
                pending.discard(key)
                record(key, outcome, payload)
        except queue.Empty:
            pass
        for key in list(pending):
            p = procs[key]
            if not p.is_alive() and p.exitcode not in (0, None):
                pending.discard(key)
                record(key, "crashed", f"process exited with code {p.exitcode}")
        if full_proof and pending:
            for key in list(pending):
                pending.discard(key)
                record(key, "stopped", "terminated: another solver established a verified full proof")
        if time.monotonic() > hard_deadline:
            for key in list(pending):
                pending.discard(key)
                record(key, "timeout", "exceeded hard deadline; process terminated")
    for p in procs.values():
        if p.is_alive():
            p.terminate()
            p.join(1)
            if p.is_alive():
                p.kill()
        p.join(timeout=1)
    q.close()
    q.cancel_join_thread()
    if cancelled:
        res["diagnostics"].append("Cancelled by user")
        return finish("CANCELLED")

    on_event({"stage": "VERIFYING", "message": "Comparing verified candidates and proof claims"})
    ext_failed = all(a["outcome"] in ("crashed", "error", "timeout", "unknown", "incompatible")
                     for a in res["attempts"] if a["solver"] not in ("exact", "cg"))
    if not candidates:
        infeasible = [a for a in res["attempts"] if a["outcome"] == "infeasible"]
        if infeasible:
            return finish("PROVEN_INFEASIBLE", basis=f"{infeasible[0]['name']}: {infeasible[0].get('basis')}")
        failed = all(a["outcome"] in ("crashed", "error", "timeout") for a in res["attempts"])
        return finish("FAILED" if failed and res["attempts"] else "UNKNOWN")
    best = min(candidates, key=lambda c: c["key"])
    if best["solver"] == "exact" and ext_failed and any(a["solver"] != "exact" for a in res["attempts"]):
        res["fallback_activated"] = True
    levels, basis = 0, None
    for c in candidates:
        n = 0
        while n < c["levels"] and c["key"][n] == best["key"][n]:
            n += 1
        if n < c["levels"]:
            res["diagnostics"].append(f"{c['solver']}: optimality claim contradicted by a better verified solution; claim ignored")
        if n > levels:
            levels, basis = n, next(a.get("basis") for a in res["attempts"] if a["solver"] == c["solver"])
    cert = {}
    for k in ("stock_count", "total_stock_length"):  # L1-type certificate: profits = item weights
        lb = bounds.certify(cp, k, [p["w"] for p in cp["parts"]])
        if lb is not None:
            cert[k] = lb
    for ys in duals.values():
        for kind, y in ys.items():
            lb = bounds.certify(cp, kind, bounds.scaled(y))
            if lb is not None and lb > cert.get(kind, -1):
                cert[kind] = lb
    lvl = bounds.level_bounds(cp, cert)
    res["certified_bounds"] = lvl
    if hub_lb:
        hub_lb = [max(v, lvl[o]) if v is not None and o in lvl else v for v, o in zip(hub_lb, objs)]
    if hub_lb:
        n = 0
        while n < len(objs) and hub_lb[n] is not None and best["key"][n] == hub_lb[n]:
            n += 1
        if n > levels:
            levels, basis = n, "verified incumbent equals certified lower bound (exact-integer Farley/LP-dual certificate)"
    lbs = [hub_lb[0]] if hub_lb and hub_lb[0] is not None else []
    lbs += [a["lower_bound"][0] for a in res["attempts"] if a.get("lower_bound") and a.get("verified") is not False]
    lb1 = best["key"][0] if levels >= 1 else (max(lbs) if lbs else None)
    if levels < len(objs):
        res["limitations"].append(f"Objective levels proven: {levels}/{len(objs)}; remaining levels are feasible, not proven optimal")
    return finish("GLOBAL_OPTIMAL" if levels == len(objs) else "FEASIBLE_NOT_PROVEN", best, levels, basis, lb1)


def _kpis(cp, vals):
    pieces = sum(p["d"] for p in cp["parts"])
    parts_len = sum(p["l"] * p["d"] for p in cp["parts"])
    total = vals["total_stock_length"]
    return {"stock_count": vals["stock_count"], "pieces": pieces, "total_stock_length": total, "parts_length": parts_len,
            "scrap_length": vals["scrap_length"], "reusable_remnant": vals["reusable_remnant"],
            "utilization": round(parts_len / total, 6) if total else None,
            "scrap_pct": round(vals["scrap_length"] / total, 6) if total else None,
            "material_cost": vals["material_cost"], "distinct_patterns": vals["distinct_patterns"],
            "currency": cp["currency"], "units": "0.01mm", "cost_units": "cents"}
