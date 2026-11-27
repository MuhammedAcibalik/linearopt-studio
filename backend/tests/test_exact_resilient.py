"""Independent small exhaustive checks and fault/route tests for 015I."""
from itertools import product
from random import Random
from collections import Counter
import time
import pytest
from optimization import exact_resilient as i, exact_resilient_runtime as runtime, exact_resilient_evidence as evidence
from optimization import exact_plan_guard as guard, physical, exact_adaptive_runtime as h
from optimization.canonical import objective_key
from test_exact_multiplicity import make_problem, independent_plans, verify
from test_exact_adaptive import published

@pytest.mark.parametrize('seed',range(240))
def test_cardinality_oracle(seed):
    r=Random(seed);w=[r.randint(1,20) for _ in range(r.randint(1,6))];d=[r.randint(0,4) for _ in w];C=r.randint(0,60);slots=r.randint(0,8);order=list(range(len(w)));r.shuffle(order)
    a=i.bounded_fill(w,d,C,slots,order,time.monotonic()+1)
    expected=max(sum(x*y for x,y in zip(w,p)) for p in product(*(range(x+1) for x in d)) if sum(p)<=slots and sum(x*y for x,y in zip(w,p))<=C)
    assert sum(w[j]*q for j,q in a)==expected
    assert sum(q for _,q in a)<=slots and all(0<q<=d[j] for j,q in a)

@pytest.mark.parametrize('seed',range(120))
def test_threshold_cover_independent_oracle(seed):
    r=Random(8000+seed);n=r.randint(1,3);multi=seed%4==0
    cp=make_problem([r.randint(2,9) for _ in range(n)],[r.randint(1,2) for _ in range(n)],stocks=tuple((r.randint(8,16),r.choice([None,0,1,3]),r.randint(0,5)) for _ in range(3)),materials=['A' if j%2==0 else 'B' for j in range(n)] if multi else None,stock_materials=['A','B','A'] if multi else None,maxp=r.choice([None,1,2,4]),rules={'kerf_mm':r.choice([0,.25,1]),'head_trim_mm':r.choice([0,1]),'tail_trim_mm':r.choice([0,1]),'min_remnant_mm':r.choice([0,2,20])},objectives=r.sample(['stock_count','material_cost','total_stock_length'],3))
    plans=independent_plans(cp);b=evidence.bounds(cp)
    if not plans:return
    assert not b['infeasible_relaxation']
    values=[physical.objective_values(cp,p) for p in plans];opt=min(objective_key(cp['objectives'],v) for v in values)
    for o,lower in b['bounds'].items():assert lower<=min(v[o] for v in values)
    for p,v in zip(plans,values):
        e=evidence.assess(cp,published(cp,p));assert e is not None
        assert objective_key(cp['objectives'],v)[:e['research_levels']]==opt[:e['research_levels']]

@pytest.mark.parametrize('seed',range(80))
def test_construct_physical(seed):
    r=Random(9000+seed);n=r.randint(2,10)
    cp=make_problem([r.randint(2,19) for _ in range(n)],[r.randint(1,15) for _ in range(n)],stocks=((25,20,4),(20,20,2),(16,None,0)),maxp=r.choice([None,2,4,8]),rules={'kerf_mm':.25,'head_trim_mm':1,'tail_trim_mm':1,'min_remnant_mm':3},objectives=r.sample(['stock_count','material_cost','total_stock_length','scrap_length','reusable_remnant','distinct_patterns'],6))
    rows=i.construct(cp,list(range(n)),list(range(3)),seed,time.monotonic()+1,{})
    if rows is not None:
        plan=i.h._dense(rows,n,time.monotonic()+1);assert verify(cp,plan)==i.h._metrics(cp,rows)

