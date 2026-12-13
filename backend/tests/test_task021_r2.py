"""Independent assignments and adversarial admission tests for local S."""
from random import Random
from time import monotonic

import pytest

import independent_cutting_oracle as oracle
from optimization import adapter_cg, certification, exact_balanced_fill as fill, exact_k_hub_adapter as adapter
from optimization import exact_residual_exchange, hub, solver_process as sp
from test_task021 import canonical, problem


def propose(cp, stats, seconds=1, cancel=False):
    return fill.propose(cp, monotonic() + seconds, lambda: cancel, stats, partition=True, flexible=True)


@pytest.mark.parametrize("slack", [0, 1, 3])
def test_quota_and_permutations(slack):
    random = Random(211)
    for trial in range(8):
        parts = []
        for demand in (1, 2):
            for length in (4, 4, 12 - slack):
                parts.append(dict(code=str(random.getrandbits(48)), length_mm=length - 1, quantity=demand))
        random.shuffle(parts)
        raw = dict(stocks=[dict(code="S", length_mm=24, quantity=3)],
                   rules=dict(kerf_mm=1, head_trim_mm=1, tail_trim_mm=2, min_remnant_mm=2),
                   parts=parts, objectives=["stock_count", "distinct_patterns", "reusable_remnant"],
                   constraints=[dict(type="max_pieces_per_pattern", value=3)])
        cp, stats = canonical(raw), {}
        plan = propose(cp, stats)
        assert hub._evaluate(cp, plan)[2] == oracle.solve(raw)["key"]
        assert stats["stop"] == "complete" and stats["work"] <= fill.MAX_WORK
        raw["stocks"][0]["quantity"] = 2
        assert propose(canonical(raw), {}) is None and oracle.solve(raw)["key"] is None


def test_cover_caps_and_unsupported_material(monkeypatch):
    raw = dict(stocks=[dict(code="S", length_mm=10, quantity=14)],
               parts=[dict(code=str(i), length_mm=x, quantity=7) for i, x in enumerate((6, 7, 3, 4))],
               objectives=["stock_count", "distinct_patterns"])
    cp = canonical(raw)
    assert propose(cp, {}) and propose(cp, {}, -1) is None and propose(cp, {}, cancel=True) is None
    raw["parts"][0]["material"] = "other"
    assert propose(canonical(raw), {}) is None
    for limit, stop in (("MAX_WORK", "work_limit"), ("MAX_SUBSETS", "storage_limit")):
        with monkeypatch.context() as m:
            m.setattr(fill, limit, 1)
            stats = {}
            assert propose(cp, stats) is None and stats["stop"] == stop


def test_pricing_only_proposes_fitting_profitable_columns():
    widths = [9, 10, 10, 12, 14, 15]
    dual = [w / 40 for w in widths]
    columns = list(adapter_cg._batch_columns(widths, 50, dual, set(), monotonic() + 1))
    assert columns and not list(adapter_cg._batch_columns(widths, 50, dual, set(), 0))
    for (stock, counts), entries in columns:
        assert stock == 0 and sum(widths[i] * v for i, v in entries) <= 50
        assert sum(q * y for q, y in zip(counts, dual)) > 1
        assert dict(entries) == {i: n for i, n in enumerate(counts) if n}


def test_support_precedes_certification_and_rejects_bad_prefix(monkeypatch):
    raw = dict(stocks=[dict(code="S", length_mm=12, quantity=3)],
               parts=[dict(code=k, length_mm=5, quantity=2) for k in ("a", "b")],
               objectives=["stock_count", "distinct_patterns"])
    cp = canonical(raw)
    plan = [(0, (2, 0), 1), (0, (0, 2), 1)]
    pub, report, key = hub._evaluate(cp, plan)
    candidate = dict(plan=plan, published=pub, report=report, key=key, solver="constructive")
    now = monotonic()
    res = dict(strategy={}, attempts=[], diagnostics=[], limitations=[], timings={"runtime_021r": dict(nominal_end=now + 1, hard_end=now + 11)})
    result = hub.finalize(cp, [candidate], res, is_cancelled=lambda: False, deadline=now + 11,
                          residual_end=now + 1, protect_support=True, parity_support=True, search_first=True)
    clock = result["timings"]["runtime_021r"]
    assert clock["q3"]["end"] <= clock["proof_start"]
    assert result["kpis"]["distinct_patterns"] == 1 and certification.verify_result(cp, result)
    # A better support value cannot excuse a different purchase or missing demand.
    monkeypatch.setattr(exact_residual_exchange, "refine_large", lambda *a, **k: [(0, (1, 1), 1)])
    for deadline in (0, monotonic() + 1):
        picked, proof = hub._refine_residual(cp, candidate, None, deadline, lambda: False, protect_support=True)
        assert picked is candidate and proof is None


def test_controlled_rollback_and_cancellation(monkeypatch):
    monkeypatch.setenv(sp.EXACT_RESEARCH_ENV, sp.EXACT_021R2_RESEARCH_MODE)
    assert adapter.version() == adapter.TASK021R2_ENGINE_VERSION
    for field, value in (("LINEAROPT_MANAGED_ROLE", "worker"), ("CLERK_PUBLISHABLE_KEY", "pk_live_"),
                         ("CLERK_SECRET_KEY", "sk_live_")):
        with monkeypatch.context() as m:
            m.setenv(field, value)
            assert sp.exact_research_mode() is None
    result = hub.run(canonical(problem()), time_limit=1, is_cancelled=lambda: True)
    assert result["status"] == "CANCELLED" and "cancel_end" in result["timings"]["runtime_021r"]
    monkeypatch.setenv(sp.EXACT_RESEARCH_ENV, sp.EXACT_021R_RESEARCH_MODE)
    assert adapter.version() == adapter.TASK021R_ENGINE_VERSION
