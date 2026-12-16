"""Cross-check bounded proposals, exact evidence and operator rollback."""
from collections import Counter
from copy import deepcopy
from itertools import product
from random import Random
from time import monotonic

import pytest

from optimization import adapter_cg as cg, bounds, certification, hub, purchase_pricing, solver_process as sp
from optimization.exact_k_budget import Budget, Stop
from optimization.support_repack import absorb_pairs, capped_batches
from test_task021 import canonical


def test_density_suffix_matches_bounded_pricer_at_each_stop():
    rng = Random(3905)
    for _ in range(80):
        widths = [rng.randrange(2, 90) for _ in range(10)]
        dual = [rng.randrange(1, 50) for _ in widths]
        demand = [80] * len(widths)
        cp = dict(parts=[dict(material="steel", w=w, d=d) for w, d in zip(widths, demand)])
        order = purchase_pricing.density_orders(cp, dual)["steel"]
        for cap, limit in product((50, 130), (1, 15, 1536)):
            actual = purchase_pricing.price(order, cap, len(dual), limit, lambda: None)
            if min(widths) > cap:
                assert actual is None
                continue
            u, exact, vector = bounds.knapsack_upper([p * bounds.DUAL_SCALE for p in dual], widths,
                                                     demand, cap, node_limit=limit, fast_search=True)
            assert actual == (u / bounds.DUAL_SCALE, exact, vector)
    assert purchase_pricing.price([(1, 3, 0, 1)], 6, 1, 100, lambda: None) is None
    assert purchase_pricing.price([(1, 3, 0, 2)], 6, 1, 4096, lambda: None) is None
    with pytest.raises(Stop):
        purchase_pricing.price(order, 130, len(order), 100, Budget(0, 3).tick)


def test_highs_increment_is_relative_to_the_reused_model_clock():
    import highspy

    h = highspy.Highs()
    h.setOptionValue("output_flag", False)
    h.setOptionValue("threads", 1)
    h.addVar(0, 1)
    h.run()
    spent = cg._native_limit(h, .125, True)
    assert spent == h.getRunTime() > 0
    assert h.getOptionValue("time_limit")[1] == spent + .125
    cg._native_limit(h, .125, False)
    assert h.getOptionValue("time_limit")[1] == .125


def test_partial_price_cannot_advance_snapshot(monkeypatch):
    cp = canonical(dict(stocks=[dict(code="S", length_mm=20)],
                        parts=[dict(code="P", quantity=7, length_mm=4)], objectives=["stock_count"]))
    monkeypatch.setenv(sp.EXACT_RESEARCH_ENV, sp.CLOSURE_MODE)

    def interrupted(*args, **kwargs):
        raise Stop("pricing_deadline")

    monkeypatch.setattr(cg, "_price", interrupted)
    stats, snapshots = {"lp_solves": 0}, []
    y, x, obj, _ = cg._cg(cp, "stock_count", monotonic() + 3, stats, work_rounds=2,
                          snapshots=snapshots, staged=True)
    assert stats["pricing_exit"] == "partial_scan"
    assert snapshots == [] and y is x is obj is None


def test_absorption_conserves_original_demand_quotas_and_capacity():
    cp = canonical(dict(stocks=[dict(code="S", length_mm=24, quantity=4)],
                        parts=[dict(code=c, quantity=q, length_mm=10) for c, q in zip("ABC", (3, 3, 2))],
                        rules=dict(kerf_mm=2), objectives=["stock_count", "distinct_patterns"]))
    rows = Counter({(0, ((0, 1), (2, 1))): 1, (0, ((1, 1), (2, 1))): 1, (0, ((0, 1), (1, 1))): 2})
    before = rows.copy()
    assert absorb_pairs(cp, rows, Budget(0, 200_000), lambda: False)[0] == 0
    assert absorb_pairs(cp, rows, Budget(monotonic() + 1, 200_000), lambda: True)[0] == 0
    assert before == rows
    assert absorb_pairs(cp, rows, Budget(monotonic() + 1, 200_000), lambda: False)[0] == 1
    assert rows == {(0, ((2, 2),)): 1, (0, ((0, 1), (1, 1))): 3}


