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


def _residual_case(widths, threshold, *, cross_pairs=False):
    cp = canonical(dict(stocks=[dict(code="S", length_mm=12, quantity=4)],
                        parts=[dict(code=str(i), length_mm=w, quantity=2) for i, w in enumerate(widths)],
                        constraints=[dict(type="max_pieces_per_pattern", value=2)],
                        rules=dict(min_remnant_mm=threshold),
                        objectives=["reusable_remnant", "stock_count", "distinct_patterns"]))
    plan = [(0, tuple(2 * int(i == j) for i in range(4)), 1) for j in range(4)]
    if cross_pairs:
        plan = [(0, tuple(int(i in (j, k)) for i in range(4)), 1)
                for j in (0, 1) for k in (2, 3)]
    pub, report, key = hub._evaluate(cp, plan)
    assert report["valid"]
    return cp, dict(solver="constructive", plan=plan, published=pub, report=report, key=key)


def test_batch_can_improve_earlier_goal_but_cannot_override_a_proof(monkeypatch):
    monkeypatch.setenv(sp.EXACT_RESEARCH_ENV, sp.CLOSURE_MODE)
    cp, previous = _residual_case((6, 6, 4, 4), 4, cross_pairs=True)
    assert previous["key"] == (0, 4, 4)
    candidate, proof = hub._refine_residual(cp, previous, None, float("inf"), lambda: False,
                                            protect_support=True, parity_support=True)
    assert proof is None and candidate["key"] == (-800, 4, 2)
    assert hub._evaluate(cp, candidate["plan"])[2] == candidate["key"]
    with pytest.raises(certification.Uncertified, match="contradicts_proven_prefix"):
        hub.finalize(cp, [previous], dict(strategy={}, timings={}, diagnostics=[]), search_first=True,
                     protect_support=True, parity_support=True, is_cancelled=lambda: False,
                     residual_end=float("inf"), retained_proof=(previous["key"], {"levels_proven": 1}))


def test_worse_batch_resumes_original_rows_and_shares_work(monkeypatch):
    monkeypatch.setenv(sp.EXACT_RESEARCH_ENV, sp.CLOSURE_MODE)
    cp, previous = _residual_case((6, 5, 4, 4), 2)
    old = deepcopy(previous)
    stats = {}
    candidate, proof = hub._refine_residual(cp, previous, None, float("inf"), lambda: False,
                                            protect_support=True, parity_support=True, stats=stats)
    assert previous == old and previous["key"] == (-1000, 4, 4)
    # The rejected 6+5 / 4+4 pairing yields only 8 units. The fallback
    # pairs 6+4 and 5+4 twice each, retaining all 10 units with two setups.
    assert candidate["key"] == (-1000, 4, 2) and proof is None
    assert stats["batch_rejected"] and stats["moves"] == 2 and 0 < stats["work"] <= 200_000
    assert hub._refine_residual(cp, previous, None, float("inf"), lambda: True,
                                protect_support=True) == (previous, None)


def test_mixed_radix_quota_digit_and_independent_marginals():
    # The only short stock patterns are B, C and CC. Long stock admits
    # all one- and two-piece assignments except AA and AB.
    cp = canonical(dict(stocks=[dict(code="S", length_mm=6, quantity=4, unit_cost=1),
                                dict(code="T", length_mm=10, quantity=9, unit_cost=5)],
                        parts=[dict(code=c, length_mm=w, quantity=d) for c, w, d in
                               (("A", 7, 3), ("B", 5, 5), ("C", 3, 6))],
                        constraints=[dict(type="max_pieces_per_pattern", value=2)],
                        rules=dict(min_remnant_mm=3),
                        objectives=["stock_count", "material_cost", "reusable_remnant", "distinct_patterns"]))
    keys = []
    for b, c, cc in product(range(5), repeat=3):
        short = b + c + cc
        if short > 4:
            continue
        for ac, bb, bc, cc2 in product(range(4), range(3), range(6), range(4)):
            singles = (3 - ac, 5 - b - bb * 2 - bc, 6 - c - cc * 2 - ac - bc - cc2 * 2)
            long = ac + bb + bc + cc2 + sum(singles)
            if min(singles) < 0 or long > 9:
                continue
            retained = 3 * c + 4 * cc2 + sum(n * w for n, w in zip(singles, (3, 5, 7)))
            support = sum(n > 0 for n in (b, c, cc, ac, bb, bc, cc2, *singles))
            keys.append((short + long, 100 * (short + 5 * long), -100 * retained, support))
    key, rows = certification.ordered_optimum(cp, None, None, trace=True)
    assert key == min(keys) == hub._evaluate(cp, list(rows))[2]
    minima = tuple(map(min, zip(*keys)))
    assert minima != key and certification.ordered_optimum(cp, None, None, marginal=True) == (minima, ())
    checked = certification.ordered_proof(cp, certification.initial_proof(cp), key, None, None, marginal=True)
    assert checked["levels_proven"] == len(key)
    assert checked["unconditional_bounds"] == dict(zip(cp["objectives"], minima))
    with pytest.raises(certification.ValidationInterrupted):
        certification.ordered_optimum(cp, None, lambda: True, marginal=True)


def test_bounded_split_keeps_every_ordered_disjoint_join():
    from itertools import combinations
    from optimization.exact_balanced_fill import _fixed_suffixes

    # Compare the full ordered list, including ties, against direct enumeration.
    widths = [33, 27, 27, 26, 23, 21, 21, 19, 12, 10, 7, 7]
    for size, cap in product(range(3, 9), (49, 82, 103, 121)):
        half = size // 2
        prefixes = list(combinations(range(len(widths)), half))
        def joined(suffixes):
            return [(x, y) for y, v in suffixes for x in prefixes
                    if x[-1] < y[0] and sum(widths[i] for i in x) + v == cap]
        full = ((s, sum(widths[i] for i in s))
                for s in combinations(range(half, len(widths)), size - half))
        assert joined(_fixed_suffixes(widths, half, size, cap, lambda: None)) == joined(full)


