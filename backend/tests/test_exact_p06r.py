"""Verification suite for TASK 018-P06-R opt-in research candidate (k-p06-r-v1)."""
from collections import Counter
from itertools import product
import multiprocessing as mp
import time
from types import SimpleNamespace

import pytest

from optimization import (
    adapter_cg,
    certification,
    exact_engine,
    exact_k_hub_adapter,
    exact_master_r3,
    exact_p03,
    exact_p06,
    exact_p06r_primal,
    exact_plan_guard,
    exact_residual_exchange,
    exact_stock_allocation,
    hub,
    physical,
    sparse_plan,
)
from optimization.canonical import ProblemIn, canonicalize, objective_key
from optimization.exact_k_budget import Budget
from optimization.solver_process import (
    EXACT_P06_RESEARCH_MODE,
    EXACT_P06R_RESEARCH_MODE,
    EXACT_RESEARCH_ENV,
    exact_research_mode,
)

CAPACITY = SimpleNamespace(cpu_units=4000, memory_bytes=9 * 1024**3)


def _cpu_spin(stop_event):
    x = 1.0
    while not stop_event.is_set():
        x = (x * 1.000001 + 0.12345) % 1e6


def _purchase_problem(parts=8, *, rmin_mm=0, objs=None):
    return canonicalize(ProblemIn(
        stocks=[
            dict(code="A", length_mm=100, unit_cost=30, quantity=6),
            dict(code="B", length_mm=120, unit_cost=34, quantity=8),
            dict(code="C", length_mm=150, unit_cost=55),
        ],
        parts=[dict(code=f"P{i}", length_mm=41 + (i * 5) % 35, quantity=6 + (i % 3)) for i in range(parts)],
        rules=dict(kerf_mm=0, head_trim_mm=0, tail_trim_mm=0, min_remnant_mm=rmin_mm),
        objectives=objs or ["material_cost", "total_stock_length", "stock_count"],
    ))


def _brute_force_best_allocation(cp, plan):
    """Exhaustive oracle over ALL valid fixed-geometry integer stock assignments."""
    stocks = cp["stocks"]
    parts = cp["parts"]
    objs = cp["objectives"]

    shapes = []
    for s, counts, reps in plan:
        load = sum(parts[i]["w"] * c for i, c in enumerate(counts))
        mat = stocks[s]["material"]
        for _ in range(reps):
            shapes.append((mat, tuple(counts), load))

    choices_per_bar = []
    for mat, counts, load in shapes:
        eligible = [si for si, st in enumerate(stocks) if st["avail"] != 0 and st["material"] == mat and st["C"] >= load]
        choices_per_bar.append(eligible)

    best_key = None
    best_plan = None
    for assign in product(*choices_per_bar):
        used = Counter(assign)
        if any(stocks[si]["avail"] is not None and cnt > stocks[si]["avail"] for si, cnt in used.items()):
            continue
        grouped = Counter((si, shapes[idx][1]) for idx, si in enumerate(assign))
        cand = [(si, pat, q) for (si, pat), q in grouped.items()]
        chk = exact_plan_guard.check(cp, cand, time.monotonic() + 2, publication=True)
        if chk is None:
            continue
        key = objective_key(objs, chk.values)
        if best_key is None or key < best_key:
            best_key = key
            best_plan = chk.plan
    return best_key, best_plan


