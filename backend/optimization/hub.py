"""LinearOpt Solver Hub â€” intelligent multi-solver orchestrator with process isolation and independent verification."""
import hashlib
import importlib
import json
import multiprocessing as mp
import os
import resource
import time
from pathlib import Path
from tempfile import TemporaryDirectory

from . import certification, divisor_fill, exact_engine, full_load, physical, verifier, primal, sparse_plan
from .canonical import objective_key
from .patterns import PatternLimit, enumerate_patterns
from .solver_process import (MIB, SolverMailbox, classify_exit, EXACT_S_RESEARCH_MODE, EXACT_T_RESEARCH_MODE,
                             EXACT_P03_RESEARCH_MODE, EXACT_P04_RESEARCH_MODE, EXACT_P04R_RESEARCH_MODE,
                             EXACT_P04R2_RESEARCH_MODE, EXACT_P06_RESEARCH_MODE, EXACT_P06R_RESEARCH_MODE,
                             EXACT_021_RESEARCH_MODE, EXACT_021R2_RESEARCH_MODE, AMI_RESEARCH_MODES, MARGINAL_RESEARCH_MODES, CLOSURE_MODE,
                             RETENTION_RESEARCH_MODES, TIMED_RESEARCH_MODES,
                             UNIFIED_RESEARCH_MODES,
                             INDUSTRIAL_RESEARCH_MODES, AFFINE_RESEARCH_MODES,
                             exact_research_enabled, exact_research_mode, exception_reason, job_memory_events,
                             linux_metrics, own_metrics, private_json, signal_name)

HUB_VERSION = "lo-solver-hub/0.4.0"
P06R_FEATURES = frozenset(("q1_primal", "q2_master", "q3_support"))
SOLVER_MEMORY_MB = {"exact": 768, "highs": 1024, "ortools": 1536, "cg": 1024}  # virtual-memory caps per solver process
MAX_PARALLEL_SOLVERS = 4
RESEARCH_CONSTRUCT_FRACTION = 0.2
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


def _child(key, cp, budget, incumbent, inject, mailbox, mem_mb=None, parent_pid=None, solver_deadline=None,
           requested_time_limit=None, legacy_fallback=False, quality_primal=False, purchase_features=(),
           skip_unreachable_leaves=False):
    # Release reserved headroom after traceback unwinding so a MemoryError
    # can still be reported synchronously under the unchanged RLIMIT_AS.
    emergency = bytearray(MIB)
    research = key == "exact" and exact_research_enabled()
    version = exact_engine.ENGINE_VERSION if key == "exact" and not research else None
    failure = None
    started = time.monotonic()
    try:
        if parent_pid is not None:
            from execution_process import arm_parent_death
            arm_parent_death(parent_pid)
        mem = (mem_mb if mem_mb is not None else SOLVER_MEMORY_MB[key]) * MIB
        resource.setrlimit(resource.RLIMIT_AS, (mem, mem))
        if inject == "crash":
            os._exit(3)
        if inject == "exception":
            raise RuntimeError("injected solver exception")
        if inject == "timeout":
            time.sleep(budget + 120)
        module = "optimization.exact_k_hub_adapter" if research else SOLVERS[key]["module"]
        mod = importlib.import_module(module)
        version = mod.version() if hasattr(mod, "version") else version
        deterministic_cg = key == "cg" and mod.deterministic_search(cp)
        strict = exact_research_mode() in TIMED_RESEARCH_MODES
        if (research or deterministic_cg or strict) and solver_deadline is not None:
            budget = min(budget, max(0, solver_deadline - time.monotonic()))
        solving = time.monotonic()
        options = {"requested_time_limit": requested_time_limit} if deterministic_cg or (strict and key == "cg") else {}
        if key == "cg" and quality_primal:
            options["quality_primal"] = True
        if key == "cg" and purchase_features:
            options["purchase_features"] = purchase_features
            if exact_research_mode() in RETENTION_RESEARCH_MODES:
                saved = SolverMailbox(mailbox.path.with_suffix(".checkpoint"))

                def checkpoint(rows):
                    wire = [(j, tuple((i, n) for i, n in enumerate(a) if n), q) for j, a, q in rows]
                    saved.put(("cg", "checkpoint", sparse_plan.payload(cp, wire)))

                options["checkpoint"] = checkpoint
        if key == "exact" and research and legacy_fallback:
            options["legacy_fallback"] = True
        if key == "exact" and not research and skip_unreachable_leaves:
            options["skip_unreachable_leaves"] = True
        if strict and budget <= 0:
            res = {"status": "unknown", "stop_reason": "nominal_budget_exhausted"}
        else:
            res = mod.solve(cp, budget, incumbent, **options)
        solved = time.monotonic()
        solve_s = round(solved - solving, 6)
        if inject == "invalid_output" and res.get("plan"):
            if isinstance(res["plan"], sparse_plan.SparsePlan):
                res["plan"] = res["plan"].dense()
            stock, counts, reps = res["plan"][0]
            counts = list(counts)
            counts[next(i for i, count in enumerate(counts) if count)] -= 1
            res["plan"][0] = (stock, tuple(counts), reps)
            res["status"], res["levels_proven"] = "optimal", len(cp["objectives"])
        serialization_s = None
        if isinstance(res.get("plan"), sparse_plan.SparsePlan):
            encoding_started = time.monotonic()
            res["plan"] = sparse_plan.payload(cp, res["plan"].rows)
            serialization_s = round(time.monotonic() - encoding_started, 6)
        elif (research or deterministic_cg) and isinstance(res.get("plan"), (tuple, list)):
            encoding_started = time.monotonic()
            encoded = sparse_plan.encode(cp, res["plan"])
            if deterministic_cg and type(encoded) is dict:
                try:
                    sparse_plan.decode(cp, encoded)
                except ValueError:
                    encoded = res["plan"]
            res["plan"] = encoded
            serialization_s = round(time.monotonic() - encoding_started, 6)
    except Exception as exc:
        failure = type(exc).__name__
    del emergency

    diagnostics = {**own_metrics(), "version": version, "exception": failure,
                   "solver_wall_s": round(time.monotonic() - started, 6)}
    if failure:
        diagnostics["reason"] = exception_reason(failure, diagnostics)
        report = (key, "resource_limited" if failure == "MemoryError" else "error", diagnostics)
    else:
        diagnostics["reason"] = res.get("stop_reason") or "solver_returned"
        if diagnostics["reason"] == "search_memory_error":
            diagnostics.update(exception="MemoryError", reason=exception_reason("MemoryError", diagnostics))
        if strict:
            diagnostics.update(child_start=started, solve_start=solving, solve_end=solved,
                               search_deadline=solver_deadline, effective_solver_budget_s=budget)
        diagnostics["search"] = {k: res[k] for k in (
            "nodes", "max_search_depth", "search_depth_limit", "patterns_generated", "pattern_generation_s",
            "memo_entries", "memo_limit", "bound_cache_hits", "bound_cache_misses",
            "q_purchase_outcome", "q_sparse_recoveries", "r_route", "r_decision",
            "r_candidate", "r_compact_recovered", "s_candidate", "s_neighborhood",
            "residual_candidate", "arc_candidate", "arc_nodes", "arc_arcs", "p03") if k in res}
        diagnostics.update(solve_s=solve_s, process_setup_s=round(solving - started, 6),
                           mailbox_write_started_ns=time.monotonic_ns())
        if research:
            diagnostics["effective_solver_budget_s"] = round(budget, 6)
        if serialization_s is not None:
            diagnostics["plan_encoding_s"] = serialization_s
        res.update(version=version, peak_rss_mb=(round(diagnostics["peak_rss_bytes"] / MIB, 1)
                                                if diagnostics.get("peak_rss_bytes") is not None else None),
                   cpu_s=diagnostics["cpu_s"], process_observation=diagnostics)
        report = (key, "ok", res)
    try:
        mailbox.put(report)
    except (OSError, TypeError, ValueError, MemoryError) as exc:
        # A failed/oversized reply is never retried as a success. A tiny
        # typed record uses the same atomic transport after partial cleanup.
        diagnostics.update(reason="ipc_write_error", exception=type(exc).__name__)
        mailbox.put((key, "ipc_error", diagnostics))


