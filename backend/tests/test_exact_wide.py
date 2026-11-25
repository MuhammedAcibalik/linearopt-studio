"""Independent small physical oracle, metamorphic tests and wide-domain guards."""
from collections import Counter
from copy import deepcopy
from random import Random
import time
import pytest
from optimization import exact_wide as wide, exact_wide_evidence as evidence, physical
from optimization.canonical import objective_key,problem_hash
from test_exact_multiplicity import make_problem, independent_plans, verify


def published(cp,plan):
    return {'units':'0.01mm','patterns':[{'stock':cp['stocks'][s]['code'],'repetitions':q,'segments':physical.layout(cp,s,a)} for s,a,q in plan]}

@pytest.mark.parametrize('seed',range(120))
def test_batch_methods_preserve_full_demand(seed):
    rng=Random(7200+seed); n=rng.randrange(1,6); cap=rng.randrange(7,18); k=rng.randrange(0,2); maxp=rng.randrange(1,7)
    lengths=[rng.randrange(1,cap+1) for _ in range(n)]; qs=[rng.randrange(1,5) for _ in lengths]
    cp=make_problem(lengths,qs,[(cap,None,1)],objectives=['stock_count','scrap_length','distinct_patterns'],rules={'kerf_mm':str(k)},maxp=maxp)
    w=[p['w'] for p in cp['parts']];d=[p['d'] for p in cp['parts']];C=cp['stocks'][0]['C'];end=time.monotonic()+2
    for first in (True,False):
        seedrows,rest=wide._complements(w,d,C,maxp,end,triple_first=first)
        rows=wide._best_fit(w,rest,C,maxp,end,seed=seedrows)
        plan=wide._dense(rows,n,0,end);v=verify(cp,plan)
        repaired,stats=wide._repair(rows,w,C,maxp,end)
        r=verify(cp,wide._dense(repaired,n,0,end)); assert r['stock_count']<=v['stock_count']
        assert stats['repair_saved_bars']==v['stock_count']-r['stock_count']

