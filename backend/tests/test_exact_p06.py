"""Runtime contract assurance tests for opt-in P06 early-proof governance."""
import multiprocessing as mp
import time
from types import SimpleNamespace

import pytest

from optimization import certification, exact_engine, exact_k_hub_adapter, exact_p03, exact_p04, exact_p06, hub
from optimization.canonical import ProblemIn, canonicalize
from optimization.solver_process import EXACT_P06_RESEARCH_MODE, EXACT_RESEARCH_ENV, exact_research_mode

CAPACITY = SimpleNamespace(cpu_units=4000, memory_bytes=9 * 1024**3)


def purchase_problem(parts=8):
    return canonicalize(ProblemIn(
        stocks=[
            dict(code="A", length_mm=100, unit_cost=3, quantity=30),
            dict(code="B", length_mm=150, unit_cost=5),
        ],
        parts=[dict(code=f"P{i}", length_mm=45 + i, quantity=20) for i in range(parts)],
        objectives=["material_cost", "stock_count", "total_stock_length"],
    ))


@pytest.mark.parametrize("field,value", [
    ("LINEAROPT_MANAGED_ROLE", "worker"),
    ("CLERK_SECRET_KEY", "sk_live_example"),
    ("CLERK_PUBLISHABLE_KEY", "pk_live_example"),
])
def test_p06_mode_blocked_in_managed_or_live(field, value, monkeypatch):
    monkeypatch.setenv(EXACT_RESEARCH_ENV, EXACT_P06_RESEARCH_MODE)
    monkeypatch.setenv(field, value)
    assert exact_research_mode() is None


@pytest.mark.parametrize("legacy_fallback", [False, True])
def test_p06_adapter_keeps_routing_and_version_contract(monkeypatch, legacy_fallback):
    cp = purchase_problem(2)
    plan = exact_engine.construct(cp, deadline=time.monotonic() + 2)
    assert plan
    calls = []

    monkeypatch.setenv(EXACT_RESEARCH_ENV, EXACT_P06_RESEARCH_MODE)
    monkeypatch.setattr(exact_p03, "improve", lambda problem, inc, lim: (None, {"grouped": False}))
    monkeypatch.setattr(exact_engine, "solve", lambda problem, rem, inc: calls.append("work") or {"plan": plan})
    monkeypatch.setattr(
        exact_k_hub_adapter,
        "_solve",
        lambda problem, rem, inc, eng: calls.append(eng) or {"status": "feasible", "plan": plan},
    )
    result = exact_k_hub_adapter.solve(cp, 5, plan, legacy_fallback=legacy_fallback)
    assert result["engine"] == exact_k_hub_adapter.P06_ENGINE_VERSION
    assert calls == ["work" if legacy_fallback else exact_k_hub_adapter.UNIFIED_ENGINE_VERSION]
    assert hub._evaluate(cp, result["plan"])[1]["valid"]


def test_controlled_clock_single_absolute_deadline_with_closing_margin(monkeypatch):
    cp = purchase_problem(4)
    initial = certification.initial_proof(cp)
    policy = exact_p06.ProofWork(cp, 5, CAPACITY, {"budget", "memory"})
    clock = {"wall": 100.0, "cpu": 10.0}
    monkeypatch.setattr(exact_p06, "monotonic", lambda: clock["wall"])
    monkeypatch.setattr(exact_p06, "process_time", lambda: clock["cpu"])

    seen = []

    def fake_incumbent(problem, init, key, duals, purchase, search_end, cancel_cb, *, memory=None, deadline=None, budget=None):
        assert budget is None
        assert deadline is not None
        # Prep advanced wall by 3ms; deadline must STILL be anchored at 100.0 + 0.3 - 0.012.
        seen.append((clock["wall"], deadline, search_end))
        clock["wall"] += 0.050
        clock["cpu"] += 0.048
        return None

    # Inject 3ms prep duration before incumbent_proof begins via bounds.scaled.
    orig_scaled = exact_p06.bounds.scaled

    def slow_scaled(values, checkpoint=None):
        if checkpoint:
            checkpoint()
        clock["wall"] += 0.003
        clock["cpu"] += 0.003
        return orig_scaled(values, checkpoint=checkpoint)

    monkeypatch.setattr(exact_p06.bounds, "scaled", slow_scaled)
    monkeypatch.setattr(exact_p04, "incumbent_proof", fake_incumbent)

    key = (20000, 60, 600000)
    duals = {"cg": {"material_cost": [150.0] * len(cp["parts"])}}
    policy.probe(initial, key, duals, {"material_cost": 19999.99}, None, 105.0, 1, lambda: False)

    assert len(seen) == 1
    entered_at, inner_deadline, outer_end = seen[0]
    assert entered_at == pytest.approx(100.003)
    assert inner_deadline == pytest.approx(100.0 + 0.3 - exact_p06.CLOSING_MARGIN_S)
    assert outer_end == 105.0
    out = policy.output()
    assert out["attempts"] == 1
    assert out["non_attempt_events"] == 0
    assert out["prep_wall_s"] == pytest.approx(0.003)
    assert out["work_wall_s"] == pytest.approx(0.050)
    assert out["wall_s"] == pytest.approx(0.053)
    assert out["cpu_s"] == pytest.approx(0.051)
    assert out["budget_exceeded"] is False