@pytest.mark.parametrize('seed',range(60))
def test_reassignment_fixed_contents_oracle(seed):
    r=Random(10000+seed);cp=make_problem([3,2],[4,4],stocks=((12,8,r.randint(0,5)),(10,2,r.randint(0,5)),(8,2,r.randint(0,5))),rules={'kerf_mm':.25,'head_trim_mm':.5,'min_remnant_mm':2},objectives=r.sample(['stock_count','material_cost','total_stock_length','scrap_length','reusable_remnant'],5))
    a=(2,0);b=(0,2);seedplan=[(0,a,2),(0,b,2)];best=guard.check(cp,seedplan,time.monotonic()+1,publication=True);assert best
    opt=[]
    for assignment in product(range(3),repeat=4):
        counts=Counter((j,p) for j,p in zip(assignment,[a,a,b,b]));plan=[(j,p,q) for (j,p),q in counts.items()];checked=guard.check(cp,plan,time.monotonic()+1)
        if checked:opt.append(objective_key(cp['objectives'],checked.values))
    result,meta=i.reassign(cp,best,time.monotonic()+2);assert objective_key(cp['objectives'],result.values)==min(opt)
    verify(cp,result.plan)


def test_threshold_detects_shortage_not_volume():
    cp=make_problem([7,1],[4,1],stocks=((10,3,1),(6,100,0)),objectives=['stock_count','material_cost'])
    assert evidence.bounds(cp)['infeasible_relaxation']
    assert not independent_plans(cp)


def test_cardinality_greedy_counterexample():
    # Greedy picks 8, cannot add a second piece; 5+5 reaches capacity.
    w=[8,5];d=[1,2];a=i.bounded_fill(w,d,10,2,[0,1],time.monotonic()+1)
    assert a==((1,2),)


def test_route_preserves_stock_count_and_small_exact(monkeypatch):
    cp=make_problem(list(range(1,41)),[2]*40,stocks=((60,100,2),(50,100,1)),objectives=['stock_count','material_cost'])
    marker={'status':'feasible','sentinel':True};monkeypatch.setattr(h,'_solve_snapshot',lambda *args:marker)
    assert runtime.solve(cp,1) is marker
    cp=make_problem([3,2],[2,2],stocks=((10,10,2),(8,10,1)),objectives=['material_cost','stock_count']);assert not runtime.route(cp)


def test_invalid_and_incumbent_preserved(monkeypatch):
    cp=make_problem(list(range(1,41)),[2]*40,stocks=((60,None,2),(50,None,1)),objectives=['material_cost','stock_count'])
    assert runtime.route(cp);assert runtime.solve({**cp,'hash':'0'*64},1)['status']=='unknown'
    with pytest.raises(ValueError):runtime.solve(cp,True)
    plan=[]
    for j in range(40):
        a=[0]*40;a[j]=1;plan.append((0,tuple(a),2))
    monkeypatch.setattr(h,'solve',lambda *args:{'status':'unknown'})
    monkeypatch.setattr(i,'search',lambda *args, **kwargs:(_ for _ in ()).throw(MemoryError()))
    result=runtime.solve(cp,1,plan);assert result['plan'];assert verify(cp,result['plan'])==verify(cp,plan);assert result['levels_proven']==0

@pytest.mark.parametrize('seed',range(80))
def test_remnant_upper_independent_oracle(seed):
    r=Random(11000+seed);cp=make_problem([r.randint(1,8) for _ in range(3)],[1,2,1],stocks=((15,None,r.randint(1,4)),(15,2,0),(10,3,2)),rules={'kerf_mm':r.choice([0,.25,1]),'head_trim_mm':r.choice([0,1]),'min_remnant_mm':r.choice([1,2,4])},objectives=['reusable_remnant','material_cost','stock_count','total_stock_length','distinct_patterns'])
    plans=independent_plans(cp);v=[physical.objective_values(cp,p) for p in plans];b=evidence.bounds(cp);assert b['remnant_upper']>=max(x['reusable_remnant'] for x in v)
    candidate=i.max_remnant_candidate(cp,time.monotonic()+1)
    if candidate is not None:
        assert candidate.values['reusable_remnant']==b['remnant_upper']==max(x['reusable_remnant'] for x in v)
        assert objective_key(cp['objectives'],candidate.values)[:4]==min(objective_key(cp['objectives'],x) for x in v)[:4]
        verify(cp,candidate.plan)


def test_support_compaction_preserves_every_additive_value():
    cp=make_problem([4,3],[20,20],stocks=((10,None,1),),objectives=['stock_count','total_stock_length','scrap_length','reusable_remnant','distinct_patterns'])
    best=guard.check(cp,[(0,(2,0),10),(0,(0,2),10)],time.monotonic()+1,publication=True);assert best
    out,m=i.compress_support(cp,best,time.monotonic()+1);assert m['support_moves']==1;assert out.plan==[(0,(1,1),20)];assert verify(cp,out.plan)=={**best.values,'distinct_patterns':1}