def test_p06r_governance_isolation_and_version_contract(monkeypatch):
    monkeypatch.delenv(EXACT_RESEARCH_ENV, raising=False)
    assert exact_research_mode() is None

    monkeypatch.setenv(EXACT_RESEARCH_ENV, EXACT_P06R_RESEARCH_MODE)
    assert exact_research_mode() == EXACT_P06R_RESEARCH_MODE
    assert exact_k_hub_adapter.version() == exact_k_hub_adapter.P06R_ENGINE_VERSION

    monkeypatch.setenv(EXACT_RESEARCH_ENV, EXACT_P06_RESEARCH_MODE)
    assert exact_k_hub_adapter.version() == exact_k_hub_adapter.P06_ENGINE_VERSION

    for field, value in (
        ("LINEAROPT_MANAGED_ROLE", "worker"),
        ("CLERK_SECRET_KEY", "sk_live_example"),
        ("CLERK_PUBLISHABLE_KEY", "pk_live_example"),
    ):
        monkeypatch.setenv(EXACT_RESEARCH_ENV, EXACT_P06R_RESEARCH_MODE)
        monkeypatch.setenv(field, value)
        assert exact_research_mode() is None
        monkeypatch.delenv(field)


@pytest.mark.parametrize("legacy_fallback", [False, True])
def test_p06r_adapter_keeps_routing_and_version_contract(monkeypatch, legacy_fallback):
    cp = _purchase_problem(2)
    plan = exact_engine.construct(cp, deadline=time.monotonic() + 2)
    assert plan
    calls = []

    monkeypatch.setenv(EXACT_RESEARCH_ENV, EXACT_P06R_RESEARCH_MODE)
    monkeypatch.setattr(exact_p03, "improve", lambda problem, inc, lim: (None, {"grouped": False}))
    monkeypatch.setattr(exact_engine, "solve", lambda problem, rem, inc: calls.append("work") or {"plan": plan})
    monkeypatch.setattr(
        exact_k_hub_adapter,
        "_solve",
        lambda problem, rem, inc, eng: calls.append(eng) or {"status": "feasible", "plan": plan},
    )
    result = exact_k_hub_adapter.solve(cp, 5, plan, legacy_fallback=legacy_fallback)
    assert result["engine"] == exact_k_hub_adapter.P06R_ENGINE_VERSION
    assert calls == ["work" if legacy_fallback else exact_k_hub_adapter.UNIFIED_ENGINE_VERSION]
    assert hub._evaluate(cp, result["plan"])[1]["valid"]


def test_stock_allocation_case_a_exhaustive_brute_force_oracle():
    # Nested stock lengths with non-monotonic unit cost / finite quotas
    cp = canonicalize(ProblemIn(
        stocks=[
            dict(code="S0", length_mm=100, unit_cost=30, quantity=2),
            dict(code="S1", length_mm=120, unit_cost=32, quantity=2),
            dict(code="S2", length_mm=150, unit_cost=55),
        ],
        parts=[
            dict(code="P0", length_mm=95, quantity=2),
            dict(code="P1", length_mm=115, quantity=2),
            dict(code="P2", length_mm=130, quantity=1),
        ],
        objectives=["material_cost", "total_stock_length", "stock_count"],
    ))
    s2 = next(i for i, st in enumerate(cp["stocks"]) if st["code"] == "S2")
    n_parts = len(cp["parts"])
    suboptimal = [
        (s2, tuple(1 if j == idx else 0 for j in range(n_parts)), cp["parts"][idx]["d"])
        for idx in range(n_parts)
    ]
    stats = {}
    actual = exact_stock_allocation.reallocate(cp, suboptimal, time.monotonic() + 2, stats=stats)
    assert stats.get("improved") is True
    actual_chk = exact_plan_guard.check(cp, actual, time.monotonic() + 2, publication=True)
    assert actual_chk is not None
    actual_key = objective_key(cp["objectives"], actual_chk.values)
    oracle_key, _ = _brute_force_best_allocation(cp, suboptimal)
    assert actual_key == oracle_key