def test_budget_exhausted_in_preparation_never_enters_inner_proof(monkeypatch):
    cp = purchase_problem(4)
    initial = certification.initial_proof(cp)
    policy = exact_p06.ProofWork(cp, 5, CAPACITY, {"budget", "memory"})
    clock = {"wall": 10.0, "cpu": 1.0}
    monkeypatch.setattr(exact_p06, "monotonic", lambda: clock["wall"])
    monkeypatch.setattr(exact_p06, "process_time", lambda: clock["cpu"])

    def fail_inner(*args, **kwargs):
        pytest.fail("inner proof should not run after prep exhausts budget")

    def slow_scaled(values, checkpoint=None):
        clock["wall"] += 0.295
        clock["cpu"] += 0.290
        if checkpoint:
            checkpoint()
        return [1] * len(values)

    monkeypatch.setattr(exact_p06.bounds, "scaled", slow_scaled)
    monkeypatch.setattr(exact_p04, "incumbent_proof", fail_inner)

    result = policy.probe(
        initial,
        (20000, 60, 600000),
        {"cg": {"material_cost": [150.0] * len(cp["parts"])}},
        {"material_cost": 19999.99},
        None,
        15.0,
        1,
        lambda: False,
    )
    assert result is None
    out = policy.output()
    assert out["attempts"] == 0
    assert out["non_attempt_events"] == 1
    assert out["non_attempt_reasons"] == {"budget_exhausted_in_prep": 1}
    assert out["wall_s"] == pytest.approx(0.295)
    assert out["cpu_s"] == pytest.approx(0.290)
    assert out["budget_exceeded"] is False


def test_duplicate_witness_charges_prep_cost_and_skips_inner(monkeypatch):
    cp = purchase_problem(3)
    initial = certification.initial_proof(cp)
    policy = exact_p06.ProofWork(cp, 5, CAPACITY, {"budget", "memory"})
    clock = {"wall": 0.0, "cpu": 0.0}
    monkeypatch.setattr(exact_p06, "monotonic", lambda: clock["wall"])
    monkeypatch.setattr(exact_p06, "process_time", lambda: clock["cpu"])

    orig_scaled = exact_p06.bounds.scaled

    def timed_scaled(values, checkpoint=None):
        clock["wall"] += 0.004
        clock["cpu"] += 0.004
        return orig_scaled(values, checkpoint=checkpoint)

    calls = []

    def fake_inner(*args, **kwargs):
        calls.append(True)
        clock["wall"] += 0.010
        clock["cpu"] += 0.010
        return None

    monkeypatch.setattr(exact_p06.bounds, "scaled", timed_scaled)
    monkeypatch.setattr(exact_p04, "incumbent_proof", fake_inner)

    key = (20000, 60, 600000)
    duals1 = {"cg": {"material_cost": [150.0] * len(cp["parts"])}}
    duals2 = {"cg": {"material_cost": [150.0 + 1e-12] * len(cp["parts"])}}
    policy.probe(initial, key, duals1, {"material_cost": 19999.99}, None, 5.0, 1, lambda: False)
    policy.probe(initial, key, duals2, {"material_cost": 19999.99}, None, 5.0, 1, lambda: False)

    out = policy.output()
    assert len(calls) == 1
    assert out["attempts"] == 1
    assert out["non_attempt_events"] == 1
    assert out["non_attempt_reasons"] == {"no_progress": 1}
    # Both probes paid 4ms prep + first probe paid 10ms inner = 18ms total.
    assert out["prep_wall_s"] == pytest.approx(0.008)
    assert out["wall_s"] == pytest.approx(0.018)


