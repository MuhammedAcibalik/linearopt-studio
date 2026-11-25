"""K1 boundary, route and oracle regressions. No authority beyond verified plan."""
import copy
import time
from types import SimpleNamespace
import pytest
from optimization import exact_portfolio as k, exact_lab_runtime as j, exact_plan_guard as guard
from optimization import exact_runtime as rt
from optimization.canonical import canonicalize, ProblemIn, problem_hash
from scripts import adversarial_lab as lab


def fixture(obj='stock_count'):
    return canonicalize(ProblemIn(stocks=[dict(code='L',length_mm=100,quantity=12,unit_cost=2),dict(code='S',length_mm=80,quantity=12,unit_cost=1)],
        parts=[dict(code='A',length_mm=40,quantity=4),dict(code='B',length_mm=30,quantity=4)],
        objectives=[obj]+[v for v in ('stock_count','material_cost','total_stock_length','scrap_length','reusable_remnant','distinct_patterns') if v!=obj]))


def initial(cp):
    result=lab.oracle(cp)
    assert result['plan'] is not None
    return result['plan']


@pytest.mark.parametrize('seed',range(180))
def test_heldout_new_oracle(seed):
    cp=lab.case(61000+seed)
    try: ref=lab.oracle(cp)
    except lab.OracleLimit: pytest.skip('oracle resource abstention')
    out=k.solve(cp,.15)
    actual,_=lab.check_plan(cp,out.get('plan'))
    assert out['levels_proven']==0 and out['search_complete'] is False
    assert out['status'] in ('feasible','unknown')
    if ref['key'] is None: assert actual is None
    elif actual is not None: assert actual>=ref['key']
    # An optimal verified warm start must never be degraded.
    if ref['plan'] is not None:
        warm=k.solve(cp,.1,ref['plan'])
        assert lab.check_plan(cp,warm.get('plan'))[0]==ref['key']


@pytest.mark.parametrize('budget',[True,-1,float('nan'),float('inf'),3601,'5',None])
def test_bad_budget(budget):
    with pytest.raises(ValueError):k.solve(fixture(),budget)


@pytest.mark.parametrize('bad',[None,[],{'objectives':['stock_count']}, {'hash':'0'*64}])
def test_bad_snapshot(bad):
    out=k.solve(bad,1)
    assert out['status']=='unknown' and 'plan' not in out and not out['portfolio_metrics']['phases']


@pytest.mark.parametrize('field,value',[('hash','0'*64),('scale',True),('currency',[]),('objectives',['stock_count','stock_count'])])
def test_mutated_snapshot(field,value):
    cp=fixture();cp[field]=value
    assert k.solve(cp,1)['canonical_hash'] is None


@pytest.mark.parametrize('kind',['worse','invalid','wrong_hash','no_plan','bad_envelope','memory','resource','mutation','fake_proof','oversize'])
def test_legacy_fault_keeps_incumbent(monkeypatch,kind):
    cp=fixture();old=initial(cp);key=lab.check_plan(cp,old)[0];original=copy.deepcopy(cp);origplan=copy.deepcopy(old)
    monkeypatch.setattr(k,'select',lambda cp:'legacy')
    def faulty(work,budget,seed):
        if kind=='memory':raise MemoryError()
        if kind=='resource':raise guard.PlanStop('private data not to be exposed')
        if kind=='bad_envelope':return []
        if kind=='mutation':
            work['parts'][0]['d']=999999;work['objectives'].clear();seed.clear()
        if kind=='oversize':return {'canonical_hash':cp['hash'],'plan':[None]*(guard.MAX_ROWS+1)}
        if kind=='invalid':return {'canonical_hash':cp['hash'],'plan':[(0,[1,0],1)]}
        if kind=='wrong_hash':return {'canonical_hash':'0'*64,'plan':old}
        if kind=='worse':return {'canonical_hash':cp['hash'],'plan':[(0,(1,0),cp['parts'][0]['d']),(0,(0,1),cp['parts'][1]['d'])]}
        if kind=='fake_proof':return {'canonical_hash':cp['hash'],'plan':old,'status':'GLOBAL_OPTIMAL','levels_proven':6,'search_complete':True,'research_witnesses':{'forged':True}}
        return {'canonical_hash':cp['hash'],'plan':None,'status':'infeasible'}
    monkeypatch.setattr(k.g,'solve',faulty)
    out=k.solve(cp,.5,old)
    assert lab.check_plan(cp,out['plan'])[0]==key
    assert out['levels_proven']==0 and out['status']=='feasible' and not out['search_complete']
    assert cp==original and old==origplan and 'research_witnesses' not in out