def test_wide_density_path_keeps_column_order_and_dynamic_fallback():
    widths = [20201, 20200, 12351, 14007, 15001, 8809, 3017, 15001, 13709, 11009]
    dual = [31, 30, 21, 17, 25, 12, 6, 25, 23, 19]
    demand = [50] * len(widths)
    cp = dict(parts=[dict(material="steel", w=w, d=d) for w, d in zip(widths, demand)])
    order = purchase_pricing.density_orders(cp, dual)["steel"]
    for cap, limit in product((31001, 123001), (1, 7, 4096, 20000)):
        expected = bounds.knapsack_upper([p * bounds.DUAL_SCALE for p in dual], widths,
                                         demand, cap, node_limit=limit, fast_search=True, fast_dp=True)
        assert purchase_pricing.price(order, cap, len(dual), limit, lambda: None) == (
            expected[0] / bounds.DUAL_SCALE, *expected[1:])
    assert purchase_pricing.price([(11, 11, 0, 9999), (9, 9, 1, 9999)], 79001, 2, 20000, lambda: None) is None
    assert purchase_pricing.price(order, 2000000, len(dual), 20000, lambda: None) is None


def test_sparse_construct_keeps_dense_geometry_and_identity():
    from optimization import exact_s_primal

    cp = canonical(dict(stocks=[dict(code="S", length_mm=15, quantity=1),
                                dict(code="T", length_mm=11, quantity=10)],
                        parts=[dict(code=str(i), length_mm=3 + i % 2, quantity=2) for i in range(6)],
                        rules=dict(kerf_mm=1, min_remnant_mm=2), objectives=["stock_count"]))
    dense = exact_s_primal.construct(cp)
    sparse = exact_s_primal.construct(cp, sparse=True)
    assert hub._evaluate(cp, dense) == hub._evaluate(cp, sparse)
    assert hub._solution_hash(dense) == hub._solution_hash(sparse)
    assert exact_s_primal.construct(cp, sparse=True, work_limit=1) is None


def test_unreachable_depth_keeps_primal_without_exhaustion(monkeypatch):
    from optimization import exact_engine

    cp = canonical(dict(stocks=[dict(code="S", length_mm=10)],
                        parts=[dict(code="A", length_mm=6, quantity=7)], objectives=["stock_count"]))
    monkeypatch.setattr(exact_engine, "STACK_STATE_BYTES", 2 * 4352)
    result = exact_engine.solve(cp, 1, skip_unreachable_leaves=True)
    assert result["stop_reason"] == "search_state_budget" and result["nodes"] == 0
    assert result["status"] == "feasible" and result["levels_proven"] == 0
    assert hub._evaluate(cp, result["plan"])[2] == (7,)


@pytest.mark.parametrize("primary", ["material_cost", "total_stock_length"])
def test_terminal_two_bar_split_respects_quota_and_full_key(primary):
    from optimization.exact_purchase_r2 import repair

    cp = canonical(dict(stocks=[dict(code="L", length_mm=12, unit_cost=5, quantity=1),
                                dict(code="S", length_mm=10, unit_cost=3, quantity=2)],
                        parts=[dict(code="A", length_mm=6, quantity=2), dict(code="B", length_mm=2, quantity=4)],
                        constraints=[dict(type="max_pieces_per_pattern", value=4)],
                        rules=dict(min_remnant_mm=2),
                        objectives=[primary, "reusable_remnant", "scrap_length", "stock_count"]))
    old = [(0, (2, 0), 1), (1, (0, 4), 1)]
    _, _, key = hub._evaluate(cp, old)
    assert key == ((800 if primary == "material_cost" else 2200), -200, 0, 2)
    # No single transfer or one-for-one swap frees exactly two units.
    stats = {}
    result = hub._terminal_purchase(cp, dict(solver="exact", plan=old, key=key, reported_levels=3),
                                    float("inf"), lambda: False, stats)
    assert result["key"] == ((600 if primary == "material_cost" else 2000), 0, 0, 2)
    assert result["report"]["valid"] and result["plan"].rows == ((1, ((0, 1), (1, 2)), 2),)
    assert "reported_levels" not in result and result["levels"] == 0
    assert stats["retained"] and stats["repacked_bars"] == 1 and stats["work"] <= 200_000
    for opts, reason in ((dict(work_limit=1), "work_limit"), (dict(is_cancelled=lambda: True), "cancelled")):
        unchanged, info = repair(cp, old, float("inf"), terminal=True, **opts)
        assert unchanged is old and info["stop"] == reason
    cp["stocks"][1]["avail"] = 1
    assert repair(cp, old, float("inf"), terminal=True)[0] is old


def test_retained_bounds_are_scoped_and_fail_closed():
    goals = ["stock_count", "material_cost", "distinct_patterns"]
    retained = ((3, 80, 3), dict(levels_proven=1, unconditional_bounds={"distinct_patterns": 2},
                                conditional_bounds=[dict(prefix=[3], lower=60, objective="material_cost")]))
    with pytest.raises(certification.Uncertified, match="contradicts_lower_bound"):
        hub._check_proven_prefix((3, 80, 1), retained, goals)
    with pytest.raises(certification.Uncertified, match="contradicts_conditional_bound"):
        hub._check_proven_prefix((3, 55, 3), retained, goals)
    hub._check_proven_prefix((4, 55, 3), retained, goals)
    hub._check_proven_prefix((3, 60, 2), retained, goals)


