"""Independent affine purchase replay, and wide grouped-plan physical invariants."""
from collections import Counter
from copy import deepcopy
from itertools import product
from fractions import Fraction
from math import ceil
from random import Random
import time

import pytest

from optimization import adapter_cg, certification, exact_t_purchase, exact_t_sparse, hub, physical, sparse_plan, verifier
from optimization.canonical import ProblemIn, canonicalize
from optimization.exact_k_budget import Budget, Stop
from optimization.solver_process import EXACT_RESEARCH_ENV, EXACT_T_RESEARCH_MODE, exact_research_mode


@pytest.mark.parametrize("seed", range(80))
def test_affine_purchase_agrees_with_exhaustive_capacity_cover(seed):
    rng = Random(seed)
    need = rng.randrange(2, 24)
    prices = [rng.randrange(0, 8) for _ in range(3)]
    prices[1] = prices[0] + 1
    base, slope = rng.randrange(2, 10), rng.randrange(1, 5)
    limits = [rng.randrange(1, 6), None, rng.randrange(0, 5)]
    stock = [dict(code=str(j), unit_cost=p, length_mm=base + slope * p, quantity=limits[j])
             for j, p in enumerate(prices)]
    # Another material forces independent summation and catches accidental quota pooling.
    stock += [{**s, "code": "B" + s["code"], "material": "B"} for s in stock]
    cp = canonicalize(ProblemIn(stocks=stock,
        parts=[dict(code="A", length_mm=1, quantity=need),
               dict(code="B", material="B", length_mm=1, quantity=need + 1)],
        objectives=["material_cost", "stock_count"]))
    expected = []
    actual = []
    for demand in (need, need + 1):
        cheapest = {}
        feasible = []
        for take in product(*(range(min(demand, cap) + 1) if cap is not None else range(demand + 1)
                              for cap in limits)):
            bars = sum(take)
            if not 1 <= bars <= demand:
                continue
            cost = 100 * sum(q * p for q, p in zip(take, prices))
            cheapest[bars] = min(cheapest.get(bars, cost), cost)
            if sum(q * (base + slope * p) for q, p in zip(take, prices)) >= demand:
                feasible.append(cost)
        # Enumerate every purchase vector and every possible integer bar
        # count. The capacity inequality alone can admit unrealizable costs.
        expected.append(min(max(cost, ceil(Fraction(100 * (demand - base * bars), slope)))
                            for bars, cost in cheapest.items()))
        actual.append(min(feasible))
    witness = exact_t_purchase.witness(cp)
    assert witness is not None
    assert certification.check_certificate(cp, witness) == {"material_cost": sum(expected)}
    assert sum(expected) <= sum(actual)


def affine_fixture():
    return canonicalize(ProblemIn(
        stocks=[dict(code="S1", length_mm=15, unit_cost=3.0, quantity=1),
                dict(code="S2", length_mm=20, unit_cost=4.0),
                dict(code="S3", length_mm=25, unit_cost=5.0, quantity=0)],
        parts=[dict(code="X", length_mm=5, quantity=11)],
        rules=dict(kerf_mm=1), objectives=["material_cost", "stock_count"]))


@pytest.mark.parametrize("field,value", [("canonical_hash", "wrong"), ("bounds", {"material_cost": 2000}),
                                         ("relations", []), ("relations", [["default",1,1,1]]),
                                         ("relations", [["DEFAULT",True,1,1]]),
                                         ("relations", [["DEFAULT",1,0,1]]),
                                         ("relations", [["DEFAULT",1,1,2**65]])])
def test_affine_purchase_rejects_adversarial_witness(field,value):
    cp = affine_fixture()
    witness = exact_t_purchase.witness(cp)
    assert witness is not None
    with pytest.raises(certification.Uncertified):
        certification.check_certificate(cp, {**witness, field:value})


def test_affine_relation_recomputed_for_every_in_stock_offer():
    cp = affine_fixture()
    old = exact_t_purchase.witness(cp)
    changed = deepcopy(cp)
    extra = next(stock for stock in changed["stocks"] if stock["avail"] == 0)
    extra.update(avail=1, cost=0)
    changed["hash"] = certification.snapshot_hash(changed)
    assert exact_t_purchase.witness(changed) is None
    with pytest.raises(certification.Uncertified):
        certification.check_certificate(changed, {**old, "canonical_hash": changed["hash"]})
    with pytest.raises(certification.ValidationInterrupted):
        certification.check_certificate(cp,old,deadline=time.monotonic()-1)


