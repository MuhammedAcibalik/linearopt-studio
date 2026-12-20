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


def exhaustive_tiny_plan(cp):
    # Enumerate unordered multisets without residual-state pruning or a setup mask.
    from itertools import combinations_with_replacement
    from collections import Counter
    patterns = lab.patterns(cp)
    demand = [p['d'] for p in cp['parts']]
    best = None
    for n in range(1, sum(demand) + 1):
        for chosen in combinations_with_replacement(range(len(patterns)), n):
            uses = Counter(patterns[t][0] for t in chosen)
            if any(s['avail'] is not None and uses[j] > s['avail']
                   for j, s in enumerate(cp['stocks'])):
                continue
            if any(sum(patterns[t][1][i] for t in chosen) != d
                   for i, d in enumerate(demand)):
                continue
            values = {o: sum(patterns[t][2][o] for t in chosen) for o in lab.GOALS}
            values['distinct_patterns'] = len(set(chosen))
            score = tuple(-values[o] if o == 'reusable_remnant' else values[o]
                          for o in cp['objectives'])
            # The least legal ordering for a fixed multiset uses the earliest
            # index covering each successive outstanding part.
            todo = list(chosen)
            path = []
            for i in range(len(demand)):
                for t in chosen:
                    if patterns[t][1][i] and t in todo:
                        path.append(t)
                        todo.remove(t)
            candidate = score, tuple(path)
            if best is None or candidate < best:
                best = candidate
    if best is None:
        return None, None
    return best[0], [(patterns[t][0], patterns[t][1], q)
                     for t, q in sorted(Counter(best[1]).items())]


@pytest.mark.parametrize('quota', [0, 1, 3, None])
@pytest.mark.parametrize('objectives', [
    ['distinct_patterns', 'stock_count', 'material_cost'],
    ['reusable_remnant', 'material_cost', 'distinct_patterns', 'stock_count'],
    ['material_cost', 'stock_count', 'total_stock_length', 'scrap_length'],
])
def test_oracle_residual_equivalence(quota, objectives):
    cp = canonicalize(ProblemIn(
        stocks=[dict(code='S', length_mm=5, quantity=quota, unit_cost=1),
                dict(code='T', length_mm=6, quantity=1, unit_cost=2)],
        parts=[dict(code='P', length_mm=2, quantity=3),
               dict(code='Q', length_mm=2, quantity=2)],
        constraints=[dict(type='max_pieces_per_pattern', value=2)],
        rules={'min_remnant_mm': 1, 'kerf_mm': Decimal('0.25')},
        objectives=objectives))
    expected = exhaustive_tiny_plan(cp)
    result = lab.oracle(cp)
    assert (result['key'], result['plan']) == expected
    if result['plan'] is not None:
        assert lab.check_plan(cp, result['plan'])[0] == result['key']


def test_oracle_keeps_repeated_signatures_and_limits():
    cp = canonicalize(ProblemIn(
        stocks=[dict(code='S', length_mm=4, quantity=3)],
        parts=[dict(code='P', length_mm=2, quantity=4),
               dict(code='Q', length_mm=2, quantity=2)],
        rules={'kerf_mm': 0}, objectives=['distinct_patterns', 'stock_count']))
    result = lab.oracle(cp)
    assert (result['key'], result['plan']) == exhaustive_tiny_plan(cp)
    assert result['key'] == (2, 3)
    assert sorted(q for _, _, q in result['plan']) == [1, 2]
    for limit in ({'state_limit': 0}, {'state_limit': result['states'] - 1}, {'seconds': 0}):
        with pytest.raises(lab.OracleLimit, match='oracle_resource_limit'):
            lab.oracle(cp, **limit)
    cp['parts'][0]['d'] = 11
    with pytest.raises(lab.OracleLimit, match='tiny_oracle_domain'):
        lab.oracle(cp)