def test_support_compaction_rejects_changed_remnant():
    cp=make_problem([4,2],[20,20],stocks=((10,None,1),),rules={'min_remnant_mm':5},objectives=['stock_count','scrap_length','distinct_patterns'])
    best=guard.check(cp,[(0,(2,0),10),(0,(0,2),10)],time.monotonic()+1,publication=True);assert best
    out,m=i.compress_support(cp,best,time.monotonic()+1);assert out.plan==best.plan and m['support_moves']==0

@pytest.mark.parametrize('seed',range(50))
def test_conditional_remnant_proof_against_all_plans(seed):
    r=Random(12000+seed);cp=make_problem([r.randint(1,7) for _ in range(2)],[2,2],stocks=((15,None,3),(15,2,1),(10,3,2)),rules={'kerf_mm':r.choice([0,.25,1]),'head_trim_mm':1,'min_remnant_mm':r.choice([1,4,20])},objectives=['reusable_remnant']+r.sample(['material_cost','stock_count','total_stock_length','scrap_length','distinct_patterns'],5))
    plans=independent_plans(cp);keys=[objective_key(cp['objectives'],physical.objective_values(cp,p)) for p in plans];opt=min(keys)
    for p,key in zip(plans,keys):
        e=evidence.assess(cp,published(cp,p));assert e is not None;assert key[:e['research_levels']]==opt[:e['research_levels']]


def test_evidence_deadline_abstains():
    cp=make_problem([4,2],[1,1]);assert evidence.bounds(cp,time.monotonic()-1) is None

@pytest.mark.parametrize('seed',range(80))
def test_forced_supply_inference_on_every_feasible_plan(seed):
    r=Random(13000+seed);cp=make_problem([r.randint(2,9) for _ in range(3)],[1,1,2],stocks=tuple((r.randint(8,16),r.choice([None,1,2,3]),r.randint(0,4)) for _ in range(3)),rules={'kerf_mm':r.choice([0,.25,1]),'head_trim_mm':r.choice([0,1])},objectives=['material_cost','stock_count'])
    f=i.forced_singleton_supply(cp,list(range(3)),list(range(3)))
    if f is None:return
    threshold,required=f
    for p in independent_plans(cp):
        for j in required:
            rows=[(a,q) for k,a,q in p if k==j];assert sum(q for a,q in rows)==cp['stocks'][j]['avail']
            assert all(sum(c for n,c in enumerate(a) if cp['parts'][n]['w']>=threshold)==1 for a,q in rows)


def test_forced_supply_uses_mandatory_residual_capacity():
    cp=make_problem([7,2],[4,4],stocks=((10,4,5),(6,None,1)),objectives=['material_cost','stock_count','distinct_patterns'])
    assert i.forced_singleton_supply(cp,[0,1],[0,1])==(700,frozenset({0}))
    rows=i.construct(cp,[0,1],[0,1],0,time.monotonic()+1,{})
    assert rows is not None
    v=verify(cp,i.h._dense(rows,2,time.monotonic()+1));assert v['stock_count']==4 and v['material_cost']==2000


@pytest.mark.parametrize(
    ("offers", "expected"),
    [
        (((10, 1, 5), (6, None, 1)), (700, frozenset({0}))),
        (((10, 1, 5), (7, None, 1)), None),
        (((14, 1, 5), (6, 2, 1)), None),
        (((10, 1, 5), (7, 1, 1)), (600, frozenset({0, 1}))),
    ],
)
def test_forced_supply_preserves_witness_at_monotone_boundaries(offers, expected):
    cp = make_problem([7, 6, 5], [1, 1, 1], stocks=offers)
    assert i.forced_singleton_supply(cp, [0, 1, 2], [0, 1]) == expected


