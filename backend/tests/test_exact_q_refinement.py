"""Independent differential tests for 015Q's bounded candidate generators."""
from collections import Counter
from copy import deepcopy
from fractions import Fraction
from functools import lru_cache
import random
import time

import pytest

from optimization import exact_plan_guard as guard, exact_q_refinement as q, physical, verifier
from optimization.canonical import ProblemIn, canonicalize, objective_key
from optimization.exact_k_budget import Budget


def checked(cp, rows):
    c = guard.check(cp, rows, time.monotonic()+10, publication=True)
    assert c is not None
    published = {'units': '0.01mm', 'patterns': [
        {'stock': cp['stocks'][j]['code'], 'repetitions': r,
         'segments': physical.layout(cp, j, a)} for j, a, r in c.plan]}
    report = verifier.verify_plan(cp, published)
    assert report['valid'], report['errors']
    assert report['objective_values'] == c.values
    return c


def fixed_pattern_oracle(cp, rows, prefix):
    """Enumerate individual bar stock assignments, tiny problems only.

    Uses the physical generator for edge eligibility, not the new heap or
    its purchase-field selector. Product verifier checks the chosen result.
    """
    bars = [a for _, a, r in rows for _ in range(r)]
    assert len(bars) <= 8
    stocks = cp['stocks']
    supply = tuple(len(bars) if s['avail'] is None else s['avail'] for s in stocks)
    choices = [tuple(j for j in range(len(stocks)) if physical.fits(cp, j, a)) for a in bars]

    @lru_cache(None)
    def visit(i, left):
        if i == len(bars):
            return (0,)*len(prefix)
        best = None
        for j in choices[i]:
            if not left[j]:
                continue
            after = list(left)
            after[j] -= 1
            tail = visit(i+1, tuple(after))
            if tail is None:
                continue
            value = objective_key(prefix, physical.additive_coeffs(cp, j, bars[i]))
            total = tuple(x+y for x, y in zip(value, tail))
            if best is None or total < best:
                best = total
        return best

    return visit(0, supply)


def random_case(seed):
    rng = random.Random(182700+seed)
    n = rng.randint(2, 5)
    mats = ['A', 'B'] if seed % 3 == 0 else ['A']
    parts = [dict(code=f'P{i}', material=mats[i % len(mats)], length_mm=rng.randint(8, 39),
                  quantity=rng.randint(1, 2)) for i in range(n)]
    # At most 8 physical bars in the independent enumeration.
    while sum(p['quantity'] for p in parts) > 8:
        next(p for p in parts if p['quantity'] == 2)['quantity'] = 1
    stocks = []
    for material in mats:
        stocks.append(dict(code=f'{material}-fallback', material=material, length_mm=100,
                           quantity=None, unit_cost=rng.randint(8, 16)))
        for j in range(3):
            stocks.append(dict(code=f'{material}-S{j}', material=material, length_mm=rng.randint(24, 100),
                               quantity=rng.choice([0, 1, 2, None]), unit_cost=rng.randint(0, 12)))
    prefixes = [('material_cost',), ('stock_count', 'material_cost', 'total_stock_length'),
                ('stock_count', 'total_stock_length', 'material_cost'),
                ('scrap_length', 'material_cost'), ('reusable_remnant', 'material_cost', 'stock_count')]
    prefix = list(prefixes[seed % len(prefixes)])
    # For scrap and reusable remnant in this prefix, remnants are disabled.
    rmin = 0 if ('scrap_length' in prefix or 'reusable_remnant' in prefix) else rng.choice([0, 9])
    cp = canonicalize(ProblemIn(stocks=stocks, parts=parts, objectives=prefix+['distinct_patterns'],
                                rules=dict(kerf_mm=1, head_trim_mm=2, tail_trim_mm=3, min_remnant_mm=rmin),
                                constraints=[dict(type='max_pieces_per_pattern', value=3)]))
    rows = []
    remaining = [s['avail'] for s in cp['stocks']]
    for i, p in enumerate(cp['parts']):
        a = tuple(int(k == i) for k in range(n))
        for _ in range(p['d']):
            choices = [j for j in range(len(stocks)) if remaining[j] != 0 and physical.fits(cp, j, a)]
            j = rng.choice(choices)
            if remaining[j] is not None:
                remaining[j] -= 1
            rows.append((j, a, 1))
    return cp, rows, prefix


@pytest.mark.parametrize('seed', range(240))
def test_fixed_pattern_exhaustive(seed):
    cp, rows, prefix = random_case(seed)
    before = checked(cp, rows)
    frozen = deepcopy(cp), deepcopy(before.plan), deepcopy(before.values)
    candidate = q.purchase_candidate(cp, before, time.monotonic()+3)
    after = checked(cp, candidate) if candidate else before
    expected = fixed_pattern_oracle(cp, before.plan, prefix)
    assert objective_key(prefix, after.values) == expected
    assert objective_key(cp['objectives'], after.values) <= objective_key(cp['objectives'], before.values)
    assert after.values['stock_count'] == before.values['stock_count']
    assert (cp, before.plan, before.values) == frozen
    assert q.purchase_candidate(cp, after, time.monotonic()+3) is None


