"""Correctness of performance techniques: exhaustive third-implementation oracles."""
import itertools
import random
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from independent_cutting_oracle import case, solve
from optimization import adapter_cg, bounds, certification, exact_engine, hub, primal
from optimization.canonical import ProblemIn, canonicalize


@pytest.mark.parametrize("seed", range(240))
def test_integer_pricing_and_traceback_against_exhaustive_count_product(seed):
    rng = random.Random(seed)
    n = rng.randint(1, 5)
    weights = [rng.randint(1, 12) for _ in range(n)]
    profits = [w * 7 for w in weights] if seed % 3 == 0 else [rng.randint(0, 25) for _ in range(n)]
    available = [rng.randint(0, 4) for _ in range(n)]
    cap = rng.randint(1, 40)
    expected = max(sum(p * q for p, q in zip(profits, a))
        for a in itertools.product(*(range(q + 1) for q in available)) if sum(w * q for w, q in zip(weights, a)) <= cap)
    upper, exact, vec = bounds.knapsack_upper(profits, weights, available, cap)
    assert exact and upper == expected
    assert all(0 <= q <= b for q, b in zip(vec, available))
    assert sum(w * q for w, q in zip(weights, vec)) <= cap
    assert sum(p * q for p, q in zip(profits, vec)) == expected
    fast_upper, fast_exact, fast_vec = bounds.knapsack_upper(profits, weights, available, cap, dynamic=False, fast_search=True)
    assert fast_exact and fast_upper == expected
    assert all(0 <= q <= b for q, b in zip(fast_vec, available))
    assert sum(w * q for w, q in zip(weights, fast_vec)) <= cap
    assert sum(p * q for p, q in zip(profits, fast_vec)) == expected
    items = [i for i in range(n) if profits[i] > 0 and available[i] > 0 and weights[i] <= cap]
    if items:
        for fast in (False, True):
            dp_upper, dp_exact, dp_vec = bounds._dynamic_knapsack(profits, weights, available, cap, items, fast_dp=fast)
            assert dp_exact and dp_upper == expected
            assert all(0 <= q <= b for q, b in zip(dp_vec, available))
            assert sum(w * q for w, q in zip(weights, dp_vec)) <= cap
            assert sum(p * q for p, q in zip(profits, dp_vec)) == expected


def test_binary_demand_groups_and_integer_overflow_fallback(monkeypatch):
    weights = [2, 5, 8]
    available = [13, 7, 2]
    items = list(range(3))
    profits = [17, 45, 70]
    assert bounds._dynamic_knapsack(profits, weights, available, 29, items, fast_dp=True)[0] == 259

    def vectorized(*_):
        pytest.fail("unsafe int64 pricing must use the exact Python fallback")

    monkeypatch.setattr(bounds, "_binary_knapsack", vectorized)
    huge = [2**62, 45, 70]
    assert bounds._dynamic_knapsack(huge, weights, available, 29, items, fast_dp=True) == (13 * huge[0], True, (13, 0, 0))


def test_pricing_respects_sibling_multiplicity_and_keeps_safe_fallback():
    profits, weights, demand = [40, 78, 44, 47], [17, 2, 12, 6], [10, 11, 8, 3]
    optimum = max(sum(p * q for p, q in zip(profits, a))
                  for a in itertools.product(*(range(d + 1) for d in demand))
                  if sum(w * q for w, q in zip(weights, a)) <= 58)
    upper, exact, pattern = bounds.knapsack_upper(profits, weights, demand, 58, 32, False, fast_search=True)
    assert exact and upper == optimum == 1043
    assert sum(p * q for p, q in zip(profits, pattern)) == optimum
    scale = 2**200
    upper, exact, pattern = bounds.knapsack_upper([p * scale for p in profits], weights, demand, 58, 1, False, fast_search=True)
    assert not exact and upper >= optimum * scale
    assert sum(w * q for w, q in zip(weights, pattern)) <= 58


def test_scarce_long_stock_witness_proves_independent_objective_prefix():
    cp = canonicalize(ProblemIn(
        stocks=[{"code": "STD", "length_mm": 100, "unit_cost": 3},
                {"code": "LONG", "length_mm": 120, "quantity": 1, "unit_cost": 3}],
        parts=[{"code": "A", "length_mm": 55, "quantity": 10},
               {"code": "B", "length_mm": 20, "quantity": 5}],
        objectives=["stock_count", "material_cost"]))
    _, verified, key = hub._evaluate(cp, exact_engine.construct(cp))
    assert verified["valid"] and key == (9, 2700)
    initial = certification.initial_proof(cp)
    early = certification.early_stock_proof(cp, initial, key, time.monotonic() + 2, lambda: False)
    checked = certification.evaluate_certificates(cp, early["certificates"], key)
    assert checked["levels_proven"] == 2
    witness = next(c for c in early["certificates"] if c["format"] == "farley/v3")
    assert witness["profits"] == [1, 0]
    with pytest.raises(certification.Uncertified):
        certification.check_certificate(cp, {**witness, "value": 10})


@pytest.mark.parametrize("seed", range(160))
def test_multistart_and_new_relaxations_against_individual_piece_oracle(seed):
    raw = case(seed * 13)
    expected = solve(raw)
    cp = canonicalize(ProblemIn(**raw))
    inc = exact_engine.construct(cp)
    candidate = primal.improve(cp, inc, time.monotonic() + 1)
    if candidate is not None:
        _, report, key = hub._evaluate(cp, candidate)
        assert report["valid"] and expected["key"] is not None and key >= expected["key"]
        if inc:
            assert key <= hub._evaluate(cp, inc)[2]
    if expected["key"] is not None:
        lower = certification.relaxation_bounds(cp)
        for i, o in enumerate(cp["objectives"]):
            value = expected["values"][o]
            assert lower[o] <= (-value if o == "reusable_remnant" else value)


def test_timeout_preserves_incumbent_and_does_not_claim_completion():
    cp = canonicalize(ProblemIn(stocks=[{"code": "S", "length_mm": 100}],
        parts=[{"code": str(i), "length_mm": 20 + i, "quantity": 10} for i in range(10)]))
    inc = exact_engine.construct(cp)
    assert primal.improve(cp, inc, time.monotonic() - 1) == inc
    result = exact_engine.solve(cp, 0, inc)
    assert result["status"] == "feasible" and result["stop_reason"] == "search_time_limit"
    assert hub._evaluate(cp, result["plan"])[1]["valid"]


