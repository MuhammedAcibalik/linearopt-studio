"""015D admission, compact physical verification and safe result boundary."""
from copy import deepcopy
from itertools import product
from random import Random
import time
import pytest
from optimization import exact_runtime as runtime, exact_plan_guard as guard, exact_intelligence, physical, verifier
from optimization.canonical import problem_hash, objective_key
from test_exact_multiplicity import make_problem, independent_plans, verify


def cp_small():
    return make_problem([6,3],[2,2],[(10,None,2)],objectives=['stock_count','scrap_length','distinct_patterns'])


@pytest.mark.parametrize('seed',range(120))
def test_compact_metrics_independent_geometry(seed):
    r=Random(seed+35100);n=r.randrange(1,4);ls=[r.randrange(1,8) for _ in range(n)];q=[r.randrange(1,3) for _ in ls]
    cp=make_problem(ls,q,[(14,r.choice([None,1,3]),2),(12,None,1)],objectives=['stock_count','reusable_remnant','material_cost','scrap_length','distinct_patterns','total_stock_length'],rules={'kerf_mm':r.choice([0,1]),'head_trim_mm':r.choice([0,1]),'tail_trim_mm':r.choice([0,1]),'min_remnant_mm':r.choice([0,2,5])},maxp=r.choice([1,2,4]))
    assert runtime.snapshot(cp)==cp
    for plan in independent_plans(cp):
        result=guard.check(cp,plan,time.monotonic()+2,publication=True)
        assert result is not None
        assert result.values==verify(cp,plan)
        assert result.segments==sum(len(physical.layout(cp,j,a)) for j,a,q in result.plan)


@pytest.mark.parametrize('field,value',[('scale',True),('scale',1),('schema','wrong'),('policy','wrong'),('currency','TR'),('objectives',[]),('objectives',['stock_count','stock_count']),('objectives',['unsupported']),('objectives',[{}]),('constraints',{'max_pieces_per_pattern':True}),('constraints',{'other':1}),('constraints',{'max_pieces_per_pattern':2**100}),('parts',{}),('stocks',[]),('stocks',[{}]),('parts',[{}]),('rules',{'k':0,'h':0,'t':0,'rmin':True}),('rules',{'k':10001,'h':0,'t':0,'rmin':0}),('extra','x')])
def test_invalid_snapshot_before_kernel(monkeypatch,field,value):
    cp=cp_small();cp[field]=value;cp['hash']=problem_hash(cp)
    monkeypatch.setattr(exact_intelligence,'solve',lambda *a,**k:pytest.fail('invalid input entered solver'))
    r=runtime.solve(cp,1);assert r['status']=='unknown' and r['stop_reason']=='invalid_canonical_snapshot' and r['levels_proven']==0


@pytest.mark.parametrize('group,index,field,value',[('parts',0,'d',True),('parts',0,'d',0),('parts',0,'d',10**30),('parts',0,'w',999),('parts',0,'l',0),('parts',0,'material',''),('parts',0,'code','x'*65),('stocks',0,'avail',True),('stocks',0,'avail',-1),('stocks',0,'C',1),('stocks',0,'W',1),('stocks',0,'cost',-1),('stocks',0,'cost',10**30),('stocks',0,'L',10**30)])
def test_invalid_nested_snapshot(group,index,field,value):
    cp=cp_small();cp[group][index][field]=value;cp['hash']=problem_hash(cp)
    with pytest.raises(runtime.AdmissionError):runtime.snapshot(cp)


def test_hash_order_duplicate_and_copy():
    cp=cp_small();original=deepcopy(cp);v=runtime.snapshot(cp);v['stocks'][0]['cost']=55;v['parts'][0]['d']=1
    assert cp==original
    cp['hash']='0'*64
    with pytest.raises(runtime.AdmissionError):runtime.snapshot(cp)
    cp=deepcopy(original);cp['parts'].reverse();cp['hash']=problem_hash(cp)
    with pytest.raises(runtime.AdmissionError):runtime.snapshot(cp)
    cp=deepcopy(original);cp['parts'][1]['code']=cp['parts'][0]['code'];cp['hash']=problem_hash(cp)
    with pytest.raises(runtime.AdmissionError):runtime.snapshot(cp)


@pytest.mark.parametrize('budget',[True,-1,float('inf'),float('nan'),3601,10**1000,'1',None])
def test_invalid_budget(budget):
    with pytest.raises(ValueError):runtime.solve(cp_small(),budget)


@pytest.mark.parametrize('plan',[[(0,(1,1),True)],[(True,(1,1),2)],[(0,(True,1),2)],[(0,(1.0,1),2)],[(0,(1,-1),2)],[(0,(1,1),10**1000)],[(0,(10**1000,1),1)],[(0,(1,1),1)],[(0,(2,2),1)],[(0,(0,0),2)],[(0,(1,),2)],[(99,(1,1),2)],[(0,(1,1),2),('bad',)],'not a plan'])
def test_malformed_plan(plan):
    assert guard.check(cp_small(),plan,time.monotonic()+1) is None


def test_dense_and_geometry_guards(monkeypatch):
    cp=cp_small();plan=[(0,(1,1),2)]
    monkeypatch.setattr(guard,'MAX_DENSE_CELLS',1)
    with pytest.raises(guard.PlanStop,match='dense_cell_limit'):guard.check(cp,plan,time.monotonic()+1)
    monkeypatch.setattr(guard,'MAX_DENSE_CELLS',8_000_000)
    huge=make_problem([1],[5000],[(5000,None,1)],objectives=['stock_count'])
    raw=[(0,(5000,),1)]
    assert guard.check(huge,raw,time.monotonic()+1).values['stock_count']==1
    with pytest.raises(guard.PlanStop,match='publication_geometry_limit'):guard.check(huge,raw,time.monotonic()+1,publication=True)


