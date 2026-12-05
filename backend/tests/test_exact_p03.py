from copy import deepcopy

from optimization import exact_engine, exact_p03, exact_t_sparse, hub
from optimization.canonical import ProblemIn, canonicalize


def repeated_problem(objectives=("stock_count",)):
    raw = {
        "stocks": [{"code": "S", "length_mm": 100, "quantity": 80},
                   {"code": "T", "length_mm": 110}],
        "parts": [{"code": f"P{i}", "length_mm": (41, 32, 23, 17)[i % 4], "quantity": 7}
                  for i in range(32)],
        "rules": {"kerf_mm": 1, "head_trim_mm": 2, "tail_trim_mm": 3, "min_remnant_mm": 8},
        "objectives": list(objectives),
    }
    return canonicalize(ProblemIn(**raw))


def test_structural_route_ignores_code_names_and_preserves_demand():
    cp = repeated_problem()
    route = exact_p03.classify(cp, 10)
    renamed = deepcopy(cp)
    for part in renamed["parts"]:
        part["code"] = "RENAME-" + part["code"]
    assert exact_p03.classify(renamed, 10) == route
    assert route["route"] == "compressed_master"
    assert route["signature"]["physical_classes"] == 4
    assert route["signature"]["pieces"] == 224
    assert exact_t_sparse.project(cp) is None  # Existing research admission remains in place.
    grouped, members = exact_t_sparse.project(cp, min_part_types=exact_p03.MIN_CODES)
    assert sorted(i for ids in members for i in ids) == list(range(32))
    assert sum(p["d"] for p in grouped["parts"]) == 224
    assert grouped["stocks"] == cp["stocks"]


def test_pattern_identity_and_short_budgets_keep_unified_policy():
    assert exact_p03.classify(repeated_problem(), .5)["reason"] == "short_budget"
    cp = repeated_problem(("stock_count", "distinct_patterns"))
    assert exact_p03.classify(cp, 10)["reason"] == "pattern_identity_sensitive"
    assert exact_t_sparse.project(cp, min_part_types=exact_p03.MIN_CODES) is None


def test_native_grouped_master_improves_decreasing_fit_and_lifts_exact_codes():
    parts = [{"code": f"P{series}-{length}", "length_mm": length, "quantity": quantity}
             for series in range(8) for length, quantity in ((51, 20), (27, 20), (26, 20), (23, 40))]
    cp = canonicalize(ProblemIn(stocks=[{"code": "S", "length_mm": 100}], parts=parts,
                               objectives=["stock_count"]))
    incumbent = exact_engine.construct(cp)
    _, _, before = hub._evaluate(cp, incumbent)
    plan, stats = exact_p03.improve(cp, incumbent, 10)
    assert stats["outcome"] == "lifted"
    assert stats["model"]["warm_start"]
    _, verified, after = hub._evaluate(cp, plan)
    assert verified["valid"] and after == (240,) and before > after


def test_invalid_grouped_plan_never_reaches_the_publisher(monkeypatch):
    cp = repeated_problem()
    monkeypatch.setattr(exact_p03.adapter_highs, "solve", lambda *args, **kwargs: {
        "status": "optimal", "plan": [(0, (1, 0, 0, 0), 1)],
    })
    plan, stats = exact_p03.improve(cp, None, 10)
    assert plan is None and stats["outcome"] == "invalid_grouped_candidate"