def test_marginal_interruption_never_invents_component_bounds(monkeypatch):
    cp = canonical(dict(stocks=[dict(code="S", length_mm=30, quantity=4, unit_cost=1),
                                dict(code="L", length_mm=45, unit_cost=7)],
                        parts=[dict(code="A", length_mm=15, quantity=14)],
                        objectives=["stock_count", "material_cost", "distinct_patterns"]))
    key, rows = certification.ordered_optimum(cp, None, None, trace=True)
    assert hub._evaluate(cp, list(rows))[2] == key
    initial = certification.initial_proof(cp)
    original = certification.check_certificate

    def interrupt(problem, witness, *args, **kwargs):
        if witness["format"] == "ordered-marginals/v1":
            raise certification.ValidationInterrupted("INCOMPLETE", "certificate_deadline")
        return original(problem, witness, *args, **kwargs)

    monkeypatch.setattr(certification, "check_certificate", interrupt)
    proof = certification.ordered_proof(cp, initial, key, None, None, marginal=True)
    assert proof["levels_proven"] == len(key)
    assert proof["rejected_evidence"] == ["certificate_deadline"]
    assert not any(c["format"] == "ordered-marginals/v1" for c in proof["certificates"])
    checked = certification.evaluate_certificates(cp, proof["certificates"], key)
    assert checked["unconditional_bounds"] == proof["unconditional_bounds"]


@pytest.mark.parametrize("cid", ["a" * 64, "", "not-an-owned-container"])
def test_smoke_timeout_is_terminal_and_cleanup_uses_only_the_invocation_id(monkeypatch, cid):
    from pathlib import Path
    import subprocess
    from scripts import smoke_managed_images as smoke

    calls = []

    def transport(*args, **kwargs):
        calls.append(args)
        if args[0] == "run":
            assert kwargs["timeout"] == 30 and "--pull=never" in args
            assert args[args.index("--network") + 1] == "none"
            assert "solver.solve(cp, 3)" in args[-1]
            compile(args[-1], "native-probe", "exec")
            if cid:
                Path(args[args.index("--cidfile") + 1]).write_text(cid)
            raise subprocess.TimeoutExpired("docker", 30, output=b"probe:python\nprobe:imports\nprobe:solve\n")
        return subprocess.CompletedProcess(args, 0)

    monkeypatch.setattr(smoke, "docker", transport)
    with pytest.raises(RuntimeError, match="last marker=solve"):
        smoke.check_native("local-worker", "adapter_highs")
    assert calls[0][0] == "run"
    assert calls[1:] == ([("rm", "-f", cid)] if len(cid) == 64 else [])


def test_smoke_stages_are_complete_ordered_and_fail_closed(monkeypatch):
    from subprocess import CompletedProcess
    from scripts import smoke_managed_images as smoke

    markers = "".join("probe:" + k + "\n" for k in smoke.NATIVE_STAGES)
    assert smoke._native_progress(markers) == "verified"
    for text in ("", "probe:verified\n", markers + markers, markers.split("probe:returned")[0]):
        monkeypatch.setattr(smoke, "docker", lambda *args, **kw: CompletedProcess(args, 0, stdout=text))
        with pytest.raises(RuntimeError, match="did not complete"):
            smoke.check_native("local-worker", "adapter_highs")


def test_support_window_keeps_admission_limits_and_prior_modes():
    cp = dict(parts=[{}] * 80, objectives=["stock_count", "distinct_patterns"])
    assert hub._reserve_support_window(cp, 90, (100, 90), sp.CLOSURE_MODE)
    assert not hub._reserve_support_window(cp, 90, (100, 90), sp.EXACT_AMI2_RESEARCH_MODE)
    assert hub._reserve_support_window(cp, 192, (300, 192), sp.EXACT_AMI2_RESEARCH_MODE)
    assert not hub._reserve_support_window(cp, 2, (100, 1), sp.CLOSURE_MODE)
    assert not hub._reserve_support_window(cp, 2049, (3000, 2049), sp.CLOSURE_MODE)
    cp["parts"] *= 20
    assert not hub._reserve_support_window(cp, 1000, (1001, 1000), sp.CLOSURE_MODE)
    cp["objectives"].reverse()
    assert not hub._reserve_support_window(cp, 90, (90, 100), sp.CLOSURE_MODE)


def test_binding_fractional_profit_must_use_general_pricer():
    # Two copies of weight 4 are the integer maximum at capacity 10,
    # but cannot fill the fractional relaxation at the first density.
    order = [(7, 4, 0, 2), (3, 3, 1, 4)]
    assert purchase_pricing.price(order, 10, 2, 1, lambda: None) is None


def test_pair_repartition_matches_physical_assignments():
    from optimization.exact_purchase_r2 import _split_pair

    widths = (3, 5, 8)
    a, b = ((0, 2), (2, 1)), ((1, 2), (2, 1))
    for left, right, cap in product(range(11, 19), range(13, 20), (2, 3, 4)):
        masks = []
        for counts in product(range(3), repeat=3):
            assigned = sum(w * n for w, n in zip(widths, counts))
            if 1 <= sum(counts) <= cap and 1 <= 6 - sum(counts) <= cap and assigned <= left and 32 - assigned <= right:
                masks.append(counts)
        result = _split_pair(a, b, widths, left, right, cap, Budget(float("inf"), 500))
        assert bool(result) == bool(masks)
        if result:
            lrow, rrow = (Counter(dict(row)) for row in result)
            assert lrow + rrow == Counter({0: 2, 1: 2, 2: 2})
            assert tuple(lrow[i] for i in range(3)) in masks


def test_equal_support_can_strictly_improve_a_prior_remnant_goal(monkeypatch):
    monkeypatch.setenv(sp.EXACT_RESEARCH_ENV, sp.CLOSURE_MODE)
    cp, previous = _residual_case((6, 6, 4, 4), 4)
    mixed = [(0, (1, 0, 1, 0), 2), (0, (0, 1, 0, 1), 2)]
    pub, report, key = hub._evaluate(cp, mixed)
    assert report["valid"] and key == (0, 4, 2)
    previous.update(plan=mixed, published=pub, report=report, key=key)
    result, proof = hub._refine_residual(cp, previous, None, float("inf"), lambda: False,
                                         protect_support=True, parity_support=True)
    assert proof is None and result["key"] == (-800, 4, 2)
    assert hub._evaluate(cp, result["plan"])[2] == result["key"]