def publish(cp, plan):
    pats = []
    sparse = isinstance(plan, sparse_plan.SparsePlan)
    rows = sorted(plan.rows, key=lambda x: (-x[2], *sparse_plan.ordering(x))) if sparse else sorted(plan, key=lambda x: (-x[2], x[0], x[1]))
    for idx, (s, counts, reps) in enumerate(rows):
        st = cp["stocks"][s]
        positive = counts if sparse else ((i, c) for i, c in enumerate(counts) if c)
        pats.append({"id": f"P{idx + 1:03d}", "stock": st["code"], "material": st["material"], "stock_length": st["L"],
                     "repetitions": reps,
                     "counts": {cp["parts"][i]["code"]: c for i, c in positive},
                     "segments": physical.sparse_layout(cp, s, counts) if sparse else physical.layout(cp, s, counts),
                     "metrics": physical.sparse_metrics(cp, s, counts) if sparse else physical.metrics(cp, s, counts)})
    return {"units": "0.01mm", "patterns": pats}


def _evaluate(cp, plan):
    """Publish + independently verify. Returns (published, report, key) or (None, report, None)."""
    rejected = {"valid": False, "errors": ["invalid or oversized raw solver plan"], "objective_values": {}}
    if isinstance(plan, sparse_plan.SparsePlan):
        pub = publish(cp, plan)
        rep = verifier.verify_plan(cp, pub)
        if rep["valid"] and rep["objective_values"] != sparse_plan.objectives(cp, plan):
            rep["valid"] = False
            rep["errors"].append("objective recomputation mismatch between generator and verifier")
        return pub, rep, objective_key(cp["objectives"], rep["objective_values"]) if rep["valid"] else None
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


def _recover_checkpoint(cp, mailbox):
    """Read one atomic, job-private primal. Never trust child bounds or objectives."""
    try:
        solver, kind, body = SolverMailbox(mailbox.path.with_suffix(".checkpoint")).read()
        if solver == "cg" and kind == "checkpoint":
            return sparse_plan.decode(cp, body)
    except (OSError, ValueError, TypeError, MemoryError):
        pass
    return None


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
        evaluation_started = time.monotonic()
        plan = payload["plan"]
        recovery = False
        if (solver == "highs" and status == "feasible" and type(payload.get("model")) is dict
                and type(claimed) is int and claimed == 0
                and not {"lower_bound", "lp_bound", "duals"}.intersection(payload)):
            method = payload["model"].get("method")
            recovery = ((method == "full_load_recovery" and full_load.scope(cp) is not None)
                        or (method == "divisor_recovery" and divisor_fill.target(cp) is not None))
        if type(plan) is dict and (recovery or (solver == "exact" and exact_research_enabled())
                                   or (solver == "cg" and exact_research_mode() in INDUSTRIAL_RESEARCH_MODES)):
            try:
                plan = sparse_plan.decode(cp, plan)
            except ValueError:
                plan = None
        pub, report, key = _evaluate(cp, plan)
        att["candidate_evaluation_s"] = round(time.monotonic() - evaluation_started, 6)
        att.update(verified=key is not None, objective=list(key) if key is not None else None)
        if key is None:
            att["verification_errors"] = report["errors"][:5]
        else:
            candidate = {"solver": solver, "plan": plan, "published": pub, "report": report, "key": key,
                         "reported_levels": att["solver_reported_levels"] or 0}
            if "objective" in payload and payload["objective"] != list(key):
                att["reported_objective_rejected"] = True
    return att, candidate, payload.get("duals") or {}


def _complete(cp, res, started, status, best=None, proof=None, *, deadline=None, is_cancelled=None):
    clock = res.get("timings", {}).get("runtime_021r")
    if is_cancelled and is_cancelled():
        status, best, proof = "CANCELLED", None, None
    if status == "CANCELLED":
        is_cancelled = None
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
        res.update(best_solver=best["solver"], plan=best["published"], verification=best["report"], solution_hash=_solution_hash(best["plan"]))
        res["kpis"] = _kpis(cp, values)
        certification.set_primal_proof(cp, res, values, proof)
    verify_started = time.monotonic()
    replay_timings = {}
    if deadline is None:
        certification.verify_result(cp, res, timings=replay_timings, is_cancelled=is_cancelled)
    else:
        certification.verify_live_result(cp, res, timings=replay_timings, deadline=deadline,
                                         reserve_s=0.5, is_cancelled=is_cancelled)
    proof = res.get("certification")
    res["timings"]["hub_replay"] = replay_timings
    res["timings"]["final_verification_s"] = round(time.monotonic() - verify_started, 4)
    res["timings"]["total_s"] = round(time.monotonic() - started, 4)
    if proof:
        for record in proof.get("level_records", []):
            record["proven_by_s"] = res["timings"].get("prefix_proven_by_s", {}).get(str(proof["level_records"].index(record)), res["timings"]["total_s"])
    if clock is not None:
        end = time.monotonic()
        if "seed_start" in clock:
            clock.setdefault("seed_end", verify_started)
        if status == "CANCELLED":
            clock.setdefault("cancel_observed", verify_started)
            clock["cancel_end"] = end
        clock.update(replay_start=verify_started, replay_end=end, end=end, outcome=res["status"],
                     nominal_excess_s=max(0., end - clock["nominal_end"]),
                     hard_violation=end > clock["hard_end"])
    return res


def _reserve_support_window(cp, rows, key, mode):
    """Reserve inside the existing nominal time, including compact reducible seeds."""
    from .exact_residual_exchange import MAX_SPARSE_CELLS, MAX_SPARSE_ROWS

    goals = cp["objectives"]
    width = len(cp["parts"])
    if (width < 64 or not 1 < rows <= MAX_SPARSE_ROWS or rows * width > MAX_SPARSE_CELLS
            or "distinct_patterns" not in goals[1:]):
        return False
    return rows >= 192 or (mode == CLOSURE_MODE and key[goals.index("distinct_patterns")] > 1)


def _refine_residual(cp, best, proof, search_end, is_cancelled, *, protect_support=False, parity_support=False,
                     adaptive_moves=False, stats=None):
    """Spend bounded time on the first independently unproven residual or support goal."""
    proven = proof["levels_proven"] if proof is not None else 0
    level = proven
    if protect_support and proven < len(cp["objectives"]) and "distinct_patterns" in cp["objectives"]:
        level = max(proven, cp["objectives"].index("distinct_patterns"))
    if (not 0 < level < len(cp["objectives"])
            or cp["objectives"][level] not in ("scrap_length", "reusable_remnant", "distinct_patterns")):
        return best, proof
    from .exact_k_budget import Budget, Stop
    from .exact_residual_exchange import refine_large

    now = time.monotonic()
    search_end = min(search_end, now + .32)
    if search_end - now < .12 or is_cancelled():
        if stats is not None:
            stats["stop"] = "insufficient_window" if search_end - now < .12 else "cancelled"
        return best, proof
    phase = Budget(min(search_end - .09, now + .20), 200_000)
    closure = proof is None and exact_research_mode() == CLOSURE_MODE
    accepted = None

    def accept_batch(plan):
        # No fixed face has been certified here. A better earlier objective
        # is a primal improvement. finalize checks it against retained proofs
        # outside this optional search's interruption handler.
        nonlocal accepted
        if time.monotonic() >= search_end or is_cancelled():
            return False
        pub, report, key = _evaluate(cp, plan)
        if key is None or key >= best["key"] or time.monotonic() >= search_end or is_cancelled():
            return False
        accepted = dict(solver="constructive", plan=plan, published=pub, report=report, key=key, levels=0)
        return True

    try:
        plan = refine_large(cp, best["plan"], cp["objectives"][level], phase, is_cancelled,
                            parity_index=parity_support, adaptive_moves=adaptive_moves, stats=stats,
                            work_limited=proof is None,
                            weighted=proof is None and exact_research_mode() in RETENTION_RESEARCH_MODES,
                            repack=closure, accept_batch=accept_batch if closure else None)
        if accepted is not None:
            return accepted, None
        if plan is not None and time.monotonic() < search_end and not is_cancelled():
            pub, report, key = _evaluate(cp, plan)
            if key is not None and key[:level] == best["key"][:level] and key[level] < best["key"][level]:
                if proof is None:
                    if time.monotonic() < search_end and not is_cancelled():
                        return {**best, "plan": plan, "published": pub, "report": report, "key": key}, None
                    return best, None
                replay = certification.replay_on_primal(cp, proof, key, search_end, is_cancelled)
                if replay["levels_proven"] >= proven:
                    return {**best, "plan": plan, "published": pub, "report": report, "key": key}, replay
    except (Stop, certification.Uncertified, MemoryError, ValueError):
        pass
    return best, proof


