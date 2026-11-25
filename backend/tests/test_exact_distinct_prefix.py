"""Independent tiny multiset oracle and adversarial proof tests for TASK 015G."""
from itertools import product
from random import Random
import json,time
from pathlib import Path
import pytest
from optimization.canonical import ProblemIn,canonicalize,objective_key
from optimization import exact_distinct_prefix as g, exact_plan_guard as guard, exact_distinct_runtime as runtime
from optimization import physical,verifier


def fixture(seed):
    r=Random(seed)
    return canonicalize(ProblemIn(stocks=[dict(code='S',length_mm=r.randint(4,8),quantity=8),dict(code='T',length_mm=r.randint(4,8),quantity=8)],parts=[dict(code=f'P{i}',length_mm=r.randint(1,4),quantity=r.randint(1,2)) for i in range(r.randint(1,3))],rules={'kerf_mm':0},objectives=['stock_count','total_stock_length','scrap_length','reusable_remnant','distinct_patterns']))


def all_faces(cp):
    # Independent enumeration from original sizes; no dual or RREF.
    d=tuple(p['d'] for p in cp['parts']);pats=[]
    for j,s in enumerate(cp['stocks']):
        for a in product(*(range(q+1) for q in d)):
            if any(a) and sum(p['l']*q for p,q in zip(cp['parts'],a))<=s['L']:pats.append((j,a))
    best={}
    def visit(i,R,U,K,L,support):
        if not any(R):
            best[K,L]=min(best.get((K,L),100),support);return
        if i==len(pats):return
        j,a=pats[i];top=min(U[j],*(q//v for q,v in zip(R,a) if v))
        for q in range(top+1):
            avail=list(U);avail[j]-=q
            visit(i+1,tuple(x-q*v for x,v in zip(R,a)),avail,K+q,L+q*cp['stocks'][j]['L'],support+bool(q))
    visit(0,d,[s['avail'] for s in cp['stocks']],0,0,0)
    return best


def witness(cp,K):
    return {'format':'implicit-master-research/v1','hash':cp['hash'],'kind':'total_stock_length','fixed_count':K,'scale':1,'part_duals':[p['w'] for p in cp['parts']],'stock_duals':[0]*len(cp['stocks']),'count_dual':0}


@pytest.mark.parametrize('seed',range(80))
def test_tiny_oracle(seed):
    cp=fixture(seed);faces=all_faces(cp)
    for (K,L),opt in faces.items():
        w=witness(cp,K);r=g.analyze(cp,w,K,L,max(1,opt-1),time.monotonic()+2)
        if r['complete']:
            assert r['lower_bound']==min(max(1,opt-1)+1,opt)
            if r.get('plan') is not None:
                ck=guard.check(cp,r['plan'],time.monotonic()+2);assert ck is not None
                assert (ck.values['stock_count'],ck.values['total_stock_length'])==(K,L)
                assert ck.values['distinct_patterns']>=opt
        else:assert r['lower_bound'] is None


def test_nonvacuous_oracle_coverage():
    checked=0;unsupported=0
    for seed in range(80):
        cp=fixture(seed)
        for (K,L),opt in all_faces(cp).items():
            r=g.analyze(cp,witness(cp,K),K,L,max(1,opt-1),time.monotonic()+2)
            if r['complete']:
                checked+=1;assert r['lower_bound']==min(max(1,opt-1)+1,opt)
            else:unsupported+=1
    print('oracle conditional faces:',checked,'complete;',unsupported,'unsupported')
    assert checked>=30


@pytest.mark.parametrize('kind',['hash','positive_stock','invalid_dual','scale','wrong_count','expired','bool'])
def test_fails_closed(kind):
    cp=fixture(0);K,L=next(iter(all_faces(cp)));w=witness(cp,K);deadline=time.monotonic()+2
    if kind=='hash':w['hash']='0'*64
    elif kind=='positive_stock':w['stock_duals'][0]=1
    elif kind=='invalid_dual':w['part_duals'][0]=10**10
    elif kind=='scale':w['scale']=0
    elif kind=='wrong_count':w['fixed_count']=K+1
    elif kind=='expired':deadline=time.monotonic()-1
    elif kind=='bool':w['scale']=True
    r=g.analyze(cp,w,K,L,7,deadline);assert not r['complete'] and r['lower_bound'] is None and r['product_levels_proven']==0


def test_zero_null_direction_and_endpoints():
    # x+y=7: both endpoints have one positive variable, interiors two.
    piv,free,dir,den,T=g._transform([[1],[1]],1)
    q=g._min_zero((7,),piv,free,dir,den);assert sum(q)==7 and sum(x>0 for x in q)==1
    with pytest.raises(g.Unsupported):g._transform([[2],[1]],1)


def test_runtime_fallback_preserves_base(monkeypatch):
    cp=fixture(0);plan=[(0,(1,)*len(cp['parts']),1)]
    base={'plan':plan,'levels_proven':0,'research_witnesses':{}}
    monkeypatch.setattr(runtime.exact_universe,'solve',lambda *a:base)
    assert runtime.solve(cp,1)==base


@pytest.mark.parametrize('case',['short','long'])
def test_industrial_fixed_face(case):
    import sys
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
    from profile_exact_universe import fixture as large
    cp=large(case);res=runtime.solve(cp,5);ck=guard.check(cp,res['plan'],time.monotonic()+2,publication=True)
    assert ck and ck.values['distinct_patterns']==8
    assert ck.values['stock_count']==(6083 if case=='short' else 6181)
    assert ck.values['total_stock_length']==(3638840000 if case=='short' else 3694550000)
    assert ck.values['reusable_remnant']==0 and res['levels_proven']==0
    assert res['distinct_research']['complete'] and res['distinct_research']['lower_bound']==8
    pub={'units':'0.01mm','patterns':[dict(stock=cp['stocks'][j]['code'],repetitions=q,segments=physical.layout(cp,j,a)) for j,a,q in res['plan']]}
    assert verifier.verify_plan(cp,pub)['valid']


@pytest.mark.parametrize('seed',range(40))
def test_independent_exclusion_oracle(seed):
    from optimization import exact_distinct_evidence as ev
    cp=fixture(seed)
    for (K,L),opt in all_faces(cp).items():
        w=witness(cp,K)
        for limit in sorted({max(1,opt-1),opt}):
            ans=ev.verify_exclusion(cp,w,K,L,limit,time.monotonic()+2)
            if ans['verified']:assert limit<opt and ans['lower_bound']<=opt


@pytest.mark.parametrize('case',['short','long'])
def test_independent_checker_industrial(case):
    import sys
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
    from profile_exact_universe import fixture as large
    from optimization import exact_distinct_evidence as ev
    cp=large(case);res=runtime.solve(cp,5);ck=guard.check(cp,res['plan'],time.monotonic()+2,publication=True);v=ck.values;w=res['research_witnesses']['conditional_witness'];K=v['stock_count'];L=v['total_stock_length']
    proof=ev.verify_exclusion(cp,w,K,L,7,time.monotonic()+10)
    assert proof['verified'] and proof['lower_bound']==8
    # An actual 8-pattern plan exists: the checker must not certify 9.
    wrong=ev.verify_exclusion(cp,w,K,L,8,time.monotonic()+10)
    assert not wrong['verified'] and wrong['reason']=='support_not_excluded'
    assert not ev.verify_exclusion(cp,{**w,'hash':'x'*64},K,L,7,time.monotonic()+1)['verified']
    assert not ev.verify_exclusion(cp,w,K,L,7,time.monotonic()-1)['verified']
