"""Order-wide recovery, finite remnant bounds and negative receipt tests."""

from collections import Counter
from copy import deepcopy
from decimal import Decimal
from random import Random
from time import monotonic

import independent_cutting_oracle as oracle
import pytest

from optimization import (
    certification,
    critical_rows,
    divisor_fill,
    hub,
    stock_unit_proof,
)
from optimization.canonical import ProblemIn, canonicalize
from optimization.exact_k_budget import Budget, Stop


def coupled_order(copies, quota=None):
    # At scale 11 the large residue on price 4 attracts the cheapest 3+4.
    # Spending those copies strands two price-8 lots. Taking the short
    # price-7 partner instead keeps both price-3 lots available.
    lots = [
        (49200, 1),
        (70500, 1),
        (70900, 1),
        (30100, 1),
        (30900, 1),
        (40100, 1),
        (81000, 2),
        (11300, 2),
        (21300, 2),
        (51300, 1),
    ]
    return {
        "parts": [
            {"code": str(i), "length_mm": Decimal(w - 100) / 100, "quantity": n * copies}
            for i, (w, n) in enumerate(lots)
        ],
        "stocks": [{"code": "S", "length_mm": 1199, "quantity": 5 * copies}],
        "rules": {"kerf_mm": 1, "min_remnant_mm": 150},
        "constraints": [] if quota is None else [{"type": "max_pieces_per_pattern", "value": quota}],
    }


def certify(cp, goal, plan):
    _, report, key = hub._evaluate(cp, plan)
    assert report["valid"] and key[0] == goal.bars
    _, proof = certification.stock_units_probe(
        cp,
        certification.initial_proof(cp),
        key,
        goal.scale,
        monotonic() + 2,
        lambda: False,
        kind=stock_unit_proof.DIVISOR_COUNT,
    )
    assert proof and proof["levels_proven"] == len(cp["objectives"])
    result = certification.evaluate_certificates(cp, proof["certificates"], key)
    assert result["levels_proven"] == len(cp["objectives"])
    return key, proof["certificates"]


@pytest.mark.parametrize("copies", [1, 2, 37, 17000])
def test_break_a_locally_valid_assignment_to_keep_the_whole_order_feasible(copies):
    raw = coupled_order(copies)
    cp = canonicalize(ProblemIn(**raw))
    before = deepcopy(cp)
    goal = divisor_fill.target(cp)
    assert goal == divisor_fill.Target(0, 11, 5 * copies, 0)
    d = [p["d"] for p in cp["parts"]]
    b = Budget(monotonic() + 3, 600000)
    rest, remaining, fixed = next(critical_rows.splits(cp["parts"], 120000, goal, 24, d, b))
    assert fixed and divisor_fill._attempt(cp, rest, 24, remaining, fixed, b) is None
    joint = divisor_fill._coordinated(cp, goal, 24, d, Counter(), b)
    plan = divisor_fill.propose(cp, goal, monotonic() + 3)
    assert joint is not None and plan == joint and cp == before
    assert len(plan.rows) <= 10
    certify(cp, goal, plan)
    raw["parts"].reverse()
    assert divisor_fill.propose(canonicalize(ProblemIn(**raw)), goal, monotonic() + 3) == plan


def test_joint_search_respects_hard_limits_and_abstains_on_incomplete_rows():
    cp = canonicalize(ProblemIn(**coupled_order(1, quota=2)))
    goal = divisor_fill.target(cp)
    assert divisor_fill.propose(cp, goal, monotonic() + 3) is None
    d = [p["d"] for p in cp["parts"]]
    with pytest.raises(Stop, match="work_limit"):
        divisor_fill._coordinated(cp, goal, 2, d, Counter(), Budget(monotonic() + 3, 1))
    # Even when every individual slot fits at its minimum, there may be
    # too few short pieces for repeated slots of the same shape.
    pieces = [{"w": 70}, {"w": 20}, {"w": 15}]
    shape = (1, 2)
    assert (
        critical_rows.assign(
            pieces, [[0], [1, 2]], [1, 1, 1], [(shape, 1)], {shape: 0}, 100, Budget(monotonic() + 3, 100)
        )
        is None
    )