def test_real_hub_serial_resource_limit_cancellation_preserves_supervision(monkeypatch):
    import worker_resources
    monkeypatch.setattr(worker_resources, "capacity", lambda: SimpleNamespace(cpu_units=1000))
    cp = canonicalize(ProblemIn(stocks=[{"code": "S", "length_mm": 10}],
        parts=[{"code": "P", "length_mm": 6, "quantity": 20}], objectives=["stock_count"]))
    events = []
    result = hub.run(cp, mode="portfolio", time_limit=2, inject={k: "timeout" for k in hub.SOLVERS},
        on_event=events.append, is_cancelled=lambda: any(e["stage"] == "RUNNING" for e in events))
    assert result["status"] == "CANCELLED"
    assert result["strategy"]["parallel_limit"] == 1
    assert sum(e["stage"] == "RUNNING" for e in events) == 1


def test_dynamic_pricing_declines_large_allocation_and_retains_safe_fallback():
    upper, exact, vec = bounds.knapsack_upper([1000000000000000000001, 1], [2, 1], [10**12, 10**12], 10**8, node_limit=4096)
    assert upper >= 50000000 * 1000000000000000000001
    assert sum(w * q for w, q in zip([2, 1], vec)) <= 10**8


def test_legacy_certificate_formats_remain_replayable_without_rewriting_history():
    cp = canonicalize(ProblemIn(stocks=[{"code": "S", "length_mm": 10}],
        parts=[{"code": "P", "length_mm": 6, "quantity": 5}], objectives=["stock_count"]))
    old = {"format": "relaxation/v1", "canonical_hash": cp["hash"], "bounds": {"stock_count": 3}}
    new = certification.initial_proof(cp)["certificates"][0]
    assert new["format"] == "relaxation/v2" and new["bounds"] == {"stock_count": 5}
    assert certification.check_certificate(cp, old) == {"stock_count": 3}
    assert certification.check_certificate(cp, new) == {"stock_count": 5}
    for version in ("farley/v1", "farley/v2"):
        cert = {"format": version, "canonical_hash": cp["hash"], "objective": "stock_count", "profits": [600], "value": 5}
        assert certification.check_certificate(cp, cert) == 5
        cert["value"] = 6
        with pytest.raises(certification.Uncertified):
            certification.check_certificate(cp, cert)


def test_finite_stock_cardinality_and_conditional_cost_proof_replay_independently():
    raw = dict(stocks=[{"code": "L", "length_mm": 110, "quantity": 1, "unit_cost": 10},
                       {"code": "S", "length_mm": 90, "unit_cost": 1}],
               parts=[{"code": "P", "length_mm": 31, "quantity": 9},
                      {"code": "Q", "length_mm": 45, "quantity": 2}],
               objectives=["stock_count", "material_cost"])
    cp = canonicalize(ProblemIn(**raw))
    expected = solve(raw)["key"]
    assert expected == (5, 1400)
    assert bounds.certify(cp, "stock_count", [1, 1]) == 4
    proof = certification.certify(cp, expected, enumerate_small=False)
    witness = next(c for c in proof["certificates"] if c.get("profits") == [1, 1])
    assert witness["format"] == "farley/v3"
    assert certification.check_certificate(cp, witness) == 5
    unconditional = [c for c in proof["certificates"] if c["format"] != "stock-prefix/v1"]
    assert certification.evaluate_certificates(cp, unconditional, expected)["levels_proven"] == 1
    assert proof["levels_proven"] == 2 and proof["guarantee"] == "independent_global"
    for update in ({"value": 6}, {"profits": [1, True]}, {"profits": [1.0, 1]}, {"value": True},
                   {"canonical_hash": "0" * 64}, {"format": "farley/v2"}):
        with pytest.raises(certification.Uncertified):
            certification.check_certificate(cp, {**witness, **update})
    raw["stocks"][0]["quantity"] = 3
    new = canonicalize(ProblemIn(**raw))
    with pytest.raises(certification.Uncertified):
        certification.check_certificate(new, {**witness, "canonical_hash": new["hash"]})


@pytest.mark.parametrize("seed", range(40))
def test_fixed_count_bounds_against_individual_piece_oracle(seed):
    raw = case(2048 + seed)
    for material in sorted({p["material"] for p in raw["parts"]}):
        raw["stocks"].append({"code": f"backup-{material}", "material": material,
                              "length_mm": 16, "unit_cost": seed % 5})
    objectives = ("material_cost", "total_stock_length", "scrap_length", "reusable_remnant")
    secondary = objectives[seed % len(objectives)]
    raw["objectives"] = ["stock_count", secondary]
    if seed % 5 == 0 and secondary in ("scrap_length", "reusable_remnant"):
        raw["objectives"].insert(1, "total_stock_length")
    cp = canonicalize(ProblemIn(**raw))
    optimum = solve(raw)["key"]
    prefix = list(optimum[:-1])
    value = certification._stock_prefix_lower(cp, prefix, secondary, lambda: None)
    cert = {"format": "stock-prefix/v1", "canonical_hash": cp["hash"], "objective": secondary,
            "prefix": prefix, "value": value}
    assert certification.check_certificate(cp, cert) <= optimum[-1]


def test_conditional_witness_cannot_fix_an_unproven_or_forged_prefix(monkeypatch):
    from copy import deepcopy
    from scripts.profile_certified_gap import fixture_006c

    cp = fixture_006c("mill-finite-600x100k")
    # Exercise industrial arithmetic with a real, independently checked plan.
    # The startup and solver race are covered separately from proof replay.
    incumbent = exact_engine.construct(cp)
    plan = primal.improve(cp, incumbent, time.monotonic() - 1, stock_deadline=time.monotonic() + 10)
    _, candidate, _ = hub.inspect_evidence(cp, "exact", {"status": "feasible", "plan": plan})
    assert candidate is not None
    monkeypatch.setattr(certification, "CONDITIONAL_SECONDS", 5)
    result = hub.finalize(cp, [candidate])
    assert result["status"] == "GLOBAL_OPTIMAL" and certification.verify_result(cp, result)
    assert result["certification"]["levels_proven"] == 2
    proof = result["certification"]
    witness = next(c for c in proof["certificates"] if c["format"] == "stock-prefix/v1")
    assert witness["value"] == 542624000 and result["kpis"]["material_cost"] == witness["value"]
    assert result["certified_bounds"]["material_cost"] < witness["value"]
    key = (49760, witness["value"])
    with pytest.raises(certification.Uncertified):
        certification.evaluate_certificates(cp, [proof["certificates"][0], witness], key)
    for change in ({"prefix": [True]}, {"prefix": [49761]}, {"value": True},
                   {"value": witness["value"] + 1}, {"objective": "scrap_length"}, {"canonical_hash": "bad"}):
        with pytest.raises(certification.Uncertified):
            certification.evaluate_certificates(cp, proof["certificates"][:-1] + [{**witness, **change}], key)
    corrupt = deepcopy(result)
    corrupt["certification"]["conditional_bounds"][0]["lower"] += 1
    with pytest.raises(certification.Uncertified):
        certification.verify_result(cp, corrupt)
    import presentation
    from openapi_models import JobResultOut
    public = JobResultOut.model_validate(presentation.result(result, False)).model_dump(exclude_unset=True)
    privileged = JobResultOut.model_validate(presentation.result(result, True)).model_dump(exclude_unset=True)
    assert "conditional_bounds" not in public["certification"]
    assert privileged["certification"]["conditional_bounds"] == proof["conditional_bounds"]


