"""Adversarial tests for the local opt-in, with a separate assignment oracle."""
import copy
from collections import Counter
from decimal import localcontext
from random import Random
from time import monotonic

import pytest

import independent_cutting_oracle as oracle
from optimization import certification as cert, exact_balanced_fill as fill, exact_k_hub_adapter as adapter
from optimization import hub, residual_support as support, solver_process as sp, verifier
from optimization.canonical import InvalidInput, ProblemIn, canonicalize


def problem():
    # Two disjoint bundles of padded width 40 and two of padded width 60.
    data = [(13, 3), (27, 3), (18, 5), (22, 5), (23, 6), (37, 6), (29, 2), (31, 2)]
    return dict(stocks=[dict(code="S", length_mm=104, quantity=8)],
                parts=[dict(code=str(i), length_mm=w - 1, quantity=q) for i, (w, q) in enumerate(data)],
                rules=dict(kerf_mm=1, head_trim_mm=1, tail_trim_mm=2, min_remnant_mm=2),
                objectives=["stock_count", "scrap_length", "distinct_patterns"])


def canonical(raw):
    return canonicalize(ProblemIn(**raw))


def witness(cp):
    return dict(format="support-cover/v2", canonical_hash=cp["hash"], objective="distinct_patterns")


def test_fixed_purchase_repack_preserves_original_codes_and_stock():
    from optimization import exact_residual_fill as repair, sparse_plan

    raw = dict(stocks=[dict(code="S", length_mm=99, unit_cost=2, quantity=2),
                       dict(code="unused", length_mm=500, unit_cost=30)],
               parts=[dict(code="a", length_mm=49, quantity=2), dict(code="b", length_mm=39, quantity=2)],
               rules=dict(kerf_mm=1, min_remnant_mm=15),
               constraints=[dict(type="max_pieces_per_pattern", value=2)],
               objectives=["material_cost", "stock_count", "total_stock_length", "scrap_length",
                           "reusable_remnant", "distinct_patterns"])
    cp = canonical(raw)
    index = next(i for i, s in enumerate(cp["stocks"]) if s["code"] == "S")
    seed = sparse_plan.decode(cp, sparse_plan.payload(cp, [(index, ((0, 1), (1, 1)), 2)]))
    before = hub._evaluate(cp, seed)[2]
    stats = {}
    plan = repair.propose(cp, seed, monotonic() + 1, lambda: False, stats)
    _, report, key = hub._evaluate(cp, plan)
    assert stats["stop"] == "complete" and report["valid"]
    assert key == (400, 2, 19800, 300, -1900, 2) and key < before
    assert repair.propose(cp, seed, 0, lambda: False, stats) is None and stats["stop"] == "deadline"
    assert repair.propose(cp, seed, monotonic() + 1, lambda: True, stats) is None and stats["stop"] == "cancelled"
    assert hub._evaluate(cp, seed)[2] == before


def test_incomplete_repack_has_no_authority(monkeypatch):
    from optimization import exact_residual_fill as repair, sparse_plan

    cp = canonical(dict(stocks=[dict(code="S", length_mm=100, quantity=16)],
                        parts=[dict(code="a", length_mm=49, quantity=32)],
                        rules=dict(min_remnant_mm=10), objectives=["stock_count", "scrap_length"]))
    seed = sparse_plan.decode(cp, sparse_plan.payload(cp, [(0, ((0, 2),), 16)]))
    assert hub._evaluate(cp, seed)[1]["valid"]
    assert repair.propose(cp, seed, monotonic() + 1, lambda: False, {}) is None
    monkeypatch.setattr(repair, "MAX_POOL", 1)
    stats = {}
    assert repair.propose(cp, seed, monotonic() + 1, lambda: False, stats) is None
    assert stats["stop"] == "pool_limit"


