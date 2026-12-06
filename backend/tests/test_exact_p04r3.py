from itertools import product
from math import nan
from time import monotonic

import pytest

from optimization import adapter_cg, exact_plan_guard, exact_residual_exchange
from optimization.canonical import ProblemIn, canonicalize
from optimization.exact_k_budget import Budget, Stop
from optimization.exact_master_r3 import CoveringIncumbent, MasterTransition, prepare_start, read_native
from optimization.solver_process import EXACT_P04R3_RESEARCH_MODE, EXACT_RESEARCH_ENV, exact_research_mode


def problem(demand=(3, 2), quota=4, *, distinct=False, cross_material=False):
    return canonicalize(ProblemIn.model_validate({
        "parts": [{"code": code, "material": "M2" if cross_material and i else "M",
                   "length_mm": 600 + i * 100, "quantity": quantity}
                  for i, (code, quantity) in enumerate(zip(("A", "B"), demand, strict=True))],
        "stocks": [{"code": "S", "material": "M", "length_mm": 1600, "quantity": quota, "unit_cost": 100}],
        "rules": {"kerf_mm": 4, "head_trim_mm": 4, "tail_trim_mm": 4, "min_remnant_mm": 0},
        "objectives": ["stock_count", "distinct_patterns"] if distinct else ["material_cost", "stock_count"],
    }))


def test_trimmed_column_can_disappear_while_cover_variables_continue():
    cp = problem((2, 3))
    cols = [(0, (2, 0)), (0, (0, 2)), (0, (1, 1))]
    covering = CoveringIncumbent(cp, "material_cost", ((0, (2, 0), 2), (0, (0, 2), 1)))
    physical = adapter_cg._trim(cp, covering.rows)
    end = monotonic() + 2
    assert exact_plan_guard.check(cp, covering.rows, end) is None
    assert exact_plan_guard.check(cp, physical, end) is not None
    assert prepare_start(cp, "material_cost", cols, None, physical, end) == (None, "missing_column", "physical")
    assert prepare_start(cp, "material_cost", cols, covering, None, end) == ([2, 1, 0], "ready", "covering")


@pytest.mark.parametrize("rows, cols, reason", [
    (((0, (2, 0), 4), (0, (0, 2), 1)), [(0, (2, 0)), (0, (0, 2))], "stock_quota"),
    (((0, (2, 0), 2),), [(0, (2, 0)), (0, (0, 2))], "uncovered_demand"),
    (((0, (2, 0), 2), (0, (0, 2), 1)), [(0, (2, 0)), (0, (2, 0))], "duplicate_column"),
    (((0, (2, 0), 1), (0, (2, 0), 1)), [(0, (2, 0)), (0, (0, 2))], "duplicate_column"),
    (((0, (3, 0), 1), (0, (0, 2), 1)), [(0, (3, 0)), (0, (0, 2))], "invalid_coefficient"),
    (((0, (2, -1), 1),), [(0, (2, -1))], "invalid_coefficient"),
    (((0, (2, 0), 2**53+1),), [(0, (2, 0))], "representation_limit"),
])
def test_covering_hint_fails_closed(rows, cols, reason):
    cp = problem()
    raw = CoveringIncumbent(cp, "material_cost", rows)
    assert prepare_start(cp, "material_cost", cols, raw, None, monotonic()+1) == (None, reason, "covering")


def test_hints_bind_to_the_private_model_and_cancel_on_deadline():
    cp = problem(cross_material=True)
    cols = [(0, (2, 0)), (0, (0, 2))]
    raw = CoveringIncumbent(cp, "material_cost", ((0, (2, 0), 2), (0, (0, 2), 1)))
    now = monotonic()
    assert prepare_start(dict(cp), "material_cost", cols, raw, None, now+1)[1] == "model_mismatch"
    assert prepare_start(cp, "stock_count", cols, raw, None, now+1)[1] == "model_mismatch"
    assert prepare_start(cp, "material_cost", cols, raw, None, now)[1] == "deadline"
    assert prepare_start(cp, "material_cost", cols, raw, None, now+1)[1] == "incompatible_material"


