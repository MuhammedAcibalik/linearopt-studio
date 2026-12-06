"""Independent proof and resource routing contracts for opt-in P04."""
import time
from types import SimpleNamespace

import pytest

from optimization import adapter_cpsat, certification, exact_p04, hub
from optimization.sparse_plan import SparsePlan, decode, payload
from optimization.canonical import ProblemIn, canonicalize
from optimization.solver_process import EXACT_P04_RESEARCH_MODE, EXACT_RESEARCH_ENV, exact_research_mode


def cutting_problem(objectives=("stock_count", "scrap_length"), **rules):
    return canonicalize(ProblemIn(
        stocks=[{"code": "ST", "length_mm": 100}],
        parts=[{"code": "A", "length_mm": 40, "quantity": 4}],
        objectives=list(objectives), rules=rules,
    ))


def test_incumbent_proof_uses_conditional_purchase_only_after_stock_count():
    cp = cutting_problem()
    initial = certification.initial_proof(cp)
    _, physical, key = hub._evaluate(cp, [(0, (2,), 2)])
    assert physical["valid"] and key == (2, 4000)
    proof = exact_p04.incumbent_proof(cp, initial, key, {"cg": {"stock_count": [.5]}}, None,
                                      time.monotonic() + 1, lambda: False)
    assert proof["levels_proven"] == 2
    assert proof["guarantee"] == "independent_global"
    assessment = certification.evaluate_certificates(cp, proof["certificates"], key)
    assert assessment["levels_proven"] == 2
    assert exact_p04.incumbent_proof(cp, initial, (4, 24000), {}, None, time.monotonic() + 1,
                                    lambda: False)["levels_proven"] == 0


def test_partial_proof_and_cancel_do_not_authorize_terminal():
    cp = canonicalize(ProblemIn(stocks=[{"code": "S", "length_mm": 100}],
                                parts=[{"code": code, "length_mm": 40, "quantity": 2} for code in ("A", "B")],
                                rules={"min_remnant_mm": 10},
                                objectives=["stock_count", "distinct_patterns", "reusable_remnant"]))
    _, valid, key = hub._evaluate(cp, [(0, (2, 0), 1), (0, (0, 2), 1)])
    assert valid["valid"]
    proof = certification.initial_proof(cp)
    partial = exact_p04.incumbent_proof(cp, proof, key, {}, None,
                                        time.monotonic() + 1, lambda: False)
    assert partial["levels_proven"] < 3
    assert exact_p04.incumbent_proof(cp, proof, key, {}, None, time.monotonic() + 1,
                                    lambda: True) is None


def test_p04_honors_explicit_solver_selection_and_independent_result(monkeypatch):
    monkeypatch.setenv(EXACT_RESEARCH_ENV, EXACT_P04_RESEARCH_MODE)
    cp = cutting_problem()
    result = hub.run(cp, requested=["highs"], time_limit=3)
    assert {a["solver"] for a in result["attempts"]} == {"highs", "exact"}
    assert result["status"] == "GLOBAL_OPTIMAL"
    assert certification.verify_result(cp, result)


@pytest.mark.parametrize(("field", "value"), [
    ("LINEAROPT_MANAGED_ROLE", "worker"),
    ("CLERK_SECRET_KEY", "sk_live_example"),
    ("CLERK_PUBLISHABLE_KEY", "pk_live_example"),
])
def test_p04_operator_flag_remains_blocked_for_managed_or_live(field, value, monkeypatch):
    monkeypatch.setenv(EXACT_RESEARCH_ENV, EXACT_P04_RESEARCH_MODE)
    monkeypatch.setenv(field, value)
    assert exact_research_mode() is None


def test_routing_omits_only_adapters_over_a_proven_model_limit():
    raw = dict(stocks=[{"code": "S", "length_mm": 100}],
               parts=[{"code": f"P{i}", "length_mm": 20, "quantity": 10} for i in range(650)],
               objectives=["stock_count"])
    now = time.monotonic()
    capacity = SimpleNamespace(cpu_units=4000, memory_bytes=9 * 1024**3)
    active = ["ortools", "highs", "cg", "exact"]
    cp = canonicalize(ProblemIn(**raw))
    decision = exact_p04.route(cp, active, {"stock_count": 1300}, 30, now + 1, capacity)
    assert decision["omitted"] == {"ortools": "bar_index_limit", "highs": "complete_pattern_limit"}
    assert decision["exact_fallback"] == "work_bounded"
    cp = canonicalize(ProblemIn(**raw, constraints=[{"type": "max_pieces_per_pattern", "value": 1}]))
    decision = exact_p04.route(cp, active, None, 30, now + 1, capacity)
    assert decision["omitted"] == {"ortools": "bar_index_limit"}
    assert decision["exact_fallback"] == "unified"


def test_unit_cost_seed_preserves_every_code_and_finite_lot():
    cp = canonicalize(ProblemIn(
        stocks=[{"code": f"L{i}", "length_mm": 100 + i, "quantity": 1, "unit_cost": 1 + i}
                for i in range(32)],
        parts=[{"code": code, "length_mm": 40, "quantity": 6} for code in ("A", "B")],
        objectives=["material_cost", "stock_count", "distinct_patterns"],
    ))
    plan = exact_p04.first_purchase_candidate(cp, time.monotonic() + 1)
    assert isinstance(plan, SparsePlan)
    published, physical, key = hub._evaluate(cp, plan)
    assert physical["valid"] and key[1] == 6
    assert {p["stock"] for p in published["patterns"]} == {f"L{i}" for i in range(6)}


def test_cpsat_rejects_an_oversized_model_before_sparse_expansion(monkeypatch):
    cp = canonicalize(ProblemIn(
        stocks=[{"code": "S", "length_mm": 100}],
        parts=[{"code": "A", "length_mm": 90, "quantity": 801}], objectives=["stock_count"],
    ))
    plan = decode(cp, payload(cp, [(0, ((0, 1),), 801)]))
    assert adapter_cpsat._bar_bounds(cp, plan) == adapter_cpsat._bar_bounds(cp, plan.dense()) == [801]

    def fail_conversion(_):
        pytest.fail("known incompatible CP-SAT model expanded its seed")

    monkeypatch.setattr(SparsePlan, "dense", fail_conversion)
    assert adapter_cpsat.solve(cp, 1, plan)["status"] == "incompatible"
