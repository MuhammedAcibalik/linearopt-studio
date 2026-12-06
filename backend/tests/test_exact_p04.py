"""Independent proof and resource routing contracts for opt-in P04."""
import time

import pytest

from optimization import certification, exact_p04, hub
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
    proof = exact_p04.incumbent_proof(cp, initial, key, {}, None, time.monotonic() + 1, lambda: False)
    assert proof["levels_proven"] == 2
    assert proof["guarantee"] == "independent_global"
    assessment = certification.evaluate_certificates(cp, proof["certificates"], key)
    assert assessment["levels_proven"] == 2
    assert exact_p04.incumbent_proof(cp, initial, (4, 24000), {}, None, time.monotonic() + 1,
                                    lambda: False)["levels_proven"] == 0


def test_partial_proof_and_cancel_do_not_authorize_terminal():
    cp = cutting_problem(("stock_count", "distinct_patterns", "reusable_remnant"), min_remnant_mm=10)
    proof = certification.initial_proof(cp)
    partial = exact_p04.incumbent_proof(cp, proof, (2, 1, -4000), {}, None,
                                        time.monotonic() + 1, lambda: False)
    assert partial["levels_proven"] < 3
    assert exact_p04.incumbent_proof(cp, proof, (2, 1, -4000), {}, None, time.monotonic() + 1,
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
