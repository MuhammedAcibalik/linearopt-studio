"""Sparse Exact K transport equivalence and fail-closed admission."""

import json

import pytest

from optimization import certification, hub, sparse_plan
from optimization.canonical import OBJECTIVES, ProblemIn, canonicalize
from optimization.exact_k_hub_adapter import ENGINE_VERSION
from optimization.solver_process import EXACT_RESEARCH_ENV, EXACT_RESEARCH_MODE


@pytest.fixture
def problem():
    return canonicalize(ProblemIn(
        stocks=[dict(code="S", length_mm=100, quantity=2, unit_cost=1),
                dict(code="T", length_mm=100, quantity=2, unit_cost=2),
                dict(code="U", material="OTHER", length_mm=100, quantity=2)],
        parts=[dict(code=code, length_mm=length, quantity=qty)
               for code, length, qty in (("A", 30, 2), ("B", 30, 2), ("C", 20, 1))],
        rules=dict(kerf_mm=2, head_trim_mm=1, tail_trim_mm=1, min_remnant_mm=8),
        constraints=[dict(type="max_pieces_per_pattern", value=2)],
        objectives=list(OBJECTIVES),
    ))


ROWS = [[0, [[1, 1], [2, 1]], 1], [0, [[0, 1], [1, 1]], 1], [1, [[0, 1]], 1]]


def wire(cp, rows):
    return {"format": sparse_plan.FORMAT, "canonical_hash": cp["hash"], "rows": rows}


def test_sparse_transport_preserves_identity_geometry_objectives_and_hash(problem):
    dense = [(0, (0, 1, 1), 1), (0, (1, 1, 0), 1), (1, (1, 0, 0), 1)]
    compact = sparse_plan.decode(problem, json.loads(json.dumps(wire(problem, ROWS))))
    assert sparse_plan.encode(problem, dense) is dense
    assert compact.dense() == dense
    assert sparse_plan.ordering(compact.rows[0]) < sparse_plan.ordering(compact.rows[1])
    assert hub._solution_hash(dense) == hub._solution_hash(compact)
    assert hub._evaluate(problem, dense) == hub._evaluate(problem, compact)
    plan, report, key = hub._evaluate(problem, compact)
    assert report["valid"] and len(key) == 6
    assert [row["counts"] for row in plan["patterns"]] == [{"B": 1, "C": 1}, {"A": 1, "B": 1}, {"A": 1}]
    assert [row["stock"] for row in plan["patterns"]] == ["S", "S", "T"]


@pytest.mark.parametrize("row", [
    [-1, [[0, 1]], 1], [3, [[0, 1]], 1], [True, [[0, 1]], 1], [0, [[0, 1]], True],
    [0, [[0, 1]], 0], [0, [[0, 1]], -1], [0, [[0, 1]], 1.0],
    [0, [], 1], [0, [[0, 1], [0, 1]], 1], [0, [[1, 1], [0, 1]], 1],
    [0, [[3, 1]], 1], [0, [[-1, 1]], 1], [0, [[False, 1]], 1],
    [0, [[0.0, 1]], 1], [0, [[0, 0]], 1], [0, [[0, -1]], 1],
    [0, [[0, True]], 1], [0, [[0, 1.0]], 1], [0, [[0, None]], 1],
    [0, [[0, 1, 1]], 1], [0, [[0, 1]], 10**40], [2, [[0, 1]], 1],
    [0, [[0, 1], [1, 1], [2, 1]], 1], [0, [[0, 1]]],
])
def test_sparse_transport_rejects_malformed_rows(problem, row):
    with pytest.raises(ValueError):
        sparse_plan.decode(problem, wire(problem, [row]))


def test_sparse_transport_envelope_order_and_limits(problem):
    valid = wire(problem, ROWS)
    for value in ({**valid, "format": "unknown"}, {**valid, "canonical_hash": "0" * 64},
                  {**valid, "extra": 1}, {**valid, "rows": "bad"},
                  wire(problem, [ROWS[0], ROWS[0]]), wire(problem, list(reversed(ROWS))),
                  wire(problem, [ROWS[0]] * 20_001)):
        with pytest.raises(ValueError):
            sparse_plan.decode(problem, value)
    wide = canonicalize(ProblemIn(stocks=[dict(code="S", length_mm=100)],
                                 parts=[dict(code=f"P{i}", length_mm=30, quantity=1) for i in range(1334)]))
    with pytest.raises(ValueError, match="admission"):
        sparse_plan.decode(wide, wire(wide, [[0, [[0, 1]], 1]] * 6000))
    big = canonicalize(ProblemIn(stocks=[dict(code="S", length_mm=1000000)],
                                parts=[dict(code="A", length_mm=1, quantity=50000)]))
    with pytest.raises(ValueError, match="geometry"):
        sparse_plan.decode(big, wire(big, [[0, [[0, 50000]], 1]]))


def test_independent_check_rejects_bad_demand_and_finite_stock(problem, monkeypatch):
    monkeypatch.setenv(EXACT_RESEARCH_ENV, EXACT_RESEARCH_MODE)
    assert hub.inspect_evidence(problem, "highs", {"status": "feasible", "plan": wire(problem, ROWS)})[1] is None
    for rows in (ROWS[:-1], [*ROWS, [1, [[0, 1], [1, 1]], 1]],
                 [ROWS[0], [0, [[0, 1]], 1], ROWS[1]]):
        attempt, candidate, _ = hub.inspect_evidence(problem, "exact", {
            "status": "optimal", "levels_proven": 6, "plan": wire(problem, rows),
        })
        assert candidate is None and not attempt["verified"] and attempt["levels_proven"] == 0
    attempt, candidate, _ = hub.inspect_evidence(problem, "exact", {
        "status": "optimal", "levels_proven": 6, "plan": wire(problem, ROWS),
    })
    assert candidate is not None and attempt["levels_proven"] == 0
    monkeypatch.delenv(EXACT_RESEARCH_ENV)
    assert hub.inspect_evidence(problem, "exact", {"status": "feasible", "plan": wire(problem, ROWS)})[1] is None


def test_spawned_exact_hub_transports_wide_plan_and_independently_replays(monkeypatch):
    monkeypatch.setenv(EXACT_RESEARCH_ENV, EXACT_RESEARCH_MODE)
    cp = canonicalize(ProblemIn(
        stocks=[dict(code="S", length_mm=100)],
        parts=[dict(code=f"A{index:03d}", length_mm=60, quantity=1) for index in range(400)],
        constraints=[dict(type="max_pieces_per_pattern", value=1)],
        objectives=["stock_count"],
    ))
    res = hub.run(cp, mode="exact", requested=["exact"], time_limit=5)
    attempt, = res["attempts"]
    assert attempt["version"] == ENGINE_VERSION and attempt["verified"], attempt
    metrics = attempt["process_diagnostics"]
    assert metrics["child_reaped"] and 0 < metrics["mailbox_bytes"] < 40_000
    assert metrics["solve_s"] > 0 and metrics["process_setup_s"] >= 0
    assert metrics["mailbox_transfer_s"] >= metrics["mailbox_read_s"] >= 0
    assert res["timings"]["hub_replay"]["physical_s"] > 0
    assert res["timings"]["hub_replay"]["certificate_s"] >= 0
    assert certification.verify_result(cp, res)
