"""Independent purchase and warm-start checks for the opt-in R2 adapter."""
from functools import lru_cache
from itertools import product
from time import monotonic

import pytest

from optimization import adapter_cg, exact_engine, exact_k_hub_adapter, exact_p03, exact_plan_guard, hub
from optimization.exact_k_budget import Budget
from optimization.exact_purchase_r2 import _pairs, _replacement, repair
from optimization.canonical import ProblemIn, canonicalize, objective_key
from optimization.solver_process import EXACT_P04R2_RESEARCH_MODE, EXACT_RESEARCH_ENV, exact_research_mode


def case(limit=1):
    return canonicalize(ProblemIn(
        parts=[{"code": "A", "length_mm": 70, "quantity": 1, "material": "X"},
               {"code": "B", "length_mm": 40, "quantity": 1, "material": "X"},
               {"code": "C", "length_mm": 60, "quantity": 1, "material": "X"},
               {"code": "D", "length_mm": 85, "quantity": 1, "material": "Y"}],
        stocks=[{"code": "CHEAP", "length_mm": 100, "quantity": limit, "unit_cost": 4, "material": "X"},
                {"code": "REG", "length_mm": 120, "unit_cost": 5, "material": "X"},
                {"code": "LONG", "length_mm": 125, "unit_cost": 7, "material": "X"},
                {"code": "OTHER", "length_mm": 110, "unit_cost": 6, "material": "Y"}],
        rules={"kerf_mm":3,"head_trim_mm":1,"tail_trim_mm":1},
        constraints=[{"type":"max_pieces_per_pattern","value":2}],
        objectives=["material_cost", "total_stock_length", "stock_count"],
    ))


def row(cp, stock, *parts):
    s=next(i for i,x in enumerate(cp["stocks"]) if x["code"]==stock)
    return s,tuple(parts.count(p["code"]) for p in cp["parts"]),1


def brute_cost(cp):
    demand=tuple(p["d"] for p in cp["parts"])
    quotas=tuple(s["avail"] if s["avail"] is not None else sum(demand) for s in cp["stocks"])
    patterns=[]
    for j, s in enumerate(cp["stocks"]):
        for shape in product(*(range(n+1) for n in demand)):
            if not 0 < sum(shape)<=2:
                continue
            if any(n and p["material"]!=s["material"] for p,n in zip(cp["parts"],shape)):
                continue
            if sum(p["w"]*n for p,n in zip(cp["parts"],shape))<=s["C"]:
                patterns.append((j,shape))

    @lru_cache(None)
    def search(left, available):
        if not any(left):
            return (0,0,0)
        options=[]
        for j,shape in patterns:
            if available[j] and all(n<=d for n,d in zip(shape,left)):
                rest=search(tuple(d-n for d,n in zip(left,shape)),
                            tuple(n-int(i==j) for i,n in enumerate(available)))
                if rest:
                    options.append(tuple(a+b for a,b in zip(rest,(cp["stocks"][j]["cost"],cp["stocks"][j]["L"],1))))
        return min(options, default=None)
    return search(demand,quotas)


def test_indexed_exchange_matches_small_inventory_oracle():
    cp=case()
    plan=[row(cp,"LONG","A","B"),row(cp,"REG","C"),row(cp,"OTHER","D")]
    prior=exact_plan_guard.check(cp,plan,monotonic()+1)
    repaired, stats=repair(cp,plan,monotonic()+1)
    _, physical, _=hub._evaluate(cp,repaired)
    assert prior and physical["valid"] and stats["exchange_bars"]==1
    assert objective_key(cp["objectives"],physical["objective_values"])==brute_cost(cp)==(1500,33000,3)
    other,_=repair(cp,list(reversed(plan)),monotonic()+1)
    assert sorted(repaired)==sorted(other)


def test_closed_quota_and_deadline_cannot_produce_partial_swap():
    cp=case(limit=0)
    plan=[row(cp,"LONG","A","B"),row(cp,"REG","C"),row(cp,"OTHER","D")]
    expired,stats=repair(cp,plan,monotonic()-1)
    assert expired is plan and stats["stop"]=="deadline"
    repaired,_=repair(cp,plan,monotonic()+1,work_limit=1)
    assert repaired is plan
    repaired,_=repair(cp,plan,monotonic()+1)
    checked=exact_plan_guard.check(cp,repaired,monotonic()+1)
    assert checked and all(cp["stocks"][stock]["code"]!="CHEAP" for stock,_,_ in checked.plan)


