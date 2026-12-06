"""Independent checks for P04-R proof admission, reuse and primal protection."""
from copy import deepcopy
from time import monotonic
from types import SimpleNamespace

import pytest

from optimization import adapter_cg, certification, exact_p04, exact_p04r, exact_t_purchase, exact_u_proof, hub
from optimization.canonical import ProblemIn, canonicalize
from optimization.solver_process import EXACT_P04R_RESEARCH_MODE, EXACT_RESEARCH_ENV, exact_research_mode


CAPACITY = SimpleNamespace(cpu_units=4000, memory_bytes=9 * 1024**3)


def purchase_problem():
    return canonicalize(ProblemIn(
        stocks=[dict(code="A", length_mm=100, unit_cost=3, quantity=30),
                dict(code="B", length_mm=150, unit_cost=5)],
        parts=[dict(code="P", length_mm=50, quantity=120)],
        objectives=["material_cost", "stock_count", "total_stock_length"],
    ))


@pytest.mark.parametrize("field,value", [
    ("LINEAROPT_MANAGED_ROLE", "worker"),
    ("CLERK_SECRET_KEY", "sk_live_example"),
    ("CLERK_PUBLISHABLE_KEY", "pk_live_example"),
])
def test_mode_remains_inaccessible_for_managed_and_live(field, value, monkeypatch):
    monkeypatch.setenv(EXACT_RESEARCH_ENV, EXACT_P04R_RESEARCH_MODE)
    monkeypatch.setenv(field, value)
    assert exact_research_mode() is None


def test_policy_defers_when_primal_evidence_is_far_from_the_dual_hint(monkeypatch):
    cp = purchase_problem()
    policy = exact_p04r.ProofWork(cp, 5, CAPACITY, {"budget"})
    initial = certification.initial_proof(cp)

    def reject(*args, **kwargs):
        pytest.fail("low-utility proof unexpectedly consumed the search window")

    monkeypatch.setattr(exact_p04, "incumbent_proof", reject)
    key = (20000, 60, 600000)
    assert policy.probe(initial, key, {"cg": {"material_cost": [151.0]}}, {"material_cost": 18900.0},
                        None, monotonic() + .55, 1, lambda: False) is None
    assert policy.output()["wall_s"] == policy.output()["attempts"] == 0
    assert policy.events[-1]["action"] == "deferred"


def test_high_utility_respects_cumulative_cap_and_cancellation(monkeypatch):
    cp = purchase_problem()
    initial = certification.initial_proof(cp)
    policy = exact_p04r.ProofWork(cp, 5, CAPACITY, {"budget"})
    now = 0.0
    allowances = []
    monkeypatch.setattr(exact_p04r, "monotonic", lambda: now)

    def probe(*args, **kwargs):
        nonlocal now
        allowances.append(kwargs["budget"])
        now += kwargs["budget"] / 2
        return None

    monkeypatch.setattr(exact_p04, "incumbent_proof", probe)
    for trial in range(12):
        policy.probe(initial, (20000, 60, 600000), {"cg": {"material_cost": [150.0]}},
                     {"material_cost": 19999.99}, None, 5, 1, lambda: False)
    assert 1 < len(allowances) < 12 and allowances[0] == pytest.approx(.3)
    assert policy.wall <= .3 and allowances == sorted(allowances, reverse=True)
    attempts = len(policy.events)
    assert policy.probe(initial, (20000, 60, 600000), {}, {}, None, 5, 1, lambda: True) is None
    assert len(policy.events) == attempts


def test_repeated_normalized_witness_is_not_retried(monkeypatch):
    cp = purchase_problem()
    initial = certification.initial_proof(cp)
    policy = exact_p04r.ProofWork(cp, 30, CAPACITY, {"memory"})
    calls = []

    def probe(*args, **kwargs):
        calls.append(args[2])
        return None

    monkeypatch.setattr(exact_p04, "incumbent_proof", probe)
    key = (20000, 60, 600000)
    for proposal in (151.25, 151.25 + 1e-12, 152.25):
        policy.probe(initial, key, {"cg": {"material_cost": [proposal]}}, {}, None, monotonic()+4, 1, lambda: False)
    assert calls == [key, key]
    assert [e["action"] for e in policy.events] == ["legacy", "no_progress", "legacy"]