def test_repetition_does_not_expand_and_rows_normalize():
    cp=make_problem([5],[10**12],[(10,None,1)],objectives=['stock_count'])
    r=guard.check(cp,[(0,(2,),10**11),(0,(2,),4*10**11)],time.monotonic()+1,publication=True)
    assert r.plan==[(0,(2,),5*10**11)] and r.segments==2 and r.values['stock_count']==5*10**11


@pytest.mark.parametrize('reply',[{'status':'optimal','levels_proven':99,'search_complete':True,'plan':[(0,(2,2),1)]},{'status':'infeasible','search_complete':True,'levels_proven':99},{'status':'optimal','search_complete':True},{'status':'GLOBAL_OPTIMAL','plan':[(0,(1,1),2)],'certification':{'secret':'x'}},None])
def test_untrusted_solver_reply_preserves_incumbent(monkeypatch,reply):
    cp=cp_small();seed=[(0,(1,1),2)]
    monkeypatch.setattr(exact_intelligence,'solve',lambda *a:reply)
    r=runtime.solve(cp,1,seed)
    assert r['status']=='feasible' and r['levels_proven']==0 and r['search_complete'] is False and r['plan']==seed and 'certification' not in r


def test_solver_mutation_cannot_change_verified_snapshot_or_seed(monkeypatch):
    cp=cp_small();before=deepcopy(cp);seed=[(0,(1,1),2)]
    def fault(local,budget,plan):
        local['parts'][0]['d']=1;plan.clear()
        return {'status':'optimal','search_complete':True,'plan':[(0,(1,1),1)]}
    monkeypatch.setattr(exact_intelligence,'solve',fault)
    r=runtime.solve(cp,1,seed);assert cp==before and seed==[(0,(1,1),2)] and r['plan']==seed and r['stop_reason']=='candidate_validation_mismatch'


def test_worse_valid_candidate_cannot_replace_incumbent(monkeypatch):
    cp=cp_small();seed=[(0,(1,1),2)];worse=[(0,(1,0),2),(0,(0,1),2)]
    monkeypatch.setattr(exact_intelligence,'solve',lambda *a:{'status':'optimal','search_complete':True,'plan':worse})
    r=runtime.solve(cp,1,seed);assert r['plan']==seed and r['stop_reason']=='candidate_worse_than_incumbent' and not r['solver_reported_complete']


def test_resource_error_retains_seed(monkeypatch):
    cp=cp_small();seed=[(0,(1,1),2)]
    def fault(*args):raise MemoryError('private diagnostic')
    monkeypatch.setattr(exact_intelligence,'solve',fault);r=runtime.solve(cp,1,seed)
    assert r['plan']==seed and r['stop_reason']=='search_memory_error' and 'private' not in str(r)


def test_time_and_infeasible_claim_never_become_proof(monkeypatch):
    cp=cp_small();r=runtime.solve(cp,0);assert r['status']=='unknown' and r['levels_proven']==0
    monkeypatch.setattr(exact_intelligence,'solve',lambda *args:{'status':'infeasible','search_complete':True,'levels_proven':10})
    r=runtime.solve(cp,1);assert r['status']=='unknown' and r['solver_reported_status']=='infeasible' and not r['search_complete']


def test_real_runtime_compatible_with_geometry():
    cp=cp_small();r=runtime.solve(cp,2)
    assert r['status']=='feasible' and r['levels_proven']==0 and verify(cp,r['plan'])['stock_count']==2


def test_expired_candidate_preserves_previously_checked_incumbent(monkeypatch):
    cp=cp_small();seed=[(0,(1,1),2)];clock=[100.0]
    monkeypatch.setattr(time,'monotonic',lambda:clock[0])
    def expire(local,budget,incumbent):
        assert 0<budget<1
        clock[0]=102.0
        return {'status':'optimal','search_complete':True,'plan':seed}
    monkeypatch.setattr(exact_intelligence,'solve',expire)
    r=runtime.solve(cp,1,seed)
    assert r['plan']==seed and r['stop_reason']=='search_time_limit' and not r['solver_reported_complete']


def test_compact_finite_stock_material_and_duplicate_identity():
    cp=make_problem([6,6],[2,2],[(10,2,1),(10,2,1)],materials=['A','B'],stock_materials=['A','B'],objectives=['stock_count','distinct_patterns'])
    # canonical material order, two separate stock identities
    plan=[(0,(1,0),2),(1,(0,1),2)]
    assert guard.check(cp,plan,time.monotonic()+1).values==verify(cp,plan)
    assert guard.check(cp,[(0,(1,0),3),(1,(0,1),2)],time.monotonic()+1) is None
    assert guard.check(cp,[(0,(0,1),2),(1,(1,0),2)],time.monotonic()+1) is None


@pytest.mark.parametrize('groups',[200,600])
def test_protected_sparse_core_through_hardened_runtime(groups):
    from test_exact_fill_core import modular_fixture
    cp=modular_fixture(groups,seed=39177+groups,kerf=4,head=10,tail=12)
    r=runtime.solve(cp,5)
    assert r['status']=='feasible' and r['levels_proven']==0
    assert verify(cp,r['plan'])['stock_count']==sum(p['d'] for p in cp['parts'])//3
