"""Independent finite assignments, negative faces, resource and mode boundaries."""
from itertools import product
from random import Random
from time import monotonic

import pytest

import independent_cutting_oracle as oracle
from optimization import certification as cert, exact_balanced_fill as fill, exact_k_hub_adapter as adapter
from optimization import exact_p06r_primal as q1, hub, residual_support as support, solver_process as sp, sparse_plan
from test_task021 import canonical, problem


def face(cp, prefix):
    stocks = cp["stocks"]
    parameter = stocks[0]["C"] // 2 if len(stocks) == 1 else max(s["avail"] or 0 for s in stocks)
    return dict(format="support-face/v1", canonical_hash=cp["hash"], objective="distinct_patterns",
                prefix=list(prefix), parameter=parameter)


def inventory():
    return dict(stocks=[dict(code="a", length_mm=10, quantity=3, unit_cost=1),
                        dict(code="b", length_mm=10, quantity=2, unit_cost=2)],
                parts=[dict(code=str(i), length_mm=10, quantity=1) for i in range(4)],
                objectives=["material_cost", "stock_count", "distinct_patterns"])


def test_faces_against_exhaustive_assignments():
    # Two codes of identical width stay distinct. Some items can repeat
    # within a signature, others can occur in several different signatures.
    checked = [0, 0]
    for kerf, trim, a, b, q in product((0, 1), (0, 1), range(2, 6), range(2, 6), (1, 2)):
        raw = dict(stocks=[dict(code="s", length_mm=12 + trim + kerf * (trim - 1), quantity=4)],
                   parts=[dict(code=str(i), length_mm=w - kerf, quantity=q)
                          for i, w in enumerate((a, b, 12 - a - b))],
                   rules=dict(kerf_mm=kerf, head_trim_mm=trim), objectives=["stock_count", "distinct_patterns"])
        cp = canonical(raw)
        key = oracle.solve(raw)["key"]
        assert key[0] == q and cert.check_certificate(cp, face(cp, key[:-1])) <= key[-1]
        checked[0] += 1
    for quota, degrees, kerf in product((2, 3, 4), product((1, 2), repeat=3), (0, 1)):
        raw = inventory()
        raw["stocks"][0]["quantity"] = quota
        raw["rules"] = dict(kerf_mm=kerf, tail_trim_mm=1)
        raw["parts"] = [dict(code=str(i), length_mm=6, quantity=d) for i, d in enumerate(degrees)]
        cp = canonical(raw)
        key = oracle.solve(raw)["key"]
        if key:
            assert cert.check_certificate(cp, face(cp, key[:-1])) <= key[-1]
            checked[1] += 1
    assert checked[0] == 128 and checked[1] >= 35


@pytest.mark.parametrize("raw,prefix", [(problem(), [8, 6400]), (inventory(), [500, 4])])
def test_implied_support_requires_proven_face(raw, prefix, monkeypatch):
    cp = canonical(raw)
    w = face(cp, prefix)
    assert cert.check_certificate(cp, w) > 0
    for change in (dict(parameter=True), dict(parameter=w["parameter"] + 1), dict(prefix=[True, prefix[1]]),
                   dict(prefix=[prefix[0] + 1, prefix[1]]), dict(envelope=[1]), dict(value=0),
                   dict(canonical_hash="0" * 64), dict(objective="scrap_length"), dict(prefix=[])):
        with pytest.raises(cert.Uncertified):
            cert.check_certificate(cp, {**w, **change})
    for key in (None, [*prefix, 4], [prefix[0], prefix[1] + 1, 4]):
        with pytest.raises(cert.Uncertified):
            cert.evaluate_certificates(cp, [w], key)
    with pytest.raises(cert.ValidationInterrupted):
        cert.check_certificate(cp, w, is_cancelled=lambda: True)
    with pytest.raises(cert.ValidationInterrupted):
        cert.check_certificate(cp, w, deadline=0)
    monkeypatch.setenv(sp.EXACT_RESEARCH_ENV, sp.EXACT_021_RESEARCH_MODE)
    assert cert.check_certificate(cp, w) > 0
    monkeypatch.delenv(sp.EXACT_RESEARCH_ENV)
    assert cert.check_certificate(cp, w) > 0
    monkeypatch.setattr(support, "_face_lower", lambda *args: (_ for _ in ()).throw(MemoryError()))
    with pytest.raises(cert.ValidationInterrupted):
        cert.check_certificate(cp, w)


@pytest.mark.parametrize("change", ["tie", "unbounded", "zero", "different_material", "wrong_order",
                                    "wrong_cost", "insufficient", "quota", "volume"])