@pytest.mark.parametrize("count", [1, 3])
def test_invalid_batch_resumes_original_rows_without_reset(monkeypatch, count):
    from optimization import support_repack

    monkeypatch.setenv(sp.EXACT_RESEARCH_ENV, sp.CLOSURE_MODE)
    cp, previous = _residual_case((6, 5, 4, 4), 2)
    old = deepcopy(previous)

    def incomplete(cp, rows, budget, cancelled, **kwargs):
        budget.tick(1000)
        # One piece is geometrically legal but demand-incomplete. Three
        # exceed even the individual row admissibility threshold.
        return Counter({(0, ((0, count),)): 1})

    monkeypatch.setattr(support_repack, "capped_batches", incomplete)
    stats = {}
    result, proof = hub._refine_residual(cp, previous, None, float("inf"), lambda: False,
                                         protect_support=True, parity_support=True, stats=stats)
    assert previous == old and proof is None and result["key"] == (-1000, 4, 2)
    assert stats["batch_rejected"] and 1000 < stats["work"] <= 200_000
    assert hub._evaluate(cp, result["plan"])[2] == result["key"]


@pytest.mark.parametrize("quantity,row_width,limit,expected", [
    (6, 2, 3, 4),  # Three identical rows can fund exactly two triple-to-pair exchanges.
    (5, 2, 3, 4),  # The remainder cannot be spent again.
    (2, 2, 3, 2),  # Three references to a signature require three actual bars.
    (6, 2, 2, 6),  # Geometry alone cannot override the piece-count cap.
    (4, 1, 2, 2),
])
def test_terminal_bar_elimination_counts_physical_repetitions(quantity, row_width, limit, expected):
    from optimization.exact_purchase_r2 import repair

    cp = canonical(dict(stocks=[dict(code="stock", length_mm=10, quantity=quantity, unit_cost=1)],
                        parts=[dict(code="a", length_mm=3, quantity=quantity * row_width)],
                        constraints=[dict(type="max_pieces_per_pattern", value=limit)],
                        objectives=["material_cost", "stock_count"]))
    old = [(0, (row_width,), quantity)]
    assert hub._evaluate(cp, old)[2] == (100 * quantity, quantity)
    result, stats = repair(cp, old, float("inf"), terminal=True)
    assert stats["evacuated_bars"] == quantity - expected
    assert hub._evaluate(cp, result)[2] == (100 * expected, expected)
    assert old == [(0, (row_width,), quantity)]
    if quantity == expected:
        assert result is old


def test_terminal_bar_elimination_cannot_borrow_incompatible_capacity():
    from optimization.exact_purchase_r2 import repair

    cp = canonical(dict(stocks=[dict(code=m, material=m, length_mm=10, quantity=1) for m in ("A", "B")],
                        parts=[dict(code=m, material=m, length_mm=4, quantity=1) for m in ("A", "B")],
                        objectives=["total_stock_length"]))
    old = [(0, (1, 0), 1), (1, (0, 1), 1)]
    result, stats = repair(cp, old, float("inf"), terminal=True)
    assert result is old and not stats["evacuated_bars"]
    assert hub._evaluate(cp, result)[2] == (2000,)


def test_affine_prefix_binds_to_verified_post_batch_plan(monkeypatch):
    from optimization import exact_t_purchase

    monkeypatch.setenv(sp.EXACT_RESEARCH_ENV, sp.CLOSURE_MODE)
    cp = canonical(dict(stocks=[dict(code="short", length_mm=12, quantity=4, unit_cost=2),
                                dict(code="long", length_mm=14, unit_cost=4)],
                        parts=[dict(code=str(i), length_mm=w, quantity=2) for i, w in enumerate((6, 6, 4, 4))],
                        constraints=[dict(type="max_pieces_per_pattern", value=2)],
                        rules=dict(min_remnant_mm=4),
                        objectives=["material_cost", "stock_count", "total_stock_length", "scrap_length",
                                    "reusable_remnant", "distinct_patterns"]))
    old = [(1, (1, 0, 1, 0), 2), (1, (0, 1, 0, 1), 2)]
    pub, report, key = hub._evaluate(cp, old)
    assert key == (800, 4, 4800, 800, 0, 2)
    previous = dict(solver="constructive", plan=old, published=pub, report=report, key=key)
    witness = exact_t_purchase.witness(cp)
    assert witness
    certify = certification.certify
    observed = []

    def observe(problem, final_key, *args, **kwargs):
        forms = kwargs["affine_conditions"]
        assert final_key == (800, 4, 4800, 0, -800, 2)
        assert all(tuple(form["prefix"]) == final_key[:len(form["prefix"])] for form in forms)
        observed.extend(form["prefix"] for form in forms if form["objective"] == "reusable_remnant")
        return certify(problem, final_key, *args, **kwargs)

    monkeypatch.setattr(certification, "certify", observe)
    result = hub.finalize(cp, [previous], dict(strategy={}, timings={}, diagnostics=[], attempts=[], limitations=[]),
                          search_first=True, protect_support=True, parity_support=True,
                          purchase_witness=witness, is_cancelled=lambda: False, residual_end=float("inf"))
    assert observed == [[800, 4, 4800, 0]]
    assert result["verification"]["valid"]


