from copy import deepcopy

import pytest

from independent_cutting_oracle import case, solve
from optimization import certification, exact_engine, exact_p03, exact_t_sparse, hub
from optimization.canonical import ProblemIn, canonicalize
from optimization.solver_process import EXACT_P03_RESEARCH_MODE, EXACT_RESEARCH_ENV, exact_research_mode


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


def test_lattice_witness_against_independent_piece_oracle():
    checked = 0
    for index in range(0, 3072, 23):
        raw = {**case(index), "objectives": ["stock_count"]}
        cp = canonicalize(ProblemIn(**raw))
        expected = solve(raw)
        bound = certification._stock_lattice_lower(cp, lambda: None)
        if expected["key"] is not None:
            assert bound is not None and bound <= expected["values"]["stock_count"]
            witness = {"format": "stock-lattice/v1", "canonical_hash": cp["hash"], "value": bound}
            assert certification.check_certificate(cp, witness) == {"stock_count": bound}
            checked += 1
    assert checked >= 50


def lattice_case():
    return canonicalize(ProblemIn(
        stocks=[{"code": "SHORT", "length_mm": 100, "quantity": 1}, {"code": "LONG", "length_mm": 120}],
        parts=[{"code": "P", "length_mm": 20, "quantity": 14}],
        rules={"kerf_mm": 1}, objectives=["stock_count"],
    ))


def test_lattice_keeps_kerf_and_finite_stock_and_can_prove_incumbent():
    cp = lattice_case()
    initial = certification.initial_proof(cp)
    assert initial["certificates"][0]["bounds"]["stock_count"] == 3
    witness = {"format": "stock-lattice/v1", "canonical_hash": cp["hash"], "value": 3}
    assert certification.check_certificate(cp, witness) == {"stock_count": 3}
    cp = canonicalize(ProblemIn(stocks=[{"code": "S", "length_mm": 6000}],
                               parts=[{"code": f"P{length}", "length_mm": length, "quantity": 10}
                                      for length in (600, 1200, 1800, 2400)],
                               rules={"kerf_mm": 3.2}, objectives=["stock_count"]))
    initial = certification.initial_proof(cp)
    _, report, key = hub._evaluate(cp, exact_engine.construct(cp))
    assert report["valid"] and key == (12,)
    updated, proof = certification.stock_lattice_probe(cp, initial, key, None, lambda: False)
    assert updated["certificates"][-1]["value"] == 12
    assert proof["guarantee"] == "independent_global"
    assert proof["levels_proven"] == 1


@pytest.mark.parametrize("patch", [
    {"value": 4}, {"value": True}, {"canonical_hash": "0" * 64},
    {"format": "stock-lattice/v2"}, {"unexpected_field": 0},
])
def test_lattice_witness_rejects_wrong_value_hash_and_schema(patch):
    cp = lattice_case()
    witness = {"format": "stock-lattice/v1", "canonical_hash": cp["hash"], "value": 3, **patch}
    with pytest.raises(certification.Uncertified):
        certification.check_certificate(cp, witness)


@pytest.mark.parametrize("key", ["LINEAROPT_MANAGED_ROLE", "CLERK_SECRET_KEY", "CLERK_PUBLISHABLE_KEY"])
def test_research_mode_rejects_managed_or_live_identity(key, monkeypatch):
    monkeypatch.setenv(EXACT_RESEARCH_ENV, EXACT_P03_RESEARCH_MODE)
    monkeypatch.setenv(key, {"LINEAROPT_MANAGED_ROLE": "worker", "CLERK_SECRET_KEY": "sk_live_stub",
                            "CLERK_PUBLISHABLE_KEY": "pk_live_stub"}[key])
    assert exact_research_mode() is None


def test_opt_in_hub_proves_lattice_candidate_and_preserves_default(monkeypatch):
    cp = canonicalize(ProblemIn(stocks=[{"code": "S", "length_mm": 100}],
                               parts=[{"code": f"P{i}", "length_mm": 20, "quantity": 20} for i in range(30)],
                               rules={"kerf_mm": 1}, objectives=["stock_count"]))
    monkeypatch.delenv(EXACT_RESEARCH_ENV, raising=False)
    default = hub.run(cp, time_limit=2)
    assert "p03" not in default["strategy"]
    assert all(c["format"] != "stock-lattice/v1" for c in default["certification"]["certificates"])
    monkeypatch.setenv(EXACT_RESEARCH_ENV, EXACT_P03_RESEARCH_MODE)
    result = hub.run(cp, time_limit=2)
    assert result["attempts"] == []
    assert result["status"] == "GLOBAL_OPTIMAL"
    assert result["verification"]["objective_values"]["stock_count"] == 150
    assert certification.verify_result(cp, result)


def test_opt_in_retains_valid_incumbent_on_exact_child_failure(monkeypatch):
    monkeypatch.setenv(EXACT_RESEARCH_ENV, EXACT_P03_RESEARCH_MODE)
    cp = repeated_problem()
    result = hub.run(cp, time_limit=3, requested=["exact"], inject={"exact": "crash"})
    assert result["verification"]["valid"]
    assert result["best_solver"] == "constructive"
    assert result["attempts"][0]["outcome"] == "crashed"
    assert certification.verify_result(cp, result)