def test_memory_reuses_independently_checked_conditional_purchase_evidence():
    cp = purchase_problem()
    initial = certification.initial_proof(cp)
    witness = exact_t_purchase.witness(cp)
    key = (19000, 50, 600000)
    memory = exact_p04r.WitnessMemory(cp)
    before = exact_u_proof.probe(cp, initial, key, witness, monotonic() + 2, None, proof_memory=memory)
    assert before["levels_proven"] == 3
    retained = memory.seed(key, [])
    assert any(c.get("prefix") for c in retained)
    combined = certification.certify(cp, key, enumerate_small=False, initial=initial, proof_memory=memory)
    assert combined["levels_proven"] == 3
    assert certification.evaluate_certificates(cp, combined["certificates"], key)["levels_proven"] == 3
    assert not any(c.get("prefix") for c in memory.seed((19100, 50, 600000), []))
    assert exact_p04r.WitnessMemory(cp).seed(key, []) == []
    changed = deepcopy(cp)
    changed["stocks"][0]["avail"] = 1
    changed["hash"] = certification.snapshot_hash(changed)
    assert not memory.for_problem(changed)
    with pytest.raises(certification.Uncertified):
        certification.evaluate_certificates(changed, combined["certificates"], key)


def test_reused_pricing_still_enters_independent_terminal_replay(monkeypatch):
    cp = purchase_problem()
    init = certification.initial_proof(cp)
    memory = exact_p04r.WitnessMemory(cp)
    search = {"cg": {"material_cost": [150.0]}}
    key = (19000, 50, 600000)
    first = certification.certify(cp, key, search, enumerate_small=False, initial=init, proof_memory=memory)
    assert any(c["format"] in certification.FARLEY_FORMATS for c in first["certificates"])
    assert memory.pricing
    check = certification.check_certificate
    checked = []

    def track(cp, certificate, *args, **kwargs):
        checked.append(certificate["format"])
        return check(cp, certificate, *args, **kwargs)

    monkeypatch.setattr(certification, "check_certificate", track)
    second = certification.certify(cp, key, search, enumerate_small=False, initial=init, proof_memory=memory)
    assert memory.reuses and any(name in certification.FARLEY_FORMATS for name in checked)
    replay = certification.evaluate_certificates(cp, second["certificates"], key)
    assert replay["levels_proven"] >= first["levels_proven"]
    bad = deepcopy(second["certificates"])
    farley = next(c for c in bad if c["format"] in certification.FARLEY_FORMATS)
    farley["format"] = "farley/v999"
    with pytest.raises(certification.Uncertified):
        certification.evaluate_certificates(cp, bad, key)


@pytest.mark.parametrize("hint", [float("nan"), 10**400, [], "19000", True])
def test_bad_scheduling_hint_cannot_spend_proof_budget(hint):
    cp = purchase_problem()
    work = exact_p04r.ProofWork(cp, 5, CAPACITY, {"budget"})
    assert work.probe(certification.initial_proof(cp), (20000,60,600000), {"cg":{"material_cost":[155.0]}},
                      {"material_cost":hint}, None, monotonic()+2, 1, lambda:False) is None


def test_equal_objective_tiebreak_is_order_independent():
    a = {"key": (2, -300), "solver": "exact", "plan": [(0, (2,), 2)]}
    b = {"key": (2, -300), "solver": "cg", "plan": [(0, (1,), 4)]}
    worse = {"key": (2, -290), "solver": "a", "plan": []}
    assert hub._best_candidate([a, b, worse], True) is hub._best_candidate([worse, b, a], True)
    assert hub._best_candidate([a, b, worse], True) is b


def test_support_repair_preserves_all_fixed_values_and_exact_demands():
    cp = canonicalize(ProblemIn(
        stocks=[{"code": "S", "length_mm": 100, "unit_cost": 6}],
        parts=[{"code": c, "length_mm": 25, "quantity": 4} for c in ("A","B")],
        objectives=["material_cost","stock_count","distinct_patterns"],
    ))
    plan = [(0,(3,1),1),(0,(1,3),1)]
    pub, report, key = hub._evaluate(cp, plan)
    candidate = {"key":key,"report":report,"published":pub,"plan":plan,"solver":"constructive"}
    proof = certification.certify(cp, key, enumerate_small=False)
    improved, evidence = hub._refine_residual(cp, candidate, proof, monotonic()+1, lambda:False, protect_support=True)
    assert improved["key"] == (*key[:2],1) and improved["report"]["valid"]
    assert certification.evaluate_certificates(cp, evidence["certificates"], improved["key"])["levels_proven"] >= proof["levels_proven"]


