from collections import Counter
from itertools import combinations_with_replacement
from random import Random
from decimal import Decimal
import time
import pytest
from optimization import exact_fill_core as core,exact_intelligence as intelligence,exact_wide_evidence as evidence
from test_exact_multiplicity import make_problem,independent_plans,verify
from test_exact_wide import published


def modular_fixture(groups, *, seed=17291, kerf=0, head=0, tail=0):
    # All exact-fill triples must have residues (1,2,8) mod 11. Then
    # (groups+1)*(i-k)+(j-k)=0 forces i=j=k. This is a synthetic
    # adversarial sparse hypergraph, not a representative industrial sample.
    C=max(610000,44*groups*groups); C-=C%11
    base_a=(C//5)//11*11+1;base_b=(C//3)//11*11+2
    ls=[];qs=[];rng=Random(seed)
    for i in range(groups):
        a=base_a+11*(groups+1)*i;b=base_b+11*i;c=C-a-b
        q=rng.randint(90,225)
        ls.extend([a-kerf,b-kerf,c-kerf]);qs.extend([q]*3)
    z=lambda x:str(Decimal(x)/100)
    L=C-kerf+(head+kerf if head else 0)+(tail+kerf if tail else 0)
    return make_problem([z(x) for x in ls],qs,[(z(L),None,7)],objectives=['stock_count','material_cost','total_stock_length','scrap_length'],maxp=3,rules={'kerf_mm':z(kerf),'head_trim_mm':z(head),'tail_trim_mm':z(tail)})

@pytest.mark.parametrize('seed',range(160))
def test_complete_full_fill_edge_generation(seed):
    rng=Random(seed+89712); C=rng.randrange(5,26);n=rng.randrange(1,min(C,8));w=rng.sample(range(1,C+1),n);d=[rng.randrange(1,5) for _ in w];m=rng.randrange(1,4)
    got=set(core._edges(w,d,C,m,time.monotonic()+1))
    want=set()
    for j in range(1,m+1):
        for ids in combinations_with_replacement(range(n),j):
            a=Counter(ids)
            if sum(w[i] for i in ids)==C and all(q<=d[i] for i,q in a.items()):want.add(tuple(sorted(a.items())))
    assert got==want

@pytest.mark.parametrize('seed',range(80))
def test_core_never_invents_a_plan(seed):
    rng=Random(seed+91712); C=rng.randrange(5,15);n=rng.randrange(1,min(C,5));w=rng.sample(range(1,C+1),n);d=[1]*n
    for _ in range(rng.randrange(0,8-n)):d[rng.randrange(n)]+=1
    cp=make_problem(w,d,[(C,None,1)],objectives=['stock_count'],maxp=3)
    r=core.solve(cp,1)
    if 'plan' in r:
        v=verify(cp,r['plan']);oracle=independent_plans(cp)
        assert v['stock_count']==min(sum(q for _,_,q in a) for a in oracle)
        assert evidence.check(cp,evidence.propose(cp),published(cp,r['plan']))['minimum_count_reached']
    else:assert r['status'] in ('unknown','incompatible') and not r['search_complete']

@pytest.mark.parametrize('n',[1,10,100,200])
def test_modular_forced_propagation(n):
    cp=modular_fixture(n,kerf=4,head=10,tail=12);r=core.solve(cp,5)
    assert r.get('volume_floor_reached') and r['full_fill_edges']==n and r['forced_patterns']==n
    v=verify(cp,r['plan']);assert v['stock_count']==sum(p['d'] for p in cp['parts'])//3
    assert evidence.check(cp,evidence.propose(cp),published(cp,r['plan']))['minimum_count_reached']


def test_exact_rational_component_and_noninteger_rejection():
    # A cyclic linear incidence system with no degree-one vertex.
    edges=[((0,1),(1,1)),((1,1),(2,1)),((0,1),(2,1))]
    r,forced,linear=core._resolve(edges,[6,5,7],time.monotonic()+1)
    assert r=={0:2,1:3,2:4} and not forced and linear==1
    r,_,_=core._resolve(edges,[1,1,1],time.monotonic()+1);assert r is None


def test_full_fill_failure_does_not_prove_infeasibility():
    cp=make_problem([6,5,3],[1,1,3],[(10,None,1)],objectives=['stock_count'],maxp=3)
    r=core.solve(cp,1);assert r['status']=='unknown' and not r['search_complete'] and r['levels_proven']==0
    assert intelligence.solve(cp,1)['status'] in ('optimal','feasible')


def test_unified_preserves_structural_solution():
    cp=modular_fixture(40);r=intelligence.solve(cp,2);assert r['all_objectives_implied_by_count'] and r['levels_proven']==0
    verify(cp,r['plan'])


def test_unified_routing_does_not_spend_core_budget_on_protected_paths(monkeypatch):
    # The core must not preempt proven structural routes or secondary
    # distinct-pattern optimization which a count floor cannot determine.
    def forbidden(*args,**kwargs):raise AssertionError('core unexpectedly selected')
    monkeypatch.setattr(core,'solve',forbidden)
    cp=make_problem([4,6],[100,100],[(10,None,1)],objectives=['stock_count']);r=intelligence.solve(cp,1)
    assert verify(cp,r['plan'])['stock_count']==100
    cp=modular_fixture(10);cp['objectives']=['stock_count','distinct_patterns']
    from optimization.canonical import problem_hash
    cp['hash']=problem_hash(cp)
    r=intelligence.solve(cp,1);assert verify(cp,r['plan'])['stock_count']==sum(p['d'] for p in cp['parts'])//3
