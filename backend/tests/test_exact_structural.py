"""TASK 015B: independently enumerated cases and structural theorem protections."""
from itertools import permutations
from random import Random
from collections import Counter
import time
import pytest
from optimization import exact_structural as structural, exact_multiplicity as mult
from optimization.canonical import objective_key, problem_hash
from test_exact_multiplicity import make_problem, independent_plans, verify, expected, random_case

ALL=("stock_count","material_cost","total_stock_length","scrap_length","distinct_patterns","reusable_remnant")

@pytest.mark.parametrize('seed',range(400,560))
def test_new_remnant_oracle(seed,monkeypatch):
    cp=random_case(seed)
    plans=independent_plans(cp); vals=[verify(cp,p) for p in plans]
    rng=Random(seed); order=list(ALL); rng.shuffle(order)
    monkeypatch.setattr(mult,'INTERVAL_MIN_Q',1)
    for obj in [('reusable_remnant',*order[:0]), ('stock_count','reusable_remnant','distinct_patterns'),tuple(order)]:
        c={**cp,'objectives':list(obj)}; c['hash']=problem_hash(c)
        want=expected(c,vals)
        for kwargs in ({},{'strong_bounds':False,'memo':False,'tighten':False}):
            r=mult.solve(c,2,**kwargs)
            assert r['search_complete'], (seed,r)
            assert r['levels_proven']==0
            if want is None: assert r['status']=='infeasible'
            else: assert r['status']=='optimal' and objective_key(obj,verify(c,r['plan']))==want

@pytest.mark.parametrize('seed',range(560,720))
def test_structural_random_oracle(seed):
    cp=random_case(seed); vals=[verify(cp,p) for p in independent_plans(cp)]
    rng=Random(seed); order=list(ALL); rng.shuffle(order)
    for obj in [order, ['stock_count','scrap_length'], ['reusable_remnant','material_cost']]:
        c={**cp,'objectives':list(obj)}; c['hash']=problem_hash(c)
        want=expected(c,vals); r=structural.solve(c,2)
        assert r['search_complete'],(seed,r)
        if want is None: assert r['status']=='infeasible'
        else: assert r['status']=='optimal' and objective_key(obj,verify(c,r['plan']))==want
        assert r['levels_proven']==0

@pytest.mark.parametrize('seed',range(720,840))
def test_pairing_and_singletons_oracle(seed):
    rng=Random(seed); n=rng.randint(1,4); q=[1]*n
    for _ in range(rng.randrange(9-n)): q[rng.randrange(n)]+=1
    ls=[rng.randint(4,10) for _ in q]
    cp=make_problem(ls,q,[(10,rng.choice([None,1,2,3,4,8]),rng.choice([0,1,4]))],
                    objectives=['stock_count','material_cost','total_stock_length','scrap_length','reusable_remnant'],
                    rules={'kerf_mm':rng.choice(['0','0.01','0.25'])},maxp=rng.choice([1,2,None]))
    vals=[verify(cp,p) for p in independent_plans(cp)]
    r=structural.solve(cp,2); want=expected(cp,vals)
    assert r['search_complete'],r
    if want is None: assert r['status']=='infeasible'
    else: assert r['status']=='optimal' and objective_key(cp['objectives'],verify(cp,r['plan']))==want

@pytest.mark.parametrize('seed',range(840,920))
def test_multimaterial_all_six(seed):
    rng=Random(seed); cp=make_problem([rng.randint(2,6) for _ in range(4)],[1,2,2,1],
       [(8,2,0),(9,None,3),(10,1,2),(7,None,1)], materials=['A','B','A','B'],stock_materials=['A','A','B','B'],
       objectives=list(ALL),rules={'kerf_mm':'0.25','min_remnant_mm':'1'})
    vals=[verify(cp,p) for p in independent_plans(cp)]; order=list(ALL); rng.shuffle(order)
    for obj in [order,['distinct_patterns','reusable_remnant','stock_count']]:
        c={**cp,'objectives':obj}; c['hash']=problem_hash(c);r=structural.solve(c,2)
        assert r['status']=='optimal' and len(r['components'])==2
        assert objective_key(obj,verify(c,r['plan']))==expected(c,vals)

