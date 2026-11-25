"""Independent local oracle, bounds, resource and compatibility checks (015H)."""
from itertools import product
from random import Random
from collections import Counter
from math import gcd
import time
import pytest
from optimization import exact_adaptive as h, exact_adaptive_runtime as runtime, exact_adaptive_evidence as evidence
from optimization import exact_plan_guard as guard, exact_distinct_runtime as previous, physical, exact_multiplicity as mult
from optimization.canonical import objective_key, problem_hash
from test_exact_multiplicity import make_problem, independent_plans, verify


def published(cp,plan):
    return {'units':'0.01mm','patterns':[{'stock':cp['stocks'][j]['code'],'repetitions':q,'segments':physical.layout(cp,j,a)} for j,a,q in plan]}


@pytest.mark.parametrize('seed',range(240))
def test_exact_lattice_against_complete_enumeration(seed):
    r=Random(seed);n=r.randint(1,6);w=[r.randint(1,30) for _ in range(n)];d=[r.randint(0,4) for _ in w];C=r.randint(0,100);order=list(range(n));r.shuffle(order)
    result=h.fill(w,d,C,sum(d),order,time.monotonic()+1)
    got=sum(w[i]*q for i,q in result)
    assert got==max(sum(x*y for x,y in zip(w,a)) for a in product(*(range(v+1) for v in d)) if sum(x*y for x,y in zip(w,a))<=C)
    assert all(0<q<=d[i] for i,q in result)


@pytest.mark.parametrize('seed',range(160))
def test_coarse_and_memory_fallback_are_physically_safe(seed):
    r=Random(1000+seed);w=[r.randint(1,10000000) for _ in range(r.randint(2,20))];d=[r.randint(0,1000) for _ in w];C=r.randint(10000,100000000);slots=r.randint(1,1000);order=list(range(len(w)));r.shuffle(order)
    for memory,coarse in ((h.DP_BYTES,True),(1,False),(h.DP_BYTES,False)):
        a=h.fill(w,d,C,slots,order,time.monotonic()+1,memory=memory,coarse=coarse)
        assert sum(w[i]*q for i,q in a)<=C and sum(q for _,q in a)<=slots
        assert len(dict(a))==len(a) and all(0<q<=d[i] for i,q in a)


@pytest.mark.parametrize('seed',range(120))
def test_independent_bounds_against_complete_physical_oracle(seed):
    r=Random(2000+seed);n=r.randint(1,3);lens=[r.randint(2,8) for _ in range(n)];qty=[r.randint(1,2) for _ in lens]
    multi=seed%5==0;materials=['A' if i%2==0 else 'B' for i in range(n)] if multi else None;stock_materials=['A','B','A'] if multi else None
    cp=make_problem(lens,qty,stocks=tuple((r.randint(9,16),r.choice([None,0,1,3,4]),r.randint(0,3)) for _ in range(3)),materials=materials,stock_materials=stock_materials,objectives=['stock_count','total_stock_length','scrap_length','reusable_remnant','distinct_patterns'],rules={'kerf_mm':r.choice([0,.25,1]),'head_trim_mm':r.choice([0,1]),'tail_trim_mm':r.choice([0,1]),'min_remnant_mm':r.choice([0,2,20])},maxp=r.choice([None,1,2,4]))
    plans=independent_plans(cp);b=evidence.bounds(cp)
    for (ids,stocks) in h.groups(cp):
        quota,volume=h.largest_quota(cp,ids,stocks)
        if quota is not None:
            q=h.quota_variant(cp,stocks,quota,volume,r,time.monotonic()+1)
            assert sum(q)==sum(quota) and sum(s['C']*a for s,a in zip(cp['stocks'],q))>=volume
            assert all(x>=0 and (s['avail'] is None or x<=s['avail']) for x,s in zip(q,cp['stocks']))
    if not plans:return
    values=[physical.objective_values(cp,p) for p in plans];keys=[objective_key(cp['objectives'],v) for v in values];opt=min(keys)
    assert b is not None and b['count_lower']<=opt[0]
    if b['count_lower']==opt[0]:assert b['conditional_length_lower']<=opt[1]
    # Replay for *every* feasible plan in small domains; independently check
    # any claimed prefix against the exhaustive assignment optimum.
    for plan,key in zip(plans,keys):
        e=evidence.assess(cp,published(cp,plan));assert e is not None
        assert key[:e['research_levels']]==opt[:e['research_levels']]
        assert not e['product_proof']


