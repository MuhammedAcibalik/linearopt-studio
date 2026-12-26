"""Independent checks on capacity pricing, sparse assignment and support reduction."""
from copy import deepcopy
from decimal import Decimal
from random import Random
from time import monotonic

import independent_cutting_oracle as oracle
import pytest

from optimization import (
    band_fill,
    certification,
    exact_residual_exchange,
    hub,
    stock_unit_proof,
)
from optimization.canonical import ProblemIn, canonicalize
from optimization.exact_k_budget import Budget


def paired(seed, count, kerf):
    """Build complementary widths but split the two sets of lots differently."""
    rng = Random(seed)
    parts = []
    bars = 0
    for i in range(count):
        delta = rng.randrange(-130, 131)
        lot = rng.randrange(7, 110)
        bars += lot
        for j, (width, quantity) in enumerate(((5800 + delta, lot), (4100 - delta, lot - 2), (4100 - delta, 2))):
            parts.append({"code": f"{i}-{j}", "quantity": quantity, "length_mm": Decimal(width - kerf) / 100})
    rng.shuffle(parts)
    return {"stocks": [{"code": "S", "length_mm": Decimal(10300 + kerf) / 100, "quantity": bars}],
            "parts": parts, "rules": {"kerf_mm": Decimal(kerf) / 100, "head_trim_mm": 1, "tail_trim_mm": 2,
                                     "min_remnant_mm": 8},
            "constraints": [{"type": "max_pieces_per_pattern", "value": 2}],
            "objectives": ["stock_count", "scrap_length", "reusable_remnant"]}, bars


def build(raw):
    return canonicalize(ProblemIn(**raw))


@pytest.mark.parametrize("seed,kerf", [(170, 0), (261, 77), (9639, 122), (275, 350)])
def test_unequal_lots_preserve_demand_quota_trims_and_conditional_proof(seed, kerf):
    raw, bars = paired(seed, 112, kerf)
    cp = build(raw)
    before = deepcopy(cp)
    stats = {}
    plan = band_fill.propose(cp, monotonic() + 1, lambda: False, stats)
    assert cp == before and stats["stop"] == "complete"
    pub, report, key = hub._evaluate(cp, plan)
    assert report["valid"] and key[0] == bars and key[2] == 0
    assert all(p["metrics"]["n"] == 2 for p in pub["patterns"])
    initial, proof = certification.stock_units_probe(
        cp, certification.initial_proof(cp), key, stats["scale"], monotonic() + 1, lambda: False)
    assert initial["certificates"][-1]["format"] == stock_unit_proof.COUNT
    assert proof["levels_proven"] == 3 and proof["guarantee"] == "independent_global"
    assert certification.evaluate_certificates(cp, proof["certificates"], key)["levels_proven"] == 3
    raw["parts"].reverse()
    assert band_fill.propose(build(raw), monotonic() + 1, lambda: False, {}) == plan


def test_auto_hub_replays_units_and_rejects_corrupted_evidence():
    raw, bars = paired(44, 95, 120)
    cp = build(raw)
    result = hub.run(cp, time_limit=5)
    assert result["status"] == "GLOBAL_OPTIMAL"
    assert result["kpis"]["stock_count"] == bars
    assert certification.verify_result(cp, result)
    proof = result["certification"]
    count = next(c for c in proof["certificates"] if c["format"] == stock_unit_proof.COUNT)
    prefix = next(c for c in proof["certificates"] if c["format"] == stock_unit_proof.PREFIX)
    for bad in [{**count, "value": bars - 1}, {**count, "scale": True}, {**count, "scale": 65},
                {**count, "canonical_hash": "0" * 64}, {**prefix, "prefix": [bars + 1]},
                {**prefix, "value": 0}, {**prefix, "objective": "stock_count"}, {**prefix, "extra": True}]:
        with pytest.raises(certification.Uncertified):
            certification.check_certificate(cp, bad)
    with pytest.raises(certification.Uncertified):
        certification.evaluate_certificates(cp, [prefix], (bars, prefix["value"], 0))
    with pytest.raises(certification.ValidationInterrupted):
        certification.check_certificate(cp, count, is_cancelled=lambda: True)


def test_no_reusable_claim_at_exact_threshold_or_with_unsaturated_units():
    raw = {"stocks": [{"code": "S", "length_mm": 100}],
           "parts": [{"code": "P", "length_mm": 43, "quantity": 2}],
           "rules": {"kerf_mm": 2, "min_remnant_mm": 10}}
    cp = build(raw)
    assert stock_unit_proof.limits(cp, 2, lambda: None) == (1, None)
    bad = {"format": stock_unit_proof.PREFIX, "canonical_hash": cp["hash"], "scale": 2,
           "prefix": [1], "objective": "scrap_length", "value": 1400}
    with pytest.raises(certification.Uncertified):
        certification.check_certificate(cp, bad)
    raw["rules"]["min_remnant_mm"] = 11
    assert stock_unit_proof.limits(build(raw), 2, lambda: None)[1]["scrap_length"] == 1400
    raw["parts"][0]["quantity"] = 3
    assert stock_unit_proof.limits(build(raw), 2, lambda: None) == (2, None)
    raw["stocks"].append({"code": "B", "length_mm": 110})
    with pytest.raises(ValueError, match="nonuniform"):
        stock_unit_proof.limits(build(raw), 2, lambda: None)