def test_balanced_transport_original_codes_and_caps():
    cp = canonical(problem())
    stats = {}
    proposal = fill.propose(cp, monotonic() + 1, lambda: False, stats)
    assert stats["joins"] == 1
    pub, report, key = hub._evaluate(cp, proposal)
    assert report["valid"] and key == (8, 6400, 3)
    assert cert._published_hash(cp, pub) == hub._solution_hash(proposal.dense())
    for option in ("stock", "material", "slots", "primary", "slack"):
        raw = problem()
        if option == "stock":
            raw["stocks"][0]["quantity"] = 7
        elif option == "material":
            raw["parts"][0]["material"] = "other"
        elif option == "slots":
            raw["constraints"] = [dict(type="max_pieces_per_pattern", value=3)]
        elif option == "primary":
            raw["objectives"].reverse()
        else:
            raw["stocks"][0]["length_mm"] += 1
        assert fill.propose(canonical(raw), monotonic() + 1, lambda: False, {}) is None


def test_budget_and_cancellation_are_not_infeasibility(monkeypatch):
    cp = canonical(problem())
    assert fill.propose(cp, 0, lambda: False, {}) is None
    assert fill.propose(cp, monotonic() + 1, lambda: True, {}) is None
    monkeypatch.setattr(fill, "MAX_WORK", 1)
    assert fill.propose(cp, monotonic() + 1, lambda: False, {}) is None
    monkeypatch.setenv(sp.EXACT_RESEARCH_ENV, sp.EXACT_021_RESEARCH_MODE)
    assert hub.run(cp, is_cancelled=lambda: True)["status"] == "CANCELLED"


def test_operator_only_and_rollback(monkeypatch):
    monkeypatch.delenv(sp.EXACT_RESEARCH_ENV, raising=False)
    assert sp.exact_research_mode() is None
    monkeypatch.setenv(sp.EXACT_RESEARCH_ENV, sp.EXACT_021_RESEARCH_MODE)
    assert adapter.version() == adapter.TASK021_ENGINE_VERSION
    for name, value in (("LINEAROPT_MANAGED_ROLE", "worker"), ("CLERK_SECRET_KEY", "sk_live_"),
                        ("CLERK_PUBLISHABLE_KEY", "pk_live_")):
        with monkeypatch.context() as m:
            m.setenv(name, value)
            assert sp.exact_research_mode() is None
    monkeypatch.setenv(sp.EXACT_RESEARCH_ENV, sp.EXACT_P06R_RESEARCH_MODE)
    assert adapter.version() == adapter.P06R_ENGINE_VERSION


def test_support_and_hash_replay_fail_closed(monkeypatch):
    cp = canonical(problem())
    monkeypatch.setenv(sp.EXACT_RESEARCH_ENV, sp.EXACT_021_RESEARCH_MODE)
    r = hub.run(cp, time_limit=3)
    assert cert.verify_result(cp, r)
    # Two patterns would use the eight codes exactly once (sum of widths
    # equals two capacities). Four different demands cannot then fit into
    # two repetition classes. The transport plan attains three.
    assert r["certification"]["levels_proven"] == 3
    assert r["status"] == "GLOBAL_OPTIMAL"
    assert r["certified_bounds"]["distinct_patterns"] == 3
    old = copy.deepcopy(r["certification"]["certificates"])
    i = old.index(witness(cp))
    old[i] = {"format": "support-cover/v1", "canonical_hash": cp["hash"]}
    assert cert.evaluate_certificates(cp, old, (8, 6400, 3))["levels_proven"] == 2
    with pytest.raises(cert.Uncertified):
        cert.verify_result(cp, {**r, "certification": {**r["certification"], "certificates": old}})
    assert r["kpis"]["distinct_patterns"] == 3
    for changes in [dict(canonical_hash="0"*64), dict(objective="stock_count"), dict(prefix=[8]),
                    dict(value=True), dict(format="support-cover/v3")]:
        with pytest.raises(cert.Uncertified):
            cert.check_certificate(cp, {**witness(cp), **changes})
    with pytest.raises(cert.Uncertified):
        cert.check_certificate(cp, witness(cp), deadline=0)
    for path, value in [(("solution_hash",), "f"*64), (("problem_hash",), "0"*64),
                        (("certification", "levels_proven"), 2), (("status",), "PROVEN_INFEASIBLE"),
                        (("certification", "primary_lower"), 9), (("certification", "unconditional_bounds"), {}),
                        (("certification", "infeasible"), True), (("certification", "infeasible"), 0),
                        (("certification", "method"), "substituted"), (("proof_basis",), "substituted"),
                        (("certification", "level_methods"), ["substituted"]),
                        (("certification", "level_records", 0, "method"), "substituted"),
                        (("certification", "level_records", 1, "conditioned_on", 0, "normalized_value"), 8.0),
                        (("plan", "patterns", 0, "repetitions"), True)]:
        other = copy.deepcopy(r)
        target = other
        for key in path[:-1]:
            target = target[key]
        target[path[-1]] = value
        with pytest.raises(cert.Uncertified):
            cert.verify_result(cp, other)
    with pytest.raises(cert.Uncertified):
        cert.evaluate_certificates(cp, r["certification"]["certificates"], (9, 6400, 3))
    monkeypatch.delenv(sp.EXACT_RESEARCH_ENV)
    assert cert.verify_result(cp, r)
    legacy = copy.deepcopy(r)
    legacy.pop("proof_basis")
    for field in ("method", "level_methods", "infeasible"):
        legacy["certification"].pop(field, None)
    assert cert.verify_result(cp, legacy)
    assert cert.check_certificate(cp, {"format": "support-cover/v1", "canonical_hash": cp["hash"]})


