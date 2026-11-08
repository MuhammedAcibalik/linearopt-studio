"""Correctness of performance techniques: exhaustive third-implementation oracles."""
import itertools
import random
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from independent_cutting_oracle import case, solve
from optimization import bounds, certification, exact_engine, hub, primal
from optimization.canonical import ProblemIn, canonicalize


@pytest.mark.parametrize("seed", range(240))
def test_integer_pricing_and_traceback_against_exhaustive_count_product(seed):
    rng = random.Random(seed)
    n = rng.randint(1, 5)
    weights = [rng.randint(1, 12) for _ in range(n)]
    profits = [w * 7 for w in weights] if seed % 3 == 0 else [rng.randint(0, 25) for _ in range(n)]
    available = [rng.randint(0, 4) for _ in range(n)]
    cap = rng.randint(1, 40)
    expected = max(sum(p * q for p, q in zip(profits, a))
        for a in itertools.product(*(range(q + 1) for q in available)) if sum(w * q for w, q in zip(weights, a)) <= cap)
    upper, exact, vec = bounds.knapsack_upper(profits, weights, available, cap)
    assert exact and upper == expected
    assert all(0 <= q <= b for q, b in zip(vec, available))
    assert sum(w * q for w, q in zip(weights, vec)) <= cap
    assert sum(p * q for p, q in zip(profits, vec)) == expected
    items = [i for i in range(n) if profits[i] > 0 and available[i] > 0 and weights[i] <= cap]
    if items:
        dp_upper, dp_exact, dp_vec = bounds._dynamic_knapsack(profits, weights, available, cap, items)
        assert dp_exact and dp_upper == expected
        assert all(0 <= q <= b for q, b in zip(dp_vec, available))
        assert sum(w * q for w, q in zip(weights, dp_vec)) <= cap
        assert sum(p * q for p, q in zip(profits, dp_vec)) == expected


@pytest.mark.parametrize("seed", range(160))
def test_multistart_and_new_relaxations_against_individual_piece_oracle(seed):
    raw = case(seed * 13)
    expected = solve(raw)
    cp = canonicalize(ProblemIn(**raw))
    inc = exact_engine.construct(cp)
    candidate = primal.improve(cp, inc, time.monotonic() + 1)
    if candidate is not None:
        _, report, key = hub._evaluate(cp, candidate)
        assert report["valid"] and expected["key"] is not None and key >= expected["key"]
        if inc:
            assert key <= hub._evaluate(cp, inc)[2]
    if expected["key"] is not None:
        lower = certification.relaxation_bounds(cp)
        for i, o in enumerate(cp["objectives"]):
            value = expected["values"][o]
            assert lower[o] <= (-value if o == "reusable_remnant" else value)


def test_timeout_preserves_incumbent_and_does_not_claim_completion():
    cp = canonicalize(ProblemIn(stocks=[{"code": "S", "length_mm": 100}],
        parts=[{"code": str(i), "length_mm": 20 + i, "quantity": 10} for i in range(10)]))
    inc = exact_engine.construct(cp)
    assert primal.improve(cp, inc, time.monotonic() - 1) == inc
    result = exact_engine.solve(cp, 0, inc)
    assert result["status"] == "feasible"
    assert hub._evaluate(cp, result["plan"])[1]["valid"]


def test_real_hub_serial_resource_limit_cancellation_preserves_supervision(monkeypatch):
    import worker_resources
    monkeypatch.setattr(worker_resources, "capacity", lambda: SimpleNamespace(cpu_units=1000))
    cp = canonicalize(ProblemIn(stocks=[{"code": "S", "length_mm": 10}],
        parts=[{"code": "P", "length_mm": 6, "quantity": 20}], objectives=["stock_count"]))
    events = []
    result = hub.run(cp, mode="portfolio", time_limit=2, inject={k: "timeout" for k in hub.SOLVERS},
        on_event=events.append, is_cancelled=lambda: any(e["stage"] == "RUNNING" for e in events))
    assert result["status"] == "CANCELLED"
    assert result["strategy"]["parallel_limit"] == 1
    assert sum(e["stage"] == "RUNNING" for e in events) == 1


def test_dynamic_pricing_declines_large_allocation_and_retains_safe_fallback():
    upper, exact, vec = bounds.knapsack_upper([1000000000000000000001, 1], [2, 1], [10**12, 10**12], 10**8, node_limit=4096)
    assert upper >= 50000000 * 1000000000000000000001
    assert sum(w * q for w, q in zip([2, 1], vec)) <= 10**8