def test_cancellation_wins_even_after_prelaunch_optimum(monkeypatch):
    monkeypatch.setenv(EXACT_RESEARCH_ENV, EXACT_P04R_RESEARCH_MODE)
    cp = canonicalize(ProblemIn(stocks=[{"code":"S","length_mm":100}], parts=[{"code":"A","length_mm":50,"quantity":4}],
                                objectives=["stock_count"]))
    cancelled = False

    def event(value):
        nonlocal cancelled
        if value["stage"] == "VERIFYING":
            cancelled = True

    result = hub.run(cp, time_limit=3, on_event=event, is_cancelled=lambda:cancelled)
    assert result["status"] == "CANCELLED" and "plan" not in result


def test_short_purchase_redistributes_master_share_without_moving_pricing_deadlines(monkeypatch):
    cp = canonicalize(ProblemIn(
        stocks=[{"code": "S0", "material": "A", "length_mm": 100, "quantity": 3, "unit_cost": 2},
                {"code": "S1", "material": "B", "length_mm": 120, "unit_cost": 3}],
        parts=[{"code": "P0", "material": "A", "length_mm": 50, "quantity": 4},
               {"code": "P1", "material": "B", "length_mm": 60, "quantity": 4}],
        objectives=["material_cost", "stock_count", "total_stock_length"],
    ))
    plan = [(0, (2, 0), 2), (1, (0, 2), 2)]
    columns = [(stock, counts) for stock, counts, _ in plan]
    pricing_deadlines, master_times = [], []

    def price(cp, objective, deadline, stats, pool, **kwargs):
        pricing_deadlines.append(deadline)
        return [1.0, 1.0], [2, 2], 1.0, columns

    def integer(cp, objective, columns, time_limit, stats):
        master_times.append(time_limit)
        return plan

    monkeypatch.setattr(adapter_cg, "time", SimpleNamespace(monotonic=lambda: 0.0))
    monkeypatch.setattr(adapter_cg, "_cg", price)
    monkeypatch.setattr(adapter_cg, "_restricted_ip", integer)
    _ = adapter_cg._solve(cp, 5, plan)
    result = adapter_cg._solve(cp, 5, plan, quality_primal=True)

    assert pricing_deadlines[:3] == pricing_deadlines[3:]
    assert master_times[0] < master_times[1] < pricing_deadlines[1]
    assert result["model"]["primary_master_extra_s"] == pytest.approx(master_times[1] - master_times[0])
    _, report, _ = hub._evaluate(cp, result["plan"])
    assert report["valid"]


@pytest.mark.parametrize("legacy_fallback", [False, True])
def test_p04r_child_keeps_p04_routing_contract(monkeypatch, legacy_fallback):
    from optimization import exact_engine, exact_k_hub_adapter, exact_p03

    cp = purchase_problem()
    plan = exact_engine.construct(cp, deadline=monotonic() + 2)
    assert plan
    grouped_decision = {"reason": "unavailable"}
    calls = []

    def grouped(problem, incumbent, limit):
        assert problem is cp and incumbent is plan and limit == 8
        calls.append("grouped")
        return None, grouped_decision

    def work_bounded(problem, remaining, incumbent):
        assert problem is cp and incumbent is plan and 0 < remaining <= 8
        calls.append("work_bounded")
        return {"plan": plan, "nodes": 7}

    def unified(problem, remaining, incumbent, engine):
        assert problem is cp and incumbent is plan and 0 < remaining <= 8
        assert engine == exact_k_hub_adapter.UNIFIED_ENGINE_VERSION
        calls.append("unified")
        return {"status": "feasible", "plan": plan}

    monkeypatch.setenv(EXACT_RESEARCH_ENV, EXACT_P04R_RESEARCH_MODE)
    monkeypatch.setattr(exact_p03, "improve", grouped)
    monkeypatch.setattr(exact_engine, "solve", work_bounded)
    monkeypatch.setattr(exact_k_hub_adapter, "_solve", unified)
    result = exact_k_hub_adapter.solve(cp, 8, plan, legacy_fallback=legacy_fallback)

    assert calls == ["grouped", "work_bounded" if legacy_fallback else "unified"]
    assert result["engine"] == exact_k_hub_adapter.P04R_ENGINE_VERSION
    assert result["plan"] == plan and result["p03"] == grouped_decision
    _, checked, _ = hub._evaluate(cp, result["plan"])
    assert checked["valid"]
