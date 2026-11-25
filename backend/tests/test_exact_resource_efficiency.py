"""Resource-only changes must preserve original D decisions and strict validation."""
from collections import Counter
from copy import deepcopy
import time
from random import Random
import pytest
from optimization import exact_wide as wide, exact_plan_guard as guard, exact_runtime, physical
from test_exact_multiplicity import make_problem, independent_plans, verify

# Frozen decision references, independent of the optimized implementations.
def reference_fit(weights,demand,capacity,maxp,*,seed=None,order=None):
    groups=Counter()
    def add(a,slack,slots,q):
        if q:groups[a,slack,slots]+=q
    for a,q in (seed or {}).items():add(a,capacity-sum(weights[i]*c for i,c in a),maxp-sum(c for _,c in a),q)
    if order is None:order=sorted(range(len(weights)),key=lambda i:(-weights[i],i))
    for i in order:
        w=weights[i];q=demand[i]
        if not q:continue
        eligible=sorted((slack,slots,a) for a,slack,slots in groups if slack>=w and slots>0)
        for slack,slots,a in eligible:
            if not q:break
            old=(a,slack,slots);count=groups.get(old,0)
            if not count:continue
            take=min(slack//w,slots);full=min(count,q//take);rem=q-full*take
            partial=min(take,rem) if full<count else 0
            if not full and not partial:continue
            del groups[old];add(a,slack,slots,count-full-int(bool(partial)))
            if full:
                b=Counter(dict(a));b[i]+=take;add(tuple(sorted(b.items())),slack-take*w,slots-take,full);q-=full*take
            if partial:
                b=Counter(dict(a));b[i]+=partial;add(tuple(sorted(b.items())),slack-partial*w,slots-partial,1);q-=partial
        if q:
            take=min(capacity//w,maxp);full,rem=divmod(q,take)
            add(((i,take),),capacity-take*w,maxp-take,full)
            if rem:add(((i,rem),),capacity-rem*w,maxp-rem,1)
    out=Counter()
    for (a,_,_),q in groups.items():out[a]+=q
    return out


def reference_complements(weights,demand,C,maxp,triple_first):
    R=list(demand);rows=Counter();buckets={}
    for i,w in enumerate(weights):buckets.setdefault(w,[]).append(i)
    widths=sorted(buckets)
    def pick(w,used):
        return next((i for i in buckets.get(w,()) if R[i]>used.get(i,0)),None)
    def pair(i):
        j=pick(C-weights[i],{i:1});return None if j is None else Counter((i,j))
    def triple(i):
        target=C-weights[i]
        for w in reversed(widths):
            if w<(target+1)//2 or w>target-widths[0]:continue
            j=pick(w,{i:1})
            if j is None:continue
            used=Counter((i,j));k=pick(target-w,used)
            if k is not None:used[k]+=1;return used
        return None
    for i in sorted(range(len(weights)),key=lambda i:(-weights[i],i)):
        while R[i]:
            p=triple(i) if triple_first and maxp>=3 else None
            if p is None and maxp>=2:p=pair(i)
            if p is None and not triple_first and maxp>=3:p=triple(i)
            if p is None:break
            q=min(R[j]//c for j,c in p.items())
            for j,c in p.items():R[j]-=q*c
            rows[tuple(sorted(p.items()))]+=q
    return rows,R

@pytest.mark.parametrize('seed',range(240))
def test_unchanged_decision_semantics(seed):
    rng=Random(991143+seed);C=rng.randrange(8,100);n=rng.randrange(1,35);maxp=rng.randrange(1,12)
    w=[rng.randrange(1,C+1) for _ in range(n)];d=[rng.randrange(0,10000) for _ in w]
    order=list(range(n));rng.shuffle(order);end=time.monotonic()+3
    assert wide._best_fit(w,d,C,maxp,end,order=order)==reference_fit(w,d,C,maxp,order=order)
    for first in (True,False):
        rows,rest=wide._complements(w,d,C,maxp,end,triple_first=first)
        assert (rows,rest)==reference_complements(w,d,C,maxp,first)
        assert wide._best_fit(w,rest,C,maxp,end,seed=rows)==reference_fit(w,rest,C,maxp,seed=rows)

@pytest.mark.parametrize('seed',range(120))
def test_sparse_guard_matches_dense_and_geometry(seed):
    r=Random(seed+153009);n=r.randrange(1,4)
    cp=make_problem([r.randrange(1,9) for _ in range(n)],[r.randrange(1,3) for _ in range(n)],[(14,r.choice([None,1,3]),2)],objectives=['stock_count','material_cost','total_stock_length','scrap_length','distinct_patterns','reusable_remnant'],rules={'kerf_mm':r.choice([0,1]),'head_trim_mm':r.choice([0,1]),'tail_trim_mm':r.choice([0,1]),'min_remnant_mm':r.choice([0,2,5])},maxp=r.choice([1,2,4]))
    for plan in independent_plans(cp):
        rows=wide._sparse(plan);end=time.monotonic()+2
        a=guard.check_sparse(cp,0,rows,end,publication=True);b=guard.check(cp,plan,end,publication=True)
        assert a is not None and b is not None
        assert a.values==b.values==verify(cp,plan)
        assert (a.segments,a.max_row_segments)==(b.segments,b.max_row_segments)
        assert sorted(wide._dense(rows,n,0,end))==b.plan

@pytest.mark.parametrize('rows',[{((True,1),):1},{((0,True),):1},{((0,1.0),):1},{((0,0),):1},{((0,-1),):1},{((0,1),):True},{((0,1),):10**1000},{((0,10**1000),):1},{((0,1),(0,1)):1},{((1,1),(0,1)):1},{((2,1),):1},{():1},{((0,1),):1},[]])
def test_sparse_rejects_malformed(rows):
    cp=make_problem([6,3],[2,2],[(10,None,1)],objectives=['stock_count'])
    assert guard.check_sparse(cp,0,rows,time.monotonic()+1) is None


def test_sparse_admission_and_expiration(monkeypatch):
    cp=make_problem([6,3],[2,2],[(10,None,1)],objectives=['stock_count'])
    rows={((0,1),(1,1)):2}
    with pytest.raises(guard.PlanStop,match='search_time_limit'):guard.check_sparse(cp,0,rows,time.monotonic()-1)
    monkeypatch.setattr(guard,'MAX_DENSE_CELLS',1)
    with pytest.raises(guard.PlanStop,match='dense_cell_limit'):guard.check_sparse(cp,0,rows,time.monotonic()+1)
    monkeypatch.setattr(guard,'MAX_DENSE_CELLS',8000000);monkeypatch.setattr(guard,'MAX_ROW_SEGMENTS',1)
    with pytest.raises(guard.PlanStop,match='publication_geometry_limit'):guard.check_sparse(cp,0,rows,time.monotonic()+1,publication=True)


def test_dense_expansion_only_for_improving_candidate(monkeypatch):
    cp=make_problem(list(range(26,46)),[30]*20,[(100,None,1)],objectives=['stock_count','scrap_length'])
    w=[p['w'] for p in cp['parts']];d=[p['d'] for p in cp['parts']];C=cp['stocks'][0]['C'];m=C//min(w)
    rows=wide._best_fit(w,d,C,m,time.monotonic()+2);calls=[];original=wide._dense
    monkeypatch.setattr(wide,'_best_fit',lambda *a,**k:rows.copy());monkeypatch.setattr(wide,'_complements',lambda *a,**k:(Counter(),d))
    monkeypatch.setattr(wide,'_repair',lambda *a,**k:(rows.copy(),{}))
    monkeypatch.setattr(wide,'_dense',lambda *a,**k:(calls.append(1),original(*a,**k))[1])
    result=wide.solve(cp,2)
    assert result['plan'] and len(calls)==1
    verify(cp,result['plan'])

@pytest.mark.parametrize('seed',range(180))
def test_sparse_legacy_construction_is_identical(seed):
    from optimization import exact_engine
    rng=Random(49282+seed);n=rng.randrange(1,35);C=rng.randrange(9,100);m=rng.randrange(1,20)
    cp=make_problem([rng.randrange(1,C+1) for _ in range(n)],[rng.randrange(1,10000) for _ in range(n)],[(C,rng.choice([None,1,5000,1000000]),2)],objectives=['stock_count','scrap_length','distinct_patterns'],maxp=m)
    w=[p['w'] for p in cp['parts']];d=[p['d'] for p in cp['parts']];s=cp['stocks'][0];deadline=time.monotonic()+3
    old=exact_engine.construct(cp,deadline)
    new=wide._construct_sparse(w,d,s['C'],m,s['avail'],deadline)
    if old is None:assert new is None
    else:assert new==wide._sparse(old)

@pytest.mark.parametrize('zero',[False,0.0])
def test_zero_fast_path_does_not_accept_noninteger(zero):
    cp=make_problem([8,2],[1,1],[(10,None,1)],objectives=['stock_count'])
    assert guard.check(cp,[(0,(1,zero),1),(0,(0,1),1)],time.monotonic()+2) is None

@pytest.mark.parametrize('seed',range(120))
def test_singleton_key_is_identical_to_dense_physics(seed):
    from optimization import exact_structural as structural
    from optimization.canonical import objective_key
    rng=Random(233002+seed);n=rng.randrange(1,15)
    obj=['stock_count','material_cost','total_stock_length','scrap_length','distinct_patterns','reusable_remnant'];rng.shuffle(obj)
    cp=make_problem([rng.randrange(2,25) for _ in range(n)],[rng.randrange(1,10000) for _ in range(n)],[(rng.randrange(10,35),None,rng.randrange(0,10)) for _ in range(6)],objectives=obj,maxp=1,rules={'kerf_mm':rng.choice(['0','0.01','0.25']),'head_trim_mm':rng.choice(['0','0.1']),'tail_trim_mm':rng.choice(['0','0.1']),'min_remnant_mm':rng.choice(['0','1','3'])})
    for i,p in enumerate(cp['parts']):
        for j,s in enumerate(cp['stocks']):
            if p['w']>s['C']:continue
            vals=physical.additive_coeffs(cp,j,structural._one(cp,i));vals={k:v*p['d'] for k,v in vals.items()};vals['distinct_patterns']=1
            assert structural._singleton_key(cp,i,j)==(objective_key(obj,vals),j)
    r=structural.solve(cp,3)
    if r.get('plan') is not None:verify(cp,r['plan'])
