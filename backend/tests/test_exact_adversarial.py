from decimal import Decimal
import copy,time,random
import pytest
from scripts import adversarial_lab as lab
from optimization import exact_lab_runtime as j,exact_resilient_runtime as i,exact_runtime as rt,exact_streaming_evidence as se,exact_plan_guard as guard
from optimization.canonical import ProblemIn,canonicalize,problem_hash

def proportional_case(n,seed=0):
 r=random.Random(seed);m=1 if n<100 else 4 if n<1000 else 1
 return canonicalize(ProblemIn(stocks=[dict(code=f'{a}-{b}',material=str(a),length_mm=L,quantity=None,unit_cost=c) for a in range(m) for b,L,c in [(0,6100 if n<1000 else 50000,2),(1,5650 if n<1000 else 40000,1)]],parts=[dict(code=f'P{x}',material=str(x%m),length_mm=(100+x if n<100 else (Decimal(100+x)/10 if n<1000 else Decimal(x+1)/100)),quantity=1000) for x in range(n)],rules={'kerf_mm':4,'head_trim_mm':10,'min_remnant_mm':200},objectives=['distinct_patterns','stock_count','material_cost','total_stock_length','scrap_length','reusable_remnant']))

@pytest.mark.parametrize('seed',range(180))
def test_heldout_oracle(seed):
 cp=lab.case(20000+seed)
 try:ref=lab.oracle(cp)
 except lab.OracleLimit:pytest.skip('bounded oracle abstention')
 v=lab.evaluate(cp,.15,'J',ref)
 assert not set(v['findings'])&{'false_feasible','oracle_contradiction','false_proof_prefix','false_shortage_bound','unexpected_product_authority'}
 # Misses/gaps are empirical findings, not falsely asserted to be impossible.
 if ref['plan'] is not None:assert lab.check_plan(cp,ref['plan'])[0]==ref['key']

@pytest.mark.parametrize('seed',range(100))
@pytest.mark.parametrize('kind',['scale3','rename','zero_stock','expand_stock'])
def test_metamorphic_oracle(seed,kind):
 cp=lab.case(30000+seed);other=lab.transform(cp,kind)
 try:a=lab.oracle(cp);b=lab.oracle(other)
 except lab.OracleLimit:pytest.skip('bounded oracle abstention')
 assert lab.relation(cp,a['key'],b['key'],kind)

@pytest.mark.parametrize('n',[40,100,400,2000])
def test_proportional_support(n):
 cp=proportional_case(n);result=j.solve(cp,1);v,_=lab.check_plan(cp,result.get('plan'));assert result['stop_reason']=='proportional_support_floor';assert v[0]==len({p['material'] for p in cp['parts']});assert result['levels_proven']==0

@pytest.mark.parametrize('seed',range(180))
def test_proportional_all_objectives(seed):
 cp=lab.case(40000+seed);cp['objectives']=['distinct_patterns']+random.Random(seed).sample(list(lab.GOALS[:-1]),5);cp['hash']=problem_hash(cp)
 try:a=lab.oracle(cp)
 except lab.OracleLimit:pytest.skip('bounded oracle abstention')
 result=j.proportional(cp,time.monotonic()+1)
 if result is not None:
  v,_=lab.check_plan(cp,result[0].plan);assert v==a['key']

@pytest.mark.parametrize('field,value',[('scale',True),('scale',0),('scale',-1),('scale',2**4097),('hash','0'*64),('fixed_count',True),('count_dual',1),('stock_duals',[1]),('part_duals',[True]),('kind','distinct_patterns'),('format','forged')])
def test_witness_tamper(field,value):
 cp=canonicalize(ProblemIn(stocks=[dict(code='S',length_mm=10)],parts=[dict(code='P',length_mm=5,quantity=2)],objectives=['stock_count']))
 w=dict(format='implicit-master-research/v1',hash=cp['hash'],kind='stock_count',fixed_count=None,scale=2,part_duals=[1],stock_duals=[0],count_dual=0)
 assert se.replay(cp,w,time.monotonic()+1)['bound']==1
 w[field]=value;assert se.replay(cp,w,time.monotonic()+1) is None

def test_shrinker():
 cp=lab.case(5);c,m=lab.minimize(cp,lambda x:sum(p['d'] for p in x['parts'])>=2);assert sum(p['d'] for p in c['parts'])==2 and m['local_minimal'];assert rt.snapshot(c)==c

def test_unrelated_route(monkeypatch):
 cp=lab.case(5);cp['objectives']=['stock_count'];cp['hash']=problem_hash(cp);marker={'sentinel':True};monkeypatch.setattr(i,'solve',lambda *args:marker);assert j.solve(cp,1) is marker

def test_deadline_abstention():
 cp=proportional_case(40);assert j.solve(cp,0).get('plan') is None

def test_one_pattern_domain_rejection():
 cp=proportional_case(40)
 for s in cp['stocks']:
  shift=s['L']-s['C'];s['L']=400000;s['W']=s['L']-cp['rules']['h']-cp['rules']['k'];s['C']=s['L']-shift
 cp['hash']=problem_hash(cp)
 assert j.proportional(cp,time.monotonic()+1) is None

def test_single_support_finite_stock_and_secondary_remnant():
 cp=canonicalize(ProblemIn(stocks=[dict(code='A',length_mm=10,quantity=2,unit_cost=1),dict(code='B',length_mm=8,quantity=4,unit_cost=0)],parts=[dict(code='P',length_mm=2,quantity=4),dict(code='Q',length_mm=1,quantity=4)],rules={'min_remnant_mm':1},objectives=['distinct_patterns','reusable_remnant','material_cost','stock_count']))
 ref=lab.oracle(cp);result=j.proportional(cp,time.monotonic()+1);assert result is not None
 assert lab.check_plan(cp,result[0].plan)[0]==ref['key']