def test_ambiguous_inventory_is_not_fixed(change):
    raw = inventory()
    a, b = raw["stocks"]
    if change == "tie":
        b["unit_cost"] = 1
    elif change == "unbounded":
        b["quantity"] = None
    elif change == "zero":
        b["quantity"] = 0
    elif change == "different_material":
        b["material"] = "B"
    elif change == "wrong_order":
        raw["objectives"][:2] = ["stock_count", "material_cost"]
    elif change == "wrong_cost":
        b["unit_cost"] = 3
    elif change == "insufficient":
        a["quantity"] = 1
    elif change == "quota":
        a["quantity"] = 2
    else:
        b["length_mm"] = 9
    cp = canonical(raw)
    with pytest.raises(cert.Uncertified):
        cert.check_certificate(cp, face(cp, [500, 4]))


def test_single_stock_conditions_and_safe_relaxation():
    for change in ("short", "slack", "order"):
        raw = problem()
        if change == "short":
            raw["stocks"][0]["quantity"] = 7
        if change == "slack":
            raw["stocks"][0]["length_mm"] += .01
        if change == "order":
            raw["objectives"][:2] = ["scrap_length", "stock_count"]
        cp = canonical(raw)
        with pytest.raises(cert.Uncertified):
            cert.check_certificate(cp, face(cp, [8, 6400]))
    assert support._intercept([1] * 27, 10, 6, 5, lambda: None) == 12


@pytest.mark.parametrize("sizes,demands,k,h,t", [((4, 7), (7, 11), 0, 0, 0),
                                                ((2, 3, 4), (31, 17, 13), 1, 1, 0),
                                                ((3, 5), (301, 421), 2, 2, 1)])
def test_partition_permuted_mixed_classes(sizes, demands, k, h, t):
    rng = Random(4321)
    parts = []
    for q in demands:
        for n in sizes:
            cuts = [0, *sorted(rng.sample(range(10, 100, 10), n - 1)), 100]
            parts.extend(dict(code=f"item-{len(parts)}", length_mm=y - x - k, quantity=q)
                         for x, y in zip(cuts, cuts[1:]))
    rng.shuffle(parts)
    raw = dict(stocks=[dict(code="a", length_mm=100 + h + t + k * ((h > 0) + (t > 0) - 1))],
               parts=parts, rules=dict(kerf_mm=k, head_trim_mm=h, tail_trim_mm=t),
               objectives=["stock_count", "distinct_patterns", "scrap_length"],
               constraints=[dict(type="max_pieces_per_pattern", value=max(sizes))])
    cp = canonical(raw)
    stats = {}
    plan = fill.propose(cp, monotonic() + 1, lambda: False, stats, partition=True)
    assert plan and stats["stop"] == "complete" and stats["work"] <= 600_000
    assert hub._evaluate(cp, plan)[2][:2] == (len(sizes) * sum(demands), len(sizes) * len(demands))
    for deadline, cancel in ((0, False), (monotonic() + 1, True)):
        assert fill.propose(cp, deadline, lambda: cancel, {}, partition=True) is None


def test_sparse_q1_admission_and_bounded_fallback(monkeypatch):
    cp = canonical(inventory())
    # Put two pieces on each stock. The cheaper stock can take one more.
    plan = sparse_plan.decode(cp, sparse_plan.payload(cp, [(i // 2, ((i, 1),), 1) for i in range(4)]))
    stats = {}
    alt = q1.propose(cp, plan, monotonic() + 1, stats=stats)
    assert stats["q1_tested"] > 1
    assert hub._evaluate(cp, alt)[2] == (500, 4, 4) < hub._evaluate(cp, plan)[2]
    monkeypatch.setattr(sparse_plan.SparsePlan, "dense", lambda *_: pytest.fail("large bridge"))
    assert q1.propose({**cp, "parts": cp["parts"] * 200}, plan, monotonic() + 1) is plan


def test_r_mode_guard_cancel_and_expired_launch(monkeypatch):
    monkeypatch.setenv(sp.EXACT_RESEARCH_ENV, sp.EXACT_021R_RESEARCH_MODE)
    assert adapter.version() == adapter.TASK021R_ENGINE_VERSION
    for field, value in (("LINEAROPT_MANAGED_ROLE", "worker"), ("CLERK_PUBLISHABLE_KEY", "pk_live_"),
                         ("CLERK_SECRET_KEY", "sk_live_")):
        with monkeypatch.context() as m:
            m.setenv(field, value)
            assert sp.exact_research_mode() is None
    cp = canonical(problem())
    result = hub.run(cp, time_limit=1, is_cancelled=lambda: True)
    assert result["status"] == "CANCELLED" and "cancel_end" in result["timings"]["runtime_021r"]
    result = hub.run(cp, time_limit=.000001, requested=["exact"])
    assert result["status"] != "PROVEN_INFEASIBLE"
    assert all(a["outcome"] == "timeout" for a in result["attempts"])
    assert cert.verify_result(cp, result)