def test_stock_prefix_compounds_two_secondary_levels():
    cp = canonicalize(ProblemIn(stocks=[{"code": "S", "length_mm": 10, "unit_cost": 5}],
        parts=[{"code": "P", "length_mm": 6, "quantity": 21}], rules={"kerf_mm": 1},
        objectives=["stock_count", "total_stock_length", "scrap_length"]))
    result = hub.run(cp, time_limit=2)
    proof = result["certification"]
    assert result["status"] == "GLOBAL_OPTIMAL"
    assert result["attempts"] == []
    assert result["strategy"]["stop_reason"] == "verified_full_proof_before_launch"
    assert proof["conditional_bounds"] == [
        {"objective": "total_stock_length", "lower": 21000, "prefix": [21]},
        {"objective": "scrap_length", "lower": 8400, "prefix": [21, 21000]},
    ]


@pytest.mark.parametrize("cost", [0, 1])
def test_cost_prefix_independently_proves_length_and_count(cost):
    from copy import deepcopy

    cp = canonicalize(ProblemIn(stocks=[{"code": "S", "length_mm": 10, "unit_cost": cost},
        {"code": "L", "length_mm": 12, "unit_cost": 3}],
        parts=[{"code": "P", "length_mm": 6, "quantity": 20}],
        objectives=["material_cost", "total_stock_length", "stock_count"]))
    key = (2000 * cost, 20000, 20)
    proof = certification.certify(cp, key, enumerate_small=False)
    witnesses = [c for c in proof["certificates"] if c["format"] == "purchase-prefix/v1"]
    assert proof["levels_proven"] == 3
    assert proof["conditional_bounds"] == [
        {"objective": "total_stock_length", "lower": 20000, "prefix": list(key[:1])},
        {"objective": "stock_count", "lower": 20, "prefix": list(key[:2])},
    ]
    assert proof["unconditional_bounds"]["stock_count"] < 20
    assert proof["unconditional_bounds"]["total_stock_length"] < 20000
    assert certification.check_certificate(cp, witnesses[0]) == 20000
    for changes in ({"value": 20001}, {"prefix": [key[0] + 1]}, {"prefix": [True]},
                    {"multiplier": [-1, 1]}, {"multiplier": [1, 0]}, {"multiplier": [1 << 64, 1]},
                    {"canonical_hash": "0" * 64}, {"divisor": True}, {"objective": "reusable_remnant"},
                    {"divisor": 4}, {"availability": [None, None]}):
        with pytest.raises(certification.Uncertified):
            certification.evaluate_certificates(cp, proof["certificates"][:-2] + [{**witnesses[0], **changes}], key)
    with pytest.raises(certification.Uncertified):
        certification.evaluate_certificates(cp, [proof["certificates"][0], witnesses[-1]], key)
    with pytest.raises(certification.Uncertified, match="conditional_cancelled"):
        certification.check_certificate(cp, witnesses[0], is_cancelled=lambda: True)
    with pytest.raises(certification.Uncertified, match="conditional_time_limit"):
        certification.check_certificate(cp, witnesses[0], deadline=time.monotonic() - 1)
    stale = deepcopy(cp)
    stale["stocks"][0]["avail"] = 1
    stale["hash"] = certification.snapshot_hash(stale)
    with pytest.raises(certification.Uncertified):
        certification.check_certificate(stale, witnesses[0])
    stock_index = next(i for i, stock in enumerate(cp["stocks"]) if stock["code"] == "S")
    _, candidate, _ = hub.inspect_evidence(cp, "cg", {"status": "feasible", "plan": [(stock_index, (1,), 20)]})
    result = hub.finalize(cp, [candidate])
    assert result["status"] == "GLOBAL_OPTIMAL" and certification.verify_result(cp, result)
    result["certification"]["certificates"].pop()
    with pytest.raises(certification.Uncertified):
        certification.verify_result(cp, result)


def test_cost_prefix_preserves_unproven_negative_normalized_remnant():
    cp = canonicalize(ProblemIn(stocks=[{"code": "S", "length_mm": 10, "unit_cost": 1},
        {"code": "L", "length_mm": 12, "unit_cost": 3}],
        parts=[{"code": "P", "length_mm": 6, "quantity": 20}], rules={"min_remnant_mm": 3},
        objectives=["material_cost", "reusable_remnant"]))
    proof = certification.certify(cp, (2000, -8000), enumerate_small=False)
    assert proof["levels_proven"] == 1 and not proof.get("conditional_bounds")
    proposed = {"format": "purchase-prefix/v1", "canonical_hash": cp["hash"], "prefix": [2000],
                "objective": "reusable_remnant", "divisor": 2, "multiplier": [1, 1], "value": -8000}
    with pytest.raises(certification.Uncertified):
        certification.check_certificate(cp, proposed)


@pytest.mark.parametrize("seed", range(40))
def test_purchase_witnesses_bound_independent_oracle(seed):
    from fractions import Fraction

    raw = case(4281 + seed)
    for material in sorted({p["material"] for p in raw["parts"]}):
        raw["stocks"].append({"code": f"backup-{material}", "material": material,
                              "length_mm": 16, "unit_cost": seed % 5})
    primary, other = ("material_cost", "total_stock_length") if seed % 2 else ("total_stock_length", "material_cost")
    target = ("stock_count", other, "scrap_length")[seed % 3]
    if target == "scrap_length":
        raw["rules"]["min_remnant_mm"] = 0
    raw["objectives"] = [primary, target]
    cp = canonicalize(ProblemIn(**raw))
    optimum = solve(raw)["key"]
    metric, offset = certification._purchase_target(cp, target)
    for divisor in certification.PURCHASE_DIVISORS:
        rows = bounds.purchase_cover(cp, divisor, primary, metric, lambda: None)
        if rows:
            for multiplier in (Fraction(1, 31), Fraction(9, 7), *bounds.purchase_multipliers(rows, lambda: None)):
                value = bounds.purchase_prefix_bound(rows, optimum[0], multiplier, lambda: None)
                witness = {"format": "purchase-prefix/v1", "canonical_hash": cp["hash"], "prefix": [optimum[0]],
                           "objective": target, "divisor": divisor, "value": value - offset,
                           "multiplier": [multiplier.numerator, multiplier.denominator]}
                assert certification.check_certificate(cp, witness) <= optimum[-1]


