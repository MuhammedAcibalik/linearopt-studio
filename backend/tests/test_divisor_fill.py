"""Discrete capacity pricing, aggregate assignments and independent proof replay."""

from collections import Counter
from copy import deepcopy
from decimal import Decimal
from random import Random
from time import monotonic

import independent_cutting_oracle as oracle
import pytest

from optimization import (
    adapter_highs,
    certification,
    divisor_fill,
    hub,
    sparse_plan,
    stock_unit_proof,
)
from optimization.canonical import ProblemIn, canonicalize


def order(scale, size, seed=17, mixed=False):
    """Plant legal rows, then discard their grouping before calling the solver."""
    rng = Random(seed)
    parts = []
    bars = 0
    cap = 600400
    while len(parts) < size - 10:
        left = scale
        row = []
        while left:
            units = rng.randint(1, min(left, (scale + 1) // 2))
            row.append(units)
            left -= units
        quantity = rng.randint(1, 10)
        bars += quantity
        widths = [cap * u // (scale + 1) + rng.randrange(1, cap // ((scale + 1) * 16)) for u in row]
        if mixed:
            # A few wide gaps *within* one price prevent loss of the physical width information.
            widths[-1] += 6500 * rng.randrange(5)
        assert sum(widths) <= cap
        for w in widths:
            parts.append({"code": f"P{len(parts)}", "length_mm": Decimal(w - 300) / 100, "quantity": quantity})
    rng.shuffle(parts)
    raw = {
        "parts": parts,
        "stocks": [{"code": "A", "length_mm": Decimal(cap + 300 + 500) / 100, "quantity": bars}],
        "rules": {
            "kerf_mm": 3,
            "head_trim_mm": 2,
            "tail_trim_mm": 3,
            "min_remnant_mm": Decimal(cap // (scale + 1)) / 100,
        },
    }
    return raw, bars


def canonical(raw):
    return canonicalize(ProblemIn(**raw))


def test_equally_priced_bands_keep_physical_widths_and_replay_in_hub():
    raw, bars = order(13, 1200, mixed=True)
    cp = canonical(raw)
    goal = divisor_fill.target(cp)
    assert goal.bars == bars
    cap = cp["stocks"][0]["C"]
    groups, prices = divisor_fill._groups(cp["parts"], cap, goal.scale, cap // 128)
    assert len(set(prices)) < len(groups)
    assert not divisor_fill._large_partition(prices, goal)
    assert certification.relaxation_bounds(cp)["stock_count"] < bars
    result = hub.run(cp, mode="adaptive", time_limit=15)
    assert result["status"] == "GLOBAL_OPTIMAL" and result["kpis"]["stock_count"] == bars
    assert result["certification"]["levels_proven"] == 2
    assert certification.verify_result(cp, result)
    witnesses = result["certification"]["certificates"]
    count = next(c for c in witnesses if c["format"] == stock_unit_proof.DIVISOR_COUNT)
    prefix = next(c for c in witnesses if c["format"] == stock_unit_proof.DIVISOR_PREFIX)
    for change in (
        {"scale": True},
        {"scale": 0},
        {"scale": 65},
        {"value": bars - 1},
        {"value": True},
        {"canonical_hash": "stale"},
        {"profits": []},
    ):
        with pytest.raises(certification.Uncertified):
            certification.check_certificate(cp, {**count, **change})
    for change in (
        {"prefix": [bars - 1]},
        {"prefix": [False]},
        {"objective": "stock_count"},
        {"value": prefix["value"] + 1},
        {"extra": []},
    ):
        with pytest.raises(certification.Uncertified):
            certification.check_certificate(cp, {**prefix, **change})
    with pytest.raises(certification.Uncertified):
        certification.evaluate_certificates(cp, [prefix], (bars, prefix["value"]))
    with pytest.raises(certification.ValidationInterrupted):
        certification.check_certificate(cp, count, is_cancelled=lambda: True)


@pytest.mark.parametrize("scale", [7, 19, 41])
def test_lot_assignment_and_flow_are_repeatable_and_convey_no_bound(scale):
    raw, bars = order(scale, 2000)
    cp = canonical(raw)
    goal = divisor_fill.target(cp)
    assert goal.bars == bars and goal.slack == 0
    _, prices = divisor_fill._groups(cp["parts"], 600400, goal.scale, 600400 // 128)
    assert divisor_fill._large_partition(prices, goal) == (scale == 41)
    result = adapter_highs.solve(cp, 15)
    assert result["status"] == "feasible" and result["levels_proven"] == 0
    assert result["model"]["method"] == "divisor_recovery"
    assert not {"lower_bound", "duals", "lp_bound"}.intersection(result)
    plan = result["plan"]
    wire = sparse_plan.payload(cp, plan.rows)
    payload = {**result, "plan": wire}
    flags, candidate, _ = hub.inspect_evidence(cp, "highs", payload)
    assert flags["verified"] and candidate["key"][0] == bars
    for change in (
        {"status": "optimal"},
        {"lower_bound": [bars]},
        {"levels_proven": 1},
        {"plan": {**wire, "rows": wire["rows"][:-1]}},
        {"plan": {**wire, "canonical_hash": "stale"}},
    ):
        assert hub.inspect_evidence(cp, "highs", {**payload, **change})[1] is None
    raw["parts"].reverse()
    assert divisor_fill.propose(canonical(raw), goal, monotonic() + 5) == plan


def test_bounded_recovery_does_not_relax_hard_constraints(monkeypatch):
    raw, bars = order(9, 100)
    cp = canonical(raw)
    before = deepcopy(cp)
    goal = divisor_fill.target(cp)
    assert goal and divisor_fill.propose(cp, goal, 0) is None
    assert cp == before
    raw["stocks"][0]["quantity"] = bars - 1
    assert divisor_fill.propose(canonical(raw), goal, monotonic() + 1) is None
    raw["stocks"][0]["quantity"] = bars
    raw["constraints"] = [{"type": "max_pieces_per_pattern", "value": 1}]
    assert divisor_fill.propose(canonical(raw), goal, monotonic() + 1) is None
    raw["parts"][0]["material"] = "other"
    assert divisor_fill.target(canonical(raw)) is None
    raw["parts"][0].pop("material")
    raw["stocks"].append({"code": "B", "length_mm": 5000})
    assert divisor_fill.target(canonical(raw)) is None
    with pytest.raises(ValueError, match="nonuniform"):
        limits(canonical(raw), goal.scale)
    monkeypatch.setattr(divisor_fill, "MAX_GROUPS", 1)
    assert divisor_fill.propose(cp, goal, monotonic() + 1) is None


def limits(cp, scale):
    return stock_unit_proof.limits(cp, scale, lambda: None, kind=stock_unit_proof.DIVISOR_COUNT)


def test_unsaturated_order_keeps_unpriced_parts_and_rejects_saturated_bound():
    raw, bars = order(9, 100)
    smallest = min(raw["parts"], key=lambda p: p["length_mm"])
    if smallest["quantity"] == 1:
        raw["parts"].remove(smallest)
    else:
        smallest["quantity"] -= 1
    raw["parts"].append({"code": "tiny", "quantity": 2, "length_mm": 3})
    cp = canonical(raw)
    goal = divisor_fill.target(cp)
    assert goal.bars == bars and goal.slack == 1
    assert limits(cp, goal.scale) == (bars, None)
    proposal = divisor_fill.propose(cp, goal, monotonic() + 2)
    plan, report, key = hub._evaluate(cp, proposal)
    assert report["valid"] and key[0] == bars
    assert sum(p["counts"].get("tiny", 0) * p["repetitions"] for p in plan["patterns"]) == 2


@pytest.mark.parametrize("q, deficit", [(7, 2), (9, 1), (9, 4), (9, 8), (11, 4), (13, 9)])
def test_reserve_and_prove_finite_demand_on_shorter_bars(q, deficit, monkeypatch):
    raw, bars = order(q, 360)
    raw["objectives"] = ["stock_count", "scrap_length", "reusable_remnant"]
    left = deficit
    for part in sorted(raw["parts"], key=lambda p: p["length_mm"]):
        take = min(left, part["quantity"])
        part["quantity"] -= take
        left -= take
        if not left:
            break
    raw["parts"] = [p for p in raw["parts"] if p["quantity"]]
    cp = canonical(raw)
    before = deepcopy(cp)
    goal = divisor_fill.target(cp)
    assert goal.bars == bars and goal.slack == deficit
    plan = divisor_fill.propose(cp, goal, monotonic() + 3)
    _, report, key = hub._evaluate(cp, plan)
    assert cp == before
    assert report["valid"] and key[0] == bars and key[2] < 0
    if (q, deficit) == (13, 9):
        # Picking the cheapest bar in isolation loses eleven length units.
        assert key[2] == -768522
    base, proof = certification.stock_units_probe(
        cp,
        certification.initial_proof(cp),
        key,
        q,
        monotonic() + 1,
        lambda: False,
        kind=stock_unit_proof.DIVISOR_COUNT,
    )
    assert proof["levels_proven"] == 3
    assert certification.evaluate_certificates(cp, proof["certificates"], key)["levels_proven"] == 3
    witness = proof["certificates"][len(base["certificates"])]
    assert witness["format"] == stock_unit_proof.DIVISOR_REMAINDER
    for change in (
        {"value": witness["value"] - 1},
        {"prefix": [bars - 1]},
        {"format": stock_unit_proof.DIVISOR_PREFIX},
        {"scale": True},
    ):
        with pytest.raises(certification.Uncertified):
            certification.check_certificate(cp, {**witness, **change})
    if (q, deficit) == (13, 9):
        monkeypatch.setattr(stock_unit_proof, "MAX_REPLAY_STEPS", 1)
        with pytest.raises(certification.Uncertified):
            certification.check_certificate(cp, witness)
        _, weaker = certification.stock_units_probe(
            cp,
            certification.initial_proof(cp),
            key,
            q,
            monotonic() + 1,
            lambda: False,
            kind=stock_unit_proof.DIVISOR_COUNT,
        )
        assert weaker is None


def test_strict_division_zero_prices_and_exact_remnant_boundary():
    raw = {
        "parts": [{"code": "P", "length_mm": 50, "quantity": 2}],
        "stocks": [{"code": "S", "length_mm": 100}],
        "rules": {"kerf_mm": 0, "min_remnant_mm": 24},
    }
    assert limits(canonical(raw), 3) == (1, None)
    raw["parts"] = [{"code": "X", "length_mm": 4, "quantity": 1}]
    with pytest.raises(ValueError, match="empty_stock_units"):
        limits(canonical(raw), 3)
    raw["parts"].append({"code": "Y", "length_mm": 76, "quantity": 1})
    assert limits(canonical(raw), 3) == (1, None)
    raw["rules"]["min_remnant_mm"] = 25
    assert limits(canonical(raw), 3) == (1, {"scrap_length": 2000, "reusable_remnant": 0})


def test_divisor_bounds_and_every_tight_suffix_against_exhaustive_assignments():
    rng = Random(2819)
    checked = Counter()
    for _ in range(120):
        raw = {
            "stocks": [{"code": "S", "length_mm": 40}],
            "parts": [
                {"code": str(i), "length_mm": rng.randrange(1, 33), "quantity": rng.randrange(1, 3)}
                for i in range(rng.randrange(1, 4))
            ],
            "rules": {
                "kerf_mm": rng.randrange(4),
                "head_trim_mm": rng.randrange(2),
                "tail_trim_mm": rng.randrange(2),
                "min_remnant_mm": rng.randrange(23),
            },
            "objectives": ["stock_count", "scrap_length", "reusable_remnant"],
        }
        key = oracle.solve(raw)["key"]
        cp = canonical(raw)
        for q in (*range(1, 21), 41, 64):
            try:
                count, suffix = limits(cp, q)
            except ValueError as exc:
                assert str(exc) == "empty_stock_units"
                checked["empty"] += 1
                continue
            assert count <= key[0]
            checked["count"] += 1
            if count == key[0] and suffix is not None:
                assert key[1:] == (suffix["scrap_length"], suffix["reusable_remnant"])
                checked["suffix"] += 1
            if count == key[0] and suffix is None:
                _, bound = stock_unit_proof.limits(
                    cp, q, lambda: None, kind=stock_unit_proof.DIVISOR_COUNT, remainder=True
                )
                if bound is not None:
                    assert bound["scrap_length"] <= key[1]
                    assert bound["reusable_remnant"] <= key[2]
                    checked["partial"] += 1
                    checked["with_reuse"] += int(bound["reusable_remnant"] < 0)
    assert checked["partial"] > 100 and checked["with_reuse"] > 20
    assert checked["count"] > 2000 and checked["empty"] and checked["suffix"] > 20