def _remnant_candidate(cp, incumbent_key, search_end, is_cancelled, stats):
    """Keep a verified remnant-first seed in the parent, independent of native stops."""
    from .exact_k_budget import Budget, Stop
    from .support_repack import remnant_singletons

    slot = Budget(min(search_end, time.monotonic() + .03), 25_000)
    try:
        plan = remnant_singletons(cp, slot, is_cancelled)
        if not plan:
            stats["stop"] = "outside_scope"
            return None
        pub, report, key = _evaluate(cp, plan)
        slot.tick(0)
        stats["stop"] = "complete"
        if key is None or (incumbent_key is not None and key >= incumbent_key) or is_cancelled():
            return None
        stats["retained"] = True
        return dict(solver="constructive", plan=plan, published=pub, report=report, key=key, levels=0)
    except Stop as error:
        stats["stop"] = str(error)
    except (ValueError, MemoryError):
        stats["stop"] = "resource_or_admission"
    finally:
        stats["work"] = slot.work
    return None


def _terminal_purchase(cp, best, search_end, is_cancelled, stats):
    """Try stock exchanges on the actual winning plan, including Exact replies."""
    from . import exact_p06r_primal as admission
    from .exact_purchase_r2 import repair

    if (len(cp["parts"]) > admission.MAX_PARTS or len(cp["stocks"]) > admission.MAX_STOCKS
            or sum(p["d"] for p in cp["parts"]) > admission.MAX_PIECES):
        stats["stop"] = "outside_purchase_scope"
        return None
    now = time.monotonic()
    if search_end - now < .12 or is_cancelled():
        stats["stop"] = "insufficient_window" if search_end - now < .12 else "cancelled"
        return None
    try:
        plan, trace = repair(cp, best["plan"], min(now + .20, search_end - .09),
                             work_limit=200_000, terminal=True, is_cancelled=is_cancelled)
        stats.update(trace)
        if plan is best["plan"] or time.monotonic() >= search_end or is_cancelled():
            return None
        pub, report, key = _evaluate(cp, plan)
    except (MemoryError, ValueError):
        stats["stop"] = "resource_or_admission"
        return None
    if key is None or key >= best["key"] or time.monotonic() >= search_end or is_cancelled():
        return None
    stats["retained"] = True
    # A new primal cannot inherit a solver's optimality claim.
    return dict(solver="constructive", plan=plan, published=pub, report=report, key=key, levels=0)


def _check_proven_prefix(key, retained, objectives=None):
    """Reject contradictions with checked optima and comparable lower bounds."""
    if retained is not None and key is not None:
        prior, proof = retained
        levels = proof["levels_proven"]
        if tuple(key[:levels]) < tuple(prior[:levels]):
            raise certification.Uncertified("verified_primal_contradicts_proven_prefix")
        if objectives is not None:
            floors = proof.get("unconditional_bounds", {})
            if any(goal in floors and key[i] < floors[goal] for i, goal in enumerate(objectives)):
                raise certification.Uncertified("verified_primal_contradicts_lower_bound")
            for row in proof.get("conditional_bounds", ()):
                prefix = tuple(row["prefix"])
                if tuple(key[:len(prefix)]) == prefix and key[len(prefix)] < row["lower"]:
                    raise certification.Uncertified("verified_primal_contradicts_conditional_bound")


def finalize(cp, candidates, res=None, duals=None, started=None, is_cancelled=None, *, deadline=None, initial=None,
             purchase_witness=None, affine_conditions=None, unified=False, residual_end=None, retained_proof=None,
             proof_memory=None, stable_ties=False, protect_support=False, parity_support=False, adaptive_moves=False,
             demand_cover=False, search_first=False):
    """Shared production/test aggregation: only independently checked evidence has proof authority."""
    started = started or time.monotonic()
    selection_started = time.monotonic()
    res = res if res is not None else {"hub": HUB_VERSION, "objectives": cp["objectives"], "attempts": [], "diagnostics": [], "limitations": []}
    best = _best_candidate(candidates, stable_ties)
    for candidate in candidates:
        n = candidate.get("reported_levels", 0)
        if n and best and candidate["key"][:n] != best["key"][:n]:
            res["diagnostics"].append(candidate["solver"] + ": solver proof claim contradicted by a verified candidate")
    timings = res.setdefault("timings", {})
    timings["selection_final_s"] = round(time.monotonic() - selection_started, 6)
    clock = timings.get("runtime_021r")

    def refine(candidate, witness):
        start = time.monotonic()
        stats = {"start": start, "deadline": residual_end} if search_first else None
        selected, checked = _refine_residual(cp, candidate, witness, residual_end, is_cancelled,
                                            protect_support=protect_support, parity_support=parity_support,
                                            adaptive_moves=adaptive_moves, stats=stats)
        end = time.monotonic()
        if stats is not None and clock is not None:
            clock["q3"] = dict(stats, end=end, before_proof=witness is None)
        if selected is not candidate:
            timings["best_incumbent_s"] = round(end - started, 4)
        timings["industrial_residual_s"] = round(end - start, 6)
        res["strategy"]["industrial_residual_improved"] = selected is not candidate
        return selected, checked

    # Search within the nominal window. Certify only the final verified key.
    before_proof = (search_first and best is not None and residual_end is not None
                    and protect_support and "distinct_patterns" in cp["objectives"][1:])
    if before_proof:
        best, _ = refine(best, None)
    if search_first and best:
        _check_proven_prefix(best["key"], retained_proof, cp["objectives"])
    # Bind conditional certificates to the winner after all pre-proof moves.
    if affine_conditions is None and purchase_witness is not None and best is not None:
        from .exact_u_proof import proposals

        affine_conditions = proposals(cp, purchase_witness, best["key"])
    proof_started = time.monotonic()
    if clock is not None:
        clock.update(proof_start=proof_started, proof_deadline=deadline - .65)
    proof = certification.certify(cp, best["key"] if best else None, duals, initial=initial,
                                  deadline=deadline - 0.65 if deadline is not None else None,
                                  is_cancelled=is_cancelled, timings=timings, purchase_witness=purchase_witness,
                                  affine_conditions=affine_conditions or (), unified=unified, proof_memory=proof_memory,
                                  demand_cover=demand_cover)
    if proof_memory is None and retained_proof is not None and best and retained_proof[0] == best["key"]:
        from .exact_p04 import proof_rank

        if proof_rank(retained_proof[1]) > proof_rank(proof):
            proof = retained_proof[1]
    timings["certification_s"] = round(time.monotonic() - proof_started, 4)
    if clock is not None:
        clock["proof_end"] = time.monotonic()
    if is_cancelled and is_cancelled():
        return _complete(cp, res, started, "CANCELLED")
    if not best:
        failed = bool(res["attempts"]) and all(a["outcome"] in ("crashed", "error", "timeout", "ipc_error", "resource_limited") for a in res["attempts"])
        return _complete(cp, res, started, "PROVEN_INFEASIBLE" if proof["infeasible"] else "FAILED" if failed else "UNKNOWN",
                         proof=proof, deadline=deadline, is_cancelled=is_cancelled)
    if residual_end is not None and not before_proof:
        best, proof = refine(best, proof)
    external = [a for a in res["attempts"] if a["solver"] not in ("exact", "cg")]
    res["fallback_activated"] = best["solver"] == "exact" and bool(external) and all(a["outcome"] in ("crashed", "error", "timeout", "ipc_error", "resource_limited", "unknown", "incompatible") or a.get("verified") is False for a in external)
    return _complete(cp, res, started, "FEASIBLE_NOT_PROVEN", best, proof,
                     deadline=deadline, is_cancelled=is_cancelled)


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


def unsupported_requirements(cp, key):
    solver = SOLVERS[key]
    objectives = solver["objectives"]
    if key == "exact" and exact_research_enabled():
        objectives = objectives | {"reusable_remnant"}
    return (set(cp["objectives"]) - objectives) | (set(cp["constraints"]) - solver["constraints"])


def select(cp, mode, requested):
    compat, incompatible = [], []
    for k in SOLVERS:
        missing = sorted(unsupported_requirements(cp, k))
        (incompatible.append({"solver": k, "reason": f"unsupported: {missing}"}) if missing else compat.append(k))
    rationale = f"mode={mode}; capability-compatible: {compat}"
    if mode == "adaptive":
        pieces = sum(p["d"] for p in cp["parts"])
        try:
            n_pat = len(enumerate_patterns(cp, 20000, deadline=time.monotonic() + .05))
        except PatternLimit:
            n_pat = None
        use_highs = n_pat is not None or full_load.scope(cp) is not None or divisor_fill.target(cp) is not None
        chosen = ["exact", "cg"] + (["highs"] if use_highs else []) + (["ortools"] if pieces <= 600 else [])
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
    if isinstance(plan, sparse_plan.SparsePlan):
        return plan.solution_hash()
    body = sorted([[s, list(c), r] for s, c, r in plan])
    return hashlib.sha256(json.dumps(body).encode()).hexdigest()


