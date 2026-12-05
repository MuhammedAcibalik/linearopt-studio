from copy import deepcopy

from optimization import exact_p03, exact_t_sparse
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
