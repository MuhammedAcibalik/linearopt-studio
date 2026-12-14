"""AMI-1 proof boundary, optional routes and identity preservation."""
from copy import deepcopy
from time import monotonic

import pytest

from optimization import certification as cert, exact_balanced_fill as fill, hub, solver_process as sp
from optimization import exact_k_hub_adapter as adapter
from test_task021 import canonical


def compact(*goals, quota=3):
    return canonical(dict(
        stocks=[dict(code="X", length_mm=91, quantity=quota, unit_cost=1),
                dict(code="Y", length_mm=91, unit_cost=2)],
        parts=[dict(code=c, length_mm=45, quantity=7) for c in "AB"],
        rules=dict(kerf_mm=1, min_remnant_mm=2), objectives=list(goals)))


@pytest.mark.parametrize("goals, expected", [
    (["stock_count", "material_cost", "distinct_patterns", "scrap_length"], (7, 1100, 2, 700)),
    (["distinct_patterns", "material_cost", "stock_count"], (1, 1400, 7)),
    (["reusable_remnant", "stock_count"], (-63000, 14)),
])
def test_layered_setup_and_equal_width_codes(goals, expected):
    cp = compact(*goals)
    value, path = cert.ordered_optimum(cp, None, None, trace=True)
    assert value == expected == hub._evaluate(cp, list(path))[2]
    proof = cert.ordered_proof(cp, cert.initial_proof(cp), value, None, None)
    assert proof["levels_proven"] == len(goals)
    witness = proof["certificates"][-1]
    for change in (dict(root_value=[False, *value[1:]]), dict(root_value=None),
                   dict(root_value=[value[0] + 1, *value[1:]]), dict(objectives=goals[::-1]), dict(extra=1)):
        with pytest.raises(cert.Uncertified):
            cert.check_certificate(cp, {**witness, **change})
    with pytest.raises(cert.Uncertified):
        cert.check_certificate(compact(*goals, quota=4), witness)
    with pytest.raises(cert.Uncertified):
        cert.evaluate_certificates(cp, [witness, witness], value)


def test_marginal_minima_are_not_a_joint_claim(monkeypatch):
    cp = compact("distinct_patterns", "material_cost", "stock_count")
    monkeypatch.setenv(sp.EXACT_RESEARCH_ENV, sp.EXACT_AMI2_RESEARCH_MODE)
    res = hub.run(cp, time_limit=4)
    proof = res["certification"]
    assert res["status"] == "GLOBAL_OPTIMAL"
    assert proof["unconditional_bounds"] == dict(distinct_patterns=1, material_cost=1100, stock_count=7)
    assert res["kpis"]["material_cost"] == 1400
    assert proof["certificates"][-1]["format"] == "ordered-marginals/v1"
    assert cert.verify_result(cp, res)
    bad = deepcopy(res)
    bad["certification"]["unconditional_bounds"]["material_cost"] = 1400
    with pytest.raises(cert.Uncertified):
        cert.verify_result(cp, bad)
    with pytest.raises(cert.Uncertified):
        cert.ordered_optimum(cp, None, None, trace=True, marginal=True)
    original = cert.ordered_optimum

    def capped(*args, **kwargs):
        if kwargs.get("marginal"):
            raise cert.Uncertified("ordered_work_limit")
        return original(*args, **kwargs)

    monkeypatch.setattr(cert, "ordered_optimum", capped)
    fallback = hub.run(cp, time_limit=4)
    assert fallback["status"] == "GLOBAL_OPTIMAL" and cert.verify_result(cp, fallback)
    assert "ordered_work_limit" in fallback["certification"]["rejected_evidence"]


def test_empty_frontier_and_interruptions():
    cp = canonical(dict(stocks=[dict(code="X", length_mm=100, quantity=6)],
                        parts=[dict(code="A", length_mm=35, quantity=13)], objectives=["stock_count"]))
    assert cert.ordered_optimum(cp, None, None) == (None, ())
    c = dict(format="ordered-pattern/v1", objectives=cp["objectives"], canonical_hash=cp["hash"], root_value=None)
    assert cert.evaluate_certificates(cp, [c])["infeasible"]
    for deadline, cancel in ((0, None), (None, lambda: True)):
        with pytest.raises(cert.ValidationInterrupted):
            cert.check_certificate(cp, c, deadline, cancel)
    too_big = canonical(dict(stocks=[dict(code="X", length_mm=100)],
                             parts=[dict(code="A", length_mm=35, quantity=33)], objectives=["stock_count"]))
    with pytest.raises(cert.Uncertified):
        cert.check_certificate(too_big, {**c, "canonical_hash": too_big["hash"]})


