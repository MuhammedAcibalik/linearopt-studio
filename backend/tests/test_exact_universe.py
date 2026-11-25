"""TASK 015F independent pricing/oracle, fallback and witness tests."""
from itertools import product
from random import Random
from fractions import Fraction
from math import gcd
import time
import pytest
from optimization import exact_streaming as stream, exact_streaming_evidence as evidence, exact_universe, exact_lazy_search as lazy, exact_multiplicity as mult, exact_runtime, physical
from optimization.canonical import objective_key, problem_hash
from test_exact_multiplicity import make_problem, independent_plans, verify, signature


def brute_patterns(cp,j):
    st=cp['stocks'][j];r=cp['rules'];p=cp['parts'];m=cp['constraints'].get('max_pieces_per_pattern',sum(x['d'] for x in p))
    for a in product(*(range(x['d']+1) for x in p)):
        n=sum(a)
        if not 1<=n<=m:continue
        if any(q and x['material']!=st['material'] for q,x in zip(a,p)):continue
        load=sum(x['l']*q for x,q in zip(p,a))+r['k']*(n-1)+r['h']+r['t']+r['k']*(bool(r['h'])+bool(r['t']))
        if load<=st['L']:yield a


@pytest.mark.parametrize('seed',range(240))
def test_pricing_exact_signed_and_lex(seed):
    rng=Random(seed);n=rng.randint(1,5)
    cp=make_problem([rng.randint(1,12) for _ in range(n)],[rng.randint(1,5) for _ in range(n)],stocks=((rng.randint(10,25),None,1),(rng.randint(10,25),8,3)),rules={'kerf_mm':rng.choice([0,.25,1]),'head_trim_mm':rng.choice([0,1]),'tail_trim_mm':rng.choice([0,1]),'min_remnant_mm':2},maxp=rng.choice([None,2,4,8]))
    j=seed%2;d=[p['d'] for p in cp['parts']];profits=tuple(tuple(rng.randint(-30,30) for _ in range(n)) for _ in range(2))
    allp=list(brute_patterns(cp,j)); got,nodes=stream.price(cp,j,d,profits,time.monotonic()+2)
    expected=min(allp,key=lambda a:(-sum(v*q for v,q in zip(profits[0],a)),-sum(v*q for v,q in zip(profits[1],a)),a)) if allp else None
    assert got==expected
    assert set(stream.patterns(cp,j,d,time.monotonic()+2))==set(allp)


@pytest.mark.parametrize('seed',range(60))
def test_master_bounds_against_individual_oracle(seed):
    rng=Random(seed); n=rng.randint(1,3); lens=[rng.randint(2,8) for _ in range(n)]; d=[rng.randint(1,2) for _ in range(n)];kind=['stock_count','material_cost','total_stock_length'][seed%3]
    cp=make_problem(lens,d,stocks=((rng.randint(8,14),rng.choice([None,1,2,4]),rng.randint(0,6)),(rng.randint(7,14),rng.choice([None,1,3]),rng.randint(0,6))),objectives=[kind],rules={'kerf_mm':rng.choice([0,.5]),'min_remnant_mm':2},maxp=rng.choice([None,2,3]))
    plans=independent_plans(cp);sol=stream.lp(cp,time.monotonic()+2,kind)
    # Infeasible LP => no integer plan. Feasible LP may be integer-infeasible.
    if sol['phase']:
        assert not plans
        return
    w=stream.witness(cp,sol);bound=evidence.replay(cp,w,time.monotonic()+2)
    assert bound is not None
    assert Fraction(bound['rational'])==sol['value']
    if plans:
        optimum=min(physical.objective_values(cp,p)[kind] for p in plans)
        assert bound['bound']<=optimum
    r=stream.solve(cp,.4)
    if r.get('plan') is not None:verify(cp,r['plan'])
    assert r['levels_proven']==0 and not r['search_complete']


@pytest.mark.parametrize('seed',range(80))
def test_lazy_exact_matches_individual_oracle(seed):
    rng=Random(1024+seed);n=rng.randint(1,3);lens=[rng.randint(2,7) for _ in range(n)];d=[rng.randint(1,2) for _ in range(n)]
    objectives=['stock_count','material_cost','total_stock_length','scrap_length','reusable_remnant','distinct_patterns'];rng.shuffle(objectives)
    cp=make_problem(lens,d,stocks=((rng.randint(8,12),rng.choice([None,1,2]),rng.randint(0,3)),(rng.randint(8,12),rng.choice([None,2,3]),rng.randint(0,3))),objectives=objectives,rules={'kerf_mm':rng.choice([0,.5]),'min_remnant_mm':2,'head_trim_mm':rng.choice([0,1]),'tail_trim_mm':rng.choice([0,1])},maxp=rng.choice([None,2,3]))
    plans=independent_plans(cp);r=lazy.solve(cp,2)
    assert r['search_complete'],r
    assert r['levels_proven']==0
    if not plans:assert 'plan' not in r
    else:
        assert 'plan' in r
        assert objective_key(objectives,verify(cp,r['plan']))==min(objective_key(objectives,physical.objective_values(cp,p)) for p in plans)