def test_reject_overprice_even_when_next_integer_profit_is_unreachable():
    # Four 25 mm parts worth two units each fit in one bar. Six units
    # cannot be a valid scale, even though exactly seven units is impossible.
    cp = build({"stocks": [{"code": "S", "length_mm": 100}],
                "parts": [{"code": "P", "length_mm": 25, "quantity": 4}]})
    with pytest.raises(ValueError, match="overflow"):
        stock_unit_proof.limits(cp, 6, lambda: None)


def test_bounded_search_rejects_partial_or_unavailable_candidates(monkeypatch):
    raw, bars = paired(71, 103, 0)
    cp = build(raw)
    assert band_fill.propose(cp, 0, lambda: False, {}) is None
    assert band_fill.propose(cp, monotonic() + 1, lambda: True, {}) is None
    raw["stocks"][0]["quantity"] = bars - 1
    assert band_fill.propose(build(raw), monotonic() + 1, lambda: False, {}) is None
    raw["stocks"][0]["quantity"] = bars
    raw["constraints"][0]["value"] = 1
    assert band_fill.propose(build(raw), monotonic() + 1, lambda: False, {}) is None
    raw["parts"][0]["material"] = "other"
    assert band_fill.propose(build(raw), monotonic() + 1, lambda: False, {}) is None
    monkeypatch.setattr(band_fill, "MAX_WORK", 2)
    stats = {}
    assert band_fill.propose(cp, monotonic() + 1, lambda: False, stats) is None
    assert stats["stop"] == "work_limit"


def test_small_assignment_oracle_bounds_every_accepted_scale():
    rng = Random(9801)
    accepted = suffixes = 0
    for _ in range(160):
        raw = {"stocks": [{"code": "S", "length_mm": 36}],
               "parts": [{"code": str(i), "quantity": rng.randrange(1, 3), "length_mm": rng.randrange(6, 25)}
                         for i in range(rng.randrange(1, 4))],
               "objectives": ["stock_count", "scrap_length", "reusable_remnant"],
               "rules": {"kerf_mm": rng.randrange(3), "min_remnant_mm": rng.randrange(18),
                         "head_trim_mm": rng.randrange(2), "tail_trim_mm": rng.randrange(2)}}
        key = oracle.solve(raw)["key"]
        cp = build(raw)
        for scale in range(1, 21):
            try:
                count, loss = stock_unit_proof.limits(cp, scale, lambda: None)
            except ValueError:
                continue
            accepted += 1
            assert count <= key[0]
            if count == key[0] and loss is not None:
                suffixes += 1
                assert key[1:] == (loss["scrap_length"], loss["reusable_remnant"])
    assert accepted and suffixes


def test_new_residual_rows_enable_further_absorption_on_the_original_budget():
    cp = build({"stocks": [{"code": "s", "length_mm": 20, "quantity": 7}],
                "parts": [{"code": str(i), "quantity": q, "length_mm": 10 - i}
                          for i, q in enumerate((4, 2, 2, 2, 4))], "objectives": ["stock_count", "distinct_patterns"]})
    seed = [(0, tuple(int(i in pair) for i in range(5)), q)
            for pair, q in zip([(0, 4), (1, 2), (0, 2), (1, 3), (3, 4)], (3, 1, 1, 1, 1))]
    before = deepcopy(seed)
    for limit in (96, 128, 200_000):
        stats = {}
        plan = exact_residual_exchange.refine_large(
            cp, seed, "distinct_patterns", Budget(monotonic() + 1, limit), lambda: False,
            parity_index=True, stats=stats, adaptive_moves=True, work_limited=True, weighted=True, repack=True)
        assert stats["work"] <= limit and seed == before
        if limit == 96:
            # Interruption before the first atomic exchange offers no replacement.
            assert plan is None and stats["absorption_stop"] == "work_limit"
            assert hub._evaluate(cp, seed)[2] == (7, 5)
            continue
        _, report, key = hub._evaluate(cp, plan)
        assert report["valid"] and key[0] == 7
        if limit == 200_000:
            assert stats["repack_passes"] >= 2 and stats["absorbed"] == 2 and key[1] == 3
        else:
            assert stats["absorption_stop"] == "work_limit" and key[1] == 4