def test_stock_allocation_case_b_rmin_cycle_cancel_exhaustive_oracle():
    # rmin=30 makes leftover >=30 count as reusable_remnant (pattern-dependent!)
    cp = canonicalize(ProblemIn(
        stocks=[
            dict(code="S0", length_mm=100, unit_cost=25, quantity=2),
            dict(code="S1", length_mm=130, unit_cost=30, quantity=2),
            dict(code="S2", length_mm=160, unit_cost=52),
        ],
        parts=[
            dict(code="P0", length_mm=90, quantity=2),
            dict(code="P1", length_mm=95, quantity=2),
            dict(code="P2", length_mm=125, quantity=1),
        ],
        rules=dict(kerf_mm=0, head_trim_mm=0, tail_trim_mm=0, min_remnant_mm=30),
        objectives=["material_cost", "reusable_remnant", "scrap_length"],
    ))
    assert cp["rules"]["rmin"] == 3000
    s2 = next(i for i, st in enumerate(cp["stocks"]) if st["code"] == "S2")
    n_parts = len(cp["parts"])
    suboptimal = [
        (s2, tuple(1 if j == idx else 0 for j in range(n_parts)), cp["parts"][idx]["d"])
        for idx in range(n_parts)
    ]
    stats = {}
    actual = exact_stock_allocation.reallocate(cp, suboptimal, time.monotonic() + 2, stats=stats)
    assert stats.get("improved") is True
    actual_chk = exact_plan_guard.check(cp, actual, time.monotonic() + 2, publication=True)
    assert actual_chk is not None
    actual_key = objective_key(cp["objectives"], actual_chk.values)
    oracle_key, _ = _brute_force_best_allocation(cp, suboptimal)
    assert actual_key == oracle_key


def test_stock_allocation_negative_guards_and_distinct_patterns_protection():
    # 1. Stock quota exceeded in input plan -> safely returns input unchanged
    cp = _purchase_problem(3)
    s0 = next(i for i, st in enumerate(cp["stocks"]) if st["avail"] is not None)
    s_unlim = next(i for i, st in enumerate(cp["stocks"]) if st["avail"] is None)
    over_quota = [(s0, tuple(1 if j == i else 0 for j in range(3)), 99 if i == 0 else p["d"])
                  for i, p in enumerate(cp["parts"])]
    assert exact_stock_allocation.reallocate(cp, over_quota, time.monotonic() + 2) is over_quota

    # 2. Large integer > 2**53 -> safely rejected
    huge = [(s_unlim, (1, 0, 0), 2**53 + 7)]
    assert exact_stock_allocation.reallocate(cp, huge, time.monotonic() + 2) is huge

    # 3. Expired deadline -> returns input cleanly without PlanStop
    valid = exact_engine.construct(cp, deadline=time.monotonic() + 2)
    assert exact_stock_allocation.reallocate(cp, valid, time.monotonic() - 1.0) is valid

    # 4. Two identical-cost stocks where splitting patterns would tie cost & worsen distinct_patterns
    cp_ties = canonicalize(ProblemIn(
        stocks=[
            dict(code="S0", length_mm=100, unit_cost=10, quantity=2),
            dict(code="S1", length_mm=100, unit_cost=10, quantity=2),
        ],
        parts=[dict(code="P0", length_mm=50, quantity=4)],
        objectives=["material_cost", "distinct_patterns"],
    ))
    same_tier = [(0, (2,), 1), (1, (2,), 1)]
    out = exact_stock_allocation.reallocate(cp_ties, same_tier, time.monotonic() + 2)
    # Must NEVER worsen objective_key
    before_key = objective_key(cp_ties["objectives"], physical.objective_values(cp_ties, same_tier))
    after_key = objective_key(cp_ties["objectives"], physical.objective_values(cp_ties, out))
    assert after_key <= before_key