def wide_problem(objectives=None):
    return canonicalize(ProblemIn(
        stocks=[dict(code="A", material="A", length_mm=600, unit_cost=2.0, quantity=5),
                dict(code="A2", material="A", length_mm=600, unit_cost=3.0),
                dict(code="B", material="B", length_mm=605)],
        parts=[dict(code=f"P{i}", material="A" if i < 360 else "B",
                    length_mm=20 if i % 3 else 42, quantity=101+i%2) for i in range(600)],
        rules=dict(kerf_mm=2, head_trim_mm=2, tail_trim_mm=3, min_remnant_mm=10),
        constraints=[dict(type="max_pieces_per_pattern", value=32)],
        objectives=objectives or ["stock_count","material_cost","total_stock_length","scrap_length","reusable_remnant"]))


def test_sparse_lift_preserves_group_shapes_inventory_objectives_and_identity():
    cp=wide_problem()
    reduced, members = exact_t_sparse.project(cp)
    assert len(members) == 4 and reduced["stocks"] == cp["stocks"]
    original = exact_t_sparse.exact_engine.construct(reduced)
    lifted = exact_t_sparse.lift(cp,original,members,Budget(time.monotonic()+2,350000))
    assert isinstance(lifted, sparse_plan.SparsePlan)
    mapping = {i:g for g,ids in enumerate(members) for i in ids}
    reconstructed = Counter()
    for stock,pairs,repeats in lifted.rows:
        counts = [0] * len(members)
        for i,count in pairs:
            counts[mapping[i]] += count
        reconstructed[stock,tuple(counts)] += repeats
    assert reconstructed == Counter({(s,a):q for s,a,q in original})
    values = physical.objective_values(reduced, original)
    published=hub.publish(cp, lifted)
    report=verifier.verify_plan(cp,published)
    assert report["valid"]
    assert all(report["objective_values"][o] == values[o] for o in cp["objectives"])
    assert hub._solution_hash(lifted)==hub._solution_hash(lifted.dense())


def test_lift_rejects_lost_demand_oversupply_budget_and_distinct_objective():
    cp=wide_problem()
    reduced, members = exact_t_sparse.project(cp)
    baseline=exact_t_sparse.exact_engine.construct(reduced)
    stock,counts,q=baseline[0]
    now=time.monotonic()
    assert exact_t_sparse.lift(cp,baseline[1:],members,Budget(now+2,350000)) is None
    assert exact_t_sparse.lift(cp,[(stock,counts,q+10**4),*baseline[1:]],members,Budget(now+2,350000)) is None
    with pytest.raises(Stop):
        exact_t_sparse.lift(cp,baseline,members,Budget(now+2,1))
    assert exact_t_sparse.construct(cp,now-1) is None
    assert exact_t_sparse.project(wide_problem(["stock_count","distinct_patterns"])) is None


@pytest.mark.parametrize("blocked",["","LINEAROPT_MANAGED_ROLE","CLERK_PUBLISHABLE_KEY"])
def test_t_mode_local_scope(monkeypatch, blocked):
    monkeypatch.setenv(EXACT_RESEARCH_ENV,EXACT_T_RESEARCH_MODE)
    for key in ("LINEAROPT_MANAGED_ROLE","CLERK_PUBLISHABLE_KEY"):
        monkeypatch.delenv(key,raising=False)
    if blocked:
        monkeypatch.setenv(blocked,"pk_live_guard" if blocked=="CLERK_PUBLISHABLE_KEY" else "worker")
    assert (exact_research_mode()==EXACT_T_RESEARCH_MODE)==(not blocked)


def test_delayed_cg_accepts_sparse_seed_when_width_classes_cannot_be_reduced(monkeypatch):
    cp = canonicalize(ProblemIn(
        stocks=[dict(code="S", length_mm=100)],
        parts=[dict(code="P1", length_mm=30, quantity=1), dict(code="P2", length_mm=20, quantity=1)],
        objectives=["stock_count"],
    ))
    rows = [(0, ((0, 1), (1, 1)), 1)]
    plan = sparse_plan.decode(cp, sparse_plan.payload(cp,rows))
    def capture_seed(_problem, _budget, seed, *, deterministic):
        assert deterministic is False
        return seed

    monkeypatch.setattr(adapter_cg, "_solve", capture_seed)
    assert adapter_cg.solve(cp, 1, plan) == plan.dense()
