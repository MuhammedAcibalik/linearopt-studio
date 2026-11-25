"""K-close independent correctness/contract tests. No claim of product CI."""
import copy,time,random,os
import pytest
from fractions import Fraction
from optimization import (exact_k_sparse_master as sm,exact_k_master as old,
    exact_k_evidence as ev,exact_k_support_proof as sp,exact_k_runtime as kr,
    exact_k_hub_adapter as adapter,exact_plan_guard as g,physical)
from optimization.exact_k_budget import Budget,Stop
from optimization.canonical import ProblemIn,canonicalize
from scripts import adversarial_lab as lab

def budget(seconds=3,work=30_000_000):return Budget(time.monotonic()+seconds,work)

@pytest.mark.parametrize('seed',range(160))
def test_sparse_price_vs_full_patterns(seed,monkeypatch):
    cp=lab.case(97000+seed);r=random.Random(seed);v=[(r.randint(-7,7),r.randint(-9,9)) for p in cp['parts']];ps=lab.patterns(cp)
    # Force the sparse frontier on alternating cases; singleton fast path
    # remains independently testable. Only memory abstention triggers it.
    if seed%2:
        def stop(*a):raise Stop('pricing_memory_admission')
        monkeypatch.setattr(sm,'dense_price',stop)
    for j,st in enumerate(cp['stocks']):
        if st['avail']==0:continue
        a,z=sm.price(cp,j,v,budget());ref=[tuple(sum(q*p[k] for q,p in zip(x,v)) for k in range(2)) for jj,x,_ in ps if jj==j]
        if not ref:assert (a,z)==(None,None);continue
        dense=[0]*len(v)
        for i,q in a:dense[i]=q
        assert physical.fits(cp,j,dense) and all(q<=p['d'] for q,p in zip(dense,cp['parts']))
        assert z==max(ref)==tuple(sum(q*p[k] for q,p in zip(dense,v)) for k in range(2))

@pytest.mark.parametrize('seed',range(90))
def test_sparse_master_vs_full_lp(seed):
    from scipy.optimize import linprog
    import numpy as np
    cp=lab.case(97200+seed);ps=lab.patterns(cp);kind=ev.KINDS[seed%3]
    if not ps:return
    finite=[(j,s['avail']) for j,s in enumerate(cp['stocks']) if s['avail'] is not None]
    ref=linprog([v[kind] for j,a,v in ps],A_eq=np.array([a for j,a,v in ps]).T,b_eq=[p['d'] for p in cp['parts']],A_ub=[[int(j==k) for j,a,v in ps] for k,q in finite] or None,b_ub=[q for j,q in finite] or None,bounds=(0,None),method='highs')
    try:r=sm.master(cp,kind,budget())
    except Stop as exc:pytest.skip(str(exc))
    if ref.status==2:assert r['phase']>0;return
    assert ref.status==0 and r['phase']==0 and abs(float(r['value'])-ref.fun)<1e-6
    w=r['witness'];assert all(sum(q*y for q,y in zip(a,w['part_duals']))+w['stock_duals'][j]<=v[kind]*w['scale'] for j,a,v in ps)
    r2=ev.replay(cp,w,budget())
    if r2 is not None:assert r2['bound']>=r['value']

@pytest.mark.parametrize('seed',range(140))
def test_general_support_decision_against_oracle(seed):
    cp=lab.case(98000+seed)
    # All additive objectives can be before support; partial prefixes and
    # support-first are also covered. Change hash through canonical helper.
    from optimization.canonical import problem_hash
    objs=list(lab.GOALS);random.Random(seed).shuffle(objs);cp['objectives']=objs;cp['hash']=problem_hash(cp)
    try:ref=lab.oracle(cp)
    except lab.OracleLimit:pytest.skip('independent oracle limit')
    if ref['plan'] is None:return
    checked=g.check(cp,ref['plan'],time.monotonic()+1);v=checked.values;k=v['distinct_patterns'];prefix={o:v[o] for o in objs[:objs.index('distinct_patterns')]}
    floor=sp.lower(cp,budget());assert floor is not None and floor<=k
    r=sp.decide(cp,k-1,prefix,budget(work=5_000_000));assert r['status'] in ('excluded','unknown'),(seed,cp,r)
    q=sp.decide(cp,k,prefix,budget(work=5_000_000));assert q['status']!='excluded'
    if q['status']=='feasible':
        c=g.check(cp,q['plan'],time.monotonic()+1);assert c and c.values['distinct_patterns']<=k and all(c.values[o]==x for o,x in prefix.items())