@pytest.mark.parametrize(("widths", "rows", "expected"), [
    ((8, 7, 3, 2), (("L", (0, 2)), ("S", (1, 3))), (200, 2000, 2)),
    ((7, 7, 2, 1, 3), (("S", (0, 2)), ("S", (1, 3)), ("S", (4,))), (200, 2000, 2)),
])
def test_near_floor_recovery_replays_physics_and_full_objective(widths, rows, expected):
    raw = dict(stocks=[{"code": "L", "length_mm": 12, "unit_cost": 3, "quantity": 1},
                       {"code": "S", "length_mm": 10, "unit_cost": 1}],
               parts=[{"code": f"P{i}", "length_mm": w, "quantity": 1} for i, w in enumerate(widths)],
               objectives=["material_cost", "total_stock_length", "stock_count"])
    cp = canonicalize(ProblemIn(**raw))
    stock_ids = {s["code"]: i for i, s in enumerate(cp["stocks"])}
    plan = [(stock_ids[s], tuple(int(int(p["code"][1:]) in row) for p in cp["parts"]), 1) for s, row in rows]
    _, before, incumbent = hub._evaluate(cp, plan)
    assert before["valid"]
    repaired = primal.near_floor_cost_recovery(cp, plan, time.monotonic() + 1)
    stats = {}
    bounded = primal.near_floor_cost_recovery(cp, plan, time.monotonic() + 1, work_limit=100, stats=stats)
    assert bounded == repaired and stats["cost_exchange_work"] <= 100
    capped_work = primal.near_floor_cost_recovery(cp, plan, time.monotonic() + 1, work_limit=0)
    assert hub._evaluate(cp, capped_work)[1]["valid"]
    _, report, key = hub._evaluate(cp, repaired)
    assert report["valid"] and key == expected == solve(raw)["key"] and key < incumbent
    assert primal.near_floor_cost_recovery(cp, plan, time.monotonic() - 1) == plan
    raw["stocks"][1]["quantity"] = len(rows)
    capped = canonicalize(ProblemIn(**raw))
    assert primal.near_floor_cost_recovery(capped, plan, time.monotonic() + 1) == plan


def test_unproven_remnant_does_not_trigger_early_completion():
    cp = canonicalize(ProblemIn(stocks=[{"code": "S", "length_mm": 10}],
        parts=[{"code": "P", "length_mm": 4, "quantity": 16}],
        rules={"min_remnant_mm": 5}, objectives=["stock_count", "reusable_remnant"]))
    result = hub.run(cp, time_limit=2)
    assert result["status"] == "FEASIBLE_NOT_PROVEN" and result["attempts"]
    assert result["certification"]["levels_proven"] == 1
    assert result["certification"]["conditional_bounds"] == [
        {"objective": "reusable_remnant", "lower": -1600, "prefix": [8]}]


@pytest.mark.parametrize("limit", ["time", "memory"])
def test_conditional_budget_exhaustion_keeps_previous_checked_prefix(monkeypatch, limit):
    cp = canonicalize(ProblemIn(
        stocks=[{"code": "L", "length_mm": 110, "quantity": 1, "unit_cost": 10},
                {"code": "S", "length_mm": 90, "unit_cost": 1}],
        parts=[{"code": "P", "length_mm": 31, "quantity": 9},
               {"code": "Q", "length_mm": 45, "quantity": 2}],
        objectives=["stock_count", "material_cost"]))
    if limit == "time":
        monkeypatch.setattr(certification, "CONDITIONAL_SECONDS", 0)
    else:
        def exhaust(*args, **kwargs):
            raise MemoryError()
        monkeypatch.setattr(bounds, "fixed_stock_bounds", exhaust)
    proof = certification.certify(cp, (5, 1400), enumerate_small=False)
    assert proof["levels_proven"] == 1 and proof["guarantee"] == "independent_prefix"
    assert f"conditional_{limit}_limit" in proof["rejected_evidence"]


def test_cancel_during_conditional_construction_does_not_publish_a_result(monkeypatch):
    cp = canonicalize(ProblemIn(stocks=[{"code": "S", "length_mm": 10, "unit_cost": 5}],
        parts=[{"code": "P", "length_mm": 6, "quantity": 21}],
        objectives=["stock_count", "material_cost"]))
    original = bounds.fixed_stock_bounds
    cancelled = False

    def cancel(*args, **kwargs):
        nonlocal cancelled
        cancelled = True
        return original(*args, **kwargs)

    monkeypatch.setattr(bounds, "fixed_stock_bounds", cancel)
    result = hub.run(cp, time_limit=2, is_cancelled=lambda: cancelled)
    assert cancelled and result["status"] == "CANCELLED" and result["attempts"] == []
    assert "plan" not in result and "certification" not in result


def test_sparse_integer_master_retains_integer_demands_and_finite_stock():
    cp = canonicalize(ProblemIn(stocks=[{"code": "L", "length_mm": 11, "quantity": 1, "unit_cost": 0},
                                        {"code": "S", "length_mm": 10, "unit_cost": 7}],
        parts=[{"code": "P", "length_mm": 5, "quantity": 4}], objectives=["material_cost"]))
    idx = {s["code"]: i for i, s in enumerate(cp["stocks"])}
    cols = [(idx[s], (2,)) for s in ("L", "S")]
    stats = {}
    plan = adapter_cg._restricted_ip(cp, "material_cost", cols, 2, stats)
    assert stats["integer_master_columns"] == 2
    assert hub._evaluate(cp, plan)[2] == (700,)
    assert adapter_cg._restricted_ip(cp, "material_cost", cols, 0) is None


def test_cg_reuses_scaled_stock_count_dual_only_for_uniform_lengths():
    raw = dict(stocks=[{"code": "S", "length_mm": 10}],
               parts=[{"code": "P", "length_mm": 4, "quantity": 12}],
               objectives=["stock_count", "scrap_length"])
    cp = canonicalize(ProblemIn(**raw))
    res = adapter_cg.solve(cp, 3, exact_engine.construct(cp))
    assert res["model"]["equivalent_length_pass_skipped"]
    assert res["duals"]["total_stock_length"] == [v * 1000 for v in res["duals"]["stock_count"]]
    assert hub._evaluate(cp, res["plan"])[2] == (6, 1200)
    raw["stocks"].append({"code": "L", "length_mm": 12})
    cp = canonicalize(ProblemIn(**raw))
    res = adapter_cg.solve(cp, 3, exact_engine.construct(cp))
    assert "equivalent_length_pass_skipped" not in res["model"]
    assert hub._evaluate(cp, res["plan"])[1]["valid"]