@pytest.mark.parametrize('kind',['invalid','mutation','worse','memory','resource'])
def test_adaptive_fault_keeps_verified_stage(monkeypatch,kind):
    cp=fixture();old=initial(cp);key=lab.check_plan(cp,old)[0];original=copy.deepcopy(cp)
    monkeypatch.setattr(k,'select',lambda cp:'adaptive')
    monkeypatch.setattr(k.rt,'solve',lambda work,budget,seed:{'canonical_hash':cp['hash'],'plan':old})
    def failed(work,until,seed,*,verify_candidate):
        if kind=='memory':raise MemoryError()
        if kind=='resource':raise guard.PlanStop('injected')
        if kind=='mutation':work['parts'][0]['d']=999;seed.plan.clear();seed.values.clear();return seed,{}
        plan=[(0,(1,0),1)] if kind=='invalid' else [(0,(1,0),cp['parts'][0]['d']),(0,(0,1),cp['parts'][1]['d'])]
        return guard.CheckedPlan(plan,{'stock_count':0},0,0),{}
    monkeypatch.setattr(k.adaptive,'solve',failed)
    out=k.solve(cp,.5)
    assert lab.check_plan(cp,out['plan'])[0]==key and cp==original
    assert out['portfolio_metrics']['winner']=='initial'


def test_invalid_incumbent_not_block_proportional(monkeypatch):
    cp=fixture('distinct_patterns')
    old=initial(cp)
    checked=guard.check(cp,old,time.monotonic()+1,publication=True)
    monkeypatch.setattr(k.j,'proportional',lambda work,until:(checked,{}))
    out=k.solve(cp,1,[None]*(guard.MAX_ROWS+1))
    assert lab.check_plan(cp,out['plan'])[0]==lab.check_plan(cp,old)[0]


def test_deadline_zero_no_phase():
    out=k.solve(fixture(),0)
    assert not out['portfolio_metrics']['phases'] and 'plan' not in out


def test_absolute_deadline_never_renews(monkeypatch):
    cp=fixture();old=initial(cp);t=[100.]
    monkeypatch.setattr(k,'time',SimpleNamespace(monotonic=lambda:t[0]))
    monkeypatch.setattr(k,'select',lambda cp:'adaptive')
    monkeypatch.setattr(k.guard,'check',lambda cp,p,end,publication:guard.CheckedPlan(list(old),{'stock_count':4,'material_cost':0,'total_stock_length':0,'scrap_length':0,'reusable_remnant':0,'distinct_patterns':1},0,0))
    def initial_stage(work,budget,seed):
        assert budget<=.25;t[0]+=budget;return {'canonical_hash':cp['hash'],'plan':old}
    def adaptive_stage(work,until,seed,*,verify_candidate):
        assert until<=101.;t[0]=101.;return None,{}
    monkeypatch.setattr(k.rt,'solve',initial_stage)
    monkeypatch.setattr(k.adaptive,'solve',adaptive_stage)
    out=k.solve(cp,1)
    assert out['duration_s']==1 and out['portfolio_metrics']['winner']=='initial'
    assert [x['name'] for x in out['portfolio_metrics']['phases']]==['initial','adaptive']


def test_legacy_research_only_for_retained_candidate(monkeypatch):
    cp=fixture();p=initial(cp)
    monkeypatch.setattr(k,'select',lambda cp:'legacy')
    monkeypatch.setattr(k.g,'solve',lambda work,budget,seed:{'canonical_hash':cp['hash'],'plan':p,'research_witnesses':{'count_witness':{'format':'implicit-master-research/v1','hash':cp['hash']},'fake':True},'levels_proven':6})
    out=k.solve(cp,1)
    assert set(out['research_witnesses'])=={'count_witness'} and out['levels_proven']==0

@pytest.mark.parametrize('fault',['memory','contract','timeout','mutated_return'])
def test_live_verified_candidate_survives_later_failure(monkeypatch,fault):
    cp=fixture();p=initial(cp);key=lab.check_plan(cp,p)[0]
    monkeypatch.setattr(k,'select',lambda cp:'adaptive')
    monkeypatch.setattr(k.rt,'solve',lambda *args:{'canonical_hash':cp['hash']})
    def stage(work,until,seed,*,verify_candidate):
        c=verify_candidate(p,until);assert c is not None
        if fault=='memory':raise MemoryError()
        if fault=='contract':return 5,{}
        if fault=='timeout':raise guard.PlanStop('search_time_limit')
        c.plan.clear();c.values.clear();return c,{}
    monkeypatch.setattr(k.adaptive,'solve',stage)
    out=k.solve(cp,.5)
    assert lab.check_plan(cp,out['plan'])[0]==key
    assert out['portfolio_metrics']['winner']=='adaptive'


def test_no_duplicate_dense_validation_of_immutable_rows(monkeypatch):
    cp=fixture();p=initial(cp);key=lab.check_plan(cp,p)[0]
    monkeypatch.setattr(k,'select',lambda cp:'adaptive')
    monkeypatch.setattr(k.rt,'solve',lambda *args:{'canonical_hash':cp['hash']})
    def stage(work,until,seed,*,verify_candidate):
        c=verify_candidate(p,until);return c,{}
    monkeypatch.setattr(k.adaptive,'solve',stage)
    out=k.solve(cp,.5)
    assert lab.check_plan(cp,out['plan'])[0]==key
    assert out['portfolio_metrics']['candidate_checks']==1


def test_route_failure_after_incumbent(monkeypatch):
    cp=fixture();p=initial(cp)
    def fail(cp):raise MemoryError()
    monkeypatch.setattr(k,'select',fail)
    out=k.solve(cp,1,p)
    assert lab.check_plan(cp,out['plan'])[0]==lab.check_plan(cp,p)[0]
    assert out['stop_reason']=='route_admission_stopped'
