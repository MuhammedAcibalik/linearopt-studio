"""Integration receipts: run against the actual complete repository in CI."""
import time

import pytest

from optimization import certification, exact_program_proof, hub, residual_support as rs
from optimization.canonical import ProblemIn, canonicalize
from optimization.solver_process import EXACT_RESEARCH_ENV, EXACT_UNIFIED_RESEARCH_MODE, exact_research_mode


def fixed_problem():
    return canonicalize(ProblemIn(stocks=[dict(code="S", length_mm=10, unit_cost=1)],
        parts=[dict(code="P", length_mm=3, quantity=3)],
        rules=dict(kerf_mm=1,min_remnant_mm=2),
        constraints=[dict(type="max_pieces_per_pattern",value=1)],
        objectives=["stock_count","total_stock_length","scrap_length","distinct_patterns"]))


def test_actual_reader_chain_and_replay():
    cp=fixed_problem()
    key=(3,3000,300,1)
    initial=certification.initial_proof(cp)
    certificates=list(initial["certificates"])
    # The existing stock-prefix replay supplies the independent second level.
    lower=certification._stock_prefix_lower(cp,[3],"total_stock_length",lambda:None)
    assert lower==3000
    certificates.append(dict(format="stock-prefix/v1",canonical_hash=cp["hash"],
                             prefix=[3],objective="total_stock_length",value=lower))
    accepted=[]
    assessed=certification.evaluate_certificates(cp,certificates,key,accepted=accepted)
    assert assessed["levels_proven"]==2
    assessed,error=exact_program_proof.enrich(cp,certificates,accepted,key,assessed,time.monotonic()+2,None)
    assert error is None and assessed["levels_proven"]==4
    assert certification.evaluate_certificates(cp,certificates,key)==assessed
    residual=next(c for c in certificates if c["format"]==rs.RESIDUAL_FORMAT)
    assert certification.check_certificate(cp,residual)==300
    with pytest.raises(certification.Uncertified):
        certification.evaluate_certificates(cp,[initial["certificates"][0],residual],key)
    with pytest.raises(certification.Uncertified):
        certification.check_certificate(cp,{**residual,"canonical_hash":"wrong"})
    with pytest.raises(certification.ValidationInterrupted):
        certification.check_certificate(cp,residual,deadline=time.monotonic()-1)


@pytest.fixture
def unified(monkeypatch):
    for k in ("LINEAROPT_MANAGED_ROLE","CLERK_SECRET_KEY","CLERK_PUBLISHABLE_KEY"):
        monkeypatch.delenv(k,raising=False)
    monkeypatch.setenv(EXACT_RESEARCH_ENV,EXACT_UNIFIED_RESEARCH_MODE)


@pytest.mark.parametrize("key,value",[("LINEAROPT_MANAGED_ROLE","worker"),
    ("CLERK_SECRET_KEY","sk_live_fixture"),("CLERK_PUBLISHABLE_KEY","pk_live_fixture")])
def test_unified_mode_is_local_only(unified,monkeypatch,key,value):
    monkeypatch.setenv(key,value)
    assert exact_research_mode() is None


def test_unified_support_first_early_proof(unified,monkeypatch):
    # Different original codes require distinct singleton signatures. No affine
    # relation exists (only one stock), so this specifically exercises V.
    cp=canonicalize(ProblemIn(stocks=[dict(code="S",length_mm=10)],
        parts=[dict(code=f"P{i}",length_mm=3,quantity=20) for i in range(3)],
        objectives=["distinct_patterns"],constraints=[dict(type="max_pieces_per_pattern",value=1)]))
    monkeypatch.setattr(hub.mp,"get_context",lambda *a:pytest.fail("proved job launched solver"))
    result=hub.run(cp,mode="portfolio",time_limit=3)
    assert result["status"]=="GLOBAL_OPTIMAL" and not result["attempts"]
    assert any(c["format"]==rs.SUPPORT_FORMAT for c in result["certification"]["certificates"])
    assert certification.verify_result(cp,result)