def make_case(objectives=('material_cost','total_stock_length','distinct_patterns'), rmin=0, count=10):
    cp = canonicalize(ProblemIn(stocks=[dict(code='large', length_mm=120, unit_cost=10),
                                     dict(code='cheap', length_mm=60, quantity=3, unit_cost=1),
                                     dict(code='medium', length_mm=80, unit_cost=4)],
                                parts=[dict(code='A', length_mm=40, quantity=count)],
                                objectives=list(objectives), rules=dict(kerf_mm=2, min_remnant_mm=rmin)))
    j = next(i for i,s in enumerate(cp['stocks']) if s['code']=='large')
    return cp, checked(cp, [(j,(1,),count)])


def test_finite_stock_split_and_large_multiplicity():
    cp, before = make_case(count=10**12)
    after = checked(cp, q.purchase_candidate(cp, before, time.monotonic()+3))
    assert after.values['stock_count'] == 10**12
    assert after.values['material_cost'] == 3*100+(10**12-3)*400
    assert after.values['distinct_patterns'] == 2


@pytest.mark.parametrize('objectives,rmin', [(['distinct_patterns','material_cost'],0),
    (['scrap_length','material_cost'],20), (['reusable_remnant','material_cost'],20),
    (['stock_count'],0)])
def test_unsupported_earlier_objective_abstains(objectives,rmin):
    cp, before = make_case(objectives,rmin)
    assert q.purchase_candidate(cp,before,time.monotonic()+3) is None


def test_expiry_and_dense_and_geometry_admission(monkeypatch):
    cp, before = make_case()
    assert q.purchase_candidate(cp,before,time.monotonic()-1) is None
    monkeypatch.setattr(q,'MAX_SCAN_CELLS',0)
    assert q.purchase_candidate(cp,before,time.monotonic()+3) is None
    monkeypatch.setattr(q,'MAX_SCAN_CELLS',1000)
    monkeypatch.setattr(q,'MAX_HUB_SEGMENTS',7)
    assert q.purchase_candidate(cp,before,time.monotonic()+3) is None


def sparse_case():
    cp = canonicalize(ProblemIn(stocks=[dict(code='S',length_mm=100,quantity=10,unit_cost=1)],
        parts=[dict(code='A',length_mm=50,quantity=3),dict(code='B',length_mm=25,quantity=3)],
        objectives=['stock_count','material_cost']))
    # 1.5*(2 A) + .75*(4 B) covers demand exactly in LP. The second
    # pattern may contain more copies than total demand, so use legal
    # alternate fractional column 2 B with x=1.5 instead.
    sol={'phase':Fraction(0),'basis':None,'basis_sparse':[(0,((0,2),)),(0,((1,2),))],
         'x':[Fraction(3,2),Fraction(3,2)]}
    return cp, sol


def exact_tiny_repair(sub, deadline):
    """Independent exhaustive single-material residual search, tiny test only."""
    n=len(sub['parts']); R=tuple(p['d'] for p in sub['parts']); A=tuple(s['avail'] for s in sub['stocks'])
    from itertools import product
    choices = [(j,a) for a in product(*(range(r+1) for r in R)) if any(a)
               for j in range(len(A)) if physical.fits(sub,j,a)]
    @lru_cache(None)
    def visit(rem, avail):
        if time.monotonic() >= deadline:
            return None
        if not any(rem):
            return ()
        best = None
        pivot = next(i for i,r in enumerate(rem) if r)
        for j,a in choices:
            if avail[j]==0 or not a[pivot] or any(x>r for x,r in zip(a,rem)):
                continue
            left=list(avail)
            if left[j] is not None: left[j]-=1
            tail=visit(tuple(r-x for x,r in zip(a,rem)),tuple(left))
            if tail is not None and (best is None or len(tail)+1<len(best)):
                best=((j,a,1),)+tail
        return best
    return visit(R,A)


def test_sparse_fractional_recovers_verified_plan():
    cp, sol = sparse_case()
    frozen = deepcopy(cp), deepcopy(sol)
    rows,meta=q.recover_sparse_fractional(cp,sol,Budget(time.monotonic()+3,100000),exact_tiny_repair)
    assert meta == {'status':'sparse_fractional_recovered','residual_pieces':2}
    assert checked(cp,rows).values['stock_count']==3
    assert (cp,sol)==frozen


@pytest.mark.parametrize('fault', ['phase','boolphase','dense','negative','float','boolstock','duplicate','index',
    'count','material','overdraw','artificial','bad_length','bits','work','deadline','no_repair','bad_repair'])
