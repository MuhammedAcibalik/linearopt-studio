"""LinearOpt Solver Hub — intelligent multi-solver orchestrator with process isolation and independent verification."""
import hashlib
import importlib
import json
import multiprocessing as mp
import os
import queue
import resource
import time

from . import certification, exact_engine, physical, verifier, primal
from .canonical import objective_key
from .patterns import PatternLimit, enumerate_patterns

HUB_VERSION = "lo-solver-hub/0.3.0"
SOLVER_MEMORY_MB = {"exact": 768, "highs": 1024, "ortools": 1536, "cg": 1024}  # virtual-memory caps per solver process
MAX_PARALLEL_SOLVERS = 4
SOLVERS = {
    "exact": {"name": "LinearOpt Exact Engine", "module": "optimization.exact_engine",
              "objectives": exact_engine.SUPPORTED_OBJECTIVES, "constraints": {"max_pieces_per_pattern"}},
    "ortools": {"name": "Google OR-Tools CP-SAT", "module": "optimization.adapter_cpsat",
                "objectives": {"stock_count", "material_cost", "total_stock_length"}, "constraints": {"max_pieces_per_pattern"}},
    "highs": {"name": "HiGHS MIP", "module": "optimization.adapter_highs",
              "objectives": {"stock_count", "material_cost", "total_stock_length", "scrap_length", "distinct_patterns",
                             "reusable_remnant"}, "constraints": {"max_pieces_per_pattern"}},
    "cg": {"name": "HiGHS column generation (LP dual bound)", "module": "optimization.adapter_cg",
           "objectives": {"stock_count", "material_cost", "total_stock_length", "scrap_length"},
           "constraints": set(), "bound_provider": True},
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
    rejected = {"valid": False, "errors": ["invalid or oversized raw solver plan"], "objective_values": {}}
    if not isinstance(plan, (list, tuple)) or len(plan) > 20000:
        return None, rejected, None
    segments = 0
    try:
        for s, counts, reps in plan:
            if type(s) is not int or not 0 <= s < len(cp["stocks"]) or type(reps) is not int or reps <= 0 or not physical.fits(cp, s, counts):
                return None, rejected, None
            segments += 2 * sum(counts) + 6
            if segments > 100000:
                return None, rejected, None
    except (ValueError, TypeError, IndexError, KeyError):
        return None, rejected, None
    pub = publish(cp, plan)
    rep = verifier.verify_plan(cp, pub)
    if rep["valid"] and rep["objective_values"] != physical.objective_values(cp, plan):
        rep["valid"] = False
        rep["errors"].append("objective recomputation mismatch between generator and verifier")
    key = objective_key(cp["objectives"], rep["objective_values"]) if rep["valid"] else None
    return pub, rep, key


def inspect_evidence(cp, solver, payload):
    """A verified primal and a solver claim are separate pieces of evidence."""
    att = {"solver": solver, "name": SOLVERS[solver]["name"], "proof_trust": "solver_report_only"}
    if not isinstance(payload, dict):
        return {**att, "outcome": "error", "error": "invalid solver payload"}, None, {}
    status = payload.get("status", "unknown")
    if status not in ("optimal", "feasible", "infeasible", "unknown", "incompatible", "error"):
        return {**att, "outcome": "error", "solver_reported_status": "invalid", "error": "invalid solver status"}, None, {}
    att.update({"outcome": status, "solver_reported_status": status,
        **{k: payload.get(k) for k in ("version", "lower_bound", "basis", "reason", "model", "nodes", "peak_rss_mb", "cpu_s", "lp_bound", "first_feasible_s")},
        "memory_cap_mb": SOLVER_MEMORY_MB[solver]})
    att["solver_runtime_s"] = payload.get("duration_s")
    claimed = payload.get("levels_proven", 0)
    att["solver_reported_levels"] = claimed if type(claimed) is int and 0 <= claimed <= len(cp["objectives"]) else None
    att["levels_proven"] = 0  # independently certified levels belong to the Hub, never the adapter
    candidate = None
    if payload.get("plan") is not None:
        pub, report, key = _evaluate(cp, payload["plan"])
        att.update(verified=key is not None, objective=list(key) if key is not None else None)
        if key is None:
            att["verification_errors"] = report["errors"][:5]
        else:
            candidate = {"solver": solver, "plan": payload["plan"], "published": pub, "report": report, "key": key,
                         "reported_levels": att["solver_reported_levels"] or 0}
            if "objective" in payload and payload["objective"] != list(key):
                att["reported_objective_rejected"] = True
    return att, candidate, payload.get("duals") or {}


def _complete(cp, res, started, status, best=None, proof=None):
    res["status"] = status
    res.setdefault("timings", {})["total_s"] = round(time.monotonic() - started, 4)
    if proof:
        res["certification"] = proof
        for record in proof.get("level_records", []):
            record["proven_by_s"] = res["timings"].get("prefix_proven_by_s", {}).get(str(proof["level_records"].index(record)), res["timings"]["total_s"])
        res["proof_basis"] = proof.get("method") or proof.get("guarantee")
    else:
        res["proof_basis"] = None
    if best:
        values = best["report"]["objective_values"]
        levels = proof["levels_proven"] if proof else 0
        res.update(best_solver=best["solver"], plan=best["published"], verification=best["report"], solution_hash=_solution_hash(best["plan"]))
        res["objective_vector"] = [{"key": o, "value": values[o], "proven": i < levels} for i, o in enumerate(cp["objectives"])]
        res["kpis"] = _kpis(cp, values)
        if proof:
            lower, upper = proof.get("primary_lower"), best["key"][0]
            res["certified_bounds"] = {k: v for k, v in proof.get("unconditional_bounds", {}).items() if k in cp["objectives"]}
            if lower is not None:
                res["bounds"] = {"objective": cp["objectives"][0], "upper": upper, "lower": lower,
                    "normalization": "minimization_key", "gap": 0.0 if upper == lower else round((upper - lower) / abs(upper), 6) if upper else None}
    verify_started = time.monotonic()
    certification.verify_result(cp, res)
    res["timings"]["final_verification_s"] = round(time.monotonic() - verify_started, 4)
    res["timings"]["total_s"] = round(time.monotonic() - started, 4)
    if proof:
        for record in proof.get("level_records", []):
            record["proven_by_s"] = res["timings"].get("prefix_proven_by_s", {}).get(str(proof["level_records"].index(record)), res["timings"]["total_s"])
    return res


def finalize(cp, candidates, res=None, duals=None, started=None):
    """Shared production/test aggregation: only independently checked evidence has proof authority."""
    started = started or time.monotonic()
    res = res if res is not None else {"hub": HUB_VERSION, "objectives": cp["objectives"], "attempts": [], "diagnostics": [], "limitations": []}
    best = min(candidates, key=lambda c: c["key"]) if candidates else None
    for candidate in candidates:
        n = candidate.get("reported_levels", 0)
        if n and best and candidate["key"][:n] != best["key"][:n]:
            res["diagnostics"].append(candidate["solver"] + ": solver proof claim contradicted by a verified candidate")
    proof_started = time.monotonic()
    proof = certification.certify(cp, best["key"] if best else None, duals)
    res.setdefault("timings", {})["certification_s"] = round(time.monotonic() - proof_started, 4)
    if not best:
        failed = bool(res["attempts"]) and all(a["outcome"] in ("crashed", "error", "timeout") for a in res["attempts"])
        return _complete(cp, res, started, "PROVEN_INFEASIBLE" if proof["infeasible"] else "FAILED" if failed else "UNKNOWN", proof=proof)
    external = [a for a in res["attempts"] if a["solver"] not in ("exact", "cg")]
    res["fallback_activated"] = best["solver"] == "exact" and bool(external) and all(a["outcome"] in ("crashed", "error", "timeout", "unknown", "incompatible") or a.get("verified") is False for a in external)
    if proof["levels_proven"] < len(cp["objectives"]):
        res["limitations"].append(f"Independently proven objective prefix: {proof['levels_proven']}/{len(cp['objectives'])}; solver OPTIMAL is a separate, trusted-model report")
    return _complete(cp, res, started, "GLOBAL_OPTIMAL" if proof["levels_proven"] == len(cp["objectives"]) else "FEASIBLE_NOT_PROVEN", best, proof)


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
            n_pat = len(enumerate_patterns(cp, 20000, deadline=time.monotonic() + .05))
        except PatternLimit:
            n_pat = None
        chosen = ["exact", "cg"] + (["highs"] if n_pat is not None else []) + (["ortools"] if pieces <= 600 else [])
        chosen = [c for c in chosen if c in compat]
        if not chosen and "highs" in compat:
            chosen = ["highs"]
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

    initial = certification.initial_proof(cp)
    res["timings"]["first_independent_bound_s"] = round(time.monotonic() - t0, 4)
    if initial["guarantee"] == "independent_infeasibility":
        return _complete(cp, res, t0, "PROVEN_INFEASIBLE", proof=initial)
    if not cp["parts"]:
        pub = {"units": "0.01mm", "patterns": []}
        report = verifier.verify_plan(cp, pub)
        candidate = {"solver": "constructive", "plan": [], "published": pub, "report": report,
                     "key": tuple(0 for _ in objs)}
        return finalize(cp, [candidate], res, started=t0)
    on_event({"stage": "PRESOLVE", "message": "Lossless aggregation and infeasibility screening"})
    diags = presolve(cp)
    res["timings"]["presolve_s"] = round(time.monotonic() - t0, 4)
    if diags:
        res["diagnostics"] = diags

    candidates = []
    inc = exact_engine.construct(cp, deadline=t0 + min(5, time_limit))
    if inc:
        pub, rep, key = _evaluate(cp, inc)
        if key is not None:
            candidates.append({"solver": "constructive", "plan": inc, "published": pub, "report": rep, "key": key,
                               "levels": 0})
            res["timings"]["first_feasible_s"] = round(time.monotonic() - t0, 4)
            res["timings"]["best_incumbent_s"] = res["timings"]["first_feasible_s"]
            on_event({"stage": "INCUMBENT", "message": "Verified constructive incumbent", "objective": list(key)})
        else:
            inc = None
    improved = primal.improve(cp, inc, min(t0 + time_limit * .1, time.monotonic() + 1.0))
    if improved is not None and improved != inc:
        pub, rep, key = _evaluate(cp, improved)
        if key is not None and (not candidates or key < min(c["key"] for c in candidates)):
            inc = improved
            candidates.append({"solver": "constructive", "plan": inc, "published": pub, "report": rep, "key": key})
            res["timings"]["best_incumbent_s"] = round(time.monotonic() - t0, 4)
            on_event({"stage": "INCUMBENT", "message": "Verified deterministic local improvement", "objective": list(key)})
    res["timings"]["heuristics_s"] = round(time.monotonic() - t0 - res["timings"]["presolve_s"], 4)
    select_started = time.monotonic()
    chosen, incompatible, rationale = select(cp, mode, requested or [])
    res["timings"]["selection_s"] = round(time.monotonic() - select_started, 4)
    res["strategy"] = {"selected": chosen, "incompatible": incompatible, "rationale": rationale,
                       "unavailable": [{"solver": k, "reason": r} for k, r in UNAVAILABLE.items()]}
    budget = min(time_limit, 10) if mode == "fast" else time_limit
    budget = max(0.5, budget - (time.monotonic() - t0))
    ctx = mp.get_context("spawn")
    q = ctx.Queue(maxsize=max(1, len(chosen)))
    from worker_resources import capacity
    parallel = min(MAX_PARALLEL_SOLVERS, max(1, capacity().cpu_units // 1000))
    res["strategy"]["parallel_limit"] = parallel
    procs, started = {}, {}
    waiting = list(chosen)
    # All waves share one deadline, rather than granting each a fresh job budget.
    solver_deadline = time.monotonic() + budget
    hard_deadline = solver_deadline + 8

    def launch(key):
        inj = inject.get(key) if inject.get(key) in INJECTIONS else None
        p = ctx.Process(target=_child, args=(key, cp, max(.01, solver_deadline - time.monotonic()), inc, inj, q, None, os.getpid()), daemon=True)
        p.start()
        procs[key], started[key] = p, time.monotonic()
        on_event({"stage": "RUNNING", "solver": key, "message": f"{SOLVERS[key]['name']} started"})
    pending = set(chosen)
    cancelled = False
    full_proof = False
    duals = {}

    def record(key, outcome, payload):
        nonlocal full_proof, inc
        if outcome != "ok":
            att = {"solver": key, "name": SOLVERS[key]["name"], "outcome": outcome, "error": payload}
        else:
            att, candidate, ys = inspect_evidence(cp, key, payload)
            if ys:
                duals[key] = ys
            if candidate:
                candidates.append(candidate)
                if inc is None or candidate["key"] < objective_key(objs, physical.objective_values(cp, inc)):
                    inc = candidate["plan"]  # independently verified; only later waves inherit it
                    res["timings"]["best_incumbent_s"] = round(time.monotonic() - t0, 4)
                if "first_feasible_s" not in res["timings"]:
                    res["timings"]["first_feasible_s"] = round(time.monotonic() - t0, 4)
                # Cheap checked relaxations can stop the race. A raw proof flag,
                # solver lower bound or unverifiable OPTIMAL can never do so.
                checked = certification.evaluate_certificates(cp, initial["certificates"], candidate["key"])
                for i in range(checked["levels_proven"]):
                    res["timings"].setdefault("prefix_proven_by_s", {}).setdefault(str(i), round(time.monotonic() - t0, 4))
                full_proof = checked["levels_proven"] == len(objs)
        att.update(duration_s=round(time.monotonic() - started.get(key, time.monotonic()), 3), injected=inject.get(key))
        res["attempts"].append(att)
        on_event({"stage": "ATTEMPT", "solver": key, "message": f"{att['name']}: {att['outcome']}"})

    wait_started = time.monotonic()
    try:
        while pending:
            # Reap completed processes before using their slot. A queued solver never
            # overlaps a still-live predecessor, including queue feeder shutdown.
            for key in procs.keys() - pending:
                procs[key].join(timeout=0)
            while waiting and sum(p.is_alive() for p in procs.values()) < parallel:
                key = waiting.pop(0)
                if time.monotonic() >= solver_deadline:
                    pending.discard(key)
                    record(key, "timeout", "shared solver budget exhausted before launch")
                else:
                    launch(key)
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
            for key in list(pending & procs.keys()):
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
    finally:
        res["timings"]["solver_wait_s"] = round(time.monotonic() - wait_started, 4)
        cleanup_started = time.monotonic()
        for p in procs.values():
            if p.is_alive():
                p.terminate()
                p.join(1)
                if p.is_alive():
                    p.kill()
            p.join(timeout=1)
        q.close()
        q.cancel_join_thread()
        res["timings"]["solver_cleanup_s"] = round(time.monotonic() - cleanup_started, 4)
    if cancelled:
        res["diagnostics"].append("Cancelled by user")
        return _complete(cp, res, t0, "CANCELLED")

    on_event({"stage": "VERIFYING", "message": "Comparing verified candidates and proof claims"})
    return finalize(cp, candidates, res, duals, t0)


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
