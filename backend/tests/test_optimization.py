"""Optimization correctness suite: exhaustive oracle, verifier negatives, failure injection."""
import itertools
import random
import sys
from functools import lru_cache
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from optimization import adapter_cpsat, adapter_highs, exact_engine, hub, verifier  # noqa: E402
from optimization.canonical import (InvalidInput, ProblemIn, UnsupportedConstraint, canonicalize,  # noqa: E402
                                    objective_key)
from optimization.solver_process import SolverMailbox  # noqa: E402


def mk(stocks, parts, kerf=0, head=0, tail=0, rmin=0, objectives=("stock_count",), constraints=()):
    return canonicalize(ProblemIn(
        stocks=[{"code": f"S{i}", "length_mm": L, "quantity": q, "unit_cost": c} for i, (L, q, c) in enumerate(stocks)],
        parts=[{"code": f"P{i}", "length_mm": l, "quantity": d} for i, (l, d) in enumerate(parts)],
        rules={"kerf_mm": kerf, "head_trim_mm": head, "tail_trim_mm": tail, "min_remnant_mm": rmin},
        objectives=list(objectives), constraints=list(constraints)))


def oracle(cp):
    """Independent exhaustive DP over bar patterns (own pattern generator, own physics)."""
    k, h, t, rmin = (cp["rules"][x] for x in ("k", "h", "t", "rmin"))
    parts, stocks = cp["parts"], cp["stocks"]
    pats = []
    for si, s in enumerate(stocks):
        usable = s["L"] - (h + k if h else 0) - (t + k if t else 0)
        for counts in itertools.product(*[range(p["d"] + 1) for p in parts]):
            n = sum(counts)
            if not n:
                continue
            load = sum(p["l"] * c for p, c in zip(parts, counts)) + k * (n - 1)
            if load > usable:
                continue
            left = usable - load
            rem = left - min(k, left)
            scrap = s["L"] - sum(p["l"] * c for p, c in zip(parts, counts)) - (rem if rmin and rem >= rmin else 0)
            vals = {"stock_count": 1, "material_cost": s["cost"], "total_stock_length": s["L"], "scrap_length": scrap}
            pats.append((si, counts, tuple(vals[o] for o in cp["objectives"])))

    @lru_cache(None)
    def best(R, avail):
        if not any(R):
            return tuple(0 for _ in cp["objectives"])
        out = None
        for si, counts, v in pats:
            if avail[si] == 0 or any(c > r for c, r in zip(counts, R)):
                continue
            sub = best(tuple(r - c for r, c in zip(R, counts)),
                       tuple(a - 1 if i == si and a is not None else a for i, a in enumerate(avail)))
            if sub is not None:
                cand = tuple(a + b for a, b in zip(v, sub))
                out = cand if out is None or cand < out else out
        return out

    return best(tuple(p["d"] for p in parts), tuple(s["avail"] for s in stocks))


def isolated(module, cp, inject=None):
    """Native solvers run in their own process, exactly as in production (OR-Tools and HiGHS bundle conflicting symbols)."""
    import multiprocessing as mp
    key = {exact_engine: "exact", adapter_highs: "highs", adapter_cpsat: "ortools"}[module]
    ctx = mp.get_context("spawn")
    with TemporaryDirectory() as directory:
        mailbox = SolverMailbox(Path(directory) / "solver.json")
        p = ctx.Process(target=hub._child, args=(key, cp, 20, exact_engine.construct(cp), inject, mailbox))
        p.start()
        try:
            p.join(60)
            assert p.exitcode == 0, p.exitcode
            _, outcome, res = mailbox.read()
        finally:
            if p.is_alive():
                p.kill()
                p.join(2)
        assert outcome == "ok", res
        return res


def random_case(rng):
    stocks = [(rng.choice([1000, 1200, 1500]), rng.choice([None, 2, 3, 5]), rng.randint(1, 9))
              for _ in range(rng.randint(1, 2))]
    parts = [(rng.randint(150, 700), rng.randint(1, 3)) for _ in range(rng.randint(1, 3))]
    objs = rng.choice([("stock_count",), ("stock_count", "scrap_length"), ("material_cost",), ("total_stock_length",)])
    return mk(stocks, parts, kerf=rng.choice([0, 3, 4.5]), head=rng.choice([0, 10]), tail=rng.choice([0, 5]),
              rmin=rng.choice([0, 200]), objectives=objs)


@pytest.mark.parametrize("seed", range(25))
@pytest.mark.parametrize("module", [exact_engine, adapter_highs, adapter_cpsat])
def test_solvers_match_exhaustive_oracle(seed, module):
    cp = random_case(random.Random(seed))
    if not set(cp["objectives"]) <= module.SUPPORTED_OBJECTIVES:
        pytest.skip("objective outside adapter capability")
    expected = oracle(cp)
    res = isolated(module, cp)
    if expected is None:
        assert res["status"] in ("infeasible", "unknown")
        return
    assert res["status"] == "optimal"
    pub = hub.publish(cp, res["plan"])
    rep = verifier.verify_plan(cp, pub)
    assert rep["valid"], rep["errors"]
    assert objective_key(cp["objectives"], rep["objective_values"]) == expected


