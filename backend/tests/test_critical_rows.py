"""Proof-carrying packing regressions generated independently of the private orders."""

from collections import Counter
from copy import deepcopy
from decimal import Decimal
from itertools import combinations_with_replacement, pairwise
from random import Random
from time import monotonic

import pytest

from optimization import (
    certification,
    critical_rows,
    divisor_fill,
    hub,
    sparse_plan,
    stock_unit_proof,
)
from optimization.canonical import ProblemIn, canonicalize
from optimization.exact_k_budget import Budget, Stop


def canonical(raw):
    return canonicalize(ProblemIn(**raw))


def planted(scale, seed, size=640, tight=0.15, spread=0.04, scarce=False, quota=None, multiplier=1):
    """Choose legal rows of known price, then discard their assignments.

    A high residue on one item makes some rows depend on scarce short partners.
    The planted bar count is a lower bound as well as a known feasible count.
    """
    rng = Random(seed)
    step = 50000
    cap = (scale + 1) * step
    parts = []
    bars = 0
    while len(parts) <= size - 10:
        n = rng.randint(2, min(7, scale, quota or 7))
        points = [0] + sorted(rng.sample(range(1, scale), n - 1)) + [scale]
        units = [y - x for x, y in pairwise(points)]
        rng.shuffle(units)
        qty = multiplier * rng.randint(1, 7)
        if rng.random() < tight:
            extra = [rng.randrange(1, 60) for _ in units]
            extra[0] = step - sum(extra) - rng.randrange(0, 5 if scarce else 200)
        else:
            extra = [rng.randint(50, int(step * min(spread, 0.96 / n))) for _ in units]
        assert 0 < min(extra) and sum(extra) <= step
        bars += qty
        for u, padding in zip(units, extra):
            w = step * u + padding
            parts.append({"code": f"P{len(parts)}", "length_mm": Decimal(w - 300) / 100, "quantity": qty})
    rng.shuffle(parts)
    raw = {
        "stocks": [{"code": "S", "length_mm": Decimal(cap + 1000) / 100, "quantity": bars}],
        "rules": {"kerf_mm": 3, "head_trim_mm": 2, "tail_trim_mm": 5, "min_remnant_mm": step // 100},
        "parts": parts,
    }
    if quota:
        raw["constraints"] = [{"type": "max_pieces_per_pattern", "value": quota}]
    return canonical(raw), bars


def assert_optimum(cp, bars):
    goal = divisor_fill.target(cp)
    assert goal and goal.bars == bars
    plan = divisor_fill.propose(cp, goal, monotonic() + 6)
    assert plan is not None
    packet = {
        "status": "feasible",
        "levels_proven": 0,
        "plan": sparse_plan.payload(cp, plan.rows),
        "model": {"method": "divisor_recovery", "patterns": len(plan.rows)},
    }
    flags, candidate, _ = hub.inspect_evidence(cp, "highs", packet)
    assert flags["verified"] and candidate["key"][0] == bars
    _, proof = certification.stock_units_probe(
        cp,
        certification.initial_proof(cp),
        candidate["key"],
        goal.scale,
        monotonic() + 2,
        lambda: False,
        kind=stock_unit_proof.DIVISOR_COUNT,
    )
    assert proof and proof["levels_proven"] == 2
    assert certification.evaluate_certificates(cp, proof["certificates"], candidate["key"])["levels_proven"] == 2
    return plan


@pytest.mark.parametrize("scale", [5, 7, 9, 11, 13, 17, 19, 23, 29, 31, 37, 41, 53, 64])
@pytest.mark.parametrize("seed", [27, 28])
def test_known_optimum_after_order_and_lot_shuffle(scale, seed):
    assert_optimum(*planted(scale, seed))


@pytest.mark.parametrize("case", range(40))
def test_known_optimum_with_varying_distributions_quotas_and_multiplicities(case):
    rng = Random(127991 + case)
    scale = rng.choice(
        [6, 8, 10, 12, 14, 15, 16, 18, 20, 21, 22, 24, 26, 28, 30, 32, 34, 38, 42, 46, 51, 54, 59, 63]
    )
    quota = rng.choice([None, None, None, 7, 8, 12])
    size = rng.choice([400, 900, 1700, 2000])
    cp, bars = planted(
        scale,
        case + 62625,
        size,
        rng.uniform(0.05, 0.32),
        rng.uniform(0.015, 0.09),
        bool(case % 2),
        quota,
        rng.choice([1, 1, 3]),
    )
    plan = assert_optimum(cp, bars)
    if quota:
        assert all(sum(n for _, n in row) <= quota for _, row, _ in plan.rows)


def test_reserved_rows_do_not_mutate_demand_or_relax_quota_and_budget():
    cp, bars = planted(17, 27)
    goal = divisor_fill.target(cp)
    d = [p["d"] for p in cp["parts"]]
    before = deepcopy(cp)
    cap = cp["stocks"][0]["C"]

    def splits(quota, steps):
        return list(critical_rows.splits(cp["parts"], cap, goal, quota, d, Budget(monotonic() + 3, steps)))

    with pytest.raises(Stop, match="work_limit"):
        splits(24, 1)
    assert not splits(1, 600000)
    splits_found = splits(24, 600000)
    assert splits_found
    for rest, remaining, fixed in splits_found:
        assert 0 < rest.bars < bars and rest.bars + sum(fixed.values()) == bars
        rebuilt = remaining.copy()
        for pairs, repeat in fixed.items():
            assert sum(cp["parts"][i]["w"] * n for i, n in pairs) <= cap
            for i, n in pairs:
                rebuilt[i] += n * repeat
        assert rebuilt == d
    assert cp == before and d == [p["d"] for p in cp["parts"]]
    assert assert_optimum(cp, bars) == assert_optimum(cp, bars)


def test_short_bar_must_release_a_partner_and_receipt_requires_the_fixed_count():
    # Withdrawing the 7 mm item for reuse would strand the 8 mm item and
    # the 2 mm item on a single bar. The 7 and 2 must share instead.
    cp = canonical(
        {
            "parts": [{"code": str(i), "length_mm": i, "quantity": 1} for i in (2, 7, 8)],
            "stocks": [{"code": "S", "length_mm": 10}],
            "rules": {"kerf_mm": 1, "min_remnant_mm": 1},
            "objectives": ["stock_count", "scrap_length", "reusable_remnant"],
        }
    )
    goal = divisor_fill.Target(0, 5, 2, 1)
    plan = divisor_fill.propose(cp, goal, monotonic() + 3)
    _, report, key = hub._evaluate(cp, plan)
    assert report["valid"] and key == (2, 200, -100)
    _, proof = certification.stock_units_probe(
        cp,
        certification.initial_proof(cp),
        key,
        5,
        monotonic() + 2,
        lambda: False,
        kind=stock_unit_proof.DIVISOR_COUNT,
    )
    assert proof["levels_proven"] == 3
    receipt = proof["certificates"][2]
    assert receipt["format"] == stock_unit_proof.DIVISOR_COMPETITION
    for change in (
        {"format": stock_unit_proof.DIVISOR_REMAINDER},
        {"value": 201},
        {"scale": True},
        {"canonical_hash": "stale"},
        {"prefix": [3]},
        {"unverified": True},
    ):
        with pytest.raises(certification.Uncertified):
            certification.check_certificate(cp, {**receipt, **change})
    with pytest.raises(certification.Uncertified):
        certification.evaluate_certificates(cp, [receipt], key)
    with pytest.raises(certification.ValidationInterrupted):
        certification.check_certificate(cp, receipt, is_cancelled=lambda: True)


def all_loads(lengths, kerf):
    """Enumerate exact physical assignments without using solver patterns or prices."""
    plans = set()

    def place(pos, loads):
        if pos == len(lengths):
            plans.add(tuple(sorted(loads)))
            return
        w = lengths[pos]
        place(pos + 1, loads + [w])
        for j, n in enumerate(loads):
            if n + w + kerf <= 10:
                place(pos + 1, loads[:j] + [n + w + kerf] + loads[j + 1 :])

    place(0, [])
    return plans


def true_key(loads, kerf, threshold, total):
    reuse = sum(10 - w - kerf for w in loads if threshold > 0 and 10 - w - kerf >= threshold)
    return len(loads), 100 * (10 * len(loads) - total - reuse), -100 * reuse


def test_replayed_bounds_never_exceed_exhaustive_small_optima():
    checked = stronger = 0
    for num in range(1, 5):
        for pieces in combinations_with_replacement(range(1, 11), num):
            for kerf in (0, 1):
                plans = all_loads(pieces, kerf)
                for threshold in (0, 1, 2, 4, 6):
                    cp = canonical(
                        {
                            "parts": [
                                {"code": str(k), "length_mm": k, "quantity": n} for k, n in Counter(pieces).items()
                            ],
                            "stocks": [{"code": "S", "length_mm": 10}],
                            "rules": {"kerf_mm": kerf, "min_remnant_mm": threshold},
                            "objectives": ["stock_count", "scrap_length", "reusable_remnant"],
                        }
                    )
                    optimum = min(true_key(loads, kerf, threshold, sum(pieces)) for loads in plans)
                    for q in range(1, 13):
                        checked += 1
                        try:
                            count, fixed = stock_unit_proof.limits(
                                cp, q, lambda: None, kind=stock_unit_proof.DIVISOR_COUNT
                            )
                        except ValueError as exc:
                            assert str(exc) == "empty_stock_units"
                            continue
                        assert count <= optimum[0]
                        if count != optimum[0]:
                            continue
                        if fixed is not None:
                            assert (fixed["scrap_length"], fixed["reusable_remnant"]) == optimum[1:]
                            continue
                        _, prior = stock_unit_proof.limits(
                            cp, q, lambda: None, kind=stock_unit_proof.DIVISOR_COUNT, remainder=True
                        )
                        if prior is not None:
                            _, new = stock_unit_proof.limits(
                                cp,
                                q,
                                lambda: None,
                                kind=stock_unit_proof.DIVISOR_COUNT,
                                remainder=True,
                                competition=True,
                            )
                            assert prior["scrap_length"] <= new["scrap_length"] <= optimum[1]
                            assert prior["reusable_remnant"] <= new["reusable_remnant"] <= optimum[2]
                            stronger += new["scrap_length"] > prior["scrap_length"]
    assert checked == 120000 and stronger > 0
