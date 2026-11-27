"""Full-checkout integration tests for the explicitly local 015Q research route."""
from fractions import Fraction
import time

import pytest

from optimization import exact_k_hub_adapter as adapter, exact_k_runtime as kr, exact_plan_guard as guard
from optimization.canonical import ProblemIn, canonicalize, objective_key
from optimization.exact_k_budget import Budget
from optimization.solver_process import EXACT_RESEARCH_ENV, EXACT_RESEARCH_MODE, EXACT_Q_RESEARCH_MODE, exact_research_mode, exact_research_enabled


@pytest.mark.parametrize('mode,managed,live,expected', [
    (None,False,False,None), ('invalid',False,False,None),
    (EXACT_RESEARCH_MODE,False,False,EXACT_RESEARCH_MODE),
    (EXACT_Q_RESEARCH_MODE,False,False,EXACT_Q_RESEARCH_MODE),
    (EXACT_RESEARCH_MODE,True,False,None), (EXACT_RESEARCH_MODE,False,True,None),
    (EXACT_Q_RESEARCH_MODE,True,False,None), (EXACT_Q_RESEARCH_MODE,False,True,None)])
def test_mode_allowlist(monkeypatch,mode,managed,live,expected):
    for key in (EXACT_RESEARCH_ENV,'LINEAROPT_MANAGED_ROLE','CLERK_PUBLISHABLE_KEY'):
        monkeypatch.delenv(key,raising=False)
    if mode is not None:monkeypatch.setenv(EXACT_RESEARCH_ENV,mode)
    if managed:monkeypatch.setenv('LINEAROPT_MANAGED_ROLE','worker')
    if live:monkeypatch.setenv('CLERK_PUBLISHABLE_KEY','pk_live_synthetic')
    assert exact_research_mode()==expected
    assert exact_research_enabled()==(expected is not None)
    assert adapter.version()==(adapter.Q_ENGINE_VERSION if expected==EXACT_Q_RESEARCH_MODE else adapter.ENGINE_VERSION)


def fixture():
    cp=canonicalize(ProblemIn(stocks=[dict(code='L',length_mm=100,unit_cost=10),
        dict(code='S',length_mm=60,quantity=3,unit_cost=1),dict(code='M',length_mm=80,unit_cost=4)],
        parts=[dict(code='A',length_mm=40,quantity=10)],objectives=['material_cost','total_stock_length','stock_count']))
    j=next(j for j,s in enumerate(cp['stocks']) if s['code']=='L')
    return cp,[(j,(1,),10)]


def test_explicit_policy_retains_prefix_improvement_and_short_budget(monkeypatch):
    cp,plan=fixture()
    # Only the baseline candidate is injected to isolate the scheduling rule;
    # the real ledger, canonical snapshot and compact guard are exercised.
    monkeypatch.setattr(kr.baseline,'solve',lambda *a,**kw:{'canonical_hash':cp['hash'],'plan':plan})
    def unexpected(*a,**kw):raise AssertionError('speculative master on a feasible incumbent')
    monkeypatch.setattr(kr.master,'master',unexpected)
    old=kr.solve(cp,5,policy='latency'); short=kr.solve(cp,1,policy='purchase-refinement')
    new=kr.solve(cp,5,policy='purchase-refinement')
    assert old['plan']==short['plan']==plan
    checked=guard.check(cp,new['plan'],time.monotonic()+2,publication=True)
    assert checked and checked.values['material_cost']==3100
    assert new['levels_proven']==0 and new['search_complete'] is False
    assert any(p.get('name')=='purchase_refinement' and p.get('candidate')=='retained' for p in new['k_metrics']['phases'])


def test_adapter_routes_only_explicit_local_mode(monkeypatch):
    cp,plan=fixture();calls=[]
    monkeypatch.delenv('CLERK_PUBLISHABLE_KEY',raising=False)
    monkeypatch.delenv('LINEAROPT_MANAGED_ROLE',raising=False)
    def candidate(cp,budget,seed,*,policy):
        calls.append(policy)
        return {'canonical_hash':cp['hash'],'plan':plan,'levels_proven':99,'search_complete':True,
                'k_research_witnesses':[{'fake':True}],
                'k_metrics':{'phases':[{'name':'purchase_refinement','candidate':'retained','secret_field':'internal'},
                                       {'name':'master','recovery':{'status':'sparse_fractional_recovered'}}]}}
    monkeypatch.setattr(kr,'solve',candidate)
    for mode,policy,version in [(EXACT_RESEARCH_MODE,'latency',adapter.ENGINE_VERSION),
                               (EXACT_Q_RESEARCH_MODE,'purchase-refinement',adapter.Q_ENGINE_VERSION)]:
        monkeypatch.setenv(EXACT_RESEARCH_ENV,mode)
        out=adapter.solve(cp,5)
        assert calls[-1]==policy and out['engine']==version and out['status']=='feasible'
        assert out['levels_proven']==0 and not out['search_complete'] and 'k_research_witnesses' not in out
        assert 'k_metrics' not in out and 'secret_field' not in out
        if mode == EXACT_Q_RESEARCH_MODE:
            assert out['q_purchase_outcome'] == 'retained' and out['q_sparse_recoveries'] == 1
        else:
            assert 'q_purchase_outcome' not in out and 'q_sparse_recoveries' not in out


def test_sparse_recovery_is_explicit_and_has_no_proof_authority():
    cp=canonicalize(ProblemIn(stocks=[dict(code='S',length_mm=100,unit_cost=1)],
        parts=[dict(code='A',length_mm=50,quantity=3),dict(code='B',length_mm=25,quantity=3)],
        objectives=['stock_count','material_cost']))
    sol={'phase':Fraction(0),'basis':None,'basis_sparse':[(0,((0,2),)),(0,((1,2),))],
        'x':[Fraction(3,2),Fraction(3,2)]}
    old,meta=kr.recover(cp,sol,None,Budget(time.monotonic()+3,100000))
    assert old is None and meta['status']=='sparse_fractional_basis'
    new,meta=kr.recover(cp,sol,None,Budget(time.monotonic()+3,100000),fractional_sparse=True)
    assert meta['status']=='sparse_fractional_recovered'
    checked=guard.check(cp,new,time.monotonic()+3,publication=True)
    assert checked and objective_key(cp['objectives'],checked.values)==(3,300)