@pytest.mark.parametrize('seed',range(90))
def test_primal_constructs_only_valid_plans(seed):
    r=Random(3000+seed);n=r.randint(1,9);cp=make_problem([r.randint(1,18) for _ in range(n)],[r.randint(1,8) for _ in range(n)],stocks=((25,20,2),(18,20,1),(11,None,0)),objectives=['stock_count','total_stock_length','scrap_length','reusable_remnant','distinct_patterns'],rules={'kerf_mm':r.choice([0,.25,.5]),'head_trim_mm':1,'tail_trim_mm':1,'min_remnant_mm':3},maxp=r.choice([None,2,5,10]))
    rows=Counter()
    for ids,js in h.groups(cp):
        quota=[s['avail'] for s in cp['stocks']];a=h.pack(cp,ids,js,quota,seed,time.monotonic()+1,{})
        if a is None:return
        rows.update(a)
    plan=h._dense(rows,len(cp['parts']),time.monotonic()+1);v=verify(cp,plan);assert v==h._metrics(cp,rows)


def test_scarce_long_stock_reserved():
    cp=make_problem([9,4],[4,8],stocks=((10,4,2),(8,4,1)),objectives=['stock_count','total_stock_length'])
    rows=h.pack(cp,[0,1],[0,1],[4,4],0,time.monotonic()+1,{})
    assert rows is not None;assert verify(cp,h._dense(rows,2,time.monotonic()+1))['stock_count']==8


def test_large_counts_not_expanded():
    a=h.fill([7,11],[10**12,10**12],10**8,10**12,[0,1],time.monotonic()+1)
    assert a and sum([7,11][i]*q for i,q in a)<=10**8
    assert sum(q for _,q in a)>10**6


def test_resource_deadline_and_incumbent_retained():
    cp=make_problem([5,4],[2,2],stocks=((10,5,2),(8,5,1)),objectives=['stock_count','total_stock_length']);seed=[(0,(1,1),2)];checked=guard.check(cp,seed,time.monotonic()+1,publication=True)
    best,metrics=h.solve(cp,time.monotonic()-1,checked);assert best is checked
    with pytest.raises(mult.SearchStop):h.fill([1],[1],1,1,[0],time.monotonic()-1)


def test_hardened_runtime_snapshot_and_no_false_status():
    cp=make_problem(list(range(1,41)),[2]*40,stocks=((60,200,3),(50,200,1)),objectives=['stock_count','total_stock_length','scrap_length','reusable_remnant','distinct_patterns']);assert runtime.route(cp)
    bad={**cp,'hash':'0'*64};assert runtime.solve(bad,.1)['status']=='unknown'
    with pytest.raises(ValueError):runtime.solve(cp,True)
    r=runtime.solve(cp,1);assert r.get('plan') is not None;verify(cp,r['plan']);assert not r['search_complete'] and r['levels_proven']==0
    pub=published(cp,r['plan']);pub['patterns'][0]['repetitions']=True;assert evidence.assess(cp,pub) is None


def test_large_type_admission_not_basis_dimension():
    for n in (40,100,400,2000):
        cp=make_problem(list(range(1,n+1)),[1]*n,stocks=((10000,2000,2),(9000,2000,1)),objectives=['stock_count','total_stock_length']);assert runtime.route(cp)


def test_small_g_path_preserved(monkeypatch):
    cp=make_problem([4,3],[2,2],stocks=((10,4,2),(8,4,1)),objectives=['stock_count','total_stock_length']);assert not runtime.route(cp)
    sentinel={'status':'feasible','levels_proven':0,'sentinel':True};monkeypatch.setattr(previous,'solve',lambda *args:sentinel)
    assert runtime.solve(cp,1) is sentinel


def test_independent_materials_and_stock_limit():
    cp=make_problem([7,5,4,3],[3,4,6,8],stocks=((10,5,2),(9,6,1),(8,10,1),(7,None,2)),materials=['A','A','B','B'],stock_materials=['A','A','B','B'],objectives=['stock_count','total_stock_length','scrap_length','reusable_remnant','distinct_patterns'],rules={'kerf_mm':.25,'min_remnant_mm':2})
    assert runtime.route(cp);r=runtime.solve(cp,1);assert r.get('plan');verify(cp,r['plan'])
    e=evidence.assess(cp,published(cp,r['plan']));assert e is not None and not e['product_proof']


def test_existing_singleton_and_equal_width_routes_preserved():
    cp=make_problem(list(range(70,110)),[3]*40,stocks=((120,100,1),(130,100,2)),objectives=['stock_count','material_cost'],maxp=1)
    assert not runtime.route(cp)
    cp=make_problem([4,5]*40,[2]*80,stocks=((10,100,1),(12,100,2)),objectives=['stock_count','total_stock_length'])
    assert not runtime.route(cp)
