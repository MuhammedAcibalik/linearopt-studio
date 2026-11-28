"""Deterministic primal equality, exact small oracle, and stopping boundaries."""
from random import Random
import time

import pytest

from optimization import exact_engine, exact_k_runtime, exact_plan_guard, exact_s_primal
from optimization.canonical import ProblemIn, canonicalize
from optimization.exact_k_budget import Budget
from optimization.exact_k_hub_adapter import S_ENGINE_VERSION, version
from optimization.solver_process import EXACT_RESEARCH_ENV, EXACT_S_RESEARCH_MODE, exact_research_mode


def canonical(stocks, parts, **kwargs):
    return canonicalize(ProblemIn(stocks=stocks, parts=parts, **kwargs))


class Clock:
    """One tick per read, independent of host scheduling."""
    def __init__(self, step=.00001):
        self.count = 0
        self.step = step

    def __call__(self):
        self.count += 1
        return self.count*self.step


@pytest.mark.parametrize("seed", range(96))
def test_indexed_construct_matches_legacy(seed):
    rng = Random(150_100 + seed)
    stocks = [
        {"code": f"S{i:02}", "length_mm": (55, 70, 100)[i % 3],
         "material": ("A", "B")[i % 2], "quantity": (None, 0, 2, 6)[rng.randrange(4)],
         "unit_cost": rng.choice((0, 1, 9, 999_999_999))}
        for i in range(rng.randint(3, 15))
    ]
    parts = [
        {"code": f"P{i:02}", "length_mm": rng.choice((8, 8, 19, 33, 42)),
         "material": ("A", "B")[i % 2], "quantity": rng.randint(1, 20)}
        for i in range(rng.randint(2, 17))
    ]
    cp = canonical(stocks, parts, rules={"kerf_mm": seed % 3, "head_trim_mm": seed%2,
                                        "tail_trim_mm": seed%3, "min_remnant_mm": 12},
                   constraints=[{"type": "max_pieces_per_pattern", "value": 1 + seed%7}])
    before = exact_engine.construct(cp)
    clock1, clock2 = Clock(), Clock()
    first, second = {}, {}
    a = exact_s_primal.construct(cp, 5, clock=clock1, stats=first)
    b = exact_s_primal.construct(cp, 5, clock=clock2, stats=second)
    assert a == b == before
    assert first == second and first["clock_reads"] == clock1.count == clock2.count
    if a is not None:
        assert exact_plan_guard.check(cp, a, time.monotonic()+2, publication=True)


def exhaustive_bar_count(widths, capacity):
    """Independent tiny bin enumeration over explicit pieces and load sums."""
    best = len(widths)
    bins = []

    def visit(i):
        nonlocal best
        if i == len(widths):
            best = min(best, len(bins))
            return
        if len(bins) >= best:
            return
        w = widths[i]
        for j, used in enumerate(bins):
            if used+w <= capacity:
                bins[j] += w
                visit(i+1)
                bins[j] -= w
        bins.append(w)
        visit(i+1)
        bins.pop()
    visit(0)
    return best


@pytest.mark.parametrize("widths", [(6,4),(6,5),(4,5,6),(2,3,4,5),(8,8,3,3),(4,4,4,4)])
def test_small_reconstruction_vs_exhaustive(widths):
    cp = canonical([{"code":"S", "length_mm":10, "quantity":len(widths)}],
                   [{"code":str(i),"length_mm":w,"quantity":1} for i,w in enumerate(widths)],
                   objectives=["stock_count","total_stock_length"])
    n = len(widths)
    plan = [(0, tuple(int(i == j) for i in range(n)), 1) for j in range(n)]
    incumbent = exact_plan_guard.check(cp, plan, time.monotonic()+2, publication=True)
    candidate, status = exact_s_primal.repair_neighborhood(cp, incumbent, Budget(time.monotonic()+2,50_000))
    optimum = exhaustive_bar_count(widths,10)
    assert (candidate is not None) == (optimum < n), status
    if candidate is not None:
        checked = exact_plan_guard.check(cp, candidate, time.monotonic()+2, publication=True)
        assert checked is not None and optimum <= checked.values["stock_count"] < n


def test_primal_budget_returns_no_partial_plan():
    cp = canonical([{"code":"S","length_mm":20}],
                   [{"code": str(i),"length_mm":5+i,"quantity":9} for i in range(8)])
    for end,work,reason in ((.00003,10_000,"deadline"),(1,10,"work_limit")):
        stats = {}
        assert exact_s_primal.construct(cp,end,clock=Clock(),work_limit=work,stats=stats) is None
        assert stats["stop"] == reason


@pytest.mark.parametrize("mode_env", ("", "worker", "live"))
def test_s_operator_only(monkeypatch, mode_env):
    monkeypatch.setenv(EXACT_RESEARCH_ENV, EXACT_S_RESEARCH_MODE)
    monkeypatch.setenv("LINEAROPT_MANAGED_ROLE", "worker" if mode_env=="worker" else "")
    monkeypatch.setenv("CLERK_PUBLISHABLE_KEY", "pk_live_synthetic" if mode_env=="live" else "")
    assert (exact_research_mode() == EXACT_S_RESEARCH_MODE) == (not mode_env)
    assert (version() == S_ENGINE_VERSION) == (not mode_env)


@pytest.mark.parametrize("budget",(.15,1))
def test_q_and_r_same_clock_same_short_path(monkeypatch,budget):
    cp = canonical([{"code":"a","length_mm":100,"unit_cost":10},{"code":"b","length_mm":70,"unit_cost":4}],
                   [{"code":f"P{i}","length_mm":6+2*i,"quantity":21+i} for i in range(18)],
                   objectives=["material_cost","stock_count"])
    results = []
    for policy in ("purchase-refinement","adaptive-memory"):
        clock = Clock(.00003)
        with monkeypatch.context() as isolated:
            isolated.setattr(time, "monotonic", clock)
            row = exact_k_runtime.solve(cp,budget,policy=policy)
        results.append((row.get("plan"),row["status"],row["stop_reason"],
                        row["k_metrics"]["phases"],clock.count))
    assert results[0] == results[1]



def test_unit_cost_seed_verified_and_stops_cleanly():
    cp = canonical([{"code":"A","length_mm":100,"unit_cost":12},
                    {"code":"B","length_mm":105,"unit_cost":2,"quantity":3}],
                   [{"code":"P","length_mm":48,"quantity":7}],
                   objectives=["material_cost","stock_count"],
                   rules={"kerf_mm":1,"head_trim_mm":1,"min_remnant_mm":20})
    candidate = exact_s_primal.unit_cost_candidate(cp,time.monotonic()+1)
    checked = exact_plan_guard.check(cp,candidate,time.monotonic()+1,publication=True)
    assert checked and checked.values["material_cost"] == 1800
    assert exact_s_primal.unit_cost_candidate(cp,time.monotonic()-1) is None