def _best_candidate(candidates, stable_ties=False):
    if not candidates:
        return None
    first = min(candidates, key=lambda c: c["key"])
    if not stable_ties:
        return first
    tied = [c for c in candidates if c["key"] == first["key"]]
    return min(tied, key=lambda c: (c["solver"], _solution_hash(c["plan"]))) if len(tied) > 1 else first


def run(cp, mode="exact", requested=None, time_limit=30, inject=None, on_event=None, is_cancelled=None, workspace=None,
        *, deadline=None, research_features=None, quality_features=None, purchase_features=None, p06r_features=None):
    on_event = on_event or (lambda e: None)
    is_cancelled = is_cancelled or (lambda: False)
    inject = inject or {}
    t0 = time.monotonic()
    objs = cp["objectives"]
    res = {"hub": HUB_VERSION, "problem_hash": cp["hash"], "schema_version": cp["schema"], "cut_policy": cp["policy"],
           "mode": mode, "objectives": objs, "attempts": [], "diagnostics": [], "limitations": [],
           "fallback_activated": False, "timings": {}}

    deadline = deadline if deadline is not None else t0 + time_limit + 11
    research_mode = exact_research_mode()
    use_021r = research_mode in TIMED_RESEARCH_MODES
    use_r3 = research_mode in RETENTION_RESEARCH_MODES
    use_r2 = use_r3 or research_mode == EXACT_021R2_RESEARCH_MODE
    limit = min(time_limit, 10) if mode == "fast" else time_limit
    search_end = min(t0 + limit, deadline - .65)
    clock = {}
    if use_021r:
        clock.update(start=t0, nominal_end=t0 + limit, search_end=search_end, hard_end=deadline)
        res["timings"]["runtime_021r"] = clock
    if is_cancelled():
        return _complete(cp, res, t0, "CANCELLED")
    initial = certification.initial_proof(cp, timings=res["timings"], deadline=deadline, is_cancelled=is_cancelled)
    res["timings"]["first_independent_bound_s"] = round(time.monotonic() - t0, 4)
    if initial["guarantee"] == "independent_infeasibility":
        return _complete(cp, res, t0, "PROVEN_INFEASIBLE", proof=initial, deadline=deadline, is_cancelled=is_cancelled)
    if not cp["parts"]:
        pub = {"units": "0.01mm", "patterns": []}
        report = verifier.verify_plan(cp, pub)
        candidate = {"solver": "constructive", "plan": [], "published": pub, "report": report,
                     "key": tuple(0 for _ in objs)}
        return finalize(cp, [candidate], res, started=t0, deadline=deadline, initial=initial, is_cancelled=is_cancelled)
    on_event({"stage": "PRESOLVE", "message": "Lossless aggregation and infeasibility screening"})
    diags = presolve(cp)
    res["timings"]["presolve_s"] = round(time.monotonic() - t0, 4)
    if diags:
        res["diagnostics"] = diags

    candidates = []
    use_exact_research = research_mode is not None
    use_unified = research_mode in UNIFIED_RESEARCH_MODES
    use_021 = use_021r or research_mode == EXACT_021_RESEARCH_MODE
    use_p06r = use_021 or research_mode == EXACT_P06R_RESEARCH_MODE
    p06r = (P06R_FEATURES if p06r_features is None else P06R_FEATURES & frozenset(p06r_features)) if (use_p06r and not requested and not inject) else frozenset()
    use_p06 = use_p06r or research_mode == EXACT_P06_RESEARCH_MODE
    use_purchase = use_p06 or research_mode == EXACT_P04R2_RESEARCH_MODE
    use_p04r = use_purchase or research_mode == EXACT_P04R_RESEARCH_MODE
    purchase = frozenset()
    if use_purchase and not requested and not inject and objs[0] == "material_cost":
        from .exact_master_r3 import FEATURES as MASTER_R3_FEATURES
        from .exact_purchase_r2 import FEATURES as PURCHASE_FEATURES

        allowed = PURCHASE_FEATURES
        if use_p06r and "q2_master" in p06r:
            allowed = PURCHASE_FEATURES | MASTER_R3_FEATURES | frozenset(("warm_cols", "p06r_alloc"))
            if use_021r:
                allowed = allowed | {"stable_purchase"}
        purchase = allowed if purchase_features is None else allowed & purchase_features
    use_p04 = use_p04r or research_mode == EXACT_P04_RESEARCH_MODE
    use_p03 = use_p04 or research_mode == EXACT_P03_RESEARCH_MODE
    quality = frozenset()
    if use_p04r and not requested and not inject:
        from . import exact_p04r

        quality = exact_p04r.FEATURES if quality_features is None else exact_p04r.FEATURES & quality_features
    features = frozenset()
    if use_p04:
        from . import exact_p04

        features = exact_p04.FEATURES if research_features is None else exact_p04.FEATURES & research_features
    use_u_proof = research_mode in AFFINE_RESEARCH_MODES
    industrial_primal = research_mode in INDUSTRIAL_RESEARCH_MODES
    if use_021r:
        clock["seed_start"] = time.monotonic()
    early_candidate = None
    if "anytime" in features and not is_cancelled():
        early_started = time.monotonic()
        early = exact_p04.first_purchase_candidate(cp, min(t0 + limit * .2, deadline - .65, early_started + .30))
        if early is not None:
            pub, report, key = _evaluate(cp, early)
            if key is not None and not is_cancelled():
                early_candidate = {"solver": "constructive", "plan": early, "published": pub, "report": report,
                                   "key": key, "levels": 0}
                candidates.append(early_candidate)
                res["timings"]["first_feasible_s"] = round(time.monotonic() - t0, 4)
                res["timings"]["best_incumbent_s"] = res["timings"]["first_feasible_s"]
                on_event({"stage": "INCUMBENT", "message": "Verified unit-cost incumbent", "objective": list(key)})
            res["timings"]["p04_purchase_seed_s"] = round(time.monotonic() - early_started, 6)
    construct_budget = min(5, time_limit)
    if use_021r:
        construct_budget = min(construct_budget, search_end - t0)
    # The older constructive pass can spend almost the full short budget on
    # high-diversity jobs. Give the opt-in solver a share of the same deadline.
    if use_exact_research and not unsupported_requirements(cp, "exact"):
        construct_budget = min(construct_budget, limit * RESEARCH_CONSTRUCT_FRACTION)
    fill_stats = {}
    if industrial_primal or research_mode == EXACT_S_RESEARCH_MODE:
        from . import exact_s_primal

        started = time.monotonic()
        inc = None
        construct_deadline = t0 + construct_budget
        if use_021 and not inject and (not requested or "exact" in requested) and not is_cancelled():
            end = min(construct_deadline, deadline - .65, started + limit * .20)
            if early_candidate is not None:
                from . import exact_residual_fill

                fill_stats["route"] = "fixed_purchase"
                inc = exact_residual_fill.propose(cp, early_candidate["plan"], min(end, started + 2.5),
                                                  is_cancelled, fill_stats, batch=research_mode in MARGINAL_RESEARCH_MODES)
                res["timings"]["residual_fill_s"] = time.monotonic() - started
            else:
                from . import exact_balanced_fill

                inc = exact_balanced_fill.propose(cp, min(end, started + 1.0), is_cancelled, fill_stats,
                                                  partition=use_021r, flexible=use_r2, adaptive=use_r3,
                                                  live=research_mode in AMI_RESEARCH_MODES,
                                                  bounded_join=research_mode == CLOSURE_MODE)
                res["timings"]["balanced_fill_s"] = time.monotonic() - started
            if use_021r:
                clock.update(fill_start=started, fill_end=time.monotonic(), fill_deadline=end)
            if is_cancelled():
                return _complete(cp, res, t0, "CANCELLED")
        if inc is None and industrial_primal and len(cp["parts"]) >= 600:
            from . import exact_t_sparse

            sparse_started = time.monotonic()
            inc = exact_t_sparse.construct(cp, min(construct_deadline, sparse_started + .25))
            res["timings"]["t_sparse_build_s"] = round(time.monotonic() - sparse_started, 6)
        if (inc is None and limit <= 1 and objs[0] == "material_cost" and 32 <= len(cp["parts"]) <= 600
                and len(cp["stocks"]) > 1):
            inc = exact_s_primal.unit_cost_candidate(cp, construct_deadline)
            res["timings"]["s_unit_cost_build_s"] = round(time.monotonic() - started, 6)
        if inc is None:
            if research_mode == CLOSURE_MODE and objs == ["stock_count"] and len(cp["parts"]) > 250:
                # No dense local improvement is applicable in this domain.
                inc = exact_s_primal.construct(cp, deadline=construct_deadline, sparse=True)
            else:
                inc = exact_s_primal.construct(cp, deadline=construct_deadline)
        res["timings"]["s_primal_build_s"] = round(time.monotonic() - started, 6)
    else:
        inc = exact_engine.construct(cp, deadline=t0 + construct_budget)
    inc_key = None
    if inc:
        pub, rep, key = _evaluate(cp, inc)
        if key is not None:
            inc_key = key
            candidates.append({"solver": "constructive", "plan": inc, "published": pub, "report": rep, "key": key,
                               "levels": 0})
            now = round(time.monotonic() - t0, 4)
            res["timings"].setdefault("first_feasible_s", now)
            if early_candidate is None or key < early_candidate["key"]:
                res["timings"]["best_incumbent_s"] = now
                on_event({"stage": "INCUMBENT", "message": "Verified constructive incumbent", "objective": list(key)})
        else:
            inc = None
    improve_started = time.monotonic()
    # Stock-only repricing runs after primal verification. A slow first
    # incumbent must not silently consume all of this cheap improvement slot.
    stock_deadline = min(search_end if use_021r else t0 + time_limit, improve_started + min(.25, time_limit * .1))
    improved = (None if isinstance(inc, sparse_plan.SparsePlan) else
                primal.improve(cp, inc, min(t0 + time_limit * .1, improve_started + 1.0,
                                            search_end if use_021r else t0 + time_limit), stock_deadline))
    if improved is not None and improved != inc:
        pub, rep, key = _evaluate(cp, improved)
        if key is not None and (not candidates or key < min(c["key"] for c in candidates)):
            inc, inc_key = improved, key
            candidates.append({"solver": "constructive", "plan": inc, "published": pub, "report": rep, "key": key})
            res["timings"]["best_incumbent_s"] = round(time.monotonic() - t0, 4)
            on_event({"stage": "INCUMBENT", "message": "Verified deterministic local improvement", "objective": list(key)})
    # Preserve the existing solver warm start while retaining the full,
    # verified anytime plan in the parent if later work fails.
    original_seed = inc
    if early_candidate is not None and (inc_key is None or early_candidate["key"] < inc_key):
        inc, inc_key = early_candidate["plan"], early_candidate["key"]
    # A verified seed remains eligible even if the bounded partition, a
    # later solver or its transport fails. Never replace it on a tie.
    complement_stats, band_stats = {}, {}
    count_floor = initial["certificates"][0]["bounds"]["stock_count"] if objs[0] == "stock_count" else None
    if not inject and count_floor is not None and primal.needs_sparse(cp) and not is_cancelled():
        from . import band_fill, exact_balanced_fill

        started = time.monotonic()
        end = min(search_end, started + min(1.5, max(0, search_end - started) * .20))
        for name, stats in (("complementary", complement_stats), ("band_fill", band_stats)):
            now = time.monotonic()
            if now >= end or is_cancelled():
                break
            if name == "complementary":
                if inc_key and inc_key[0] == count_floor:
                    continue
                proposal = exact_balanced_fill.complementary(cp, min(end, now + 1), is_cancelled, stats)
            else:
                proposal = band_fill.propose(cp, end, is_cancelled, stats, inc_key[0] if inc_key else None)
            res["timings"][name + "_s"] = round(time.monotonic() - now, 6)
            if proposal and not is_cancelled():
                pub, rep, key = _evaluate(cp, proposal)
                if key is not None and (inc_key is None or key < inc_key) and not is_cancelled():
                    inc, inc_key = proposal, key
                    candidates.append({"solver": "constructive", "plan": inc, "published": pub,
                                       "report": rep, "key": key, "levels": 0})
                    stats["accepted"] = True
                    elapsed = round(time.monotonic() - t0, 4)
                    res["timings"].setdefault("first_feasible_s", elapsed)
                    res["timings"]["best_incumbent_s"] = elapsed
                    on_event({"stage": "INCUMBENT", "message": "Verified sparse patterns", "objective": list(key)})
    res["timings"]["heuristics_s"] = round(time.monotonic() - t0 - res["timings"]["presolve_s"], 4)
    select_started = time.monotonic()
    chosen, incompatible, rationale = select(cp, mode, requested or [])
    res["timings"]["selection_s"] = round(time.monotonic() - select_started, 4)
    res["strategy"] = {"selected": chosen, "incompatible": incompatible, "rationale": rationale,
                       "unavailable": [{"solver": k, "reason": r} for k, r in UNAVAILABLE.items()]}
    if use_021:
        res["strategy"]["balanced_fill"] = fill_stats
    if complement_stats:
        res["strategy"]["complementary"] = complement_stats
    if band_stats:
        res["strategy"]["band_fill"] = band_stats
    unit_proof = None
    if "scale" in band_stats and not requested and time.monotonic() < search_end:
        probe_started = time.monotonic()
        initial, unit_proof = certification.stock_units_probe(
            cp, initial, inc_key, band_stats["scale"],
            min(search_end, probe_started + certification.CONDITIONAL_SECONDS), is_cancelled)
        res["timings"]["stock_units_s"] = round(time.monotonic() - probe_started, 6)
        if initial["certificates"][-1]["format"] == certification.stock_unit_proof.COUNT:
            count_floor = max(count_floor, initial["certificates"][-1]["value"])
    if (not inject and count_floor is not None and unit_proof is None and not use_exact_research
            and len(cp["parts"]) >= 64 and time.monotonic() < search_end and not is_cancelled()):
        probe_started = time.monotonic()
        target = divisor_fill.target(cp)
        if target and target.bars >= count_floor:
            initial, unit_proof = certification.stock_units_probe(
                cp, initial, inc_key, target.scale, min(search_end, probe_started + certification.CONDITIONAL_SECONDS),
                is_cancelled, kind=certification.stock_unit_proof.DIVISOR_COUNT)
            witness = initial["certificates"][-1]
            if witness["format"] == certification.stock_unit_proof.DIVISOR_COUNT:
                count_floor = max(count_floor, witness["value"])
        res["timings"]["stock_divisor_s"] = round(time.monotonic() - probe_started, 6)
    lattice_proof = None
    if use_p03:
        from .exact_p03 import classify

        res["strategy"]["p03"] = classify(cp, limit)
        probe_started = time.monotonic()
        if not inject:
            initial, lattice_proof = certification.stock_lattice_probe(
                cp, initial, inc_key, min(t0 + limit, deadline - .65, probe_started + .075), is_cancelled)
        res["timings"]["p03_lattice_s"] = round(time.monotonic() - probe_started, 6)
    purchase_witness = None
    proof_on_improvement = use_u_proof and not inject and not requested
    if use_u_proof:
        from . import exact_t_purchase, exact_u_proof

        purchase_witness = exact_t_purchase.witness(cp)

    proved_candidate = None
    retained_proof = None

    def proof_probe(key):
        if (not purchase_witness and not use_unified) or time.monotonic() >= t0 + limit or is_cancelled():
            return None
        started = time.monotonic()
        proof = exact_u_proof.probe(cp, initial, key, purchase_witness, min(t0 + limit, started + .05), is_cancelled, unified=use_unified)
        timings = res["timings"]
        timings["u_affine_probe_s"] = round(timings.get("u_affine_probe_s", 0) + time.monotonic() - started, 6)
        if proof is not None:
            timings["u_affine_probe_levels"] = proof["levels_proven"]
            if proof["levels_proven"] == len(objs):
                return proof
        return None

    if candidates and not inject and (not requested or fill_stats.get("stop") == "complete") and not is_cancelled():
        probe_started = time.monotonic()
        best = _best_candidate(candidates, "tie" in quality)
        proof = unit_proof or lattice_proof or (proof_probe(best["key"]) if proof_on_improvement else None)
        if proof is None:
            proof = certification.early_stock_proof(
                cp, initial, best["key"], min(t0 + time_limit, probe_started + certification.CONDITIONAL_SECONDS),
                is_cancelled)
        res["timings"]["early_certification_s"] = round(time.monotonic() - probe_started, 4)
        if is_cancelled():
            return _complete(cp, res, t0, "CANCELLED")
        if proof:
            res["strategy"].update(selected=[], stop_reason="verified_full_proof_before_launch")
            on_event({"stage": "VERIFYING", "message": "Checking the independently proven incumbent"})
            return _complete(cp, res, t0, "GLOBAL_OPTIMAL", best, proof, deadline=deadline, is_cancelled=is_cancelled)
    if (research_mode in AMI_RESEARCH_MODES and not inject and (not requested or "exact" in requested)
            and certification.ordered_scope(cp)):
        start = time.monotonic()
        end = min(search_end, start + min(.5, limit * .20))
        try:
            key, rows = certification.ordered_optimum(cp, end, is_cancelled, trace=True)
            if candidates and (key is None or min(c["key"] for c in candidates) < key):
                raise certification.Uncertified("ordered_incumbent_conflict")
            best = None
            if key is not None:
                plan = list(rows)
                pub, report, checked = _evaluate(cp, plan)
                if checked != key:
                    raise certification.Uncertified("ordered_primal_mismatch")
                best = {"solver": "constructive", "plan": plan, "published": pub, "report": report, "key": key, "levels": 0}
                candidates.append(best)
                elapsed = round(time.monotonic() - t0, 6)
                res["timings"].setdefault("first_feasible_s", elapsed)
                res["timings"]["best_incumbent_s"] = elapsed
                on_event({"stage": "INCUMBENT", "message": "Verified pattern incumbent", "objective": list(key)})
            proof = certification.ordered_proof(cp, initial, key, end, is_cancelled,
                                               marginal=research_mode in MARGINAL_RESEARCH_MODES)
        except certification.Uncertified as exc:
            res["timings"]["ordered_stop"] = str(exc)
        else:
            res["timings"]["ordered_s"] = time.monotonic() - start
            res["strategy"].update(selected=[], stop_reason="verified_ordered_patterns_before_launch")
            status = "GLOBAL_OPTIMAL" if best else "PROVEN_INFEASIBLE"
            return _complete(cp, res, t0, status, best, proof, deadline=deadline, is_cancelled=is_cancelled)
        if is_cancelled():
            return _complete(cp, res, t0, "CANCELLED")
    q1_plan = None
    skip_sparse = use_021 and not use_021r and isinstance(inc, sparse_plan.SparsePlan)
    if "q1_primal" in p06r and not skip_sparse and not is_cancelled():
        from . import exact_p06r_primal

        q1_started = time.monotonic()
        q1_stats = {}
        q1_plan = exact_p06r_primal.propose(cp, inc, min(t0 + limit, deadline - .65), stats=q1_stats,
                                           prefer_flow=use_r2 and "reusable_remnant" in objs,
                                           purchase_first=use_r3 and "distinct_patterns" in objs,
                                           regroup_cancelled=(is_cancelled if research_mode == CLOSURE_MODE
                                                              and "q3_support" in p06r else None))
        res["strategy"]["p06r_q1"] = q1_stats
        res["timings"]["p06r_q1_s"] = round(time.monotonic() - q1_started, 6)
        if q1_plan is not None and q1_plan is not inc and not is_cancelled():
            pub, rep, key = _evaluate(cp, q1_plan)
            if key is not None and (inc_key is None or key < inc_key):
                inc, inc_key = q1_plan, key
                candidates.append({"solver": "constructive", "plan": inc, "published": pub, "report": rep, "key": key})
                res["timings"]["best_incumbent_s"] = round(time.monotonic() - t0, 4)
                on_event({"stage": "INCUMBENT", "message": "Verified P06-R primal portfolio improvement", "objective": list(key)})
                if proof_on_improvement:
                    improved_proof = proof_probe(inc_key)
                    if improved_proof is not None and not is_cancelled():
                        res["strategy"].update(selected=[], stop_reason="verified_full_proof_before_launch")
                        on_event({"stage": "VERIFYING", "message": "Checking the independently proven incumbent"})
                        return _complete(cp, res, t0, "GLOBAL_OPTIMAL", candidates[-1], improved_proof, deadline=deadline, is_cancelled=is_cancelled)
    if (research_mode == CLOSURE_MODE and "q3_support" in p06r and len(cp["parts"]) < 64
            and objs[0] == "reusable_remnant" and "distinct_patterns" in objs and cp["rules"]["rmin"]
            and not is_cancelled() and time.monotonic() < search_end):
        stats = res["strategy"]["remnant_singletons"] = {}
        proposal = _remnant_candidate(cp, inc_key, search_end, is_cancelled, stats)
        if proposal is not None:
            inc, inc_key = proposal["plan"], proposal["key"]
            candidates.append(proposal)
            elapsed = round(time.monotonic() - t0, 4)
            res["timings"].setdefault("first_feasible_s", elapsed)
            res["timings"]["best_incumbent_s"] = elapsed
            on_event({"stage": "INCUMBENT", "message": "Verified remnant allocation",
                      "objective": list(inc_key)})
    budget = max(0.5, limit - (time.monotonic() - t0))
    ctx = mp.get_context("spawn")
    from worker_resources import capacity
    limits = capacity()
    if use_p06 and quality.intersection({"budget", "collection", "memory"}):
        from . import exact_p06

        proof_work = exact_p06.ProofWork(cp, limit, limits, quality)
    elif quality.intersection({"budget", "collection", "memory"}):
        proof_work = exact_p04r.ProofWork(cp, limit, limits, quality)
    else:
        proof_work = None
    adaptive = None
    if "routing" in features and not requested and not inject:
        route_started = time.monotonic()
        best = min(candidates, key=lambda c: c["key"]) if candidates else None
        adaptive = exact_p04.route(cp, chosen, best["report"]["objective_values"] if best else None,
                                   t0 + limit - route_started, min(t0 + limit, route_started + .10), limits)
        chosen = [key for key in chosen if key not in adaptive["omitted"]]
        res["strategy"].update(selected=chosen, p04_routing=adaptive)
        res["timings"]["p04_routing_s"] = round(time.monotonic() - route_started, 6)
        budget = max(0.5, limit - (time.monotonic() - t0))
    parallel = min(MAX_PARALLEL_SOLVERS, max(1, limits.cpu_units // 1000))
    res["strategy"]["parallel_limit"] = parallel
    waiting = list(chosen)
    procs, mailboxes, observations, launched, memory_at_launch = {}, {}, {}, {}, {}
    pending = set(chosen)
    cancelled = False
    full_proof = False
    duals = {}
    lp_hints = {}
    proof_pending = False
    proof_requeue_budget = len(chosen)
    solver_deadline = search_end if use_021r else time.monotonic() + budget
    reserve = 64 <= len(cp["parts"]) <= 600
    if use_r2 and inc_key and "q3_support" in p06r and "distinct_patterns" in objs:
        rows = len(inc.rows if isinstance(inc, sparse_plan.SparsePlan) else inc)
        cells = rows * len(cp["parts"])
        reserve = _reserve_support_window(cp, rows, inc_key, research_mode)
        clock.update(q3_seed_rows=rows, q3_cells=cells, q3_reserved=reserve and limit >= 3)
    if (use_021r and "q3_support" in p06r and inc_key and reserve
            and limit >= 3 and "distinct_patterns" in objs):
        # Reserve within the search window for the existing checked Q3 pass.
        solver_deadline -= min(.45, limit * .1)
    hard_deadline = min(deadline - .65, solver_deadline + 8) if use_021r else solver_deadline + 8
    if use_021r:
        clock.update(seed_end=time.monotonic(), solver_end=solver_deadline, supervisor_end=hard_deadline)
    exact_observation = Path(workspace) / "exact-observation.json" if workspace else None

    def record_exact(o):
        if exact_observation is not None:
            try:
                private_json(exact_observation, o, 4096)
            except OSError:
                # The in-memory attempt remains available if diagnostic scratch is unwritable.
                pass

    def launch(key, directory):
        inj = inject.get(key) if inject.get(key) in INJECTIONS else None
        mailbox = SolverMailbox(Path(directory) / f"{key}.json")
        clamp_budget = use_021r or (key == "exact" and use_exact_research) or (key == "cg" and use_unified)
        kwargs = {"solver_deadline": min(solver_deadline, t0 + limit)} if clamp_budget else {}
        if key == "cg" and use_unified:
            kwargs["requested_time_limit"] = limit
        if key == "cg" and "primal" in quality:
            kwargs["quality_primal"] = True
        if key == "cg" and purchase:
            kwargs["purchase_features"] = purchase - {"stable_purchase"} if use_021r and limit > (10 if use_r2 else 8) else purchase
        if key == "exact" and adaptive and adaptive["exact_fallback"] == "work_bounded":
            kwargs["legacy_fallback"] = True
        if (key == "exact" and not use_exact_research and not requested and not inject
                and inc_key and inc_key[0] == count_floor):
            # Once count meets the independently replayed floor, only a
            # complete leaf can improve the suffix. The default DFS consumes
            # one frame per bar. Keep its normal search for open counts.
            kwargs["skip_unreachable_leaves"] = True
        short_mat_purchase = (use_p06r and limit <= 8 and objs[0] == "material_cost" and len(objs) > 1
                              and len({p["material"] for p in cp["parts"]}) > 1
                              and any(s["avail"] not in (None, 0) for s in cp["stocks"]))
        if use_r3:
            from .adapter_cg import short_purchase

            short_mat_purchase = short_purchase(cp, limit)
            clock.update(short_purchase=short_mat_purchase, requested_limit_s=limit)
        solver_incumbent = original_seed if (
            (early_candidate is not None and inc is early_candidate["plan"])
            or (short_mat_purchase and q1_plan is not None and inc is q1_plan)
        ) else inc
        if "sparse" in features and key == "highs":
            solver_incumbent = None  # Its ordinary master does not accept hints.
        if isinstance(solver_incumbent, sparse_plan.SparsePlan):
            if industrial_primal and key == "highs":
                solver_incumbent = None  # HiGHS does not consume an incumbent.
            elif (not industrial_primal or key != "cg") and not (use_p03 and key == "exact") and not (
                    "sparse" in features and key == "ortools"):
                solver_incumbent = solver_incumbent.dense()
        if use_021r and time.monotonic() >= solver_deadline:
            pending.remove(key)
            record(key, *collect(key))
            return
        p = ctx.Process(target=_child, args=(key, cp, max(.01, solver_deadline - time.monotonic()),
                                             solver_incumbent,
                                             inj, mailbox, None, os.getpid()), kwargs=kwargs, daemon=True)
        memory_at_launch[key] = job_memory_events()
        launched[key] = time.monotonic()
        p.start()
        procs[key], mailboxes[key] = p, mailbox
        observations[key] = {"pid": p.pid, "solver": key, "canonical_hash": cp["hash"],
                             "part_types": len(cp["parts"]), "stock_types": len(cp["stocks"]),
                             "total_demand": sum(part["d"] for part in cp["parts"]),
                             "version": exact_engine.ENGINE_VERSION if key == "exact" and not use_exact_research else None,
                             "requested_rlimit_as_bytes": SOLVER_MEMORY_MB[key] * MIB,
                             "reason": "running", "exit_code": None, "signal": None,
                             "verified_incumbent_retained": inc is not None}
        observations[key].update(linux_metrics(p.pid))
        parent = linux_metrics(os.getpid())
        observations[key].update(parent_pid=os.getpid(), parent_start_ticks=parent.get("start_ticks"),
                                 parent_hwm_bytes=parent.get("peak_rss_bytes"), parent_rss_bytes=parent.get("rss_bytes"))
        if use_p04:
            observations[key].update(
                launch_offset_s=round(launched[key] - t0, 6),
                spawn_s=round(time.monotonic() - launched[key], 6),
                incumbent_transport=("sparse" if isinstance(solver_incumbent, sparse_plan.SparsePlan)
                                     else "none" if solver_incumbent is None else "dense"))
        if use_021r:
            observations[key].update(launch_start=launched[key], launch_end=time.monotonic())
        if key == "exact":
            record_exact(observations[key])
        on_event({"stage": "RUNNING", "solver": key, "message": f"{SOLVERS[key]['name']} started"})

    def collect(key, forced=None):
        p = procs.get(key)
        if p is None:
            return "timeout", {"reason": "budget_before_launch"}
        o = observations[key]
        p.join(timeout=0)
        o.update(exit_code=p.exitcode, signal=signal_name(p.exitcode),
                 observed_wall_s=round(time.monotonic() - launched[key], 6),
                 child_reaped=p.exitcode is not None)
        before, after = memory_at_launch[key], job_memory_events()
        events = {k: after[k] - before[k] for k in after} if before is not None and after is not None else None
        o["job_memory_events_delta"] = events
        if forced or p.exitcode:
            o["reason"] = classify_exit(p.exitcode, forced, events)
            return {"cancelled": "cancelled", "proof_race": "stopped", "supervisor_deadline": "timeout"}.get(forced, "crashed"), o
        try:
            read_started = time.monotonic_ns()
            wire_bytes = mailboxes[key].path.stat().st_size
            returned_key, outcome, payload = mailboxes[key].read()
            if returned_key != key or outcome not in ("ok", "error", "ipc_error", "resource_limited"):
                raise ValueError("invalid solver reply identity")
        except (OSError, ValueError, MemoryError):
            o["reason"] = "ipc_result_missing" if not mailboxes[key].path.exists() else "ipc_result_invalid"
            return "ipc_error", o
        read_finished = time.monotonic_ns()
        o.update(payload.pop("process_observation", {}) if outcome == "ok" else payload)
        write_started = o.pop("mailbox_write_started_ns", None)
        o["mailbox_bytes"] = wire_bytes
        o["mailbox_read_s"] = (read_finished - read_started) / 1e9
        if use_021r:
            o.update(ipc_start=write_started / 1e9 if type(write_started) is int else None,
                     ipc_end=read_finished / 1e9)
        if use_p04:
            o["reply_offset_s"] = round(read_finished / 1e9 - t0, 6)
        if type(write_started) is int and 0 <= write_started <= read_started:
            o["mailbox_transfer_s"] = (read_finished - write_started) / 1e9
            if use_p04r:
                o["mailbox_write_offset_s"] = round(write_started / 1e9 - t0, 6)
        return outcome, payload if outcome == "ok" else o

    def evaluate_incumbent(candidate):
        nonlocal full_proof, proved_candidate, retained_proof, proof_pending, proof_requeue_budget
        if is_cancelled() or candidate is None or candidate["key"] != inc_key:
            return
        probe_started = time.monotonic()
        proof_end = min(t0 + limit, deadline - .65)
        if proof_work is None:
            proof = exact_p04.incumbent_proof(cp, initial, inc_key, duals, purchase_witness, proof_end, is_cancelled)
            res["timings"]["p04_incumbent_proof_s"] = round(
                res["timings"].get("p04_incumbent_proof_s", 0) + time.monotonic() - probe_started, 6)
        else:
            alive = [p for key, p in procs.items() if key in pending and p.exitcode is None]
            if use_p06:
                proof = proof_work.probe(
                    initial, inc_key, duals, lp_hints, purchase_witness,
                    proof_end, len(alive), is_cancelled,
                    child_ready=lambda: any(p.exitcode is not None for p in alive),
                )
            else:
                proof = proof_work.probe(initial, inc_key, duals, lp_hints, purchase_witness,
                                         proof_end, len(alive), is_cancelled)
            res["timings"]["p04_incumbent_proof_s"] = round(proof_work.wall, 6)
            if proof_work.events and (proof_work.events[-1].get("wall_s") or proof_work.events[-1].get("child_preempted")):
                proof_work.events[-1]["child_replies_ready_during_probe"] = sum(p.exitcode is not None for p in alive)
            if use_p06 and proof_work.events and proof_work.events[-1].get("child_preempted"):
                still_running = any(p.exitcode is None for p in alive)
                if still_running and proof_requeue_budget > 0 and proof_work.wall + exact_p06.MIN_ALLOWANCE_S <= proof_work.budget_cap:
                    proof_requeue_budget -= 1
                    proof_pending = True
        if proof is None or is_cancelled():
            return
        if (retained_proof is None or retained_proof[0] != inc_key
                or exact_p04.proof_rank(proof) > exact_p04.proof_rank(retained_proof[1])):
            retained_proof = inc_key, proof
        for i in range(proof["levels_proven"]):
            res["timings"].setdefault("prefix_proven_by_s", {}).setdefault(str(i), round(time.monotonic() - t0, 4))
        if proof["levels_proven"] == len(objs):
            proved_candidate = candidate, proof
            full_proof = True

    def record(key, outcome, payload):
        nonlocal full_proof, inc, inc_key, proved_candidate, proof_pending
        if (use_r3 and key == "cg" and key in mailboxes and outcome not in ("cancelled", "stopped")
                and (outcome != "ok" or payload.get("plan") is None or payload.get("restore_interrupted"))
                and time.monotonic() < deadline - .65 and not is_cancelled()):
            saved = _recover_checkpoint(cp, mailboxes[key])
            if saved:
                observations[key]["checkpoint_after"] = outcome
                outcome, payload = "ok", {"status": "feasible", "plan": saved}
        if outcome != "ok":
            att = {"solver": key, "name": SOLVERS[key]["name"], "outcome": outcome, "error": payload["reason"]}
        else:
            checked_at = time.monotonic()
            try:
                att, candidate, ys = inspect_evidence(cp, key, payload)
            except MemoryError:
                att = {"solver": key, "name": SOLVERS[key]["name"], "outcome": "resource_limited",
                       "error": "hub_evaluation_memory_error"}
                observations[key]["evaluation_error"] = "MemoryError"
                candidate, ys = None, {}
            if use_p04 and key in observations:
                observations[key]["independent_candidate_check_s"] = round(time.monotonic() - checked_at, 6)
                if use_021r:
                    observations[key].update(admission_start=checked_at, admission_end=time.monotonic())
            if ys:
                duals[key] = ys
                if proof_work is not None and isinstance(att.get("lp_bound"), dict):
                    lp_hints.update({o: att["lp_bound"][o] for o in objs if o in att["lp_bound"]})
            if candidate:
                candidates.append(candidate)
                improved = inc_key is None or candidate["key"] < inc_key
                if improved:
                    if use_r3:
                        _check_proven_prefix(candidate["key"], retained_proof)
                        if proved_candidate:
                            _check_proven_prefix(candidate["key"], (proved_candidate[0]["key"], proved_candidate[1]))
                    inc, inc_key = candidate["plan"], candidate["key"]
                    res["timings"]["best_incumbent_s"] = round(time.monotonic() - t0, 4)
                    on_event({"stage": "INCUMBENT", "solver": key, "message": "Improved independently verified plan",
                              "objective": list(candidate["key"])})
                    if proof_on_improvement and "proof" not in features:
                        proof = proof_probe(inc_key)
                        if proof is not None:
                            proved_candidate = candidate, proof
                            full_proof = True
                    # At the count floor, replay the conditional objectives
                    # immediately. A restricted LP never contributes a bound.
                    if (not use_exact_research and not inject and not requested
                            and inc_key[0] == count_floor and time.monotonic() < search_end):
                        proof = certification.early_stock_proof(
                            cp, initial, inc_key, min(search_end, time.monotonic() + certification.CONDITIONAL_SECONDS),
                            is_cancelled)
                        if proof is not None:
                            proved_candidate = candidate, proof
                            full_proof = True
                if "first_feasible_s" not in res["timings"]:
                    res["timings"]["first_feasible_s"] = round(time.monotonic() - t0, 4)
                if "proof" in features and proof_on_improvement:
                    if improved:
                        full_proof = False
                    if (improved or ys and candidate["key"] == inc_key) and not full_proof and not is_cancelled():
                        if "collection" in quality:
                            proof_pending = True
                        else:
                            evaluate_incumbent(candidate)
                else:
                    checked = certification.evaluate_certificates(cp, initial["certificates"], candidate["key"])
                    for i in range(checked["levels_proven"]):
                        res["timings"].setdefault("prefix_proven_by_s", {}).setdefault(str(i), round(time.monotonic() - t0, 4))
                    full_proof = full_proof or checked["levels_proven"] == len(objs)
        if key in observations:
            o = observations[key]
            o["verified_incumbent_retained"] = inc is not None
            att["process_diagnostics"] = o
            att.setdefault("version", o.get("version"))
            att.setdefault("cpu_s", o.get("cpu_s"))
            att.setdefault("peak_rss_mb", round(o["peak_rss_bytes"] / MIB, 1) if o.get("peak_rss_bytes") else None)
            if key == "exact":
                record_exact(o)
        att.update(duration_s=round(time.monotonic() - launched.get(key, time.monotonic()), 3), injected=inject.get(key))
        res["attempts"].append(att)
        on_event({"stage": "ATTEMPT", "solver": key, "message": f"{att['name']}: {att['outcome']}"})

    def drain_ready():
        for key in procs:
            if key in pending and procs[key].exitcode is not None:
                pending.remove(key)
                record(key, *collect(key))

    wait_started = time.monotonic()
    forced = None
    sampled_at = 0.0
    exact_checkpoint = 0.0
    with TemporaryDirectory(prefix="solvers-", dir=workspace) as directory:
        try:
            while pending:
                now = time.monotonic()
                if is_cancelled():
                    if use_021r:
                        clock["cancel_observed"] = now
                    cancelled, forced = True, "cancelled"
                    break
                if now >= hard_deadline:
                    forced = "supervisor_deadline"
                    break
                if "collection" in quality:
                    drain_ready()
                    if proof_pending and not full_proof:
                        proof_pending = False
                        evaluate_incumbent(_best_candidate(candidates, "tie" in quality))
                    if use_p06 and proof_pending and not full_proof:
                        # Reap any child that exited during the probe before re-probing.
                        drain_ready()
                    if full_proof:
                        drain_ready()
                        if full_proof and pending:
                            forced = "proof_race"
                            break
                while waiting and sum(procs[k].exitcode is None for k in pending if k in procs) < parallel:
                    key = waiting.pop(0)
                    if time.monotonic() >= solver_deadline:
                        pending.remove(key)
                        record(key, *collect(key))
                    else:
                        launch(key, directory)
                if now >= sampled_at:
                    for key in pending & procs.keys():
                        sample = linux_metrics(procs[key].pid)
                        o = observations[key]
                        if sample and sample["start_ticks"] == o.setdefault("start_ticks", sample["start_ticks"]):
                            o.update(sample)
                    sampled_at = now + .025
                    if "exact" in pending and "exact" in observations and now >= exact_checkpoint:
                        record_exact(observations["exact"])
                        exact_checkpoint = now + .25
                # Reap before classifying the exit or accepting the atomic reply.
                if "collection" not in quality:
                    drain_ready()
                if full_proof and pending and (not use_u_proof or proof_on_improvement):
                    forced = "proof_race"
                    break
                if pending:
                    time.sleep(.025)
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
            for key in chosen:
                if key in pending and forced:
                    if key in procs:
                        record(key, *collect(key, forced))
                    elif forced != "cancelled":
                        record(key, "stopped" if forced == "proof_race" else "timeout", {"reason": forced})
            res["timings"]["solver_cleanup_s"] = round(time.monotonic() - cleanup_started, 4)
            if use_021r:
                clock.update(portfolio_start=wait_started, cleanup_start=cleanup_started,
                             cleanup_end=time.monotonic(), stop=forced or "drained")

    if cancelled:
        res["diagnostics"].append("Cancelled by user")
        return _complete(cp, res, t0, "CANCELLED")

    on_event({"stage": "VERIFYING", "message": "Comparing verified candidates and proof claims"})
    if research_mode == EXACT_T_RESEARCH_MODE:
        from .exact_t_purchase import witness

        purchase_witness = witness(cp)
    if proved_candidate is not None and proved_candidate[0]["key"] == inc_key:
        best, proof = proved_candidate
        if "tie" in quality:
            best = _best_candidate(candidates, True)
        res["strategy"]["stop_reason"] = "verified_full_proof_during_portfolio"
        result = _complete(cp, res, t0, "GLOBAL_OPTIMAL", best, proof, deadline=deadline, is_cancelled=is_cancelled)
    else:
        if (research_mode == CLOSURE_MODE and "q1_primal" in p06r and candidates
                and objs[0] in ("material_cost", "total_stock_length") and "distinct_patterns" not in objs
                and not is_cancelled()
                and (retained_proof is None or not retained_proof[1]["levels_proven"])):
            stats = res["strategy"]["terminal_purchase"] = {}
            improved = _terminal_purchase(cp, _best_candidate(candidates, "tie" in quality),
                                          search_end, is_cancelled, stats)
            if improved:
                _check_proven_prefix(improved["key"], retained_proof, objs)
                inc_key = improved["key"]
                candidates.append(improved)
                res["timings"]["best_incumbent_s"] = round(time.monotonic() - t0, 4)
                on_event({"stage": "INCUMBENT", "solver": "constructive",
                          "message": "Verified terminal stock exchange", "objective": list(inc_key)})
        residual_objectives = {"distinct_patterns"}
        if cp["rules"]["rmin"]:
            residual_objectives.update(("scrap_length", "reusable_remnant"))
        use_q3 = "q3_support" in p06r
        residual_end = (deadline - .8
                        if (((use_unified and limit >= 5 and len(cp["parts"]) >= 256)
                             or (use_q3 and limit >= 2 and len(cp["parts"]) >= 64))
                            and residual_objectives.intersection(objs)) else None)
        if use_021r and residual_end is not None:
            residual_end = min(residual_end, search_end)
        result = finalize(cp, candidates, res, duals, t0, is_cancelled=is_cancelled, deadline=deadline, initial=initial,
                          purchase_witness=purchase_witness, unified=use_unified,
                          residual_end=residual_end, retained_proof=retained_proof,
                          proof_memory=proof_work.memory if proof_work else None,
                          stable_ties="tie" in quality, protect_support="primal" in quality,
                          parity_support=use_q3, adaptive_moves=use_q3, demand_cover=use_021, search_first=use_r2 and use_q3)
    if proof_work is not None:
        result["strategy"]["p04r_proof"] = proof_work.output()
        if use_p06:
            result["strategy"]["p06_runtime_contract"] = True
        if use_p06r:
            result["strategy"]["p06r_mode"] = True
    if "exact" in observations:
        o = observations["exact"]
        o["verified_fallback_completed"] = result.get("best_solver") not in (None, "exact") and bool(
            result.get("verification", {}).get("valid")
        )
        record_exact(o)
    return result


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