def short_bars(q):
    cap = 1000 * (q + 1)
    # One missing unit leaves too little reusable material. Two bars each
    # missing two units can yield 29 and 28.49 mm. The cheapest copy is unique.
    lots = [(cap - 900, 2), (cap - 1900, 1), (1100, 1), (cap - 2900, 1), (cap - 2849, 1)]
    return {
        "parts": [{"code": str(i), "length_mm": Decimal(w) / 100, "quantity": n} for i, (w, n) in enumerate(lots)],
        "stocks": [{"code": "S", "length_mm": Decimal(cap) / 100}],
        "rules": {"kerf_mm": 0, "min_remnant_mm": 21},
        "objectives": ["stock_count", "scrap_length", "reusable_remnant"],
    }


@pytest.mark.parametrize("q", [6, 7, 11, 17, 23, 24, 25, 29, 31, 41, 53, 64])
def test_multiple_deficits_use_each_cheap_copy_once(q):
    raw = short_bars(q)
    cp = canonicalize(ProblemIn(**raw))
    goal = divisor_fill.Target(0, q, 5, 4)
    key, receipts = certify(cp, goal, divisor_fill.propose(cp, goal, monotonic() + 3))
    assert key == oracle.solve(raw)["key"] == (5, 2600, -5749)
    for r in receipts[-2:]:
        assert r["format"] == stock_unit_proof.DIVISOR_REMNANTS
        for change in (
            {"value": r["value"] + 1},
            {"prefix": [6]},
            {"scale": True},
            {"canonical_hash": "stale"},
            {"format": stock_unit_proof.DIVISOR_REMAINDER},
            {"unexpected": 1},
        ):
            with pytest.raises(certification.Uncertified):
                certification.check_certificate(cp, {**r, **change})
        with pytest.raises(certification.Uncertified):
            certification.evaluate_certificates(cp, [r], key)
        with pytest.raises(certification.ValidationInterrupted):
            certification.check_certificate(cp, r, is_cancelled=lambda: True)


def test_incomplete_remnant_search_never_accepts_a_proof(monkeypatch):
    cp = canonicalize(ProblemIn(**short_bars(29)))
    goal = divisor_fill.Target(0, 29, 5, 4)
    _, receipts = certify(cp, goal, divisor_fill.propose(cp, goal, monotonic() + 3))
    monkeypatch.setattr(stock_unit_proof, "MAX_REPLAY_STEPS", 1)
    with pytest.raises(certification.Uncertified):
        certification.check_certificate(cp, receipts[-1])


def test_no_overclaim_against_independent_physical_assignment_oracle():
    def bounds(cp, q, value):
        return stock_unit_proof.limits(
            cp,
            q,
            lambda: None,
            kind=stock_unit_proof.DIVISOR_COUNT,
            remainder=True,
            claim=("scrap_length", value),
        )

    rng = Random(14175)
    checked = confirmed = 0
    for _ in range(240):
        raw = {
            "parts": [
                {"code": str(i), "length_mm": rng.randint(1, 29), "quantity": rng.randint(1, 2)}
                for i in range(rng.randint(1, 3))
            ],
            "stocks": [{"code": "S", "length_mm": 39}],
            "rules": {
                "kerf_mm": rng.choice([0, 0.01, 1, 2]),
                "head_trim_mm": rng.randrange(2),
                "tail_trim_mm": rng.randrange(2),
                "min_remnant_mm": rng.randint(1, 20),
            },
            "constraints": [{"type": "max_pieces_per_pattern", "value": rng.randint(1, 5)}],
            "objectives": ["stock_count", "scrap_length", "reusable_remnant"],
        }
        cp = canonicalize(ProblemIn(**raw))
        key = oracle.solve(raw)["key"]
        for q in (3, 5, 8, 11, 17, 23, 25, 29, 31, 41, 53, 64):
            try:
                bars, valid = bounds(cp, q, key[1])
            except ValueError as exc:
                assert str(exc) == "empty_stock_units"
                continue
            if bars != key[0]:
                continue
            checked += 1
            confirmed += valid is not None
            assert bounds(cp, q, key[1] + 1)[1] is None
    assert checked > 500 and confirmed > 100