@pytest.mark.parametrize("seed", range(36))
def test_separated_pricing_against_individual_piece_oracle(seed):
    raw = case(2048 + seed)
    # Ensure a completion even when a generated, compatible stock is exhausted.
    for material in sorted({p["material"] for p in raw["parts"]}):
        raw["stocks"].append({"code": f"backup-{material}", "material": material,
                              "length_mm": 16, "unit_cost": seed % 5})
    primary = ("stock_count", "material_cost", "total_stock_length")[seed % 3]
    raw["objectives"] = [primary, "reusable_remnant"]
    cp = canonicalize(ProblemIn(**raw))
    expected = solve(raw)["key"][0]
    for profits in ([1] * len(cp["parts"]), [p["w"] for p in cp["parts"]],
                    [3 * i for i in range(1, len(cp["parts"]) + 1)]):
        value = bounds.certify(cp, primary, profits, separated=True)
        witness = {"format": "farley/v3", "canonical_hash": cp["hash"], "objective": primary,
                   "profits": profits, "value": value}
        assert 0 <= certification.check_certificate(cp, witness) <= expected
        legacy = bounds.certify(cp, primary, profits)
        if legacy is not None:
            assert value >= legacy


def test_separated_cost_witness_requires_financial_permission():
    import presentation
    cp = canonicalize(ProblemIn(
        stocks=[{"code": "L", "length_mm": 10, "quantity": 1, "unit_cost": 2},
                {"code": "S", "length_mm": 8, "unit_cost": 7}],
        parts=[{"code": "P", "length_mm": 4, "quantity": 6}],
        objectives=["material_cost", "stock_count"],
    ))
    _, candidate, _ = hub.inspect_evidence(cp, "cg", {"status": "feasible", "plan": exact_engine.construct(cp)})
    result = hub.finalize(cp, [candidate])
    assert certification.verify_result(cp, result)
    privileged = presentation.result(result, True)
    unprivileged = presentation.result(result, False)
    assert any(c["format"] == "farley/v3" and c.get("objective") == "material_cost"
               for c in privileged["certification"]["certificates"])
    assert "certificates" not in unprivileged["certification"]
    assert "material_cost" not in unprivileged["certified_bounds"] and "bounds" not in unprivileged
    assert unprivileged["objective_vector"][0]["restricted"]
    assert "value" not in unprivileged["objective_vector"][0]


def test_column_generation_recovers_grouped_codes_and_dual_row_order():
    raw = dict(
        stocks=[{"code": "L", "length_mm": 26, "material": "M", "quantity": 1, "unit_cost": 1},
                {"code": "S", "length_mm": 24, "material": "M", "unit_cost": 2},
                {"code": "N", "length_mm": 30, "material": "N", "unit_cost": 3}],
        parts=[{"code": code, "material": material, "length_mm": 5, "quantity": quantity}
               for code, material, quantity in (("A", "M", 1), ("B", "N", 1), ("C", "M", 4),
                                                 ("D", "N", 2), ("E", "M", 1))],
        rules={"kerf_mm": 1, "head_trim_mm": 1, "tail_trim_mm": 2, "min_remnant_mm": 3},
        objectives=["stock_count", "material_cost", "total_stock_length"],
    )
    cp = canonicalize(ProblemIn(**raw))
    incumbent = exact_engine.construct(cp)
    result = adapter_cg.solve(cp, 2, incumbent)
    _, report, key = hub._evaluate(cp, result["plan"])
    expected = solve(raw)
    assert result["model"]["effective_rows"] == 2 and result["model"]["rows"] == 5
    assert report["valid"] and key == expected["key"]
    assert report["objective_values"]["reusable_remnant"] == expected["values"]["reusable_remnant"] > 0
    assert result["duals"]
    for vector in result["duals"].values():
        assert len(vector) == 5
        by_code = {p["code"]: v for p, v in zip(cp["parts"], vector, strict=True)}
        assert by_code["A"] == by_code["C"] == by_code["E"]
        assert by_code["B"] == by_code["D"]
    reduced, seed, groups = adapter_cg._equivalent_parts(cp, incumbent)
    assert "hash" not in reduced
    assert adapter_cg._restore_part_codes(cp, seed, groups, time.monotonic() - 1) is None
    timed_out = adapter_cg.solve(cp, 0, incumbent)
    assert timed_out["plan"] == incumbent and hub._evaluate(cp, timed_out["plan"])[1]["valid"]
    scrap_cp = canonicalize(ProblemIn(**{**raw, "objectives": ["stock_count", "scrap_length"]}))
    scrap_result = adapter_cg.solve(scrap_cp, 2, exact_engine.construct(scrap_cp))
    assert "effective_rows" not in scrap_result["model"]
    assert hub._evaluate(scrap_cp, scrap_result["plan"])[1]["valid"]
    assert adapter_cg.solve({**cp, "objectives": ["distinct_patterns"]}, 1)["status"] == "incompatible"
    assert adapter_cg.solve({**cp, "constraints": {"max_pieces_per_pattern": 2}}, 1)["status"] == "incompatible"


def test_grouped_repetitions_split_only_at_original_demand_boundaries():
    cp = canonicalize(ProblemIn(stocks=[{"code": "S", "length_mm": 10}],
        parts=[{"code": "A", "length_mm": 4, "quantity": 3},
               {"code": "B", "length_mm": 4, "quantity": 9}], objectives=["stock_count"]))
    plan = adapter_cg._restore_part_codes(cp, [(0, (2,), 6)], [[0, 1]], time.monotonic() + 1)
    assert plan == [(0, (2, 0), 1), (0, (1, 1), 1), (0, (0, 2), 4)]
    assert hub._evaluate(cp, plan)[1]["valid"]


def test_incremental_lp_deadline_after_append_retains_matching_primal_dimension(monkeypatch):
    cp = canonicalize(ProblemIn(stocks=[{"code": "S", "length_mm": 10}],
        parts=[{"code": "A", "length_mm": 6, "quantity": 2}, {"code": "B", "length_mm": 4, "quantity": 2}], objectives=["stock_count"]))
    clock = [0.0]
    monkeypatch.setattr(adapter_cg.time, "monotonic", lambda: clock[0])
    def price(*_):
        clock[0] = 11.0
        return 2.0, False, (1, 1)
    monkeypatch.setattr(adapter_cg, "_price", price)
    y, x, _, cols = adapter_cg._cg(cp, "stock_count", 10, {"lp_solves": 0})
    assert y and len(x) == len(cols)
    assert x[-1] == 0 and cols[-1] == (0, (1, 1))
    assert hub._evaluate(cp, adapter_cg._round(cp, cols, x))[1]["valid"]


def test_cg_work_cap_is_unchanged_by_solver_start_delay(monkeypatch):
    cp = canonicalize(ProblemIn(
        stocks=[{"code": "S", "length_mm": 10, "quantity": 2, "unit_cost": 1}],
        parts=[{"code": "A", "length_mm": 6, "quantity": 2},
               {"code": "B", "length_mm": 4, "quantity": 2}],
        objectives=["material_cost"]))
    monkeypatch.setattr(adapter_cg, "deterministic_search", lambda _: True)
    observed = []

    def capture(_cp, wall, _seed, *, work_rounds):
        observed.append((wall, work_rounds))

    monkeypatch.setattr(adapter_cg, "_solve", capture)
    for wall in (2.54, 3.10):
        adapter_cg.solve(cp, wall, requested_time_limit=5)
    assert observed == [(2.54, 4), (3.10, 4)]