@pytest.mark.parametrize('n',[400,1000,2000])
def test_large_sparse_singleton_and_proof(n):
    cp=canonicalize(ProblemIn(stocks=[dict(code='U',length_mm=6250,quantity=None,unit_cost=2),dict(code='F',length_mm=6300,quantity=100,unit_cost=3)],parts=[dict(code=f'P{i}',length_mm=3200+i,quantity=50) for i in range(n)],objectives=['stock_count','material_cost','distinct_patterns']))
    r=sm.master(cp,'stock_count',budget());assert r['value']==50*n and r['peak_inverse_nnz']==n+1
    assert ev.replay(cp,r['witness'],budget())['bound']==50*n
    assert sp.lower(cp,budget())==n
    if n==2000:
        plan,meta=kr.recover(cp,r,None,budget());assert plan and meta['status']=='integral_sparse_master';assert g.check(cp,plan,time.monotonic()+2,publication=True).values['stock_count']==50*n

@pytest.mark.parametrize('seed',range(40))
def test_fixed_count_sparse_vs_dense(seed):
    cp=lab.case(97500+seed)
    try:ref=lab.oracle(cp)
    except lab.OracleLimit:pytest.skip('oracle limit')
    if not ref['plan']:return
    v=g.check(cp,ref['plan'],time.monotonic()+1).values;K=v['stock_count']
    try:a=old.master(cp,'total_stock_length',budget(),K);b=sm.master(cp,'total_stock_length',budget(),K)
    except Stop as exc:pytest.skip(str(exc))
    assert a['phase']==b['phase']==0 and a['value']==b['value']

def big_fixture():
    return canonicalize(ProblemIn(stocks=[dict(code='S',length_mm=100,quantity=None,unit_cost=1)],parts=[dict(code=f'P{i}',length_mm=60,quantity=1) for i in range(320)],objectives=['stock_count']))

@pytest.mark.parametrize('fault',['none','changed_row','changed_values','different_cp','old_scope','fabricated','nonpublication'])
def test_validation_receipt(fault):
    cp=big_fixture();n=len(cp['parts']);plan=[(0,tuple(int(i==j) for i in range(n)),1) for j in range(n)]
    with g.capture(cp) as box:
        c=g.check(cp,plan,time.monotonic()+2,publication=fault!='nonpublication');assert c
        if fault=='changed_row':c.plan[0]=(0,c.plan[0][1],2)
        elif fault=='changed_values':c.values['stock_count']+=1
        elif fault=='fabricated':c=g.CheckedPlan(c.plan,c.values,c.segments,c.max_row_segments)
        elif fault=='old_scope':
            with g.capture(cp) as other:g.record_final(cp,c)
            assert g.receipt_for(other,cp,c.plan) is None;return
        work=copy.deepcopy(cp)
        if fault=='different_cp':work['parts'][0]['d']+=1
        g.record_final(work,c)
        receipt=g.receipt_for(box,cp,c.plan)
    assert (receipt is not None)==(fault=='none')
    if receipt:
        receipt.values['stock_count']=0;assert g.receipt_for(box,cp,c.plan).values['stock_count']==n