def test_batch_respects_quota_and_rejects_incompatible_geometry():
    cp = canonical(dict(stocks=[dict(code="A", length_mm=25, quantity=1),
                                dict(code="B", length_mm=22, quantity=3)],
                        parts=[dict(code=c, quantity=2, length_mm=10) for c in "ABCD"],
                        constraints=[dict(type="max_pieces_per_pattern", value=2)],
                        rules=dict(kerf_mm=2), objectives=["stock_count", "distinct_patterns"]))
    rows = Counter({(int(i > 0), ((i, 2),)): 1 for i in range(4)})
    proposal = capped_batches(cp, rows, Budget(monotonic() + 1, 500), lambda: False)
    assert len(proposal) == 3
    assert sum(q for (s, _), q in proposal.items() if s == 0) == 1
    cp["stocks"][1]["C"] -= 1
    assert capped_batches(cp, rows, Budget(monotonic() + 1, 500), lambda: False) is None


@pytest.mark.parametrize("quota", [0, 2, 4])
def test_enumerate_bar_multisets_without_layered_dp(quota):
    # Enumerate physical bars directly, including trim kerfs, final cut and
    # separate minima. Never use the solver's pattern generator or dominance.
    cp = canonical(dict(stocks=[dict(code="S", length_mm=27, quantity=quota, unit_cost=1),
                                dict(code="T", length_mm=32, quantity=8, unit_cost=2)],
                        parts=[dict(code="A", length_mm=11, quantity=7), dict(code="B", length_mm=9, quantity=6)],
                        rules=dict(kerf_mm=1, head_trim_mm=1, tail_trim_mm=1, min_remnant_mm=4),
                        constraints=[dict(type="max_pieces_per_pattern", value=2)],
                        objectives=["distinct_patterns", "material_cost", "reusable_remnant", "scrap_length"]))
    feasible = []
    # All two-piece or one-piece compositions. For each small-stock choice
    # and each large-stock pair count, singles are determined by conservation.
    for small in product(range(quota + 1), repeat=5):
        if sum(small) > quota:
            continue
        for aa, ab, bb in product(range(4), range(7), range(4)):
            a = 7 - 2 * (small[0] + aa) - small[1] - ab - small[3]
            b = 6 - 2 * (small[2] + bb) - small[1] - ab - small[4]
            large = (aa, ab, bb, a, b)
            if min(a, b) < 0 or sum(large) > 8:
                continue
            scrap = reuse = 0
            for stock, counts in [(27, small), (32, large)]:
                for q, length, cuts in zip(counts, (22, 20, 18, 11, 9), (1, 1, 1, 0, 0)):
                    leftover = stock - 4 - length - cuts - 1
                    usable = leftover if leftover >= 4 else 0
                    reuse += q * usable
                    scrap += q * (stock - length - usable)
            feasible.append((sum(q > 0 for q in small + large), 100 * sum(small) + 200 * sum(large),
                             -100 * reuse, 100 * scrap))
    assert certification.ordered_optimum(cp, None, None)[0] == min(feasible)
    assert certification.ordered_optimum(cp, None, None, marginal=True)[0] == tuple(map(min, zip(*feasible)))


def test_closure_is_local_and_rollback_rechecks_hash_and_proof(monkeypatch):
    monkeypatch.setenv(sp.EXACT_RESEARCH_ENV, sp.CLOSURE_MODE)
    assert sp.exact_research_mode() == sp.CLOSURE_MODE
    cp = canonical(dict(stocks=[dict(code="X", length_mm=91, quantity=3, unit_cost=1),
                                dict(code="Y", length_mm=91, unit_cost=2)],
                        parts=[dict(code=c, length_mm=45, quantity=7) for c in "AB"],
                        rules=dict(kerf_mm=1), objectives=["stock_count", "material_cost", "distinct_patterns"]))
    result = hub.run(cp, time_limit=4)
    assert result["status"] == "GLOBAL_OPTIMAL"
    assert result["certification"]["certificates"][-1]["format"] == "ordered-marginals/v1"
    for env, value in [("LINEAROPT_MANAGED_ROLE", "worker"), ("CLERK_PUBLISHABLE_KEY", "pk_live_"),
                       ("CLERK_SECRET_KEY", "sk_live_")]:
        with monkeypatch.context() as m:
            m.setenv(env, value)
            assert sp.exact_research_mode() is None
    monkeypatch.delenv(sp.EXACT_RESEARCH_ENV)
    assert certification.verify_result(cp, result)
    bad = deepcopy(result)
    bad["certification"]["certificates"][-1]["canonical_hash"] = "0" * 64
    with pytest.raises(certification.Uncertified):
        certification.verify_result(cp, bad)