def test_work_limited_cg_discards_an_interrupted_pricing_round(monkeypatch):
    from collections import deque
    from optimization.exact_k_budget import Stop

    cp = canonicalize(ProblemIn(
        stocks=[{"code": code, "length_mm": 10} for code in ("S1", "S2")],
        parts=[{"code": code, "length_mm": width, "quantity": 2}
               for code, width in (("A", 6), ("B", 4))], objectives=["stock_count"]))

    def price(_cp, _duals, stock, _fast, *, checkpoint):
        checkpoint()
        if stock == 1:
            raise Stop("pricing_deadline")
        return 2.0, True, (1, 1)

    monkeypatch.setattr(adapter_cg, "_price", price)
    stats, snapshots = {"lp_solves": 0}, deque(maxlen=3)
    y, x, _, cols = adapter_cg._cg(cp, "stock_count", time.monotonic() + 5, stats,
                                 work_rounds=4, snapshots=snapshots)
    assert y and len(x) == len(cols) == snapshots[0][0] == len(snapshots[0][1])
    assert (0, (1, 1)) not in cols
    assert stats["lp_solves"] == stats["pricing_calls"] == stats["interrupted_pricing_rounds"] == 1


def test_cg_recovery_keeps_the_best_checked_lexicographic_plan(monkeypatch):
    from optimization.exact_portfolio import Ledger

    cp = canonicalize(ProblemIn(
        stocks=[{"code": code, "length_mm": length, "unit_cost": 1, "quantity": quantity}
                for code, length, quantity in (("L", 8, 1), ("S", 5, 2))],
        parts=[{"code": code, "length_mm": width, "quantity": 2}
               for code, width in (("A", 3), ("B", 2))],
        objectives=["material_cost", "total_stock_length", "stock_count"]))
    stock = {s["code"]: i for i, s in enumerate(cp["stocks"])}
    seed = [(stock["L"], (1, 1), 1), (stock["S"], (1, 1), 1)]
    best = [(stock["S"], (1, 1), 2)]
    invalid = [(stock["L"], (1, 1), 2)]
    recovered = iter((best, invalid, None))
    monkeypatch.setattr(adapter_cg, "_round", lambda *_: next(recovered))
    monkeypatch.setattr(adapter_cg, "_restricted_ip", lambda *_, **__: seed)
    deadline = time.monotonic() + 5
    ledger = Ledger(cp, deadline)
    assert ledger.retain(seed, "input") == "retained"
    stats = {}
    adapter_cg._recover(cp, "material_cost", [], [(0, [])] * 3, ledger, deadline, 5, stats)
    assert ledger.best.plan == best
    assert ledger.key == (200, 1000, 2)
    assert stats["retained_recoveries"] == 1 and stats["candidates_checked"] == 4
    assert hub._evaluate(cp, ledger.best.plan)[2] == ledger.key


@pytest.mark.parametrize("unit_cost", [0, 1])
def test_cg_only_inserts_actual_reduced_cost_improvements(monkeypatch, unit_cost):
    cp = canonicalize(ProblemIn(stocks=[{"code": "S", "length_mm": 10, "unit_cost": unit_cost}],
        parts=[{"code": code, "length_mm": width, "quantity": 6}
               for code, width in (("A", 6), ("B", 3), ("C", 2))], objectives=["material_cost"]))
    pattern = tuple(int(part["code"] in {"B", "C"}) for part in cp["parts"])
    monkeypatch.setattr(adapter_cg, "_price", lambda *_: (1000.0, False, pattern))
    stats = {"lp_solves": 0}
    _, _, _, columns = adapter_cg._cg(cp, "material_cost", time.monotonic() + 2, stats)
    assert (0, pattern) not in columns
    assert stats["lp_solves"] == stats["inexact_prices"] == stats["envelope_only"] == 1


def test_cost_first_cardinality_witness_keeps_finite_availability_and_proof_prefix():
    cp = canonicalize(ProblemIn(
        stocks=[{"code": "STD", "length_mm": 100, "unit_cost": 3},
                {"code": "LONG", "length_mm": 120, "unit_cost": 5, "quantity": 10}],
        parts=[{"code": "A", "length_mm": 55, "quantity": 100},
               {"code": "B", "length_mm": 20, "quantity": 50}],
        objectives=["material_cost", "stock_count"]))
    stocks = {s["code"]: i for i, s in enumerate(cp["stocks"])}
    single = tuple(int(p["code"] == "A") for p in cp["parts"])
    plan = [(stocks["LONG"], tuple(2 * q for q in single), 10),
            (stocks["STD"], (1, 1), 50), (stocks["STD"], single, 30)]
    _, report, key = hub._evaluate(cp, plan)
    assert report["valid"] and key == (29000, 90)
    proof = certification.certify(cp, key=key, duals={"cg": {"material_cost": [1, 1]}}, enumerate_small=False)
    witness = next(c for c in proof["certificates"] if c["format"] == "farley/v3" and c["value"] == 29000)
    assert witness["profits"] == list(single)
    assert not any(c.get("profits") == [bounds.DUAL_SCALE, bounds.DUAL_SCALE] for c in proof["certificates"])
    assert certification.check_certificate(cp, witness) == key[0]
    historical = [c for c in proof["certificates"] if c["format"] != "purchase-prefix/v1"]
    assert certification.evaluate_certificates(cp, historical, key)["levels_proven"] == 1
    checked = certification.evaluate_certificates(cp, proof["certificates"], key)
    assert checked["levels_proven"] == 2
    assert checked["conditional_bounds"] == [{"objective": "stock_count", "lower": 90, "prefix": [29000]}]
    with pytest.raises(certification.Uncertified):
        certification.check_certificate(cp, {**witness, "value": 29001})


def test_primal_diversification_uses_exact_fill_and_available_demand(monkeypatch):
    from optimization import physical
    cp = canonicalize(ProblemIn(stocks=[{"code": "S", "length_mm": 10, "material": "M"}],
        parts=[{"code": code, "length_mm": width, "quantity": 1, "material": "M"}
               for code, width in (("A", 2), ("B", 3), ("C", 5), ("D", 4))],
        objectives=["stock_count", "scrap_length"]))
    plan = adapter_cg._exact_fill_columns(cp, time.monotonic() + 1)
    assert plan == [(0, tuple(int(p["code"] in {"A", "B", "C"}) for p in cp["parts"]))]
    assert all(physical.fits(cp, index, counts) for index, counts in plan)
    assert adapter_cg._exact_fill_columns(cp, time.monotonic() - 1) == []
    monkeypatch.setattr(adapter_cg, "_exact_fill_columns", lambda *_: pytest.fail("long runs keep the original pool"))
    result = adapter_cg._solve(cp, 120, exact_engine.construct(cp))
    assert hub._evaluate(cp, result["plan"])[1]["valid"]