def stress(group):
    from optimization.canonical import canonicalize,ProblemIn
    qty=[19850,19849,19850,19849] if group=='short' else [19849,19850,19849,19850]
    return canonicalize(ProblemIn(stocks=[dict(code=f'{group}-{l}',material=group,length_mm=l,quantity=1557) for l in [5650,5900,6100,6250]],parts=[dict(code=f'P{l}',material=group,length_mm=l,quantity=q) for l,q in zip([327,419,487,581],qty)],rules={'kerf_mm':4,'head_trim_mm':10 if group=='short' else 50,'tail_trim_mm':0 if group=='short' else 46,'min_remnant_mm':200},objectives=['stock_count','total_stock_length','scrap_length','reusable_remnant','distinct_patterns']))


@pytest.mark.parametrize('group,K,L,num',[('short',6083,3638840000,9256),('long',6181,3694550000,8781)])
def test_real_stress_over_old_universe_limit(group,K,L,num):
    cp=stress(group);r=exact_universe.solve(cp,5);v=verify(cp,r['plan'])
    assert r['fallback_trigger']=='pattern_universe_limit'
    assert (v['stock_count'],v['total_stock_length'],v['reusable_remnant'])==(K,L,0)
    proofs=r['research_witnesses'];a=evidence.replay(cp,proofs['count_witness'],time.monotonic()+2);b=evidence.replay(cp,proofs['conditional_witness'],time.monotonic()+2)
    assert a['bound']==K and a['patterns_checked']==num and not a['conditional']
    assert b['bound']==L and b['patterns_checked']==num and b['conditional'] and b['fixed_count']==K
    assert r['levels_proven']==0 and not r['search_complete']
    # Forged positive finite-stock dual, wrong hash, bool scale, or impossible inequality must fail.
    for patch in ({'hash':'0'*64},{'scale':True},{'stock_duals':[1]*4},{'part_duals':[10**30]*4}):
        assert evidence.replay(cp,{**proofs['count_witness'],**patch},time.monotonic()+2) is None
    assert evidence.replay(cp,proofs['count_witness'],time.monotonic()-1) is None


def test_lazy_fallback_other_objective(monkeypatch):
    monkeypatch.setattr(mult,'MAX_PATTERNS',1)
    cp=make_problem([4,3],[3,2],stocks=((10,None,2),(8,3,1)),objectives=['distinct_patterns','reusable_remnant'],rules={'min_remnant_mm':2})
    r=exact_universe.solve(cp,2)
    assert r['fallback_trigger']=='pattern_universe_limit'
    assert r['fallback_attempts'][0]['engine'].startswith('lo-exact-lazy')
    assert objective_key(cp['objectives'],verify(cp,r['plan']))==min(objective_key(cp['objectives'],physical.objective_values(cp,p)) for p in independent_plans(cp))


def test_large_pattern_space_does_not_materialize():
    # 100 million legal one-type pattern quantities, solved by linear pricing.
    cp=make_problem([.01],[100000000],stocks=((1000000,None,1),(500000,None,2)),objectives=['stock_count'])
    # Direct pricing, not publication of a geometry with 100 million segments.
    a,n=stream.price(cp,0,[100000000],((1,),(2,)),time.monotonic()+1)
    assert a==(100000000,) and n==1


def test_timeout_and_untrusted_snapshot():
    cp=stress('short');base=exact_runtime.solve(cp,1)
    assert base.get('plan')
    assert exact_universe.solve(cp,0).get('plan') is None
    bad={**cp,'hash':'0'*64};assert exact_universe.solve(bad,1).get('plan') is None
    with pytest.raises(ValueError):exact_universe.solve(cp,True)
    r=stream.solve(cp,0,base['plan']);assert not r['search_complete'] and r['levels_proven']==0


def test_expired_materialization_threshold_is_deadline_not_terminal_cap(monkeypatch):
    cp=stress('short')
    def expired(*args,**kwargs):
        return {'canonical_hash':cp['hash'],'status':'unknown','stop_reason':'pattern_universe_limit','solver_reported_status':'unknown','levels_proven':0}
    monkeypatch.setattr(exact_runtime,'solve',expired)
    r=exact_universe.solve(cp,0)
    assert r['stop_reason']=='search_time_limit' and r['fallback_trigger']=='pattern_universe_limit'