@pytest.mark.parametrize('seed',range(180))
def test_bound_against_independent_physical_oracle(seed):
    rng=Random(77100+seed);n=rng.randrange(1,5); lengths=[rng.randrange(1,9) for _ in range(n)];qs=[1]*n
    for _ in range(rng.randrange(0,8-n)):qs[rng.randrange(n)]+=1
    stocks=[(rng.randrange(3,12),rng.choice([None,0,1,2,3,4]),rng.randrange(0,5)) for _ in range(rng.randrange(1,4))]
    if seed%3==0: mats=[rng.choice(['A','B']) for _ in lengths];smats=[rng.choice(['A','B']) for _ in stocks]
    else:mats=smats=None
    cp=make_problem(lengths,qs,stocks,objectives=['stock_count','material_cost'],rules={'kerf_mm':rng.choice(['0','0.25']),'head_trim_mm':rng.choice(['0','0.1']),'tail_trim_mm':rng.choice(['0','0.1'])},maxp=rng.choice([None,1,2,3]),materials=mats,stock_materials=smats)
    plans=independent_plans(cp)
    try:cert=evidence.propose(cp)
    except ValueError:
        assert not plans;return
    checked=evidence.check(cp,cert);assert checked['checked']
    if plans:
        optimum=min(sum(q for _,_,q in plan) for plan in plans)
        assert checked['lower_bound']<=optimum
        # Verify every evaluated witness family, not just the selected winner.
        for group in evidence._groups(cp).values():
            C=group[2]
            for t in {1,C//2,C//2+1,*[w for w,_ in group[0]]}:
                for kind in ('cardinality','dual-threshold'):
                    if t<1 or t>C or kind=='dual-threshold' and t>C//2:continue
                    assert evidence._evaluate(group,kind,t)<=optimum
        best=next(p for p in plans if sum(q for _,_,q in p)==optimum)
        checked=evidence.check(cp,cert,published(cp,best)); assert checked['minimum_count_reached']==(checked['lower_bound']==optimum)

@pytest.mark.parametrize('seed',range(100))
def test_exact_two_bin_dp(seed):
    rng=Random(29200+seed);n=rng.randrange(2,9);w=[rng.randrange(1,15) for _ in range(n)];C=rng.randrange(5,30);maxp=rng.randrange(1,6);counts=Counter(range(n))
    expect=any(0<mask<(1<<n)-1 and mask.bit_count()<=maxp and n-mask.bit_count()<=maxp and sum(w[i] for i in range(n) if mask>>i&1)<=C and sum(w[i] for i in range(n) if not mask>>i&1)<=C for mask in range(1<<n))
    r=wide._partition_two(w,counts,C,maxp,time.monotonic()+1)
    assert (r is not None)==expect
    if r:
        a,b=map(lambda p:Counter(dict(p)),r);assert a+b==counts
        assert all(sum(w[i]*q for i,q in p.items())<=C and sum(p.values())<=maxp for p in (a,b))

def test_repair_batches_3_to_2():
    # Three 6+? underfilled patterns; no pair fits one but three fit two.
    w=[4,2];rows=Counter({((0,1),(1,1)):3000});end=time.monotonic()+2
    result,stats=wide._repair(rows,w,10,10,end)
    assert sum(result.values())==2000 and stats['repair_saved_bars']==1000
    got=Counter()
    for a,q in result.items():
        for i,c in a:got[i]+=c*q
    assert got=={0:3000,1:3000}

def test_supply_and_dual_improve_volume():
    cp=make_problem([5],[100],[(10,1,1),(6,None,1)],objectives=['stock_count']);c=evidence.propose(cp); assert c['value']==99
    cp=make_problem([6,5],[10,10],[(10,None,1)],objectives=['stock_count']);c=evidence.propose(cp);assert c['value']==15
    assert c['witnesses'][0]['kind']=='dual-threshold'
    p=[(0,(1,0),10),(0,(0,2),5)]
    assert evidence.check(cp,c,published(cp,p))['minimum_count_reached']
    for field,value in [('value',16),('canonical_hash','wrong'),('objective','material_cost'),('format','fake')]:
        bad=deepcopy(c);bad[field]=value;assert not evidence.check(cp,bad)['checked']
    for field,value in [('value',16),('threshold',True),('material','fake'),('kind','fake')]:
        bad=deepcopy(c);bad['witnesses'][0][field]=value;assert not evidence.check(cp,bad)['checked']
    bad=deepcopy(c);bad['witnesses']*=2;assert not evidence.check(cp,bad)['checked']
    bad=deepcopy(cp);bad['parts'][0]['w']+=1;bad['hash']=problem_hash(bad);assert not evidence.check(bad,evidence.propose(cp))['checked']

def test_wide_finite_never_claims_infeasible_on_heuristic_failure():
    cp=make_problem(list(range(1,15)),[10]*14,[(20,1,1)],objectives=['stock_count']);r=wide.solve(cp,1)
    assert r['status']=='unknown' and not r['search_complete'] and r['levels_proven']==0

def test_wide_zero_budget_and_incumbent():
    cp=make_problem(list(range(1,15)),[20]*14,[(20,None,1)],objectives=['stock_count']);r=wide.solve(cp,0);assert r['status']=='unknown'
    r=wide.solve(cp,1);assert r['status']=='feasible';v=verify(cp,r['plan']);s=wide.solve(cp,.02,r['plan']);assert s['status']=='feasible';assert verify(cp,s['plan'])['stock_count']<=v['stock_count']

def test_wide_unique_and_large_counts():
    cp=make_problem(list(range(200,500)),[300]*300,[(1000,None,1)],objectives=['stock_count','scrap_length']);r=wide.solve(cp,3);assert r['status']=='feasible';verify(cp,r['plan']);assert len(r['plan'])<3000
    cp=make_problem(list(range(2,16)),[10**12]*14,[(20,None,1)],objectives=['stock_count']);r=wide.solve(cp,1);assert r['status']=='feasible';verify(cp,r['plan']);assert len(r['plan'])<100