def test_complete_prefix_stops_before_launch(monkeypatch):
    raw = problem()
    raw["objectives"].pop()
    cp = canonical(raw)
    monkeypatch.setenv(sp.EXACT_RESEARCH_ENV, sp.EXACT_021_RESEARCH_MODE)
    r = hub.run(cp, requested=["exact"], time_limit=3)
    assert not r["attempts"] and r["status"] == "GLOBAL_OPTIMAL"
    assert r["certification"]["levels_proven"] == 2
    assert cert.verify_result(cp, r)


def test_hundredths_do_not_depend_on_decimal_context():
    for key in ("length_mm", "unit_cost"):
        raw = problem()
        raw["stocks"][0][key] = "104.000000000000000000000000000000000001"
        with pytest.raises(InvalidInput):
            canonical(raw)
    raw = problem()
    raw["stocks"][0]["length_mm"] = "104.01"
    with localcontext() as ctx:
        ctx.prec = 3
        assert canonical(raw)["stocks"][0]["L"] == 10401


def test_support_exhaustive_assignment_counterexamples():
    # Includes repeated physical widths under different codes, finite offers,
    # substitutions, differing materials, kerf, trim and arbitrary order.
    feasible = 0
    for i in range(oracle.CASE_COUNT):
        raw = oracle.case(i)
        raw["objectives"] = ["distinct_patterns"]
        optimum = oracle.solve(raw)["key"]
        if optimum is None:
            continue
        cp = canonical(raw)
        bound = cert.check_certificate(cp, witness(cp))["distinct_patterns"]
        assert support.support_lower(cp) <= bound <= optimum[0], i
        feasible += 1
    assert feasible > 1000


def test_new_cover_strictly_improves_and_never_merges_codes():
    raw = dict(stocks=[dict(code="S", length_mm=10)],
               parts=[dict(code=str(i), length_mm=5, quantity=i) for i in range(1, 5)],
               objectives=["distinct_patterns"])
    cp = canonical(raw)
    assert support.support_lower(cp) == 2
    assert cert.check_certificate(cp, witness(cp)) == {"distinct_patterns": 3}
    assert oracle.solve(raw)["key"] == (3,)


def test_random_balanced_proposals_keep_exact_multiplicity():
    rng = Random(21091)
    for _ in range(100):
        raw = problem()
        a, b = rng.sample(range(1, 40), 2)
        c = rng.randrange(1, a+b)
        total = a+b
        raw["stocks"][0]["quantity"] = total
        for p, q in zip(raw["parts"], (a, a, b, b, c, c, total-c, total-c), strict=True):
            p["quantity"] = q
        cp = canonical(raw)
        plan = fill.propose(cp, monotonic()+1, lambda: False, {})
        assert plan is not None
        pub, rep, key = hub._evaluate(cp, plan)
        assert verifier.verify_plan(cp, pub)["valid"] and rep["valid"]
        assert key[0] == total and key[2] <= 3
        assert Counter(p["code"] for p in cp["parts"]) == Counter({k: 1 for row in pub["patterns"] for k in row["counts"]})
