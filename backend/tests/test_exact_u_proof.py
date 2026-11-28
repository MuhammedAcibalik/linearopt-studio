"""Independent physical oracle and adversarial replay for U conditional proofs."""
from copy import deepcopy
from random import Random
from time import monotonic

import pytest

from independent_cutting_oracle import solve as exhaustive
from optimization import affine_prefix, certification, exact_s_primal, exact_t_purchase, exact_u_proof, hub, primal
from optimization.canonical import ProblemIn, canonicalize
from optimization.solver_process import EXACT_RESEARCH_ENV, EXACT_U_RESEARCH_MODE, exact_research_mode


def problem(materials=1, objectives=None, rules=None):
    return dict(
        stocks=[dict(code=f"S{m}{j}", material=f"M{m}", length_mm=length, unit_cost=price,
                     quantity=30 if j==0 else None)
                for m in range(materials) for j, (length, price) in enumerate(((100,3),(150,5)))],
        parts=[dict(code=f"P{m}", material=f"M{m}", length_mm=50, quantity=120) for m in range(materials)],
        objectives=objectives or ["material_cost","stock_count","total_stock_length"],
        rules=rules or {},
    )


@pytest.mark.parametrize("seed",range(80))
def test_affine_conditional_replay_is_bounded_by_individual_piece_oracle(seed):
    rng = Random(seed)
    materials = 1 + seed%2
    stocks, parts = [], []
    for i in range(materials):
        intercept = rng.randrange(2, 6)
        slope = rng.randrange(1, 4)
        prices = [0, 2, 2] if seed%3==0 else [1, 3, 4]
        for j, price in enumerate(prices):
            stocks.append(dict(code=f"S{i}{j}",material=str(i),length_mm=intercept+slope*price,
                               unit_cost=price,quantity=None if j==2 else rng.randrange(1,4)))
        parts += [dict(code=f"P{i}A",material=str(i),length_mm=rng.randrange(1,4),quantity=rng.randrange(1,3)),
                  dict(code=f"P{i}B",material=str(i),length_mm=rng.randrange(1,4),quantity=1)]
    objectives=["material_cost","stock_count","total_stock_length","scrap_length","reusable_remnant"]
    if seed%4:
        objectives[1],objectives[2]=objectives[2],objectives[1]
    rng.shuffle(stocks)
    raw = dict(stocks=stocks,parts=parts,objectives=objectives,
               rules=dict(kerf_mm=seed%2,min_remnant_mm=seed%3))
    cp=canonicalize(ProblemIn(**raw))
    truth=exhaustive(raw)["key"]
    witness=exact_t_purchase.witness(cp)
    assert witness is not None and truth is not None
    bound=certification.check_certificate(cp,witness)["material_cost"]
    assert bound <= truth[0]
    initial=certification.initial_proof(cp)
    proof=exact_u_proof.probe(cp,initial,truth,witness,monotonic()+2,None)
    if bound==truth[0]:
        assert proof is not None and proof["levels_proven"]>=1
        for condition in proof.get("conditional_bounds",[]):
            i=objectives.index(condition["objective"])
            assert condition["prefix"]==list(truth[:i]) and condition["lower"]<=truth[i]
        assert certification.evaluate_certificates(cp,proof["certificates"],truth)["levels_proven"]==proof["levels_proven"]
    else:
        assert not proof or not proof.get("conditional_bounds")


def test_stock_length_relaxation_negative_and_zero_slopes():
    rows=[(1,3,2,10,9,()),(1,4,2,10,9,())]
    assert affine_prefix._stock_length(rows,[10,15],[(2,5),(1,8)],-4,None)==45
    assert affine_prefix._stock_length(rows,[10,15],[(2,5),(1,8)],-4,6)==45
    assert affine_prefix._stock_length(rows,[10,15],[(2,5),(1,8)],-4,4)==47


@pytest.mark.parametrize("change",["hash","relation","material","cost","bool","target","shape","claim","second_material_omitted"])
def test_tampered_affine_witness_fails_closed(change):
    cp=canonicalize(ProblemIn(**problem(2)))
    basis=exact_t_purchase.witness(cp)
    c=deepcopy(exact_u_proof.proposals(cp,basis,(38000,100,1200000))[0])
    if change=="hash":
        c["canonical_hash"]="other"
    elif change=="relation":
        c["relations"][0][2]+=1
    elif change=="material":
        c["relations"][0][0]=c["relations"][1][0]
    elif change=="cost":
        c["prefix"][0]+=1
    elif change=="bool":
        c["relations"][0][1]=True
    elif change=="target":
        c["objective"]="distinct_patterns"
    elif change=="shape":
        c["prefix"].append(100)
    elif change=="claim":
        c["value"]=99
    else:
        c["relations"].pop()
    with pytest.raises(certification.Uncertified):
        certification.check_certificate(cp,c)


