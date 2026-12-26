"""Full-load candidate search: synthetic orders only, no private order data."""

from collections import Counter
from copy import deepcopy
from decimal import Decimal
from random import Random
from time import monotonic

import pytest
from independent_cutting_oracle import solve

from optimization import adapter_highs, certification, full_load, hub, sparse_plan
from optimization.canonical import ProblemIn, canonicalize
from optimization.exact_k_budget import Stop


def order(seed=8, copies=1):
    # Mix triples and quadruples, distinct quantities, two trimmed ends, finite stock.
    # The known partition proves a test target without using solver output.
    rng = Random(seed)
    cap, kerf = 990001, 375
    parts = []
    bars = 0
    for i in range(80):
        size = 3 + i % 2
        base = cap // size
        widths = [base + rng.randint(-35000, 35000) for _ in range(size - 1)]
        widths.append(cap - sum(widths))
        q = (1 + i % 7) * copies
        bars += q
        for w in widths:
            parts.append({"code": f"P{len(parts)}", "length_mm": Decimal(w - kerf) / 100, "quantity": q})
    rng.shuffle(parts)
    return canonicalize(
        ProblemIn(
            stocks=[{"code": "S", "length_mm": Decimal(cap + kerf + 500) / 100, "quantity": bars}],
            rules={"kerf_mm": Decimal(kerf) / 100, "head_trim_mm": 2, "tail_trim_mm": 3, "min_remnant_mm": 500},
            constraints=[{"type": "max_pieces_per_pattern", "value": 4}],
            parts=parts,
            objectives=["stock_count", "scrap_length"],
        )
    ), bars


@pytest.mark.parametrize("seed, copies", [(8, 1), (52, 100)])
def test_restricted_master_is_only_a_primal(seed, copies):
    cp, bars = order(seed, copies)
    assert full_load.scope(cp).exceeds(adapter_highs.PATTERN_LIMIT)
    assert "highs" in hub.select(cp, "adaptive", [])[0]
    res = adapter_highs.solve(cp, 8)
    assert res["status"] == "feasible" and res["levels_proven"] == 0
    assert "lower_bound" not in res and "duals" not in res
    plan = res["plan"]
    assert isinstance(plan, sparse_plan.SparsePlan)
    wire = sparse_plan.payload(cp, plan.rows)
    flags, candidate, _ = hub.inspect_evidence(cp, "highs", dict(res, plan=wire))
    assert flags["verified"] and flags["levels_proven"] == 0
    assert candidate["key"][0] == bars
    result = hub.finalize(cp, [candidate])
    assert result["status"] == "GLOBAL_OPTIMAL"
    assert result["certification"]["levels_proven"] == 2
    assert certification.verify_result(cp, result)
    for changed in (
        {"status": "optimal"},
        {"levels_proven": 1},
        {"model": {}},
        {"lower_bound": [bars]},
        {"duals": {}},
        {"lp_bound": {"stock_count": bars}},
        {"levels_proven": False},
        {"plan": dict(wire, canonical_hash="stale")},
        {"plan": dict(wire, rows=wire["rows"][:-1])},
    ):
        assert hub.inspect_evidence(cp, "highs", {**res, "plan": wire, **changed})[1] is None


def test_reconstruct_equal_widths_across_lot_boundaries():
    cp = canonicalize(
        ProblemIn(
            stocks=[{"code": "S", "length_mm": 100}],
            parts=[{"code": code, "length_mm": 50, "quantity": q} for code, q in [("A", 5), ("B", 2), ("C", 1)]],
        )
    )
    plan = full_load._restore(cp, 0, 100, 4, Counter({(50, 50): 1}))
    assert hub._evaluate(cp, plan)[2] == (4, 0)
    with pytest.raises(ValueError, match="incomplete_assignment"):
        full_load._restore(cp, 0, 100, 1, Counter({(50, 50): 1}))


def test_restoration_preserves_counts_when_swapping_full_rows():
    cap = 100
    packed = [(10, 20, 30, 40)]
    tail = (19, 25, 30, 36, 41, 49)
    # Two residual bars are possible only after opening an existing bar.
    assert full_load._subset(tail, cap) is None
    assert full_load._finish(tail, cap, 4).total() == 3
    demand = Counter(tail) + Counter(x for row in packed for x in row)
    result = full_load._repair(packed, tail, cap, 4, monotonic() + 1)
    assert result.total() == 3
    assert all(sum(row) == cap and len(row) <= 4 for row in result)
    assert Counter(x for row in result.elements() for x in row) == demand