def test_q1_primal_portfolio_improves_and_respects_caps():
    cp = _purchase_problem(10)
    s_unlim = next(i for i, st in enumerate(cp["stocks"]) if st["avail"] is None)
    # Weak initial plan putting small parts sparsely onto the expensive unlimited C stock
    weak = [(s_unlim, tuple(1 if j == i else 0 for j in range(10)), p["d"]) for i, p in enumerate(cp["parts"])]
    stats = {}
    proposed = exact_p06r_primal.propose(cp, weak, time.monotonic() + 2, stats=stats)
    assert stats["q1_improved"] is True
    weak_chk = exact_plan_guard.check(cp, weak, time.monotonic() + 2, publication=True)
    prop_chk = exact_plan_guard.check(cp, proposed, time.monotonic() + 2, publication=True)
    assert weak_chk is not None and prop_chk is not None
    assert objective_key(cp["objectives"], prop_chk.values) < objective_key(cp["objectives"], weak_chk.values)

    # Size-cap guard returns incumbent untouched
    big_cp = canonicalize(ProblemIn(
        stocks=[dict(code="S", length_mm=1000, unit_cost=10)],
        parts=[dict(code=f"P{i}", length_mm=100, quantity=1) for i in range(exact_p06r_primal.MAX_PARTS + 1)],
        objectives=["stock_count"],
    ))
    sentinel = []
    assert exact_p06r_primal.propose(big_cp, sentinel, time.monotonic() + 2) is sentinel


def test_q2_missing_warm_columns_and_allocated_master_confirmation():
    cp = canonicalize(ProblemIn(
        stocks=[
            dict(code="A0", material="A", length_mm=100, unit_cost=30, quantity=40),
            dict(code="A1", material="A", length_mm=150, unit_cost=55),
            dict(code="B0", material="B", length_mm=100, unit_cost=28, quantity=40),
            dict(code="B1", material="B", length_mm=150, unit_cost=50),
        ],
        parts=[
            dict(code=f"PA{i}", material="A", length_mm=33 + i * 3, quantity=6) for i in range(6)
        ] + [
            dict(code=f"PB{i}", material="B", length_mm=31 + i * 3, quantity=6) for i in range(6)
        ],
        objectives=["material_cost", "total_stock_length", "stock_count"],
    ))
    inc = exact_p06r_primal.propose(cp, None, time.monotonic() + 2)
    assert inc is not None

    # Create a CG column subset deliberately missing all incumbent columns
    dummy_cols = [
        (1, tuple(1 if j == i else 0 for j in range(12))) for i in range(12)
    ]
    missing = exact_master_r3.missing_warm_columns(cp, dummy_cols, inc, time.monotonic() + 2)
    assert len(missing) > 0

    # Negative: corrupted plan must return empty
    bad_plan = [(0, (999,) + (0,) * 11, 1)]
    assert exact_master_r3.missing_warm_columns(cp, dummy_cols, bad_plan, time.monotonic() + 2) == ()

    # Now drive _allocated_purchase_master through two-stage + reuse + warm_cols + p06r_alloc
    full_cols = dummy_cols + list(missing)
    # Build two snapshots so policy evaluates a proper prefix < full_cols
    snapshots = [(len(dummy_cols), [float(p["d"]) for p in cp["parts"]])]
    x = [0.0] * len(full_cols)
    for col_idx in range(len(dummy_cols), len(full_cols)):
        x[col_idx] = 1.0
    stats = {}
    earlier, current = adapter_cg._allocated_purchase_master(
        cp,
        "material_cost",
        full_cols,
        snapshots,
        x,
        1.5,
        inc,
        stats,
        frozenset({"warm", "allocate", "reuse", "warm_cols"}),
    )
    assert (earlier or current) is not None
    assert stats["warm_start_outcome"] == "accepted_api"
    assert stats["warm_start_native_confirmed"] is True
    if stats.get("master_allocation") == "two_stage":
        assert stats.get("integer_reused_columns", 0) > 0