def test_compact_lp_seed_preserves_stock_identity_and_primal_availability(monkeypatch):
    cp = canonicalize(ProblemIn(
        stocks=[{"code": "A", "length_mm": 9, "quantity": 1, "unit_cost": 1},
                {"code": "B", "length_mm": 12, "unit_cost": 2}],
        parts=[{"code": "P", "length_mm": 4, "quantity": 6}], objectives=["material_cost"]))
    stats = {"lp_solves": 0}
    _, x, objective, cols = adapter_cg._cg(cp, "material_cost", time.monotonic() + 2, stats)
    assert {cp["stocks"][i]["code"]: counts for i, counts in cols} == {"A": (2,), "B": (3,)}
    assert objective == pytest.approx(300)
    assert stats["first_lp_ready_s"] >= 0
    _, verified, _ = hub._evaluate(cp, adapter_cg._round(cp, cols, x))
    assert verified["valid"]

    choices = []
    price = adapter_cg._price

    def record(cp, y, stock, fast_search):
        choices.append(fast_search)
        return price(cp, y, stock, fast_search)

    monkeypatch.setattr(adapter_cg, "_price", record)
    protected = {**cp, "objectives": ["stock_count", "material_cost"]}
    _, _, _, cols = adapter_cg._cg(protected, "stock_count", time.monotonic() + 2, {"lp_solves": 0})
    assert {(cp["stocks"][i]["code"], counts) for i, counts in cols} == {
        ("A", (1,)), ("A", (2,)), ("B", (1,)), ("B", (3,))}
    assert choices and not any(choices)


def test_incomplete_pattern_enumeration_is_explicit_and_never_used_as_complete():
    from optimization.patterns import enumerate_patterns, PatternLimit
    cp = canonicalize(ProblemIn(stocks=[{"code": "S", "length_mm": 100}],
        parts=[{"code": str(i), "length_mm": i + 1, "quantity": 3} for i in range(10)]))
    with pytest.raises(PatternLimit, match="deadline"):
        enumerate_patterns(cp, 20000, time.monotonic() - 1)


@pytest.mark.parametrize("tamper", ["value", "bool_profit", "float_profit", "snapshot", "new_snapshot", "objective"])
def test_checked_bound_cache_cannot_authorize_mutated_evidence(tamper):
    import copy
    cp = canonicalize(ProblemIn(stocks=[{"code": "S", "length_mm": 10}],
        parts=[{"code": "P", "length_mm": 6, "quantity": 5}], objectives=["stock_count"]))
    cert = {"format": "farley/v2", "canonical_hash": cp["hash"], "objective": "stock_count", "profits": [1], "value": 5}
    assert certification.check_certificate(cp, cert) == 5
    cp, cert = copy.deepcopy(cp), copy.deepcopy(cert)
    if tamper == "value": cert["value"] = 6
    elif tamper == "bool_profit": cert["profits"] = [True]
    elif tamper == "float_profit": cert["profits"] = [1.0]
    elif tamper in ("snapshot", "new_snapshot"):
        cp["stocks"][0].update(L=1200, W=1200, C=1200)
        if tamper == "new_snapshot":
            cp["hash"] = certification.snapshot_hash(cp)
            cert["canonical_hash"] = cp["hash"]
    else: cert["objective"] = "distinct_patterns"
    with pytest.raises(certification.Uncertified):
        certification.check_certificate(cp, cert)


def test_checked_bound_reuse_is_bounded_and_recomputes_for_a_new_snapshot(monkeypatch):
    certification._checked_farley.clear()
    actual, calls = bounds.certify, []
    def counted(*args, **kwargs):
        calls.append(1)
        return actual(*args, **kwargs)
    monkeypatch.setattr(bounds, "certify", counted)
    for i in range(40):
        cp = canonicalize(ProblemIn(stocks=[{"code": "S", "length_mm": 10, "unit_cost": i}],
            parts=[{"code": "P", "length_mm": 6, "quantity": 5}], objectives=["stock_count"]))
        cert = {"format": "farley/v2", "canonical_hash": cp["hash"], "objective": "stock_count", "profits": [1], "value": 5}
        assert certification.check_certificate(cp, cert) == certification.check_certificate(cp, cert) == 5
    assert len(calls) == 40 and len(certification._checked_farley) == 32


@pytest.mark.parametrize("seed", range(12))
def test_sparse_pattern_cursor_matches_exhaustive_counts(seed):
    from optimization import physical

    rng = random.Random(seed)
    cp = canonicalize(ProblemIn(stocks=[
        {"code": "A", "length_mm": "16", "material": "M", "quantity": 2},
        {"code": "B", "length_mm": "18", "material": "M"},
        {"code": "C", "length_mm": "20", "material": "N"},
    ], parts=[{"code": str(i), "length_mm": str(rng.randrange(2, 7)),
               "material": "M" if i < 3 else "N", "quantity": rng.randrange(1, 4)} for i in range(4)],
        rules={"kerf_mm": "0.2", "head_trim_mm": "1", "tail_trim_mm": "1", "min_remnant_mm": "2"},
        constraints=[{"type": "max_pieces_per_pattern", "value": 4}]))
    remaining = [p["d"] for p in cp["parts"]]
    first = seed % len(remaining)
    available = [0 if seed % 2 and s["avail"] is not None else s["avail"] for s in cp["stocks"]]
    compatible = [tuple(i for i, p in enumerate(cp["parts"])
                        if p["material"] == s["material"] and p["w"] <= s["C"]) for s in cp["stocks"]]
    expected = []
    order = [first, *(i for i in range(len(remaining)) if i != first)]
    for stock, _ in enumerate(cp["stocks"]):
        if available[stock] == 0:
            continue
        candidates = [c for c in itertools.product(*(range(d + 1) for d in remaining))
                      if c[first] and physical.fits(cp, stock, c)]
        expected.extend((stock, c) for c in sorted(candidates, key=lambda c: tuple(c[i] for i in order), reverse=True))
    observed = []
    for stock, sparse in exact_engine._patterns_with(cp, first, remaining, available, compatible, time.monotonic() + 2):
        dense = dict(sparse)
        observed.append((stock, tuple(dense.get(i, 0) for i in range(len(remaining)))))
    assert observed == expected