@pytest.mark.parametrize("copies,quota,unit_price,slots,expected", [
    (4, 3, 10, 4, 3),
    (4, 3, 11, 4, 3),
    (8, 6, 11, 4, 6),
    (8, 3, 11, 4, 7),
    (4, 2, 10, 4, 4),
    (4, 3, 14, 4, 4),
    (4, 3, 10, 3, 4),
])
def test_distributed_slack_requires_complete_affordable_batch(copies, quota, unit_price, slots, expected):
    from optimization.exact_purchase_r2 import repair

    # With kerf and both trims the usable transformed capacities are 10
    # and 12. Three pieces use 9. No two or three old bars can lose a bar.
    cp = canonical(dict(stocks=[dict(code="short", length_mm=13, unit_cost=10, quantity=copies),
                                dict(code="long", length_mm=15, unit_cost=unit_price, quantity=quota)],
                        parts=[dict(code="first", length_mm=2, quantity=2 * copies),
                               dict(code="second", length_mm=2, quantity=copies)],
                        rules=dict(head_trim_mm=1, tail_trim_mm=1, kerf_mm=1),
                        constraints=[dict(type="max_pieces_per_pattern", value=slots)],
                        objectives=["material_cost", "stock_count", "total_stock_length"]))
    index = {stock["code"]: j for j, stock in enumerate(cp["stocks"])}
    old = [(index["short"], (2, 1), copies)]
    assert hub._evaluate(cp, old)[2] == (1000 * copies, copies, 1300 * copies)
    result, trace = repair(cp, old, float("inf"), work_limit=200_000, terminal=True)
    _, report, key = hub._evaluate(cp, result)
    assert report["valid"] and key[1] == expected
    assert trace["evacuated_bars"] == copies - expected
    assert trace["work"] <= 200_000 and old == [(index["short"], (2, 1), copies)]
    if expected == copies:
        assert result is old and not trace.get("consolidations")
    else:
        assert key[0] < 1000 * copies
        assert sum(q for stock, _, q in result.rows if stock == index["long"]) == 3 * (copies - expected) <= quota
        assert sum(v["primary_decrease"] for v in trace["consolidations"]) == copies * 1000 - key[0]
        assert repair(cp, old, float("inf"), terminal=False)[0] is old