def test_index_range_lookup_has_same_order_as_exhaustive_swaps():
    candidates=[(3,4),(5,1),(5,3),(7,2),(13,0)]
    widths=[w for w,_ in candidates]
    outgoing=[(14,0),(8,1),(22,3)]
    for deficit,spare,allow in product(range(1,24),range(1,24),(False,True)):
        expected=next(((i,j) for w,i in outgoing for q,j in [(0,None),*sorted(candidates,key=lambda p:p[1])]
                         if deficit<=w-q<=spare and (allow or j is not None)),None)
        measured=_replacement(outgoing,widths,candidates,deficit,spare,allow,Budget(monotonic()+1,500),
                              {"index_queries":0,"replacement_coefficients":0},True)
        assert measured==expected
    assert _pairs((0,256,0,65536))==((1,256),(3,65536))


def test_warm_start_rejects_missing_columns_duplicate_lots_and_wrong_material():
    cp=case()
    plan=[row(cp,"CHEAP","A"),row(cp,"REG","B","C"),row(cp,"OTHER","D")]
    cols=[r[:2] for r in plan]
    assert adapter_cg._master_start(cp,cols,plan,monotonic()+2)==[1,1,1]
    assert adapter_cg._master_start(cp,cols[:-1],plan,monotonic()+2) is None
    duplicate=[plan[0],row(cp,"CHEAP","B"),row(cp,"REG","C"),plan[2]]
    assert adapter_cg._master_start(cp,[r[:2] for r in duplicate],duplicate,monotonic()+2) is None
    wrong=[plan[0],plan[1],row(cp,"CHEAP","D")]
    assert adapter_cg._master_start(cp,[r[:2] for r in wrong],wrong,monotonic()+2) is None
    assert adapter_cg._master_start(cp,cols,plan,monotonic()-1) is None


@pytest.mark.parametrize("key,value", [("LINEAROPT_MANAGED_ROLE","worker"),("CLERK_SECRET_KEY","sk_live_example"),
                                       ("CLERK_PUBLISHABLE_KEY","pk_live_example")])
def test_r2_cannot_activate_in_managed_or_live(key,value,monkeypatch):
    monkeypatch.setenv(EXACT_RESEARCH_ENV,EXACT_P04R2_RESEARCH_MODE)
    monkeypatch.setenv(key,value)
    assert exact_research_mode() is None


@pytest.mark.parametrize("legacy",[False,True])
def test_r2_keeps_work_bounded_and_unified_exact_routes(monkeypatch,legacy):
    cp=case()
    plan=[row(cp,"CHEAP","A"),row(cp,"REG","B","C"),row(cp,"OTHER","D")]
    used=[]
    monkeypatch.setenv(EXACT_RESEARCH_ENV,EXACT_P04R2_RESEARCH_MODE)
    monkeypatch.setattr(exact_p03, "improve", lambda *a: (None,{"grouped":False}))

    def work(*args):
        used.append("work")
        return {"plan":plan}

    def unified(problem,limit,seed,engine):
        used.append(engine)
        return {"plan":plan, "status":"feasible"}

    monkeypatch.setattr(exact_engine,"solve",work)
    monkeypatch.setattr(exact_k_hub_adapter,"_solve",unified)
    result=exact_k_hub_adapter.solve(cp,5,plan,legacy_fallback=legacy)
    assert result["engine"]==exact_k_hub_adapter.P04R2_ENGINE_VERSION
    assert used==["work" if legacy else exact_k_hub_adapter.UNIFIED_ENGINE_VERSION]
    assert hub._evaluate(cp,result["plan"])[1]["valid"]


def test_near_floor_keeps_bounded_empty_bar_recovery():
    cp = canonicalize(ProblemIn(
        parts=[{"code": "L", "length_mm": 65, "quantity": 2}, {"code": "S", "length_mm": 22, "quantity": 1}],
        stocks=[{"code": "LOW", "length_mm": 100, "unit_cost": 2}],
        rules={"kerf_mm": 0, "head_trim_mm": 0, "tail_trim_mm": 0},
        objectives=["material_cost", "stock_count"],
    ))
    large = row(cp, "LOW", "L")
    plan = [(large[0], large[1], 2), row(cp, "LOW", "S")]
    changed, stats = repair(cp, plan, monotonic() + 1, near_floor=True)
    checked = exact_plan_guard.check(cp, changed, monotonic() + 1)
    assert stats["evacuated_bars"] == 1
    assert (checked.values["material_cost"], checked.values["stock_count"]) == (400, 2)
