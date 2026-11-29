"""Integration tests against real canonical, ledger and independent certifier."""
import time
import pytest
from optimization import certification, exact_residual_exchange, exact_plan_guard, price_penalty_proof
from optimization.canonical import ProblemIn, canonicalize, objective_key
from optimization.exact_k_budget import Budget


def test_price_penalty_reader_and_replayed_primary_bound():
    cp=canonicalize(ProblemIn(stocks=[dict(code='cheap',length_mm=1,unit_cost=1,quantity=1),
                                    dict(code='costly',length_mm=1,unit_cost=5)],
        parts=[dict(code='P',length_mm=1,quantity=3)],rules=dict(kerf_mm=0,head_trim_mm=0,tail_trim_mm=0,min_remnant_mm=0),objectives=['material_cost']))
    c=dict(format=price_penalty_proof.FORMAT,canonical_hash=cp['hash'],objective='material_cost',scale=1,profits=[500])
    assert certification.check_certificate(cp,c)=={'material_cost':1100}
    initial=certification.initial_proof(cp)
    proof=certification.evaluate_certificates(cp,[*initial['certificates'],c],(1100,))
    assert proof['levels_proven']==1 and proof['primary_lower']==1100
    with pytest.raises(certification.Uncertified):
        certification.evaluate_certificates(cp,[*initial['certificates'],c],(1099,))
    with pytest.raises(certification.Uncertified):
        certification.check_certificate(cp,{**c,'profits':[True]})
    with pytest.raises(certification.ValidationInterrupted):
        certification.check_certificate(cp,c,deadline=time.monotonic()-1)


def test_exchange_real_physical_guard_and_objective_key():
    cp=canonicalize(ProblemIn(stocks=[dict(code='S',length_mm=10,unit_cost=2,quantity=200)],
        parts=[dict(code='A',length_mm=2,quantity=300),dict(code='B',length_mm=3,quantity=200)],
        rules=dict(kerf_mm=0,head_trim_mm=0,tail_trim_mm=0,min_remnant_mm=5),objectives=['material_cost','stock_count','total_stock_length','scrap_length','distinct_patterns']))
    n=len(cp['parts']); assert n==2
    i=next(i for i,p in enumerate(cp['parts']) if p['code']=='A')
    a=tuple(3 if j==i else 0 for j in range(n));b=tuple(0 if j==i else 2 for j in range(n))
    deadline=time.monotonic()+3
    base=exact_plan_guard.check(cp,[(0,a,100),(0,b,100)],deadline,publication=True)
    assert base is not None
    candidate=exact_residual_exchange.improve(cp,base,Budget(deadline,100000))
    checked=exact_plan_guard.check(cp,candidate,deadline,publication=True)
    assert checked is not None
    assert objective_key(cp['objectives'],checked.values)<objective_key(cp['objectives'],base.values)
    assert all(checked.values[o]==base.values[o] for o in cp['objectives'][:3])

    # Work exhaustion after evaluating a legal improvement can retain it.
    # The physical/lexicographic checks are still performed by the ledger.
    limited = Budget(deadline, 14)
    partial = exact_residual_exchange.improve(cp, base, limited)
    early = exact_plan_guard.check(cp, partial, deadline, publication=True)
    assert limited.work == limited.limit
    assert early is not None
    assert objective_key(cp["objectives"], early.values) < objective_key(cp["objectives"], base.values)