@pytest.mark.parametrize('n,total',[(300,50000),(600,100000),(1800,200000),(2000,200000)])
def test_large_pair_structure(n,total):
    # Unique codes, complementary lengths; even demand totals on both sides.
    ls=[40+i%10 for i in range(n//2)]; a=[total//n+(i<((total//2)%(n//2))) for i in range(n//2)]
    cp=make_problem(ls+[100-i for i in ls],a+a,[(100,None,1)],objectives=['stock_count','scrap_length'])
    r=structural.solve(cp,5); assert r['status']=='optimal',r
    assert r['components'][0]['method']=='threshold-pairing'
    vals=verify(cp,r['plan']); assert vals['stock_count']==sum(a) and vals['scrap_length']==0
    assert r['levels_proven']==0

@pytest.mark.parametrize('q',[10,10**12])
def test_homogeneous_large_multiplicity(q):
    cp=make_problem([2],[q],[(10,None,0)],objectives=['material_cost','stock_count','scrap_length'])
    r=structural.solve(cp,1); assert r['status']=='optimal'
    assert verify(cp,r['plan'])['stock_count']==(q+4)//5


def test_pair_finite_infeasibility():
    cp=make_problem([4,6],[5,5],[(10,4,1)],objectives=['stock_count'])
    r=structural.solve(cp,1); assert r['status']=='infeasible' and r['search_complete']
    assert r['levels_proven']==0


def test_singletons_finite_alternatives_not_greedy():
    cp=make_problem([5,7],[3,5],[(9,0,0),(10,None,6),(9,2,4)],maxp=1,objectives=list(ALL))
    r=structural.solve(cp,1); assert r['components'][0]['method']=='multiplicity'
    assert verify(cp,r['plan'])['material_cost']==4400


def test_large_mixed_distinct_identity():
    n=20; cp=make_problem([6,4]*n,[5,5]*n,[(10,None,1)]*n,
        materials=[f'M{i}' for i in range(n) for _ in range(2)],stock_materials=[f'M{i}' for i in range(n)],
        objectives=['stock_count','distinct_patterns','reusable_remnant'])
    r=structural.solve(cp,3); assert r['status']=='optimal' and len(r['components'])==n
    vals=verify(cp,r['plan']); assert vals['stock_count']==n*5 and vals['distinct_patterns']==n


def test_unsupported_general_domain_is_not_infeasible():
    cp=make_problem([1]*13,[10]*13,[(20,None,1)],objectives=['distinct_patterns','stock_count'])
    r=structural.solve(cp,1); assert r['status']=='incompatible' and not r['search_complete']


def test_budget_preserves_incumbent(monkeypatch):
    cp=make_problem([6,4],[5,5],[(10,None,1)],objectives=['stock_count'])
    from optimization import exact_engine
    seed=exact_engine.construct(cp)
    def stop(*a,**kw): raise mult.SearchStop('search_time_limit')
    monkeypatch.setattr(structural,'_local',stop)
    r=structural.solve(cp,1,seed); assert r['status']=='feasible' and not r['search_complete']
    verify(cp,r['plan'])


def test_negative_remnant_bound_counterexample():
    cp=make_problem([7,1],[2,2],[(10,None,1),(20,None,3)],objectives=['reusable_remnant','material_cost'],rules={'min_remnant_mm':'1'})
    r=structural.solve(cp,2); vals=[verify(cp,p) for p in independent_plans(cp)]
    assert objective_key(cp['objectives'],verify(cp,r['plan']))==expected(cp,vals)
    assert r['status']=='optimal'


def test_no_stock_for_material():
    cp=make_problem([4],[1],[(10,None,1)],materials=['X'],stock_materials=['Y'],objectives=['stock_count'])
    r=structural.solve(cp,1); assert r['status']=='infeasible' and r['search_complete'] and r['levels_proven']==0

@pytest.mark.parametrize('seed',range(920,1120))
def test_finite_allocation_oracle(seed):
    rng=Random(seed); n=rng.randint(1,4);q=[1]*n
    for _ in range(rng.randrange(9-n)):q[rng.randrange(n)]+=1
    stocks=[(rng.randint(5,13),rng.choice([None,0,1,2,3,5]),rng.randint(0,6)) for _ in range(rng.randint(2,4))]
    cp=make_problem([rng.randint(2,10) for _ in range(n)],q,stocks,maxp=1,
        rules={'kerf_mm':rng.choice(['0','0.01','0.25']),'min_remnant_mm':rng.choice(['0','1','3'])})
    vals=[verify(cp,p) for p in independent_plans(cp)]
    order=[o for o in ALL if o!='distinct_patterns'];rng.shuffle(order)
    for obj in [order,['material_cost','reusable_remnant'],['reusable_remnant','scrap_length','material_cost']]:
        c={**cp,'objectives':obj};c['hash']=problem_hash(c);r=structural.solve(c,2);want=expected(c,vals)
        assert r['search_complete'],(seed,r)
        if want is None: assert r['status']=='infeasible'
        else: assert r['status']=='optimal' and objective_key(obj,verify(c,r['plan']))==want


def test_allocation_batch_avoids_scarce_stock_greedy_trap():
    # Cheap long stock is scarce. Reserve it for the long piece; allocating it
    # to short demand first creates a very expensive purchase.
    cp=make_problem([8,4],[100000,100000],[(10,100000,1),(9,None,20),(5,None,2)],maxp=1,
        objectives=['material_cost','total_stock_length','stock_count'])
    r=structural.solve(cp,2);assert r['status']=='optimal' and r['components'][0]['method']=='lexicographic-allocation'
    assert verify(cp,r['plan'])['material_cost']==30_000_000
    assert r['components'][0]['augmentations']<=4


def test_allocation_edge_limit_is_not_proof(monkeypatch):
    from optimization import exact_allocation
    monkeypatch.setattr(exact_allocation,'MAX_EDGES',1)
    cp=make_problem([8,4],[10,10],[(10,10,1),(9,None,20),(5,None,2)],maxp=1,objectives=['material_cost'])
    r=structural.solve(cp,2);assert r['status']=='feasible' and not r['search_complete']
    verify(cp,r['plan'])

@pytest.mark.parametrize('seed',range(1120,1220))
def test_equal_width_grouping_oracle(seed,monkeypatch):
    from optimization import exact_grouping
    rng=Random(seed); cp=make_problem([2,2,4,4],[1,2,1,2],[(10,2,3),(8,None,2)],
        objectives=['reusable_remnant','material_cost','stock_count','scrap_length'],rules={'kerf_mm':rng.choice(['0','0.01','0.25']),'min_remnant_mm':rng.choice(['0','1','2'])})
    order=list(cp['objectives']);rng.shuffle(order);cp['objectives']=order;cp['hash']=problem_hash(cp)
    vals=[verify(cp,p) for p in independent_plans(cp)]
    # Force the grouping admission on small instances to compare directly to
    # an oracle that places every original-code piece individually.
    monkeypatch.setattr(mult,'MAX_PARTS',2)
    r=structural.solve(cp,2);assert r['status']=='optimal',r
    assert r['components'][0]['method']=='equal-width-multiplicity'
    assert objective_key(order,verify(cp,r['plan']))==expected(cp,vals)
    assert r['levels_proven']==0

@pytest.mark.parametrize('n,total',[(300,50000),(600,100000),(1800,200000)])
def test_equal_width_large_full_plan(n,total):
    # 3 pieces per bar possible: this is not the pair-only structural path.
    # A length 2+3+5 exact fill, quantities equal per width class.
    # Use 3 equal populations and no physical-piece expansion.
    n=3*(n//3); each=total//3; m=n//3
    q=[each//m+int(i<each%m) for i in range(m)]
    cp=make_problem([2]*m+[3]*m+[5]*m,q*3,[(10,None,1)],objectives=['stock_count','scrap_length'])
    r=structural.solve(cp,5); assert r['status']=='optimal',r
    assert r['components'][0]['method']=='equal-width-multiplicity'
    v=verify(cp,r['plan']);assert v['stock_count']==each and v['scrap_length']==0


def test_grouping_never_merges_distinct_objective():
    from optimization import exact_grouping
    cp=make_problem([2]*13,[2]*13,[(10,None,1)],objectives=['distinct_patterns','stock_count'])
    assert exact_grouping.group(cp,time.monotonic()+1) is None
    r=structural.solve(cp,1);assert r['status']=='incompatible' and not r['search_complete']


def test_expansion_trillion_quantity_and_original_codes():
    from optimization import exact_grouping
    cp=make_problem([2,2,2],[10**12,10**12,10**12],[(10,None,1)],objectives=['stock_count','scrap_length'])
    sub,members=exact_grouping.group(cp,time.monotonic()+1)
    p=[(0,(5,),600_000_000_000)]
    rows=exact_grouping.expand(cp,members,p,time.monotonic()+1)
    assert len(rows)<=5 and verify(cp,rows)['stock_count']==600_000_000_000


def test_grouping_output_limit_is_not_proof(monkeypatch):
    from optimization import exact_grouping
    monkeypatch.setattr(exact_grouping,'MAX_OUTPUT_CELLS',1)
    cp=make_problem([2]*13,[3]*13,[(10,None,1)],objectives=['stock_count'])
    r=structural.solve(cp,1);assert not r['search_complete'] and r['status']=='unknown'


def test_explicit_fallback_uncovered_general():
    cp=make_problem(list(range(1,14)),[2]*13,[(20,None,1)],objectives=['stock_count','distinct_patterns'])
    r=structural.solve_with_fallback(cp,.2);assert r.get('research_fallback') and r['levels_proven']==0
    verify(cp,r['plan'])


def test_timed_single_component_keeps_candidate(monkeypatch):
    from optimization import exact_engine
    cp=make_problem([6,4,3],[10,12,14],[(10,None,1)],objectives=['stock_count','distinct_patterns'])
    seed=exact_engine.construct(cp)
    def timed(c,budget,incumbent=None,**kw):
        time.sleep(budget+.001)
        return {'status':'feasible','plan':seed,'search_complete':False,'stop_reason':'search_time_limit','levels_proven':0}
    monkeypatch.setattr(mult,'solve',timed)
    r=structural.solve(cp,.03)
    assert r['status']=='feasible' and not r['search_complete']
    verify(cp,r['plan'])

@pytest.mark.parametrize('seed',range(1220,1320))
def test_independent_hall_bound(seed):
    from optimization import exact_structural_evidence as ev, physical
    rng=Random(seed);n=rng.randint(2,4);q=[1]*n
    for _ in range(rng.randrange(9-n)):q[rng.randrange(n)]+=1
    cp=make_problem([rng.randint(4,10) for _ in q],q,[(10,None,rng.randint(0,4))],objectives=['stock_count','material_cost','scrap_length'])
    r=structural.solve(cp,1);assert r['status']=='optimal'
    pub={'units':'0.01mm','patterns':[{'stock':cp['stocks'][j]['code'],'repetitions':reps,'segments':physical.layout(cp,j,a)} for j,a,reps in r['plan']]}
    check=ev.check(cp,pub); assert check['checked'],check
    vals=[verify(cp,p) for p in independent_plans(cp)]
    assert check['minimum_bars']==min(x['stock_count'] for x in vals)
    assert check['product_proof_levels']==0


def test_independent_bound_fails_closed():
    from optimization import exact_structural_evidence as ev,physical
    cp=make_problem([4,6],[2,2],[(10,None,1)],objectives=['stock_count'])
    # A feasible but unnecessarily wasteful plan cannot pass the bound test.
    bad={'units':'0.01mm','patterns':[{'stock':cp['stocks'][0]['code'],'repetitions':2,'segments':physical.layout(cp,0,a)} for a in [(1,0),(0,1)]]}
    assert ev.check(cp,bad)['reason']=='bound_not_reached'
    wrong={**cp,'hash':'not-the-hash'};assert ev.check(wrong,bad)['reason']=='canonical_hash'
    c={**cp,'objectives':['distinct_patterns']};c['hash']=problem_hash(c);assert ev.check(c,bad)['reason']=='unsupported_objectives'
    malformed={**bad,'patterns':[{'stock':cp['stocks'][0]['code'],'repetitions':True,'segments':physical.layout(cp,0,(1,1))}]}
    assert ev.check(cp,malformed)['reason']=='physical_plan_invalid'