def test_local_route_and_replay_after_rollback(monkeypatch):
    cp = compact("stock_count", "material_cost", "distinct_patterns")
    monkeypatch.setenv(sp.EXACT_RESEARCH_ENV, sp.EXACT_AMI_RESEARCH_MODE)
    assert adapter.version() == adapter.AMI_ENGINE_VERSION
    result = hub.run(cp, time_limit=4)
    assert result["status"] == "GLOBAL_OPTIMAL"
    assert result["certification"]["certificates"][-1]["format"] == "ordered-pattern/v1"
    monkeypatch.delenv(sp.EXACT_RESEARCH_ENV)
    assert sp.exact_research_mode() is None and cert.verify_result(cp, result)
    bad = deepcopy(result)
    bad["certification"]["certificates"][-1]["root_value"][1] -= 1
    with pytest.raises(cert.Uncertified):
        cert.verify_result(cp, bad)
    monkeypatch.setenv(sp.EXACT_RESEARCH_ENV, sp.EXACT_AMI_RESEARCH_MODE)
    monkeypatch.setenv("LINEAROPT_MANAGED_ROLE", "worker")
    assert sp.exact_research_mode() is None


def test_dense_cover_never_merges_original_identities():
    cp = canonical(dict(stocks=[dict(code="X", length_mm=100)],
                        parts=[dict(code=str(i), length_mm=w, quantity=2)
                               for i, w in enumerate([25, 35, 40] * 8)], objectives=["stock_count"]))
    stats = {}
    plan = fill.propose(cp, monotonic() + 1, lambda: False, stats, adaptive=True, live=True)
    assert stats["live_classes"] == 1 and stats["work"] < fill.MAX_WORK
    assert hub._evaluate(cp, plan)[2] == (16,)
    assert fill.propose(cp, monotonic() + 1, lambda: True, {}, adaptive=True, live=True) is None
    assert fill.propose(cp, 0, lambda: False, {}, adaptive=True, live=True) is None


def test_quota_batch_and_budget_fallback(monkeypatch):
    from optimization import exact_residual_fill as repair, sparse_plan

    monkeypatch.setenv(sp.EXACT_RESEARCH_ENV, sp.EXACT_AMI2_RESEARCH_MODE)
    assert adapter.version() == adapter.AMI2_ENGINE_VERSION
    cp = canonical(dict(stocks=[dict(code="X", length_mm=99, quantity=40, unit_cost=3)],
                        parts=[dict(code="A", length_mm=49, quantity=38),
                               dict(code="B", length_mm=49, quantity=40),
                               dict(code="C", length_mm=39, quantity=2)],
                        rules=dict(kerf_mm=1, min_remnant_mm=12),
                        objectives=["material_cost", "stock_count", "scrap_length", "distinct_patterns"]))
    seed = sparse_plan.decode(cp, sparse_plan.payload(cp, [
        (0, ((0, 2),), 19), (0, ((1, 2),), 19), (0, ((1, 1), (2, 1)), 2)]))

    def run(enabled, stats):
        plan = repair.propose(cp, seed, monotonic() + 1, lambda: False, stats, batch=enabled)
        return hub._evaluate(cp, plan)[2]

    baseline = run(False, {})
    stats = {}
    selected = run(True, stats)
    assert stats["batch"]["stop"] == "complete"
    assert selected[:3] == baseline[:3] == (12000, 40, 4100) and selected <= baseline
    assert stats["work"] <= repair.MAX_WORK
    monkeypatch.setattr(repair, "MAX_WORK", stats["work"] - 1)
    stats = {}
    assert run(True, stats) == baseline
    assert stats["batch"]["stop"] == "work_limit"