def test_conditions_require_correct_predecessors_and_quota_replay():
    cp=canonicalize(ProblemIn(**problem()))
    first=exact_t_purchase.witness(cp)
    solution=(19000,50,600000)
    count,length=exact_u_proof.proposals(cp, first, solution)
    initial=certification.initial_proof(cp)["certificates"]
    assert certification.check_certificate(cp,count)==50
    assert certification.check_certificate(cp,length)==600000
    for certs, key in ((initial+[length],solution),(initial+[first,length],solution),
                      (initial+[first,count,length],(19000,51,600000)),(initial+[first,count],(19000,49,600000))):
        with pytest.raises(certification.Uncertified):
            certification.evaluate_certificates(cp,certs,key)
    changed=deepcopy(cp)
    next(s for s in changed["stocks"] if s["avail"]==30)["avail"]=29
    changed["hash"]=certification.snapshot_hash(changed)
    with pytest.raises(certification.Uncertified):
        certification.check_certificate(changed,{**count,"canonical_hash":changed["hash"]})
    with pytest.raises(certification.ValidationInterrupted):
        certification.check_certificate(cp,count,monotonic()-1)
    with pytest.raises(certification.ValidationInterrupted):
        certification.check_certificate(cp,count,is_cancelled=lambda:True)


def test_big_integers_serialized_with_exact_arithmetic():
    raw=problem()
    raw["stocks"][0].update(unit_cost=700000000,quantity=0)
    raw["stocks"][1].update(unit_cost=200000000)
    raw["stocks"].append(dict(code="S2",material="M0",length_mm=125,unit_cost=100000000,quantity=None))
    raw["parts"][0]["quantity"]=10**10
    cp=canonicalize(ProblemIn(**raw))
    first=exact_t_purchase.witness(cp)
    bound=certification.check_certificate(cp,first)["material_cost"]
    p=exact_u_proof.proposals(cp,first,(bound,0,0))[0]
    assert type(bound) is int and bound>2**63
    assert certification.check_certificate(cp,p)>0


@pytest.fixture
def local_u(monkeypatch):
    monkeypatch.setenv(EXACT_RESEARCH_ENV,EXACT_U_RESEARCH_MODE)
    for key in ("LINEAROPT_MANAGED_ROLE","CLERK_SECRET_KEY","CLERK_PUBLISHABLE_KEY"):
        monkeypatch.delenv(key,raising=False)


@pytest.mark.parametrize("key,value",[("LINEAROPT_MANAGED_ROLE","worker"),("CLERK_PUBLISHABLE_KEY","pk_live_fixture"),
                                       ("CLERK_SECRET_KEY","sk_live_fixture")])
def test_u_declines_nonlocal_config(local_u,monkeypatch,key,value):
    monkeypatch.setenv(key,value)
    assert exact_research_mode() is None


@pytest.mark.parametrize("mode",["portfolio","adaptive"])
def test_full_independent_proof_stops_before_starting_solvers(local_u,monkeypatch,mode):
    cp=canonicalize(ProblemIn(**problem()))
    def refuse(*args):
        pytest.fail("full proof started a solver")
    monkeypatch.setattr(hub.mp,"get_context",refuse)
    result=hub.run(cp,mode=mode,time_limit=3)
    assert result["status"]=="GLOBAL_OPTIMAL" and not result["attempts"]
    assert result["strategy"]["stop_reason"]=="verified_full_proof_before_launch"
    assert certification.verify_result(cp,result)


def test_verified_improvement_can_stop_automatic_portfolio(local_u,monkeypatch):
    cp=canonicalize(ProblemIn(**problem()))
    stock=next(i for i,s in enumerate(cp["stocks"]) if s["avail"] is None)
    monkeypatch.setattr(exact_s_primal,"construct",lambda *a,**kw:[(stock,(3,),40)])
    monkeypatch.setattr(primal,"improve",lambda *a,**kw:None)
    result=hub.run(cp,mode="portfolio",time_limit=5)
    assert result["status"]=="GLOBAL_OPTIMAL" and result["attempts"]
    assert result["strategy"]["stop_reason"]=="verified_full_proof_during_portfolio"
    assert result["objective_vector"][0]["value"]==19000
    launched = [a for a in result["attempts"] if "process_diagnostics" in a]
    queued = [a for a in result["attempts"] if "process_diagnostics" not in a]
    assert launched and all(a["process_diagnostics"]["child_reaped"] for a in launched)
    assert all(a["outcome"] == "stopped" and a["error"] == "proof_race" for a in queued)
    assert {a["solver"] for a in result["attempts"]} == set(result["strategy"]["selected"])
    assert certification.verify_result(cp,result)


@pytest.mark.parametrize("inject",[None,{"exact":"exception"}])
def test_explicit_solver_choice_and_fault_remain_observable(local_u,inject):
    cp=canonicalize(ProblemIn(**problem()))
    result=hub.run(cp,mode="portfolio",requested=["exact"],time_limit=2,inject=inject)
    attempt,=result["attempts"]
    assert attempt["solver"]=="exact" and attempt["process_diagnostics"]["child_reaped"]
    if inject:
        assert attempt["outcome"]=="error"
    assert result["status"]=="GLOBAL_OPTIMAL"
    assert certification.verify_result(cp,result)


def test_cancellation_precedes_proof_completion(local_u):
    cp=canonicalize(ProblemIn(**problem()))
    seen=[]
    result=hub.run(cp,mode="portfolio",time_limit=2,on_event=seen.append,
                   is_cancelled=lambda:any(e["stage"]=="INCUMBENT" for e in seen))
    assert result["status"]=="CANCELLED" and not result.get("plan")