@pytest.mark.parametrize(
    ("budget", "primary", "with_incumbent", "expected"),
    [
        (0, "material_cost", False, []),
        (.08, "material_cost", False, [1, 0]),
        (.149, "material_cost", False, [1, 0]),
        (.150, "material_cost", False, [1, 0]),
        (.151, "material_cost", False, ["portfolio", 0, 1]),
        (.25, "material_cost", False, ["portfolio", 0, 1]),
        (.08, "material_cost", True, ["portfolio", 0, 1]),
        (.08, "total_stock_length", False, ["portfolio", 0, 1]),
    ],
)
def test_short_cost_runtime_prioritizes_unit_cost(monkeypatch, budget, primary, with_incumbent, expected):
    cp = make_problem(
        list(range(1, 41)), [1] * 40,
        stocks=((60, None, 2), (50, None, 1)), objectives=[primary, "stock_count"],
    )
    assert runtime.route(cp)
    plan = [(0, tuple(int(k == j) for k in range(40)), 1) for j in range(40)]
    events = []
    monkeypatch.setattr(time, "monotonic", lambda: 10.0)

    def portfolio(*args):
        events.append("portfolio")
        return {"stop_reason": "no_plan"}

    def construct(cp, ids, offers, seed, end, stats):
        if len([event for event in events if isinstance(event, int)]) == 2:
            raise i.mult.SearchStop("search_time_limit")
        events.append(seed)
        return Counter({(0, ((part_id, 1),)): 1 for part_id in ids})

    monkeypatch.setattr(h, "solve", portfolio)
    monkeypatch.setattr(i, "construct", construct)
    monkeypatch.setattr(i, "reassign", lambda cp, best, end: (best, {}))

    result = runtime.solve(cp, budget, plan if with_incumbent else None)
    assert events == expected
    assert result["levels_proven"] == 0
    if budget == 0:
        assert result["status"] == "unknown"
        assert "plan" not in result
        return
    assert result["status"] == "feasible"
    assert verify(cp, result["plan"]) == verify(cp, plan)


@pytest.mark.parametrize("primary", ["material_cost", "stock_count"])
@pytest.mark.parametrize("reverse_offers", [False, True])
@pytest.mark.parametrize(
    ("lengths", "quantities", "offers", "materials", "possible"),
    [
        ([3, 2], [2, 2], [(10, None, 0, "A")], ["A", "A"], True),
        ([7, 2], [2, 2], [(12, 2, 1, "A"), (6, None, 1, "A")], ["A", "A"], True),
        ([7, 2], [2, 2], [(12, 1, 1, "A"), (6, None, 0, "A")], ["A", "A"], False),
        ([7, 2, 3], [2, 2, 2], [(12, 2, 0, "A"), (8, None, 0, "B")],
         ["A", "A", "B"], True),
    ],
    ids=["single-unlimited", "scarce-long", "impossible-shortage", "mixed-materials"],
)
def test_first_restart_construction_against_independent_oracle(
    monkeypatch, primary, reverse_offers, lengths, quantities, offers, materials, possible,
):
    ordered = list(reversed(offers)) if reverse_offers else offers
    cp = make_problem(
        lengths, quantities,
        stocks=[(length, count, cost) for length, count, cost, _ in ordered],
        materials=materials, stock_materials=[material for _, _, _, material in ordered],
        objectives=[primary, "reusable_remnant"],
        rules={"kerf_mm": .25, "head_trim_mm": .5, "tail_trim_mm": .5, "min_remnant_mm": 2},
    )
    # Freeze time and stop at the second restart after one real construction.
    monkeypatch.setattr(time, "monotonic", lambda: 10.0)
    construct = i.construct
    first_seed = int(primary == "material_cost")

    def first_restart(cp, ids, stocks, seed, end, stats):
        if seed != first_seed:
            raise i.mult.SearchStop("search_time_limit")
        return construct(cp, ids, stocks, seed, end, stats)

    monkeypatch.setattr(i, "construct", first_restart)
    checked, _ = i.search(cp, 10.15, prioritize_unit_cost=bool(first_seed))
    oracle = independent_plans(cp)
    assert bool(oracle) == (checked is not None) == possible
    if checked is not None:
        assert verify(cp, checked.plan) == checked.values
        assert objective_key(cp["objectives"], checked.values) in {
            objective_key(cp["objectives"], physical.objective_values(cp, plan)) for plan in oracle
        }
