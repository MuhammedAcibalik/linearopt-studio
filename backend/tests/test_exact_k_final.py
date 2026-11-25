import copy,random,time
import pytest
from optimization import exact_k_master as m,exact_k_evidence as e,exact_k_support as s,exact_k_conflicts as c,exact_k_runtime as r,exact_plan_guard as g,physical
from optimization.exact_k_budget import Budget,Stop
from optimization.canonical import ProblemIn,canonicalize
from scripts import adversarial_lab as lab

def budget(work=20_000_000,seconds=3):return Budget(time.monotonic()+seconds,work)

@pytest.mark.parametrize('seed',range(180))
def test_price(seed):
    cp=lab.case(81200+seed);rng=random.Random(seed);ps=lab.patterns(cp)
    v=[(rng.randint(-9,9),rng.randint(-8,8)) for _ in cp['parts']]
    for j,st in enumerate(cp['stocks']):
        if st['avail']==0:continue
        a,p=m.price(cp,j,v,budget())
        values=[tuple(sum(q*x[k] for q,x in zip(a,v)) for k in range(2)) for jj,a,_ in ps if jj==j]
        if not values:assert a is None and p is None
        else:assert physical.fits(cp,j,a) and all(q<=p['d'] for q,p in zip(a,cp['parts'])) and p==max(values) and p==tuple(sum(q*x[k] for q,x in zip(a,v)) for k in range(2))

@pytest.mark.parametrize('seed',range(90))
def test_master_oracle(seed):
    cp=lab.case(83000+seed);kind=e.KINDS[seed%3];ps=lab.patterns(cp)
    from scipy.optimize import linprog
    import numpy as np
    if not ps:return
    costs=[v[kind] for j,a,v in ps];Aeq=np.array([a for j,a,v in ps]).T;d=[p['d'] for p in cp['parts']]
    finite=[(j,s['avail']) for j,s in enumerate(cp['stocks']) if s['avail'] is not None];Aub=[[int(j==k) for j,a,v in ps] for k,_ in finite]
    lp=linprog(costs,A_eq=Aeq,b_eq=d,A_ub=Aub or None,b_ub=[q for _,q in finite] or None,bounds=(0,None),method='highs')
    try:sol=m.master(cp,kind,budget())
    except Stop as exc:pytest.skip(str(exc))
    if lp.status==2:assert sol['phase']>0
    elif lp.status==0:
        assert sol['phase']==0 and abs(float(sol['value'])-lp.fun)<1e-6
        w=sol['witness'];y=w['part_duals'];z=w['stock_duals'];scale=w['scale']
        assert all(v<=0 for v in z)
        assert all(sum(a[i]*y[i] for i in range(len(a)))+z[j]<=v[kind]*scale for j,a,v in ps)
        rep=e.replay(cp,w,budget())
        if rep is not None:assert rep['bound']>=sol['value']
    else:pytest.skip('reference LP did not finish')

@pytest.mark.parametrize('seed',range(100))
def test_support_floor(seed):
    cp=lab.case(85000+seed)
    try:ref=lab.oracle(cp)
    except lab.OracleLimit:pytest.skip('oracle budget')
    if ref['plan'] is None:return
    v=g.check(cp,ref['plan'],time.monotonic()+1)
    assert e.support_floor(cp)<=v.values['distinct_patterns']
    q,meta=s.reduce(cp,v,budget())
    assert all(q.values[o]==v.values[o] for o in v.values if o!='distinct_patterns') and q.values['distinct_patterns']<=v.values['distinct_patterns']

def fixture():
    return canonicalize(ProblemIn(stocks=[dict(code='S',length_mm=100,quantity=100,unit_cost=1)],parts=[dict(code='A',length_mm=20,quantity=8),dict(code='B',length_mm=10,quantity=8)],objectives=['stock_count','total_stock_length','scrap_length','reusable_remnant','distinct_patterns']))

def test_integer_nullspace_move():
    cp=fixture();plan=[(0,(3,1),1),(0,(1,3),1),(0,(2,2),2)]
    v=g.check(cp,plan,time.monotonic()+1,publication=True);assert v
    new,meta=s.reduce(cp,v,budget());assert new.values['distinct_patterns']<v.values['distinct_patterns'] and meta['moves']>=1
    assert all(new.values[o]==v.values[o] for o in v.values if o!='distinct_patterns')

@pytest.mark.parametrize('seed',range(70))
def test_conflict_reconstruction(seed):
    cp=lab.case(86000+seed);ps=lab.patterns(cp)
    try:ref=lab.oracle(cp)
    except lab.OracleLimit:pytest.skip('oracle budget')
    pool=[(j,a) for j,a,v in ps];d=[p['d'] for p in cp['parts']];A=[s['avail'] for s in cp['stocks']]
    plan,meta=c.reconstruct(cp,d,A,pool,sum(d),budget())
    if meta['status']=='resource_stop':pytest.skip('conflict search resource stop')
    assert (plan is None)==(ref['plan'] is None)
    if plan is not None:assert g.check(cp,plan,time.monotonic()+1)