def test_cancellation_paths_discard_proof_and_preserve_prior_state(monkeypatch):
    cp = purchase_problem(2)
    initial = certification.initial_proof(cp)
    policy = exact_p06.ProofWork(cp, 5, CAPACITY, {"budget", "memory"})

    # 1) Cancelled before prep
    assert policy.probe(initial, (20000, 60, 600000), {}, {}, None, time.monotonic() + 5, 1, lambda: True) is None
    assert policy.output()["non_attempt_reasons"].get("cancelled") == 1

    # 2) Cancelled during inner proof -> returned proof MUST be discarded
    cancel_flag = {"now": False}

    def cancelling_inner(problem, init, key, duals, purchase, search_end, stop_cb, **kwargs):
        cancel_flag["now"] = True
        assert stop_cb() is True
        return {
            "version": certification.VERSION,
            "guarantee": "independent_global",
            "levels_proven": 3,
            "certificates": list(init["certificates"]),
            "unconditional_bounds": {"material_cost": 20000},
            "conditional_bounds": [],
        }

    monkeypatch.setattr(exact_p04, "incumbent_proof", cancelling_inner)
    res = policy.probe(
        initial,
        (20000, 60, 600000),
        {"cg": {"material_cost": [150.0, 150.0]}},
        {"material_cost": 19999.99},
        None,
        time.monotonic() + 5,
        1,
        lambda: cancel_flag["now"],
    )
    assert res is None
    assert policy.levels == 0 and policy.best == {}
    assert policy.events[-1]["stop_reason"] == "cancelled"


def test_invalid_or_mismatched_witness_envelope_never_accepted(monkeypatch):
    cp = purchase_problem(2)
    initial = certification.initial_proof(cp)
    policy = exact_p06.ProofWork(cp, 5, CAPACITY, {"budget", "memory"})

    forgeries = [
        {"guarantee": "independent_global", "levels_proven": 3, "certificates": []},
        {
            "guarantee": "independent_global",
            "levels_proven": 3,
            "certificates": [{"format": "relaxation/v2", "canonical_hash": "wrong-hash"}],
            "unconditional_bounds": {"material_cost": 999999},
        },
        {"guarantee": "invented", "levels_proven": 1, "certificates": initial["certificates"]},
    ]

    for idx, forged in enumerate(forgeries):
        monkeypatch.setattr(exact_p04, "incumbent_proof", lambda *a, f=forged, **kw: f)
        out = policy.probe(
            initial,
            (20000, 60, 600000),
            {"cg": {"material_cost": [150.0 + idx, 150.0]}},
            {"material_cost": 19999.99},
            None,
            time.monotonic() + 5,
            1,
            lambda: False,
        )
        assert out is None
        assert policy.levels == 0 and policy.best == {}
        assert policy.events[-1]["stop_reason"] == "invalid_witness_discarded"


def test_ready_solver_child_preempts_early_proof_without_poisoning_seen(monkeypatch):
    cp = purchase_problem(3)
    initial = certification.initial_proof(cp)
    policy = exact_p06.ProofWork(cp, 5, CAPACITY, {"budget", "memory"})
    ready = {"flag": False}

    def slow_inner(problem, init, key, duals, purchase, search_end, stop_cb, *, deadline=None, **kwargs):
        assert stop_cb() is False
        ready["flag"] = True
        assert stop_cb() is True
        return None

    monkeypatch.setattr(exact_p04, "incumbent_proof", slow_inner)
    key = (20000, 60, 600000)
    duals = {"cg": {"material_cost": [150.0] * len(cp["parts"])}}
    policy.probe(
        initial, key, duals, {"material_cost": 19999.99}, None, time.monotonic() + 5, 1, lambda: False,
        child_ready=lambda: ready["flag"],
    )
    assert policy.events[-1]["child_preempted"] is True
    assert policy.events[-1]["stop_reason"] == "child_ready"
    # Preemption must not mark stamp as seen, so a follow-up probe can resume.
    ready["flag"] = False
    policy.probe(
        initial, key, duals, {"material_cost": 19999.99}, None, time.monotonic() + 5, 1, lambda: False,
        child_ready=lambda: ready["flag"],
    )
    assert policy.output()["attempts"] == 2


def _cpu_spin(stop_event):
    x = 0
    while not stop_event.is_set():
        x = (x + 1) & 0xFFFF