def test_restricted_failure_or_expired_budget_conveys_no_proof(monkeypatch):
    cp, _ = order()
    with pytest.raises(Stop):
        full_load.propose(cp, full_load.scope(cp), monotonic() - 1)
    for value in (None, []):
        monkeypatch.setattr(full_load, "_patterns", lambda *args, value=value: value)
        result = adapter_highs.solve(cp, 1)
        assert result["status"] == "incompatible"
        assert not {"plan", "lower_bound", "duals", "levels_proven"}.intersection(result)


def test_unsupported_or_insufficient_stock_skips_recovery():
    cp, bars = order()
    for stock_change in ({"avail": bars - 1}, {"avail": 0}, {"material": "OTHER"}):
        case = deepcopy(cp)
        case["stocks"][0].update(stock_change)
        assert full_load.scope(case) is None
    assert full_load.scope(dict(cp, stocks=cp["stocks"] * 2)) is None
    assert full_load.scope(dict(cp, objectives=["scrap_length", "stock_count"])) is None
    assert full_load.scope(dict(cp, constraints={"max_pieces_per_pattern": 3})) is None


def test_duplicate_lengths_and_inexact_rounding_never_overdraw():
    packed, tail = full_load._withdraw(
        [2, 3, 4], [3, 2, 4], [(0, 0, 1), (1, 2)], [2.999999999, 0.8], monotonic() + 1
    )
    assert packed == [(2, 2, 3), (3, 4)]
    assert tail == (2, 4, 4, 4)


def test_dense_mixed_order_reaches_planted_floor_in_real_portfolio():
    # Independent order with thousands of different lengths and uneven demand.
    # No patterns or known target are passed to the Hub.
    rng = Random(29)
    demand = Counter()
    bars = 0
    for i in range(570):
        while True:
            row = [rng.randint(48000, 298000) for _ in range(2 + i % 2)]
            row.append(610300 - sum(row))
            if 48000 < row[-1] < 298000:
                break
        quantity = rng.randint(1, 7)
        for width in row:
            demand[width] += quantity
        bars += quantity
    parts = [
        {"code": f"S{i}", "length_mm": Decimal(w - 300) / 100, "quantity": q}
        for i, (w, q) in enumerate(demand.items())
    ]
    cp = canonicalize(
        ProblemIn(
            stocks=[{"code": "R", "length_mm": 6100}], rules={"kerf_mm": 3, "min_remnant_mm": 500}, parts=parts
        )
    )
    assert (len(parts), demand.total(), bars) == (1989, 8110, 2320)
    result = hub.run(cp, mode="adaptive", time_limit=30)
    assert result["status"] == "GLOBAL_OPTIMAL"
    assert result["certification"]["levels_proven"] == 2
    assert result["kpis"]["stock_count"] == bars
    assert certification.verify_result(cp, result)


@pytest.mark.parametrize("kerf", [0, 200])
@pytest.mark.parametrize("delta", [-1, 0, 1])
@pytest.mark.parametrize("objective", ["scrap_length", "reusable_remnant"])
def test_end_cut_and_reuse_boundary_matches_independent_oracle(kerf, delta, objective):
    # One bar, both trims, two parts, possible final cut. Equality is reusable.
    length = 10000 + 300 + 4 * kerf + 500 + delta
    raw = {
        "stocks": [{"code": "R", "length_mm": Decimal(length) / 100}],
        "parts": [{"code": "A", "length_mm": 50, "quantity": 2}],
        "rules": {"head_trim_mm": 1, "tail_trim_mm": 2, "kerf_mm": kerf // 100, "min_remnant_mm": 5},
        "objectives": ["stock_count", objective],
    }
    cp = canonicalize(ProblemIn(**raw))
    key = solve(raw)["key"]
    value = length - 10000 if objective == "scrap_length" else 0
    proof = {
        "canonical_hash": cp["hash"],
        "format": "stock-slack-prefix/v1",
        "prefix": [1],
        "objective": objective,
        "value": value,
    }
    if delta >= 0:
        assert key[1] < value
        with pytest.raises(certification.Uncertified):
            certification.check_certificate(cp, proof)
        return
    assert certification.check_certificate(cp, proof) == key[1]
    initial = certification.initial_proof(cp)["certificates"]
    assert certification.evaluate_certificates(cp, initial + [proof], key)["levels_proven"] == 2
    for change in (
        {"canonical_hash": "bad"},
        {"value": value + 1},
        {"value": False},
        {"prefix": [True]},
        {"prefix": [2]},
        {"extra": 0},
        {"objective": "material_cost"},
    ):
        with pytest.raises(certification.Uncertified):
            certification.check_certificate(cp, {**proof, **change})
    raw["stocks"].append({"code": "T", "length_mm": 200})
    mixed = canonicalize(ProblemIn(**raw))
    with pytest.raises(certification.Uncertified):
        certification.check_certificate(mixed, {**proof, "canonical_hash": mixed["hash"]})