@pytest.mark.parametrize('mutation',['hash','scale','stock_sign','size','bool','kind','negative','eta'])
def test_bad_witness(mutation):
    cp=fixture();w=m.master(cp,'stock_count',budget())['witness'];assert w and e.replay(cp,w,budget())
    if mutation=='hash':w['hash']='0'*64
    elif mutation=='scale':w['scale']=0
    elif mutation=='stock_sign':w['stock_duals'][0]=1
    elif mutation=='size':w['part_duals'].append(0)
    elif mutation=='bool':w['part_duals'][0]=True
    elif mutation=='kind':w['kind']='scrap_length'
    elif mutation=='negative':w['part_duals'][0]=10**10
    elif mutation=='eta':w['count_dual']=1
    assert e.replay(cp,w,budget()) is None

@pytest.mark.parametrize('fault',['memory','wrong_hash','bad_plan','fake_status','mutation'])
def test_runtime_boundary(monkeypatch,fault):
    cp=fixture();old=[(0,(2,2),4)];key=lab.check_plan(cp,old)[0];snap=copy.deepcopy(cp)
    def fake(work,seconds,seed):
        if fault=='memory':raise MemoryError
        if fault=='mutation':work['parts'][0]['d']=1000;seed.clear()
        return {'canonical_hash':'0'*64 if fault=='wrong_hash' else cp['hash'],'plan':[(0,(999,0),1)] if fault=='bad_plan' else old,'levels_proven':6,'status':'GLOBAL_OPTIMAL','search_complete':True}
    monkeypatch.setattr(r.baseline,'solve',fake)
    out=r.solve(cp,.3,old,work_limit=0)
    assert cp==snap and lab.check_plan(cp,out['plan'])[0]==key and out['levels_proven']==0 and not out['search_complete']

def test_work_limit():
    cp=fixture()
    with pytest.raises(Stop):m.master(cp,'stock_count',budget(0))
    out=r.solve(cp,.2,[(0,(2,2),4)],work_limit=0)
    assert out['plan'] and out['k_metrics']['work']==0

def test_fixed_count_conditional_witness():
    cp=fixture();sol=m.master(cp,'total_stock_length',budget(),fixed_count=4)
    assert not sol['phase'];w=sol['witness'];result=e.replay(cp,w,budget());assert result and result['conditional'] and result['fixed_count']==4

@pytest.mark.parametrize('fault',['digest','wrong_hash','fake_plan','too_large','truncated','non_bytes'])
def test_checkpoint(fault):
    from optimization import exact_k_checkpoint as k
    from hashlib import sha256
    import json
    cp=fixture();p=[(0,(2,2),4)];data=k.save(cp,p,time.monotonic()+1)
    assert k.restore(cp,data,time.monotonic()+1).plan==p
    if fault=='digest':data=b'0'+data[1:] if data[:1]!=b'0' else b'1'+data[1:]
    elif fault=='wrong_hash' or fault=='fake_plan':
        obj=json.loads(data[65:]);obj['hash']='0'*64 if fault=='wrong_hash' else cp['hash']
        if fault=='fake_plan':obj['plan']=[(0,[999,0],1)]
        b=json.dumps(obj,separators=(',',':')).encode();data=sha256(b).hexdigest().encode()+b'\n'+b
    elif fault=='too_large':data=b'0'*(k.MAX_BYTES+1)
    elif fault=='truncated':data=data[:-1]
    else:data=list(data)
    assert k.restore(cp,data,time.monotonic()+1) is None


def test_four_column_trade():
    cp=canonicalize(ProblemIn(stocks=[dict(code='S',length_mm=100,quantity=100,unit_cost=1)],parts=[dict(code=f'P{i}',length_mm=20+i,quantity=20) for i in range(4)],objectives=['stock_count','distinct_patterns']))
    plan=[(0,(1,1,0,0),10),(0,(0,0,1,1),10),(0,(1,0,1,0),10),(0,(0,1,0,1),10)]
    old=g.check(cp,plan,time.monotonic()+1,publication=True);new,meta=s.reduce(cp,old,budget());assert new.values['distinct_patterns']==2 and old.values['stock_count']==new.values['stock_count']==40


def test_invalid_incumbent_does_not_block(monkeypatch):
    cp=fixture();old=[(0,(2,2),4)]
    monkeypatch.setattr(r.baseline,'solve',lambda *args:{'canonical_hash':cp['hash'],'plan':old})
    out=r.solve(cp,.5,[None]*(g.MAX_ROWS+1),work_limit=0)
    assert lab.check_plan(cp,out['plan'])[0]==lab.check_plan(cp,old)[0]
