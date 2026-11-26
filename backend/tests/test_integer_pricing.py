"""Independent pricing and durable Farley protocol regression tests."""

from fractions import Fraction
from itertools import product
from random import Random

import pytest

from independent_cutting_oracle import solve as oracle
from optimization import bounds, certification
from optimization.canonical import ProblemIn, canonicalize


def exhaustive(items, capacity, slots):
    return max(sum(q * p for q, (_, _, p) in zip(counts, items))
               for counts in product(*(range(d + 1) for _, d, _ in items))
               if sum(q * w for q, (w, _, _) in zip(counts, items)) <= capacity
               and (slots is None or sum(counts) <= slots))


@pytest.mark.parametrize("seed", range(72))
def test_exact_shared_pricing_matches_independent_enumeration(seed):
    rng = Random(150700 + seed)
    unit = rng.choice((1, 2, 7, 20))
    scale = rng.choice((1, 10**200, 2**60 + 13))
    items = [(rng.randrange(1, 13) * unit, rng.randrange(5), rng.randrange(-20, 32) * scale)
             for _ in range(rng.randrange(1, 6))]
    items += [items[0]] if seed % 5 == 0 else []
    cap = rng.randrange(1, 18) * unit
    capacities = sorted({0, cap - 1, cap, cap + 1, cap + 5 * unit})
    slots = rng.choice((None, 0, 1, 2, 5, 20))
    got = bounds.pricing_ceilings(items, capacities, slots)
    assert got == {c: (exhaustive(items, c, slots), True) for c in capacities}


def test_bitset_proportional_with_kerf_lattice_boundaries():
    items = [(37, 2, 37), (39, 2, 39), (72, 2, 72), (72, 1, -100)]
    caps = tuple(range(141, 149))
    assert bounds.pricing_ceilings(items, caps) == {c: (exhaustive(items, c, None), True) for c in caps}


def test_incomplete_pricing_and_cardinality_ceiling_do_not_claim_exact(monkeypatch):
    monkeypatch.setattr(bounds, "V4_QUERY_NODES", 4)
    items = [(42001, 2, 12), (51999, 3, 11), (82000, 2, 21), (29500, 2, -70)]
    caps = (156499, 156500, 156501, 195998)
    for slots in (1, 2, None):
        result = bounds.pricing_ceilings(items, caps, slots)
        assert any(not exact for _, exact in result.values())
        for c, (value, exact) in result.items():
            true = exhaustive(items, c, slots)
            assert value >= true and (not exact or value == true)
    def cancelled():
        raise certification.Uncertified("cancelled")
    with pytest.raises(certification.Uncertified, match="cancelled"):
        bounds.pricing_ceilings(items, caps, checkpoint=cancelled)


def witness(cp, fmt, profits, value, **fields):
    return {"format": fmt, "canonical_hash": cp["hash"], "objective": "total_stock_length",
            "profits": profits, "value": value, **fields}