def test_kerf_exact_fit_and_material_balance():
    cp = mk([(1000, None, 0)], [(498.5, 2)], kerf=3)  # 498.5+3+498.5 = 1000 -> exact fit, no final kerf
    res = hub.run(cp, mode="exact", time_limit=10)
    assert res["status"] == "GLOBAL_OPTIMAL" and res["kpis"]["stock_count"] == 1
    segs = res["plan"]["patterns"][0]["segments"]
    assert sum(s["length"] for s in segs) == 100000 and [s["kind"] for s in segs] == ["part", "kerf", "part"]


def test_clipped_final_kerf_and_remnant_classification():
    cp = mk([(1000, None, 0)], [(400, 2)], kerf=5, rmin=150)
    pat = hub.run(cp, time_limit=10)["plan"]["patterns"][0]
    kinds = [(s["kind"], s["length"]) for s in pat["segments"]]
    assert kinds == [("part", 40000), ("kerf", 500), ("part", 40000), ("kerf", 500), ("remnant", 19000)]


def test_verifier_rejects_tampered_plans():
    cp = mk([(1000, 1, 0)], [(400, 2)], kerf=5)
    res = hub.run(cp, time_limit=10)
    pub = res["plan"]
    import copy
    bad = copy.deepcopy(pub)
    bad["patterns"][0]["segments"][1]["length"] = 100  # shrink kerf
    assert not verifier.verify_plan(cp, bad)["valid"]
    bad = copy.deepcopy(pub)
    bad["patterns"][0]["repetitions"] = 2  # overconsume stock / overproduce
    assert not verifier.verify_plan(cp, bad)["valid"]
    bad = copy.deepcopy(pub)
    bad["patterns"][0]["segments"][-1]["kind"] = "remnant"
    assert not verifier.verify_plan(cp, bad)["valid"]


def test_infeasible_and_unsupported():
    assert hub.run(mk([(1000, None, 0)], [(1200, 1)]), time_limit=5)["status"] == "PROVEN_INFEASIBLE"
    assert hub.run(mk([(1000, 1, 0)], [(600, 2)]), time_limit=5)["status"] == "PROVEN_INFEASIBLE"
    with pytest.raises(UnsupportedConstraint):
        mk([(1000, None, 0)], [(100, 1)], constraints=[{"type": "grain_direction"}])
    with pytest.raises(InvalidInput):
        mk([(1000, None, 0)], [(100.001, 1)])


def test_large_quantities_are_multiplicity_aware():
    cp = mk([(6000, None, 0)], [(1000, 10**9)], kerf=0)
    res = hub.run(cp, mode="exact", time_limit=10)
    assert res["status"] == "GLOBAL_OPTIMAL" and res["kpis"]["stock_count"] == 166666667


def test_max_pieces_constraint_enforced():
    cp = mk([(1000, None, 0)], [(100, 10)], constraints=[{"type": "max_pieces_per_pattern", "value": 4}])
    res = hub.run(cp, time_limit=10)
    assert res["status"] == "GLOBAL_OPTIMAL" and res["kpis"]["stock_count"] == 3


@pytest.mark.parametrize("mode", ["crash", "exception", "timeout"])
def test_failure_injection_fallback(mode):
    cp = mk([(1000, None, 0)], [(450, 3), (300, 4)], kerf=3)
    res = hub.run(cp, mode="portfolio", time_limit=4, inject={"ortools": mode, "highs": mode})
    assert res["status"] == "GLOBAL_OPTIMAL"
    assert res["best_solver"] in ("exact", "constructive")
    assert res["verification"]["valid"]


def test_invalid_output_preserves_verified_fallback():
    cp = mk([(1000, None, 0)], [(450, 3), (300, 4)], kerf=3)
    _, fallback, _ = hub.inspect_evidence(cp, "exact", isolated(exact_engine, cp))
    assert fallback is not None
    attempts = []
    # Require both real corrupt replies. A portfolio may stop either child
    # after a proof arrives or exhaust the shared budget before a reply.
    for solver, module in (("ortools", adapter_cpsat), ("highs", adapter_highs)):
        payload = isolated(module, cp, inject="invalid_output")
        attempt, candidate, _ = hub.inspect_evidence(cp, solver, payload)
        assert candidate is None and attempt.get("verified") is False, attempt
        assert attempt["solver_reported_levels"] == 1 and attempt["levels_proven"] == 0
        attempts.append(attempt)
    res = hub.finalize(cp, [fallback], {"attempts": attempts, "diagnostics": [], "limitations": []})
    assert res["status"] == "GLOBAL_OPTIMAL"
    assert res["best_solver"] == "exact" and res["fallback_activated"] and res["verification"]["valid"]