def test_consolidation_releases_only_removed_local_copies_and_is_atomic():
    from optimization.exact_purchase_r2 import _consolidate
    from optimization.exact_k_budget import Stop

    cp = canonical(dict(stocks=[dict(code=m, material=m, length_mm=12, quantity=4, unit_cost=1)
                                for m in ("A", "B")],
                        parts=[dict(code=m, material=m, length_mm=3, quantity=12) for m in ("A", "B")],
                        objectives=["total_stock_length", "stock_count"]))
    old = Counter({(i, ((i, 3),)): 4 for i in range(2)})
    offers = {"A": [0], "B": [1]}
    for limit in (1, 18, 36, 70, 90, 500):
        plan, used = old.copy(), Counter({0: 4, 1: 4})
        work = Budget(float("inf"), limit)
        stats = {"evacuated_bars": 0}
        try:
            _consolidate(cp, plan, used, offers, [300, 300], "L", work, stats)
        except Stop as exc:
            assert str(exc) == "work_limit"
        assert work.work <= limit
        assert all(v >= 0 for v in plan.values())
        for stock in range(2):
            subset = [(shape, n) for (s, shape), n in plan.items() if stock == s and n]
            assert used[stock] == sum(n for _, n in subset) in (3, 4)
            assert subset == [(((stock, 12 // used[stock]),), used[stock])]
        if limit == 500:
            assert used == {0: 3, 1: 3} and stats["evacuated_bars"] == 2


def test_bounded_consolidation_preserves_every_feasible_integer_multiset():
    from optimization.exact_purchase_r2 import _pack_short_rows

    weights = [2, 2, 3, 5]
    hits = misses = 0
    for counts in product(range(4), repeat=4):
        pieces = [i for i, n in enumerate(counts) for _ in range(n)]
        if not pieces:
            continue
        for slots in (2, 4):
            for capacity in (4, 7, 11):
                packed = _pack_short_rows(pieces, weights, capacity, slots, 3, Budget(float("inf"), 200_000))
                if packed is None:
                    misses += 1
                    continue
                hits += 1
                assert 0 < len(packed) <= 3
                assert sum((Counter(dict(row)) for row in packed), Counter()) == Counter(pieces)
                assert all(0 < sum(n for _, n in row) <= slots
                           and sum(weights[i] * n for i, n in row) <= capacity for row in packed)
    assert hits and misses


def _remnant_problem(quota, other=None):
    return dict(
        stocks=[dict(code="L", length_mm=17, quantity=quota, unit_cost=3),
                dict(code="S", length_mm=16, quantity=other, unit_cost=1)],
        parts=[dict(code="x", length_mm=4, quantity=2),
               dict(code="y", length_mm=4, quantity=3)],
        rules=dict(kerf_mm=1, head_trim_mm=1, tail_trim_mm=1, min_remnant_mm=7),
        objectives=["reusable_remnant", "stock_count", "scrap_length",
                    "distinct_patterns", "material_cost", "total_stock_length"],
        constraints=[dict(type="max_pieces_per_pattern", value=3)])


@pytest.mark.parametrize("quota", [0, 1, 2, 3, 4, 5, None])
def test_remnant_lot_allocation_matches_piece_partitions(quota):
    import independent_cutting_oracle as oracle

    raw = _remnant_problem(quota)
    cp = canonical(raw)
    original = deepcopy(cp)
    stats = {}
    candidate = hub._remnant_candidate(cp, None, monotonic() + 1, lambda: False, stats)
    assert candidate["key"] == oracle.solve(raw)["key"]
    assert candidate["key"][3] == (3 if quota in (1, 4) else 2)
    assert candidate["report"]["valid"] and candidate["levels"] == 0
    assert stats["retained"] and stats["work"] <= 25_000 and cp == original
    assert hub._remnant_candidate(cp, candidate["key"], monotonic() + 1, lambda: False, {}) is None


def test_remnant_lot_reconstruction_minimizes_splits():
    from optimization.support_repack import _allocate_lots

    for demands in product(range(1, 5), repeat=3):
        whole = {sum(x * y for x, y in zip(demands, flags)) for flags in product((0, 1), repeat=3)}
        for target in range(sum(demands) + 1):
            take = _allocate_lots(demands, target, Budget(monotonic() + 1, 100), lambda: False)
            assert sum(take) == target and all(0 <= x <= n for x, n in zip(take, demands))
            assert sum(0 < x < n for x, n in zip(take, demands)) == int(target not in whole)


def test_remnant_multiple_materials_and_interruption():
    from optimization.support_repack import remnant_singletons

    data = _remnant_problem(3, 2)
    data["stocks"].append(dict(code="B1", material="B", length_mm=17, quantity=2))
    data["parts"].append(dict(code="z", material="B", length_mm=5, quantity=2))
    cp = canonical(data)
    candidate = hub._remnant_candidate(cp, None, monotonic() + 1, lambda: False, {})
    assert candidate["key"][1:4] == (7, 3500, 3)
    assert candidate["report"]["valid"]
    for budget in (Budget(0, 1000), Budget(monotonic() + 1, 4)):
        with pytest.raises(Stop):
            remnant_singletons(cp, budget, lambda: False)
    for deadline, cancelled in [(0, False), (monotonic() + 1, True)]:
        assert hub._remnant_candidate(cp, None, deadline, lambda: cancelled, {}) is None
    data["stocks"][-1]["quantity"] = 1
    assert hub._remnant_candidate(canonical(data), None, monotonic() + 1, lambda: False, {}) is None


def test_remnant_wrong_face_or_insufficient_full_bar_supply_abstains():
    for rule, quota, swap in [(0, 3, False), (8, 3, False), (7, 1, False), (7, 3, True)]:
        data = _remnant_problem(quota, 2)
        data["rules"]["min_remnant_mm"] = rule
        if swap:
            data["objectives"].reverse()
        stats = {}
        assert hub._remnant_candidate(canonical(data), None, monotonic() + 1, lambda: False, stats) is None
        assert "retained" not in stats


def test_remnant_rejects_an_incomplete_or_overquota_proposal(monkeypatch):
    from optimization import support_repack

    cp = canonical(_remnant_problem(2))
    for bad in [[(0, (1, 0), 2)], [(0, (1, 0), 2), (0, (0, 1), 3)]]:
        monkeypatch.setattr(support_repack, "remnant_singletons", lambda *args: bad)
        assert hub._remnant_candidate(cp, None, monotonic() + 1, lambda: False, {}) is None


def _paired_lots(amounts, lengths=None, quota=None, minimum=1):
    lengths = lengths or [3] * len(amounts)
    return canonical(dict(
        stocks=[dict(code="s", length_mm=12, quantity=quota, unit_cost=1)],
        parts=[dict(code=f"P{i}", length_mm=w, quantity=n)
               for i, (w, n) in enumerate(zip(lengths, amounts))],
        objectives=["material_cost", "distinct_patterns", "stock_count", "scrap_length"],
        rules=dict(kerf_mm=1, min_remnant_mm=minimum),
        constraints=[dict(type="max_pieces_per_pattern", value=2)]))


def _consecutive_seed(cp):
    pieces = [i for i, part in enumerate(cp["parts"]) for _ in range(part["d"])]
    rows = Counter()
    for pos in range(0, len(pieces), 2):
        pair = pieces[pos:pos + 2]
        rows[tuple(pair.count(i) for i in range(len(cp["parts"])))] += 1
    return [(0, counts, reps) for counts, reps in sorted(rows.items())]


def test_q1_protects_cost_and_odd_lot_pairing_before_portfolio():
    from optimization import exact_p06r_primal as q1

    cp = _paired_lots([3, 5, 7, 7], quota=11)
    seed = _consecutive_seed(cp)
    snapshot = deepcopy(seed)
    old = q1.propose(cp, seed, monotonic() + 1, purchase_first=True)
    stats = {}
    new = q1.propose(cp, seed, monotonic() + 1, purchase_first=True,
                     regroup_cancelled=lambda: False, stats=stats)
    published, report, key = hub._evaluate(cp, new)
    assert seed == snapshot and report["valid"] and published
    assert key[:3] == (1100, 3, 11) and key < hub._evaluate(cp, old)[2]
    assert stats["regroup_outcome"] == "retained" and stats["regroup_work"] <= 200_000
    assert stats["q1_winner"] == "capped_purchase"
    assert q1.propose(cp, seed, 0, regroup_cancelled=lambda: False) is seed


def test_odd_lot_residuals_preserve_all_original_codes_and_units():
    from optimization.support_repack import regroup_purchase

    for amounts in product(range(1, 7), repeat=3):
        cp = _paired_lots(amounts)
        seed = _consecutive_seed(cp)
        result = regroup_purchase(cp, seed, Budget(monotonic() + 1, 10_000), lambda: False)
        _, report, key = hub._evaluate(cp, result)
        assert report["valid"] and key[2] == (sum(amounts) + 1) // 2
        assert key[0] == 100 * key[2]


def test_regroup_rejects_physical_mismatch_and_does_not_mutate_on_interrupt():
    from optimization.support_repack import regroup_purchase

    # Balanced long/short bars fit. Two long pieces on a bar do not.
    cp = _paired_lots([2, 2, 2, 2], lengths=[8, 8, 2, 2], quota=4)
    seed = [(0, (1, 0, 1, 0), 2), (0, (0, 1, 0, 1), 2)]
    original = deepcopy(seed)
    assert hub._evaluate(cp, seed)[1]["valid"]
    assert regroup_purchase(cp, seed, Budget(monotonic() + 1, 1000), lambda: False) is None
    for stop in (Budget(0, 1000), Budget(monotonic() + 1, 6)):
        with pytest.raises(Stop):
            regroup_purchase(cp, seed, stop, lambda: False)
    with pytest.raises(Stop):
        regroup_purchase(cp, seed, Budget(monotonic() + 1, 1000), lambda: True)
    assert seed == original


def test_q1_regroup_interrupt_keeps_last_verified_seed(monkeypatch):
    from optimization import exact_p06r_primal as q1, support_repack

    cp = _paired_lots([3, 5])
    seed = _consecutive_seed(cp)
    original = q1.propose(cp, seed, monotonic() + 1)

    def interrupted(*args):
        raise Stop("work_limit")

    monkeypatch.setattr(support_repack, "regroup_purchase", interrupted)
    stats = {}
    keep = q1.propose(cp, seed, monotonic() + 1, regroup_cancelled=lambda: False, stats=stats)
    assert keep == original and stats["regroup_outcome"] == "interrupted"
    monkeypatch.setattr(support_repack, "regroup_purchase", lambda *args: [(0, (2, 0), 1)])
    assert q1.propose(cp, seed, monotonic() + 1, regroup_cancelled=lambda: False) == original


def _stock_lots(*, quota=6, cap=3):
    return canonical(dict(
        stocks=[dict(code="s", length_mm=13, quantity=quota)],
        parts=[dict(code=f"P{i}", length_mm=w, quantity=3)
               for i, w in enumerate((6, 5, 5, 4, 3, 3))],
        objectives=["stock_count", "distinct_patterns", "scrap_length"],
        rules=dict(kerf_mm=0),
        constraints=[dict(type="max_pieces_per_pattern", value=cap)]))


def test_stock_first_q1_recovers_capacity_before_native_search():
    from optimization import exact_p06r_primal as q1

    cp = _stock_lots(quota=9)
    seed = q1.propose(cp, None, monotonic() + 1)
    snapshot = deepcopy(seed)
    stats = {}
    plan = q1.propose(cp, seed, monotonic() + 1, stats=stats, regroup_cancelled=lambda: False)
    _, report, key = hub._evaluate(cp, plan)
    # Eighteen pieces force six triples. Six codes force at least two signatures.
    assert seed == snapshot and report["valid"] and key == (6, 2, 0)
    assert hub._evaluate(cp, seed)[2] > key
    assert stats["q1_winner"] == "capped_stock_count"
    assert stats["regroup_outcome"] == "retained" and stats["regroup_work"] <= 200_000


def test_stock_first_lots_keep_identity_material_quota_and_partial_tail():
    from optimization.support_repack import stock_count_batches

    for cap, a, b in product((2, 3), range(1, 7), range(1, 7)):
        cp = canonical(dict(
            stocks=[dict(code="big", material="A", length_mm=17, quantity=1),
                    dict(code="other", material="B", length_mm=14, quantity=1),
                    dict(code="small", material="A", length_mm=14, quantity=None)],
            parts=[dict(code="first", quantity=a, length_mm=3, material="A"),
                   dict(code="second", quantity=b, length_mm=3, material="A"),
                   dict(code="last", quantity=1, length_mm=3, material="B")],
            rules=dict(head_trim_mm=1, kerf_mm=1, min_remnant_mm=2),
            constraints=[dict(type="max_pieces_per_pattern", value=cap)],
            objectives=["stock_count", "distinct_patterns", "reusable_remnant"]))
        base = deepcopy(cp)
        plan = stock_count_batches(cp, Budget(monotonic() + 1, 10_000), lambda: False)
        _, report, key = hub._evaluate(cp, plan)
        assert cp == base and report["valid"] and key[0] == (a + b + cap - 1) // cap + 1


def test_stock_first_lots_abort_without_a_partial_plan_or_claim():
    from optimization.support_repack import stock_count_batches

    cp = _stock_lots()
    snapshot = deepcopy(cp)
    for budget, cancelled in [(Budget(0, 1000), False), (Budget(monotonic() + 1, 8), False),
                              (Budget(monotonic() + 1, 1000), True)]:
        with pytest.raises(Stop):
            stock_count_batches(cp, budget, lambda: cancelled)
    assert cp == snapshot
    for invalid in (_stock_lots(quota=5), _stock_lots(cap=4), _paired_lots([1, 1])):
        assert stock_count_batches(invalid, Budget(monotonic() + 1, 1000), lambda: False) is None
    # Two long cuts cannot share a bar. Missing the count floor is not infeasibility.
    narrow = canonical(dict(
        stocks=[dict(code="S", length_mm=10)],
        parts=[dict(code="p", length_mm=6, quantity=2)],
        rules=dict(kerf_mm=0), objectives=["stock_count", "distinct_patterns"],
        constraints=[dict(type="max_pieces_per_pattern", value=2)]))
    assert stock_count_batches(narrow, Budget(monotonic() + 1, 1000), lambda: False) is None
    assert hub._evaluate(narrow, [(0, (1,), 2)])[1]["valid"]


def test_stock_first_q1_rechecks_full_key_and_rejects_incomplete_proposals(monkeypatch):
    from optimization import exact_p06r_primal as q1, support_repack

    cp = _stock_lots(quota=9)
    best = support_repack.stock_count_batches(cp, Budget(monotonic() + 1, 1000), lambda: False)
    before = deepcopy(best)
    for bad in (best[:-1], q1.propose(cp, None, monotonic() + 1)):
        monkeypatch.setattr(support_repack, "stock_count_batches", lambda *args: bad)
        plan = q1.propose(cp, best, monotonic() + 1, regroup_cancelled=lambda: False)
        assert best == before and hub._evaluate(cp, plan)[2] == (6, 2, 0)


def _tight_test(length=10, threshold=2):
    return canonical(dict(
        stocks=[dict(code="a", length_mm=length, quantity=1),
                dict(code="b", length_mm=length, quantity=3)],
        parts=[dict(code=f"P{i}", length_mm=w, quantity=2) for i, w in enumerate((5, 4, 2, 1))],
        objectives=["stock_count", "scrap_length", "total_stock_length", "reusable_remnant", "distinct_patterns"],
        rules=dict(kerf_mm=1, min_remnant_mm=threshold),
        constraints=[dict(type="max_pieces_per_pattern", value=2)]))


def test_scrap_priority_separates_short_final_cuts_and_reusable_tails():
    from optimization.support_repack import stock_count_batches

    for length, expected in [(10, 600), ("10.25", 650)]:
        cp = _tight_test(length)
        plan = stock_count_batches(cp, Budget(monotonic() + 1, 10_000), lambda: False)
        _, report, key = hub._evaluate(cp, plan)
        # Exactly two pairs of 5 + 4 can avoid a full final kerf. The two
        # remaining pairs both leave salvage. The first offer has quota one.
        assert report["valid"] and key[:2] == (4, expected)
        assert sum(q for j, v, q in plan if j == 0) == 1
        assert sum(q for j, v, q in plan if j == 1) == 3


def test_tight_lots_abort_on_lost_salvage_or_cancellation():
    from optimization.support_repack import stock_count_batches

    for cp in (_tight_test(threshold=8), _tight_test(length=20)):
        assert stock_count_batches(cp, Budget(monotonic() + 1, 10_000), lambda: False) is None
    cp = _tight_test()
    original = deepcopy(cp)
    stop = iter([False] * 22 + [True])
    with pytest.raises(Stop, match="cancelled"):
        stock_count_batches(cp, Budget(monotonic() + 1, 10_000), lambda: next(stop, True))
    assert cp == original


def _aligned_grid(amounts):
    return Counter({(0, ((i, 1), (j, 1))): n
                    for (i, j), n in zip(product((0, 1), (2, 3)), amounts)})


def test_same_geometry_alignment_improves_after_both_pair_neighborhoods_stop(monkeypatch):
    from optimization import exact_residual_exchange as exchange, support_repack

    cp = canonical(dict(stocks=[dict(code="bar", length_mm=24, quantity=10, unit_cost=3)],
                        parts=[dict(code=name, quantity=n, length_mm=w)
                               for name, n, w in zip("ABCD", (3, 7, 4, 6), (10, 10, 6, 6))],
                        rules=dict(kerf_mm=1, head_trim_mm=1, min_remnant_mm=2),
                        objectives=["material_cost", "stock_count", "distinct_patterns",
                                    "scrap_length", "reusable_remnant"]))
    rows = _aligned_grid((1, 2, 3, 4))
    seed = [(j, tuple(dict(row).get(i, 0) for i in range(4)), q) for (j, row), q in rows.items()]
    prior = deepcopy(seed)

    def trial(stats):
        return exchange.refine_large(cp, seed, "distinct_patterns", Budget(monotonic() + 1, 200_000),
                                     lambda: False, parity_index=True, stats=stats, adaptive_moves=True,
                                     work_limited=True, weighted=True, repack=True)

    # Only this proposal changes. All four rows have different multiplicities.
    with monkeypatch.context() as patch:
        patch.setattr(support_repack, "align_equal_widths", lambda *args: (None, "off"))
        assert trial({}) is None
    stats = {}
    result = trial(stats)
    before = hub._evaluate(cp, seed)[2]
    _, report, key = hub._evaluate(cp, result)
    assert report["valid"] and seed == prior and stats["aligned"] == 1
    assert key[2] == 3 and key[:2] == before[:2] and key[3:] == before[3:]
    assert stats["absorbed"] == stats["moves"] == 0 and stats["work"] <= 200_000


def test_alignment_preserves_every_code_and_physical_slot_without_expansion():
    from optimization.support_repack import align_equal_widths

    def totals(rows, widths):
        demand, geometries = Counter(), Counter()
        for (j, shape), q in rows.items():
            assert q > 0 and tuple(sorted(dict(shape).items())) == shape
            slots = Counter()
            for i, n in shape:
                assert n > 0
                slots[widths[i]] += n
                demand[j, i] += n * q
            geometries[j, tuple(sorted(slots.items()))] += q
        return demand, geometries

    gains = 0
    for amounts in product(range(1, 5), repeat=4):
        for widths in [(10, 10, 6, 6), (10, 10, 10, 10)]:
            rows = _aligned_grid(amounts)
            rows[1, ((0, 2),)] = 10**9
            rows[0, ((3, 1),)] = 11
            snapshot = rows.copy()
            result, stop = align_equal_widths(rows, widths, Budget(monotonic() + 1, 1000), lambda: False)
            assert rows == snapshot and stop == "pass_complete"
            if result is not None:
                assert len(result) < len(rows)
                assert totals(result, widths) == totals(snapshot, widths)
                gains += 1
    assert gains > 0


def test_alignment_discards_incomplete_sweeps_and_keeps_distinct_widths():
    from optimization.support_repack import align_equal_widths

    rows = _aligned_grid((1, 2, 3, 4))
    snapshot = rows.copy()
    result, reason = align_equal_widths(rows, (11, 10, 9, 8), Budget(monotonic() + 1, 1000), lambda: False)
    assert result is None and reason == "pass_complete"
    for limit in (0, 14, 30):
        result, reason = align_equal_widths(rows, (11, 11, 8, 8), Budget(monotonic() + 1, limit), lambda: False)
        assert result is None and reason == "work_limit"
    stop = iter([False] * 5 + [True])
    result, reason = align_equal_widths(rows, (11, 11, 8, 8), Budget(monotonic() + 1, 1000), lambda: next(stop, True))
    assert result is None and reason == "cancelled" and rows == snapshot