@pytest.mark.parametrize("values", [(1.01,), (nan,), (-1.0,), (float(2**54),), (1., 2.)])
def test_native_variable_admission(values):
    assert read_native(problem(), "material_cost", [(0, (2, 0))], values) is None


def test_real_highs_carries_cover_and_reuses_only_the_matching_prefix():
    cp = problem()
    cols = [(0, (2, 0)), (0, (0, 2))]
    first = MasterTransition(keep_model=True)
    end = monotonic()+1
    earlier = adapter_cg._restricted_ip(cp, "material_cost", cols, .25, {}, recovery_end=end, transition=first)
    assert earlier and first.output and first.reusable
    assert exact_plan_guard.check(cp, first.output.rows, end) is None
    assert exact_plan_guard.check(cp, earlier, end)
    step = MasterTransition(previous=first.output, reusable=first.reusable)
    stats = {}
    candidate = adapter_cg._restricted_ip(cp, "material_cost", [*cols, (0, (1, 1))], .25, stats,
                                         recovery_end=end, transition=step)
    assert candidate and exact_plan_guard.check(cp, candidate, end)
    assert stats["purchase_master_warm_start"] is True
    assert stats["warm_start_source"] == "covering"
    assert stats["integer_reused_columns"] == 2
    assert stats["integer_appended_columns"] == 1
    assert isinstance(stats["warm_start_native_confirmed"], bool)


def test_parity_compaction_preserves_code_and_stock_against_small_oracle():
    cp = problem((2, 2), distinct=True)
    source = [(0, (2, 0), 1), (0, (0, 2), 1)]
    possible = [a for a in product(range(3), repeat=2) if 0 < sum(a)
                and sum(p["w"] * n for p,n in zip(cp["parts"],a,strict=True)) <= cp["stocks"][0]["C"]]
    minimum = min(len({a,b}) for a,b in product(possible,repeat=2) if tuple(x+y for x,y in zip(a,b,strict=True))==(2,2))
    stats = {}
    result = exact_residual_exchange.refine_large(cp, source, "distinct_patterns", Budget(monotonic()+1,100),
                                                  lambda:False, parity_index=True, stats=stats)
    checked = exact_plan_guard.check(cp,result.dense(),monotonic()+1)
    assert checked.values["stock_count"]==2 and checked.values["material_cost"]==20_000
    assert checked.values["distinct_patterns"]==minimum==1
    assert stats["moves"]==1
    assert source==[(0,(2,0),1),(0,(0,2),1)]


def test_compaction_interruption_cannot_change_the_incumbent():
    cp = problem((2, 2), distinct=True)
    source = [(0, (2, 0), 1), (0, (0, 2), 1)]
    assert exact_residual_exchange.refine_large(cp,source,"distinct_patterns",Budget(monotonic()+1,100),
                                                 lambda:True,parity_index=True) is None
    with pytest.raises(Stop):
        exact_residual_exchange.refine_large(cp,source,"distinct_patterns",Budget(monotonic()+1,1),
                                               lambda:False,parity_index=True)
    assert source==[(0,(2,0),1),(0,(0,2),1)]


@pytest.mark.parametrize(("key","value"), [
    ("LINEAROPT_MANAGED_ROLE","worker"), ("CLERK_SECRET_KEY","sk_live_example"), ("CLERK_PUBLISHABLE_KEY","pk_live_example"),
])
def test_r3_remains_operator_only(monkeypatch,key,value):
    monkeypatch.setenv(EXACT_RESEARCH_ENV,EXACT_P04R3_RESEARCH_MODE)
    assert exact_research_mode()==EXACT_P04R3_RESEARCH_MODE
    monkeypatch.setenv(key,value)
    assert exact_research_mode() is None
