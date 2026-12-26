"""Count-first, high-multiplicity plans and stalled restricted masters."""
from copy import deepcopy
from decimal import Decimal
from random import Random
from time import monotonic

import pytest

from optimization import (
    adapter_cg,
    certification,
    exact_engine,
    hub,
    sparse_plan,
    verifier,
)
from optimization import exact_balanced_fill as fill
from optimization.canonical import ProblemIn, canonicalize


def lots(size, groups, patterns, *, seed, kerf=250, slack=0, materials=1):
    """Plant disjoint partitions, then remove the ordering information.

    All widths are greater than C/(size+1). This gives an oracle for
    minimum count independent of the constructor and of column generation.
    """
    rng = Random(seed)
    mean = rng.randrange(90000, 130000)
    stocks, parts = [], []
    bars = 0
    for m in range(materials):
        material = f"m{m}"
        q = rng.sample(range(30, 300), groups)
        quantity = patterns * sum(q)
        bars += quantity
        stocks.append({"code": f"s{m}", "material": material, "quantity": quantity,
                           "length_mm": Decimal(size * mean + slack + 800 + kerf) / 100})
        for demand in q:
            for _ in range(patterns):
                # Vary both halves independently while maintaining the sum.
                while True:
                    deviations = [rng.randrange(-mean // 10, mean // 10) for _ in range(size - 1)]
                    if abs(sum(deviations)) <= mean // 10:
                        break
                deviations.append(-sum(deviations))
                for delta in deviations:
                    parts.append({"code": str(rng.getrandbits(64)), "material": material, "quantity": demand,
                                      "length_mm": Decimal(mean + delta - kerf) / 100})
    rng.shuffle(parts)
    return {"stocks": stocks, "parts": parts, "rules": {"kerf_mm": Decimal(kerf) / 100, "head_trim_mm": 3,
                "tail_trim_mm": 5, "min_remnant_mm": 1}, "objectives": ["stock_count", "scrap_length"]}, bars


def build(raw):
    return canonicalize(ProblemIn(**raw))


def propose(cp, **kwargs):
    return fill.complementary(cp, kwargs.get("end", monotonic() + 2),
                              kwargs.get("cancel", lambda: False), kwargs.get("stats", {}))


@pytest.mark.parametrize("size", [2, 3, 4, 5, 6])
@pytest.mark.parametrize("kerf,slack", [(0, 0), (250, 0), (350, 102), (250, 250), (125, 600)])
def test_partition_is_independent_of_final_cut_and_original_code_order(size, kerf, slack):
    raw, optimum = lots(size, 4, 3, seed=17 * size + slack, kerf=kerf, slack=slack, materials=2)
    cp = build(raw)
    before = deepcopy(cp)
    ss = {s["material"]: s for s in cp["stocks"]}
    assert all(p["w"] * (size + 1) > ss[p["material"]]["C"] for p in cp["parts"])
    plan = propose(cp)
    pub, report, key = hub._evaluate(cp, plan)
    assert report["valid"] and key[0] == optimum and cp == before
    assert all(p["metrics"]["n"] == size for p in pub["patterns"])
    assert sum(p["repetitions"] for p in pub["patterns"]) == optimum
    assert all(p["metrics"]["leftover"] == slack for p in pub["patterns"])
    raw["parts"].reverse()
    assert propose(build(raw)) == plan


def test_unmatched_and_repeated_widths_preserve_each_original_code():
    raw = {"stocks": [{"code": "s", "length_mm": 100}],
               "parts": [{"code": str(i), "quantity": q, "length_mm": l}
                      for i, (l, q) in enumerate([(57, 10), (43, 4), (43, 6), (25, 23), (12, 11)])],
               "constraints": [{"type": "max_pieces_per_pattern", "value": 3}]}
    cp = build(raw)
    stats = {}
    pub, report, _ = hub._evaluate(cp, propose(cp, stats=stats))
    assert report["valid"] and stats["residual_codes"] == len(raw["parts"])
    assert all(p["metrics"]["n"] <= 3 for p in pub["patterns"])
    assert any(max(p["counts"].values()) > 1 for p in pub["patterns"])
    pub["patterns"][0]["repetitions"] += 1
    assert not verifier.verify_plan(cp, pub)["valid"]


def test_no_trust_in_a_partial_assignment_or_disallowed_stock(monkeypatch):
    raw, _ = lots(4, 8, 4, seed=771)
    cp = build(raw)
    assert propose(cp, end=0) is None
    assert propose(cp, cancel=lambda: True) is None
    raw["stocks"][0]["quantity"] -= 1
    assert propose(build(raw)) is None
    raw["stocks"][0]["quantity"] += 1
    raw["constraints"] = [{"type": "max_pieces_per_pattern", "value": 3}]
    assert propose(build(raw)) is None
    raw["constraints"] = []
    raw["parts"][0]["material"] = "missing"
    assert propose(build(raw)) is None
    monkeypatch.setattr(fill, "MAX_WORK", 1)
    stats = {}
    assert propose(cp, stats=stats) is None and stats["stop"] == "work_limit"


def test_wide_repeated_groups_and_partial_cut_reach_cardinality_floor():
    raw, floor = lots(4, 21, 14, seed=97, kerf=321, slack=90)
    cp = build(raw)
    stats = {}
    plan = propose(cp, stats=stats)
    _, report, key = hub._evaluate(cp, plan)
    assert report["valid"] and key[0] == floor
    assert len(plan.rows) == 21 * 14 and stats["covered"] == 21
    assert stats["work"] < fill.MAX_WORK and stats["residual_codes"] == 0


def test_admission_falls_back_to_mixed_demand_and_respects_piece_limits():
    rng = Random(525)
    for _ in range(60):
        raw = {"stocks": [{"code": "s", "length_mm": 100}],
                   "parts": [{"code": str(i), "quantity": rng.randrange(1, 15), "length_mm": rng.randrange(1, 101)}
                          for i in range(rng.randrange(1, 70))],
                   "constraints": [{"type": "max_pieces_per_pattern", "value": rng.randrange(1, 10)}]}
        cp = build(raw)
        assert hub._evaluate(cp, propose(cp))[1]["valid"]


def test_stalled_pricing_adds_only_feasible_improving_columns(monkeypatch):
    raw, floor = lots(4, 12, 7, seed=34, slack=250)
    raw["stocks"][0]["quantity"] = None
    cp = build(raw)
    # Exercise the native LP and the real knapsack under an early node stop.
    price = adapter_cg._price

    def interrupted(*args, **kwargs):
        return price(*args, **kwargs, node_limit=1)

    monkeypatch.setattr(adapter_cg, "_price", interrupted)
    stats = {"lp_solves": 0}
    _, _, obj, cols = adapter_cg._cg(cp, "stock_count", monotonic() + 5, stats)
    assert stats["inexact_prices"] and stats["recovery_columns"] > 0 and stats["lp_solves"] > 1
    assert len(cols) == len(set(cols)) and obj >= floor - 1e-7
    for j, counts in cols:
        assert sum(p["w"] * n for p, n in zip(cp["parts"], counts)) <= cp["stocks"][j]["C"]
        assert all(0 <= n <= p["d"] for p, n in zip(cp["parts"], counts))
    assert not list(adapter_cg._recover_pricing(cp, [0] * len(cp["parts"]), set(), monotonic() + 1))


def test_hub_keeps_verified_plan_and_certifies_only_an_independent_prefix():
    raw, floor = lots(4, 8, 9, seed=150, kerf=200, slack=200)
    raw["stocks"][0]["quantity"] = None
    cp = build(raw)
    seed = exact_engine.construct(cp)
    assert hub._evaluate(cp, seed)[2][0] > floor
    result = hub.run(cp, time_limit=5, requested=["exact"])
    assert result["strategy"]["complementary"]["accepted"]
    assert result["kpis"]["stock_count"] == result["certification"]["primary_lower"] == floor
    assert result["certification"]["levels_proven"] >= 1
    assert certification.verify_result(cp, result)
    changed = deepcopy(result)
    changed["plan"]["patterns"][0]["repetitions"] += 1
    assert not verifier.verify_plan(cp, changed["plan"])["valid"]


def test_unavailable_or_worse_repack_cannot_replace_a_verified_seed(monkeypatch):
    raw, _ = lots(4, 6, 11, seed=42, slack=250)
    raw["stocks"][0]["quantity"] = None
    cp = build(raw)
    seed = exact_engine.construct(cp)
    original = hub._evaluate(cp, seed)[2]
    singles = [(0, ((i, 1),), p["d"]) for i, p in enumerate(cp["parts"])]
    worse = sparse_plan.decode(cp, sparse_plan.payload(cp, singles))
    monkeypatch.setattr(fill, "complementary", lambda *args: worse)
    result = hub.run(cp, time_limit=1, requested=["exact"])
    assert result["kpis"]["stock_count"] <= original[0] and certification.verify_result(cp, result)