def test_search_state_budget_preserves_primal_and_does_not_claim_exhaustion(monkeypatch):
    cp = canonicalize(ProblemIn(stocks=[{"code": "S", "length_mm": 10}],
        parts=[{"code": "A", "length_mm": 6, "quantity": 7}, {"code": "B", "length_mm": 5, "quantity": 7}],
        objectives=["distinct_patterns", "stock_count"]))
    monkeypatch.setattr(exact_engine, "STACK_STATE_BYTES", 1)
    result = exact_engine.solve(cp, 2)
    assert result["stop_reason"] == "search_state_budget"
    assert result["status"] == "feasible" and result["levels_proven"] == 0
    _, candidate, _ = hub.inspect_evidence(cp, "exact", result)
    assert candidate is not None
    assert hub.finalize(cp, [candidate])["status"] == "FEASIBLE_NOT_PROVEN"

    monkeypatch.setattr(exact_engine, "construct", lambda *args: None)
    empty = exact_engine.solve(cp, 2)
    assert empty["status"] == "unknown" and empty["stop_reason"] == "search_state_budget"


def test_memory_exhaustion_during_search_preserves_last_constructed_plan(monkeypatch):
    cp = canonicalize(ProblemIn(stocks=[{"code": "S", "length_mm": 10}],
        parts=[{"code": "A", "length_mm": 6, "quantity": 7}, {"code": "B", "length_mm": 5, "quantity": 7}],
        objectives=["distinct_patterns", "stock_count"]))

    def exhausted(*args):
        raise MemoryError

    monkeypatch.setattr(exact_engine, "_patterns_with", exhausted)
    result = exact_engine.solve(cp, 1)
    assert result["stop_reason"] == "search_memory_error"
    assert result["status"] == "feasible" and result["levels_proven"] == 0
    assert hub._evaluate(cp, result["plan"])[1]["valid"]


@pytest.mark.parametrize("case_name", ["300x50k", "300x100k", "600x50k", "600x100k"])
def test_previously_crashing_industrial_exact_process_keeps_a_verified_plan(case_name):
    from scripts.profile_exact_engine import fixture

    cp = fixture(case_name)
    result = hub.run(cp, requested=["exact"], time_limit=5)
    exact = next(a for a in result["attempts"] if a["solver"] == "exact")
    receipt = exact["process_diagnostics"]
    assert receipt["exit_code"] == 0 and receipt["signal"] is None and receipt["child_reaped"]
    assert receipt["reason"] in {"search_time_limit", "search_state_budget"}
    assert receipt["search"]["max_search_depth"] > 0
    assert receipt["canonical_hash"] == cp["hash"]
    assert receipt["part_types"] == len(cp["parts"])
    assert receipt["total_demand"] == sum(p["d"] for p in cp["parts"])
    assert receipt["rlimit_as_bytes"] == [768 * 1024**2] * 2
    assert receipt["peak_rss_bytes"] < 256 * 1024**2
    assert exact["verified"] and receipt["verified_incumbent_retained"]
    assert result["status"] == "FEASIBLE_NOT_PROVEN" and certification.verify_result(cp, result)


def _typed_child_failure(key, cp, budget, incumbent, injection, mailbox, mem_mb=None, parent_pid=None):
    def exhaust(*args):
        chunks = []
        while True:
            chunks.append(bytearray(1024**2))

    exact_engine.solve = exhaust
    hub._child(key, cp, budget, incumbent, injection, mailbox, 192, parent_pid)


def test_real_address_space_exhaustion_reports_without_losing_hub_incumbent(monkeypatch):
    from scripts.profile_exact_engine import fixture

    monkeypatch.setattr(hub, "_child", _typed_child_failure)
    cp = fixture("medium")
    result = hub.run(cp, requested=["exact"], time_limit=2)
    exact = result["attempts"][0]
    receipt = exact["process_diagnostics"]
    assert exact["outcome"] == "resource_limited"
    assert receipt["exception"] == "MemoryError" and receipt["reason"] == "rlimit_as_exhaustion"
    assert receipt["exit_code"] == 0 and receipt["peak_virtual_bytes"] <= 192 * 1024**2
    assert receipt["verified_incumbent_retained"] and receipt["verified_fallback_completed"]
    assert result["status"] in ("FEASIBLE_NOT_PROVEN", "GLOBAL_OPTIMAL")
    assert result["verification"]["valid"] and certification.verify_result(cp, result)


def _abnormal_exact_child(key, cp, budget, incumbent, injection, mailbox, mem_mb=None, parent_pid=None):
    import os
    import resource
    import signal

    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    if injection == "crash":
        os.kill(os.getpid(), signal.SIGSEGV)
    # Returning without an atomic reply is an IPC failure even with exit zero.


@pytest.mark.parametrize(("injection", "exit_code", "signal_name", "reason", "outcome"), [
    ("crash", -11, "SIGSEGV", "segmentation_fault", "crashed"),
    (None, 0, None, "ipc_result_missing", "ipc_error"),
])
def test_real_exit_classification_distinguishes_signal_from_missing_reply(monkeypatch, injection, exit_code, signal_name, reason, outcome):
    from scripts.profile_exact_engine import fixture

    monkeypatch.setattr(hub, "_child", _abnormal_exact_child)
    cp = fixture("medium")
    result = hub.run(cp, requested=["exact"], time_limit=2, inject={"exact": injection})
    attempt = result["attempts"][0]
    receipt = attempt["process_diagnostics"]
    assert (receipt["exit_code"], receipt["signal"], receipt["reason"], attempt["outcome"]) == (exit_code, signal_name, reason, outcome)
    assert receipt["verified_fallback_completed"] and certification.verify_result(cp, result)


def test_real_industrial_supervisor_cancel_reaps_exact_search():
    from execution_process import arm_subreaper
    from scripts.profile_exact_engine import measure

    arm_subreaper()
    row = measure("600x100k", 30, 1, cancel=True)
    assert row["cancellation_cleanup_s"] < 3
    assert row["cleanup"]["orphans_remaining"] == 0
    receipt = row["cleanup"]["exact_solver_diagnostics"]
    assert receipt["reason"] == "worker_supervisor_shutdown"
    assert receipt["verified_incumbent_retained"]
    assert receipt["process_tree_orphans"] == 0
    assert receipt["exit_code"] in (-15, -9) and receipt["child_reaped"]



def test_injected_python_exception_is_typed_and_message_is_omitted():
    from scripts.profile_exact_engine import fixture
    from optimization.solver_process import classify_exit, exception_reason

    result = hub.run(fixture("medium"), requested=["exact"], time_limit=2, inject={"exact": "exception"})
    attempt = result["attempts"][0]
    receipt = attempt["process_diagnostics"]
    assert attempt["outcome"] == "error" and attempt["error"] == "python_exception"
    assert receipt["exception"] == "RuntimeError" and receipt["exit_code"] == 0
    assert "injected solver exception" not in str(attempt)
    assert classify_exit(-9) == "abnormal_signal"
    assert classify_exit(-9, events={"oom_kill": 1}) == "sigkill_with_job_oom_event"
    assert classify_exit(-15, supervisor_reason="supervisor_deadline") == "supervisor_deadline"
    assert exception_reason("RecursionError", {}) == "recursion_overflow"
