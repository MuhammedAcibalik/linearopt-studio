"""R research activation, admission, sparse output and conservative retention."""
from fractions import Fraction
from time import monotonic

import pytest

from optimization import exact_k_hub_adapter as adapter, exact_k_runtime as runtime
from optimization import exact_k_sparse_master as master, exact_q_refinement as q
from optimization import exact_r_policy as routing, exact_plan_guard as guard
from optimization.canonical import ProblemIn, canonicalize
from optimization.exact_k_budget import Budget
from optimization.exact_portfolio import Ledger
from optimization.solver_process import EXACT_RESEARCH_ENV, EXACT_R_RESEARCH_MODE, exact_research_mode


def problem(objectives=("total_stock_length", "stock_count"), max_pieces=None):
    return canonicalize(ProblemIn(
        stocks=[{"code": "A100", "length_mm": 100, "unit_cost": 4}],
        parts=[{"code": "P50", "length_mm": 50, "quantity": 3},
               {"code": "P25", "length_mm": 25, "quantity": 3}],
        objectives=list(objectives),
        constraints=[] if max_pieces is None else [{"type": "max_pieces_per_pattern", "value": max_pieces}],
    ))


@pytest.mark.parametrize(("managed", "clerk", "accepted"), [
    (None, None, True), ("worker", None, False), (None, "pk_live_synthetic", False),
])
def test_r_is_local_operator_only(monkeypatch, managed, clerk, accepted):
    monkeypatch.setenv(EXACT_RESEARCH_ENV, EXACT_R_RESEARCH_MODE)
    for key, value in (("LINEAROPT_MANAGED_ROLE", managed), ("CLERK_PUBLISHABLE_KEY", clerk)):
        if value is None:
            monkeypatch.delenv(key, raising=False)
        else:
            monkeypatch.setenv(key, value)
    assert (exact_research_mode() == EXACT_R_RESEARCH_MODE) is accepted
    assert adapter.version() == (adapter.R_ENGINE_VERSION if accepted else adapter.ENGINE_VERSION)


def test_r_admission_spends_no_work_on_closed_or_over_budget_cases(monkeypatch):
    cp = problem(("stock_count",))
    good = guard.check(cp, [(0, (2,0),1), (0,(1,2),1), (0,(0,1),1)], monotonic()+2)
    assert good is not None
    monkeypatch.setattr(routing, "relaxation_bounds", lambda _cp: {"stock_count": 3})
    assert routing.eligible_search(cp, good, monotonic()+1, 1_200_000) == (None, "primary_closed")
    assert routing.eligible_search(cp, good, monotonic(), 1_200_000) == (None, "budget")
    monkeypatch.setattr(routing, "own_metrics", lambda: {"rlimit_as_bytes": [40*2**20, 40*2**20],
                                                       "peak_virtual_bytes": 20*2**20})
    assert routing.eligible_search(cp, good, monotonic()+1, 1_200_000) == (None, "memory_headroom")


def test_sparse_master_representation_preserves_exact_witness_and_recovery():
    cp = problem()
    dense = master.master(cp, "stock_count", Budget(monotonic()+2, 1_200_000))
    sparse = master.master(cp, "stock_count", Budget(monotonic()+2, 1_200_000), sparse_output=True)
    assert dense["basis"] is not None and sparse["basis"] is None
    assert dense["value"] == sparse["value"] and dense["witness"] == sparse["witness"]
    assert any(isinstance(value, Fraction) and value.denominator > 1 for value in sparse["x"])
    eager, em = q.recover_sparse_fractional(cp, sparse, Budget(monotonic()+2, 120_000), runtime.exact_engine.construct)
    late, lm = q.recover_sparse_fractional(cp, sparse, Budget(monotonic()+2, 120_000),
                                           runtime.exact_engine.construct, defer_dense=True)
    assert eager == late and late is not None and lm == em
    assert guard.check(cp, late, monotonic()+2) is not None


def test_r_compact_recovery_and_ledger_decision_are_distinct():
    cp = problem()
    ledger = Ledger(cp, monotonic()+4)
    assert ledger.retain([(0,(1,0),3), (0,(0,1),3)], "incumbent") == "retained"
    record = runtime.adaptive_search(cp, ledger, Budget(monotonic()+2, 1_200_000), monotonic()+1)
    assert record["route"] == "master"
    assert record["recovery"]["status"] == "sparse_fractional_recovered"
    assert record["candidate"] == "retained" and ledger.best.values["stock_count"] < 6
    record = runtime.adaptive_search(cp, ledger, Budget(monotonic()+2, 1_200_000), monotonic()+1)
    assert record["recovery"]["status"] == "sparse_fractional_recovered"
    assert record["candidate"] == "equal"


def test_r_failed_residual_avoids_dense_materialization(monkeypatch):
    cp = problem()
    sol = {"phase": Fraction(0), "basis": None, "basis_sparse": [(0,((0,2),)), (0,((1,2),))],
           "x": [Fraction(3,2), Fraction(3,2)]}
    def unexpected(*args):
        pytest.fail("dense materialization before known residual outcome")
    monkeypatch.setattr(q, "_dense_row", unexpected)
    result, meta = q.recover_sparse_fractional(cp, sol, Budget(monotonic()+2, 120_000),
                                               lambda *_args: None, defer_dense=True)
    assert result is None and meta["status"] == "sparse_residual_unrepaired"


def test_r_short_budget_preserves_q_plan_and_proof_boundary(monkeypatch):
    cp = problem()
    incumbent = [(0,(2,0),1), (0,(1,2),1), (0,(0,1),1)]
    monkeypatch.setattr(runtime.baseline, "solve", lambda *_: {
        "canonical_hash": cp["hash"], "plan": incumbent, "levels_proven": 99})
    monkeypatch.setenv(EXACT_RESEARCH_ENV, EXACT_R_RESEARCH_MODE)
    monkeypatch.delenv("LINEAROPT_MANAGED_ROLE", raising=False)
    monkeypatch.delenv("CLERK_PUBLISHABLE_KEY", raising=False)
    q_result = runtime.solve(cp, .15, policy="purchase-refinement")
    r_result = adapter.solve(cp, .15)
    assert r_result["engine"] == adapter.R_ENGINE_VERSION
    assert r_result["plan"] == q_result["plan"]
    assert r_result["levels_proven"] == 0 and not r_result["search_complete"]
    assert r_result["r_candidate"] == "not_run" and r_result["q_purchase_outcome"] == "not_run"