def test_sparse_rejects_or_abstains(fault):
    cp,sol=sparse_case(); deadline=time.monotonic()+3; work=100000; repair=exact_tiny_repair
    if fault=='phase':sol['phase']=1
    elif fault=='boolphase':sol['phase']=False
    elif fault=='dense':sol['basis']=[]
    elif fault=='negative':sol['x'][0]=Fraction(-1,2)
    elif fault=='float':sol['x'][0]=1.5
    elif fault=='boolstock':sol['basis_sparse'][0]=(True,((0,2),))
    elif fault=='duplicate':sol['basis_sparse'][0]=(0,((0,1),(0,1)))
    elif fault=='index':sol['basis_sparse'][0]=(0,((2,1),))
    elif fault=='count':sol['basis_sparse'][0]=(0,((0,4),))
    elif fault=='material':cp['stocks'][0]['material']='wrong'
    elif fault=='overdraw':sol['x'][0]=Fraction(5,2)
    elif fault=='artificial':sol['basis_sparse'][0]=(-2,0)
    elif fault=='bad_length':sol['x'].append(Fraction(0))
    elif fault=='bits':sol['x'][0]=Fraction(1,1<<2050)
    elif fault=='work':work=1
    elif fault=='deadline':deadline=time.monotonic()-1
    elif fault=='no_repair':repair=lambda *args:None
    elif fault=='bad_repair':repair=lambda *args:[(0,(3,3),1)]
    rows,meta=q.recover_sparse_fractional(cp,sol,Budget(deadline,work),repair)
    assert rows is None
    assert meta['status'] != 'sparse_fractional_recovered'


@pytest.mark.parametrize('seed', range(160))
def test_multipiece_patterns_exhaustive(seed):
    cp, _, prefix = random_case(seed+3000)
    rng = random.Random(seed+19015)
    n=len(cp['parts']); bars=[]
    for material in sorted({p['material'] for p in cp['parts']}):
        todo=[i for i,p in enumerate(cp['parts']) if p['material']==material for _ in range(p['d'])]
        rng.shuffle(todo)
        while todo:
            take=todo[:rng.randint(1,2)];del todo[:len(take)]
            counts=Counter(take)
            bars.append(tuple(counts[i] for i in range(n)))
    avail=[s['avail'] for s in cp['stocks']]; rows=[]
    for a in bars:
        choices=[j for j in range(len(avail)) if avail[j]!=0 and physical.fits(cp,j,a)]
        j=rng.choice(choices)
        if avail[j] is not None:avail[j]-=1
        rows.append((j,a,1))
    before=checked(cp,rows)
    candidate=q.purchase_candidate(cp,before,time.monotonic()+3)
    after=checked(cp,candidate) if candidate else before
    assert objective_key(prefix,after.values)==fixed_pattern_oracle(cp,before.plan,prefix)
    assert objective_key(cp['objectives'],after.values)<=objective_key(cp['objectives'],before.values)


def test_fractional_floor_finite_supply_and_residual():
    cp=canonicalize(ProblemIn(stocks=[dict(code='S',length_mm=100,quantity=2,unit_cost=1),
        dict(code='F',length_mm=100,quantity=None,unit_cost=3)],
        parts=[dict(code='A',length_mm=50,quantity=3),dict(code='B',length_mm=25,quantity=3)],
        objectives=['material_cost','stock_count']))
    s=next(j for j,x in enumerate(cp['stocks']) if x['code']=='S')
    f=next(j for j,x in enumerate(cp['stocks']) if x['code']=='F')
    sol={'phase':Fraction(0),'basis':None,'basis_sparse':[(s,((0,2),)),(f,((1,2),))],
         'x':[Fraction(3,2),Fraction(3,2)]}
    rows,meta=q.recover_sparse_fractional(cp,sol,Budget(time.monotonic()+3,100000),exact_tiny_repair)
    assert meta['status']=='sparse_fractional_recovered'
    assert checked(cp,rows).values['stock_count']==3
    assert sum(r for j,a,r in rows if j==s)<=2


@pytest.mark.parametrize('count', [3, 5, 101, 10001])
def test_actual_constructive_residual(count):
    from optimization.exact_engine import construct
    cp=canonicalize(ProblemIn(stocks=[dict(code='S',length_mm=100,quantity=None,unit_cost=1)],
        parts=[dict(code='A',length_mm=50,quantity=count),dict(code='B',length_mm=25,quantity=count)],
        objectives=['stock_count','material_cost']))
    sol={'phase':Fraction(0),'basis':None,'basis_sparse':[(0,((0,2),)),(0,((1,2),))],
         'x':[Fraction(count,2),Fraction(count,2)]}
    rows,meta=q.recover_sparse_fractional(cp,sol,Budget(time.monotonic()+3,100000),construct)
    assert meta['status']=='sparse_fractional_recovered'
    assert checked(cp,rows).values['stock_count']==count