def test_q3_parity_consolidation_and_rmin_protection():
    # Case 1: two disjoint-width pairs with matching odd parities can only match on parity_index=True
    cp = canonicalize(ProblemIn(
        stocks=[dict(code="S0", length_mm=1000, unit_cost=100)],
        parts=[
            dict(code="P0", length_mm=100, quantity=8),
            dict(code="P1", length_mm=130, quantity=8),
            dict(code="P2", length_mm=170, quantity=4),
            dict(code="P3", length_mm=210, quantity=4),
        ],
        objectives=["stock_count", "distinct_patterns"],
    ))
    # Sorted order: P3(210), P2(170), P1(130), P0(100) with demands (4, 4, 8, 8).
    # Load A = 210+170+130+300 = 810, Load B = 210+170+390+100 = 870; distinct loads, matching odd parities!
    sparse = sparse_plan.encode(cp, [
        (0, (1, 1, 1, 3), 2),
        (0, (1, 1, 3, 1), 2),
    ])
    budget_no_parity = Budget(time.monotonic() + 1, 50_000)
    assert exact_residual_exchange.refine_large(cp, sparse, "distinct_patterns", budget_no_parity, lambda: False,
                                              parity_index=False) is None

    stats = {}
    budget_parity = Budget(time.monotonic() + 1, 50_000)
    consolidated = exact_residual_exchange.refine_large(
        cp, sparse, "distinct_patterns", budget_parity, lambda: False,
        parity_index=True, stats=stats, adaptive_moves=True,
    )
    assert consolidated is not None
    assert stats["moves"] >= 1 and stats["move_cap"] == exact_residual_exchange.ADAPTIVE_MAX_MOVES
    chk = exact_plan_guard.check(cp, consolidated.dense(), time.monotonic() + 2, publication=True)
    assert chk is not None and chk.values["distinct_patterns"] == 1

    # Case 2: rmin > 0 with scrap_length ahead of distinct_patterns must NOT break scrap_length
    cp_rmin = canonicalize(ProblemIn(
        stocks=[dict(code="S0", length_mm=100, unit_cost=100)],
        parts=[dict(code="P0", length_mm=20, quantity=4)],
        rules=dict(kerf_mm=0, head_trim_mm=0, tail_trim_mm=0, min_remnant_mm=50),
        objectives=["stock_count", "scrap_length", "distinct_patterns"],
    ))
    assert cp_rmin["rules"]["rmin"] == 5000
    # Left (3*20=60 -> rem=0, scrap=40) and Right (1*20=20 -> rem=80, scrap=0) have average (2*20=40 -> rem=0, scrap=60)!
    # Total scrap before = 40+0 = 40; midpoint scrap = 2*60 = 120 (worse!). Guard must forbid it!
    bad_merge = sparse_plan.encode(cp_rmin, [(0, (3,), 1), (0, (1,), 1)])
    assert exact_residual_exchange.refine_large(
        cp_rmin, bad_merge, "distinct_patterns", Budget(time.monotonic() + 1, 50_000), lambda: False,
        parity_index=True, adaptive_moves=True,
    ) is None


def test_active_path_proof_work_300ms_and_contention(monkeypatch):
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
    plan = exact_p06r_primal.propose(cp, None, time.monotonic() + 2)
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
        for round_idx in range(5):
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
                child_ready=lambda: False,
            )
    finally:
        stop_burn.set()
        for proc in burners:
            proc.join(timeout=2)
            if proc.is_alive():
                proc.kill()
                proc.join(timeout=1)

    out = policy.output()
    assert out["attempts"] >= 1
    assert out["cpu_s"] <= 0.300
    assert out["wall_s"] <= 0.350
    assert out["budget_exceeded"] is False

    # End-to-end hub.run in k-p06-r-v1 mode
    monkeypatch.setenv(EXACT_RESEARCH_ENV, EXACT_P06R_RESEARCH_MODE)
    result = hub.run(cp, mode="exact", time_limit=5)
    assert result["status"] in ("GLOBAL_OPTIMAL", "FEASIBLE_NOT_PROVEN")
    assert result["verification"]["valid"] is True
    assert certification.verify_result(cp, result)
    assert result["strategy"].get("p06_runtime_contract") is True
    assert result["strategy"].get("p06r_mode") is True
    proof_telemetry = result["strategy"]["p04r_proof"]
    assert proof_telemetry["budget_exceeded"] is False
    assert proof_telemetry["wall_s"] <= 0.300