@pytest.mark.parametrize('fault',['invalid_hash','geometry','fake_claim','empty','normal'])
def test_adapter_contract(fault,monkeypatch):
    cp=lab.case(100003);ref=lab.oracle(cp)
    if ref['plan'] is None:pytest.skip('test fixture not feasible')
    p=ref['plan'];raw={'plan':p,'canonical_hash':cp['hash'],'status':'GLOBAL_OPTIMAL','levels_proven':6,'search_complete':True,'k_research_witnesses':[{'fake':True}]}
    if fault=='invalid_hash':raw['canonical_hash']='0'*64
    elif fault=='geometry':monkeypatch.setattr(adapter,'HUB_SEGMENT_BUDGET',0)
    elif fault=='empty':raw.pop('plan')
    monkeypatch.setattr(kr,'solve',lambda *a,**kw:raw)
    result=adapter.solve(cp,1)
    assert result['levels_proven']==0 and not result['search_complete'] and 'k_research_witnesses' not in result
    assert ('plan' in result)==(fault in ('fake_claim','normal'))
    if 'plan' in result:assert lab.check_plan(cp,result['plan'])[0]==ref['key']

def test_deadline_and_work_abstain():
    cp=big_fixture()
    assert sp.decide(cp,1,{},budget(work=0))['status']=='unknown'
    with pytest.raises(Stop):sm.master(cp,'stock_count',budget(work=0))

def test_latency_policy_preserves_valid_baseline(monkeypatch):
    cp=big_fixture();plan=[(0,tuple(int(i==j) for i in range(len(cp['parts']))),1) for j in range(len(cp['parts']))]
    def fake(*args):return {'canonical_hash':cp['hash'],'plan':plan}
    def bomb(*args):raise AssertionError('unnecessary master work')
    monkeypatch.setattr(kr.baseline,'solve',fake);monkeypatch.setattr(sm,'master',bomb)
    assert kr.solve(cp,1)['plan']==sorted(plan)

def test_support_chain_and_no_unproven_prefix():
    cp=canonicalize(ProblemIn(stocks=[dict(code='S',length_mm=100,quantity=None,unit_cost=1)],parts=[dict(code='A',length_mm=40,quantity=6),dict(code='B',length_mm=60,quantity=6)],objectives=['stock_count','total_stock_length','distinct_patterns']))
    p=[(0,(1,1),6)];_,pub=lab.check_plan(cp,p);r=sp.assess_chain(cp,pub,[],budget());assert r['research_levels']==3 and r['support_lower']==1
    cp2=copy.deepcopy(cp);cp2['objectives']=['material_cost','distinct_patterns'];from optimization.canonical import problem_hash;cp2['hash']=problem_hash(cp2);_,pub=lab.check_plan(cp2,p)
    r=sp.assess_chain(cp2,pub,[],budget());assert r['research_levels']==0 and 'support_decision' not in r

def test_whole_row_stock_substitution_preserves_priority():
    cp=canonicalize(ProblemIn(stocks=[dict(code='L',length_mm=1100,quantity=None,unit_cost=1),dict(code='S',length_mm=1000,quantity=1,unit_cost=2)],parts=[dict(code='A',length_mm=400,quantity=2),dict(code='B',length_mm=600,quantity=2)],objectives=['stock_count','total_stock_length','material_cost','distinct_patterns']))
    # Only one short stock is available. Move one complete row rather than
    # split a two-repeat row. Both demand and stock availability are hard.
    p=[(0,(1,1),1),(0,(1,1),1)]
    checked=g.check(cp,p,time.monotonic()+1);assert checked.values['stock_count']==2
    assert kr.shorten_stock(cp,checked,time.monotonic()+1) is None
    cp=canonicalize(ProblemIn(stocks=[dict(code='L',length_mm=1100,quantity=None,unit_cost=1),dict(code='S',length_mm=1000,quantity=1,unit_cost=2)],parts=[dict(code='A',length_mm=400,quantity=1),dict(code='B',length_mm=600,quantity=1)],objectives=['stock_count','total_stock_length','material_cost','distinct_patterns']))
    checked=g.check(cp,[(0,(1,1),1)],time.monotonic()+1);new=kr.shorten_stock(cp,checked,time.monotonic()+1);q=g.check(cp,new,time.monotonic()+1)
    assert q.values['stock_count']==1 and q.values['total_stock_length']==100000 and q.values['material_cost']>checked.values['material_cost']