def test_legacy_certificate_formats_remain_replayable_without_rewriting_history():
    cp = canonicalize(ProblemIn(stocks=[{"code": "S", "length_mm": 10}],
        parts=[{"code": "P", "length_mm": 6, "quantity": 5}], objectives=["stock_count"]))
    old = {"format": "relaxation/v1", "canonical_hash": cp["hash"], "bounds": {"stock_count": 3}}
    new = certification.initial_proof(cp)["certificates"][0]
    assert new["format"] == "relaxation/v2" and new["bounds"] == {"stock_count": 5}
    assert certification.check_certificate(cp, old) == {"stock_count": 3}
    assert certification.check_certificate(cp, new) == {"stock_count": 5}
    for version in ("farley/v1", "farley/v2"):
        cert = {"format": version, "canonical_hash": cp["hash"], "objective": "stock_count", "profits": [600], "value": 5}
        assert certification.check_certificate(cp, cert) == 5
        cert["value"] = 6
        with pytest.raises(certification.Uncertified):
            certification.check_certificate(cp, cert)


def test_incremental_lp_deadline_after_append_retains_matching_primal_dimension(monkeypatch):
    from optimization import adapter_cg
    cp = canonicalize(ProblemIn(stocks=[{"code": "S", "length_mm": 10}],
        parts=[{"code": "A", "length_mm": 6, "quantity": 2}, {"code": "B", "length_mm": 4, "quantity": 2}], objectives=["stock_count"]))
    clock = [0.0]
    monkeypatch.setattr(adapter_cg.time, "monotonic", lambda: clock[0])
    def price(*_):
        clock[0] = 11.0
        return 2.0, (1, 1)
    monkeypatch.setattr(adapter_cg, "_price", price)
    y, x, _, cols = adapter_cg._cg(cp, "stock_count", 10, {"lp_solves": 0})
    assert y and len(x) == len(cols)
    assert x[-1] == 0 and cols[-1] == (0, (1, 1))
    assert hub._evaluate(cp, adapter_cg._round(cp, cols, x))[1]["valid"]


def test_incomplete_pattern_enumeration_is_explicit_and_never_used_as_complete():
    from optimization.patterns import enumerate_patterns, PatternLimit
    cp = canonicalize(ProblemIn(stocks=[{"code": "S", "length_mm": 100}],
        parts=[{"code": str(i), "length_mm": i + 1, "quantity": 3} for i in range(10)]))
    with pytest.raises(PatternLimit, match="deadline"):
        enumerate_patterns(cp, 20000, time.monotonic() - 1)


@pytest.mark.parametrize("tamper", ["value", "bool_profit", "float_profit", "snapshot", "new_snapshot", "objective"])
def test_checked_bound_cache_cannot_authorize_mutated_evidence(tamper):
    import copy
    cp = canonicalize(ProblemIn(stocks=[{"code": "S", "length_mm": 10}],
        parts=[{"code": "P", "length_mm": 6, "quantity": 5}], objectives=["stock_count"]))
    cert = {"format": "farley/v2", "canonical_hash": cp["hash"], "objective": "stock_count", "profits": [1], "value": 5}
    assert certification.check_certificate(cp, cert) == 5
    cp, cert = copy.deepcopy(cp), copy.deepcopy(cert)
    if tamper == "value": cert["value"] = 6
    elif tamper == "bool_profit": cert["profits"] = [True]
    elif tamper == "float_profit": cert["profits"] = [1.0]
    elif tamper in ("snapshot", "new_snapshot"):
        cp["stocks"][0].update(L=1200, W=1200, C=1200)
        if tamper == "new_snapshot":
            cp["hash"] = certification.snapshot_hash(cp)
            cert["canonical_hash"] = cp["hash"]
    else: cert["objective"] = "distinct_patterns"
    with pytest.raises(certification.Uncertified):
        certification.check_certificate(cp, cert)


def test_checked_bound_reuse_is_bounded_and_recomputes_for_a_new_snapshot(monkeypatch):
    certification._checked_farley.clear()
    actual, calls = bounds.certify, []
    def counted(*args, **kwargs):
        calls.append(1)
        return actual(*args, **kwargs)
    monkeypatch.setattr(bounds, "certify", counted)
    for i in range(40):
        cp = canonicalize(ProblemIn(stocks=[{"code": "S", "length_mm": 10, "unit_cost": i}],
            parts=[{"code": "P", "length_mm": 6, "quantity": 5}], objectives=["stock_count"]))
        cert = {"format": "farley/v2", "canonical_hash": cp["hash"], "objective": "stock_count", "profits": [1], "value": 5}
        assert certification.check_certificate(cp, cert) == certification.check_certificate(cp, cert) == 5
    assert len(calls) == 40 and len(certification._checked_farley) == 32