def test_archived_replay_numeric_value_can_differ_at_the_real_4096_node_limit():
    # Residues of 101 and 100 widths. Best pattern uses 9,950 and 51 items.
    # The older policy returns floor(110 * C / 101), the new one finds the exact best.
    cp = canonicalize(ProblemIn(
        stocks=[{"code": "S", "length_mm": "10100.50"}],
        parts=[{"code": "A", "length_mm": "1.01", "quantity": 30000},
               {"code": "B", "length_mm": "1.00", "quantity": 30000}],
        objectives=["total_stock_length"],
    ))
    cap, demand = cp["stocks"][0]["C"], 30000 * (110 + 108)
    items = [(101, 30000, 110), (100, 30000, 108)]
    exact = max(q * 110 + min(30000, (cap - 101 * q) // 100) * 108 for q in range(cap // 101 + 1))
    old_cap = (110 * cap) // 101
    assert (exact, old_cap) == (1100008, 1100054)
    assert bounds.pricing_ceilings(items, [cap]) == {cap: (exact, True)}
    old = -(-Fraction(demand * cap, old_cap) // 1)
    new = -(-Fraction(demand * cap, exact) // 1)
    assert old != new
    old_cert = witness(cp, "farley/v2", [110, 108], old)
    new_cert = witness(cp, "farley/v4", [110, 108], new, separated=False)
    assert certification.check_certificate(cp, old_cert) == old
    assert certification.check_certificate(cp, new_cert) == new
    with pytest.raises(certification.Uncertified):
        certification.check_certificate(cp, {**old_cert, "value": new})
    with pytest.raises(certification.Uncertified):
        certification.check_certificate(cp, {**new_cert, "value": old})


def fixture(materials=True):
    return {
        "stocks": [{"code": "F", "length_mm": "0.15", "quantity": 1, "unit_cost": 0},
                   {"code": "F2", "length_mm": "0.15", "quantity": 1, "unit_cost": "0.08"},
                   {"code": "U", "length_mm": "0.16", "unit_cost": "0.11"},
                   {"code": "M", "material": "AL", "length_mm": "0.15", "quantity": 2, "unit_cost": "0.09"}],
        "parts": [{"code": "A", "length_mm": "0.05", "quantity": 2},
                  {"code": "B", "length_mm": "0.04", "quantity": 3},
                  {"code": "C", "material": "AL" if materials else "DEFAULT", "length_mm": "0.04", "quantity": 2}],
        "rules": {"kerf_mm": "0.01", "head_trim_mm": "0.01", "tail_trim_mm": "0.01", "min_remnant_mm": "0.02"},
        "constraints": [{"type": "max_pieces_per_pattern", "value": 2}],
        "objectives": ["material_cost", "stock_count", "total_stock_length", "scrap_length",
                       "reusable_remnant", "distinct_patterns"],
    }


@pytest.mark.parametrize("materials", [True, False])
@pytest.mark.parametrize("separated", [True, False])
def test_v4_bounds_are_admissible_against_independent_physical_assignment(materials, separated):
    raw = fixture(materials)
    cp = canonicalize(ProblemIn(**raw))
    optimal = oracle(raw)["values"]
    for name in ("material_cost", "stock_count", "total_stock_length"):
        profits = [(2**150 + 37) * (3 ** i) for i in range(len(cp["parts"]))]
        got = bounds.certify_integer(cp, name, profits, separated)
        if name == "material_cost" and not separated:
            assert got is None  # The pooled relaxation uses a ratio and abstains on a free offer.
            continue
        assert got <= optimal[name]
        cert = witness(cp, "farley/v4", profits, got, separated=separated)
        cert["objective"] = name
        assert certification.check_certificate(cp, cert) == got


def test_v4_rejects_tampering_even_when_identical_context_already_cached():
    cp = canonicalize(ProblemIn(**fixture()))
    profits = [2, 3, 5]
    value = bounds.certify_integer(cp, "total_stock_length", profits, True)
    state = witness(cp, "farley/v4", profits, value, separated=True)
    assert certification.check_certificate(cp, state) == value
    for delta in ({"format": "farley/v5"}, {"canonical_hash": "0" * 64}, {"separated": 1},
                  {"value": value + 1}, {"value": float(value)}, {"profits": [True, 3, 5]},
                  {"profits": [-2, 3, 5]}, {"profits": [2, 3, 1 << 1024]}, {"unknown": 0}):
        with pytest.raises(certification.Uncertified):
            certification.check_certificate(cp, {**state, **delta})
    assert certification.check_certificate(cp, state) == value


@pytest.mark.parametrize("cancel", [True, False])
def test_cancelled_or_expired_pricing_keeps_independent_initial_evidence(monkeypatch, cancel):
    cp = canonicalize(ProblemIn(**fixture()))
    monkeypatch.setenv("LINEAROPT_FARLEY_V4_WRITE", "true")
    monkeypatch.setattr(certification, "INTEGER_PRICING_MIN_STOCKS", 1)
    if not cancel:
        monkeypatch.setattr(certification, "INTEGER_PRICING_SECONDS", 0)
    exact = oracle(fixture())["key"]
    initial = certification.initial_proof(cp)
    generated = certification.certify(cp, exact, enumerate_small=False, is_cancelled=lambda: cancel, initial=initial)
    assert generated["certificates"][0] == certification.initial_proof(cp)["certificates"][0]
    assert "integer_pricing_interrupted" in generated["rejected_evidence"]
    assert all(c["format"] != "farley/v4" for c in generated["certificates"])
    replay = certification.evaluate_certificates(cp, generated["certificates"], exact)
    assert replay["levels_proven"] == generated["levels_proven"]