def test_cumulative_multi_call_and_cpu_contention_honor_real_300ms_cap():
    cp = canonicalize(ProblemIn(
        stocks=[
            {"code": f"S{i}", "material": f"M{i % 2}", "length_mm": 5500 + i * 100, "quantity": 40, "unit_cost": 100 + i}
            for i in range(6)
        ],
        parts=[
            {"code": f"P{i}", "material": f"M{i % 2}", "length_mm": 300 + (i * 37) % 1400, "quantity": 12 + i % 5}
            for i in range(80)
        ],
        objectives=["material_cost", "total_stock_length", "stock_count"],
    ))
    initial = certification.initial_proof(cp)
    plan = exact_engine.construct(cp, deadline=time.monotonic() + 2)
    assert plan
    _, report, key = hub._evaluate(cp, plan)
    assert report["valid"]

    policy = exact_p06.ProofWork(cp, 5, CAPACITY, {"budget", "memory"})
    ctx = mp.get_context("spawn")
    stop_burn = ctx.Event()
    burners = [ctx.Process(target=_cpu_spin, args=(stop_burn,), daemon=True) for _ in range(2)]
    for proc in burners:
        proc.start()
    try:
        for round_idx in range(6):
            duals = {"cg": {"material_cost": [float(10 + round_idx + (i % 7)) for i in range(len(cp["parts"]))]}}
            policy.probe(
                initial,
                key,
                duals,
                {"material_cost": float(key[0])},
                None,
                time.monotonic() + 4.5,
                1,
                lambda: False,
            )
    finally:
        stop_burn.set()
        for proc in burners:
            proc.join(timeout=2)
            if proc.is_alive():
                proc.kill()
                proc.join(timeout=1)

    out = policy.output()
    assert out["cpu_s"] <= 0.300
    assert out["wall_s"] <= 0.350
    assert out["attempts"] >= 1
    assert out["prep_wall_s"] + out["work_wall_s"] == pytest.approx(out["wall_s"], abs=1e-4)


def test_cumulative_multi_call_uncontended_honors_strict_300ms_cap():
    cp = canonicalize(ProblemIn(
        stocks=[
            {"code": f"S{i}", "material": f"M{i % 2}", "length_mm": 5500 + i * 100, "quantity": 40, "unit_cost": 100 + i}
            for i in range(6)
        ],
        parts=[
            {"code": f"P{i}", "material": f"M{i % 2}", "length_mm": 300 + (i * 37) % 1400, "quantity": 12 + i % 5}
            for i in range(80)
        ],
        objectives=["material_cost", "total_stock_length", "stock_count"],
    ))
    initial = certification.initial_proof(cp)
    plan = exact_engine.construct(cp, deadline=time.monotonic() + 2)
    assert plan
    _, report, key = hub._evaluate(cp, plan)
    assert report["valid"]

    policy = exact_p06.ProofWork(cp, 5, CAPACITY, {"budget", "memory"})
    for round_idx in range(6):
        duals = {"cg": {"material_cost": [float(10 + round_idx + (i % 7)) for i in range(len(cp["parts"]))]}}
        policy.probe(
            initial,
            key,
            duals,
            {"material_cost": float(key[0])},
            None,
            time.monotonic() + 4.5,
            1,
            lambda: False,
        )

    out = policy.output()
    assert out["wall_s"] <= 0.300
    assert out["budget_exceeded"] is False
    assert out["attempts"] >= 1
    assert out["prep_wall_s"] + out["work_wall_s"] == pytest.approx(out["wall_s"], abs=1e-4)


def test_real_hub_p06_mode_collects_ready_child_and_certifies(monkeypatch):
    monkeypatch.setenv(EXACT_RESEARCH_ENV, EXACT_P06_RESEARCH_MODE)
    cp = canonicalize(ProblemIn(
        stocks=[
            {"code": "S0", "material": "A", "length_mm": 5500, "quantity": 25, "unit_cost": 100},
            {"code": "S1", "material": "A", "length_mm": 5700, "quantity": 25, "unit_cost": 103},
            {"code": "S2", "material": "B", "length_mm": 5600, "quantity": 25, "unit_cost": 99},
            {"code": "S3", "material": "B", "length_mm": 5800, "unit_cost": 105},
        ],
        parts=[
            {"code": f"P{i}", "material": "A" if i % 2 == 0 else "B", "length_mm": 400 + (i * 41) % 1500, "quantity": 8}
            for i in range(40)
        ],
        objectives=["material_cost", "total_stock_length", "stock_count"],
    ))
    result = hub.run(cp, mode="exact", time_limit=5)
    assert result["status"] in ("GLOBAL_OPTIMAL", "FEASIBLE_NOT_PROVEN")
    assert result["verification"]["valid"] is True
    assert certification.verify_result(cp, result)
    assert result["strategy"].get("p06_runtime_contract") is True
    proof_telemetry = result["strategy"]["p04r_proof"]
    assert proof_telemetry["budget_exceeded"] is False
    assert proof_telemetry["wall_s"] <= 0.300
