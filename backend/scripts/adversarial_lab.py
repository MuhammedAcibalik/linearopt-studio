"""Deterministic offline differential lab; independent tiny exact oracle."""
import argparse,copy,itertools,json,os,random,resource,time
from collections import Counter
from functools import lru_cache
from pathlib import Path
from decimal import Decimal
from optimization.canonical import ProblemIn,canonicalize,problem_hash
GOALS=('stock_count','material_cost','total_stock_length','scrap_length','reusable_remnant','distinct_patterns')
class OracleLimit(Exception):pass
def key(cp,v):return tuple(-v[o] if o=='reusable_remnant' else v[o] for o in cp['objectives'])
def case(seed):
 r=random.Random(seed);f=seed%8;n=r.randint(1,5);m=r.randint(1,4);d=[1]*n
 for _ in range(r.randint(0,8-n)):d[r.randrange(n)]+=1
 mats=['A','B'] if f==2 else ['A'];k=r.randint(0,3);h=r.choice([0,1,3]);t=r.choice([0,1,2]);lens=[r.randint(1,20) for _ in d]
 if f==1:lens=[r.choice([4,7,10]) for _ in d]
 if f==3:lens=[r.randint(1,3) for _ in d]
 if f==4:lens=[r.randint(10,25) for _ in d]
 if f==5:k=h=t=0
 trim=h+t+k*(bool(h)+bool(t));mm=lambda x:Decimal(x)/100
 stocks=[dict(code=f'S{j}',material=mats[j%len(mats)],length_mm=mm(trim+r.randint(6,32)),quantity=r.choice([None,0,1,2,4,8]),unit_cost=mm(r.randint(0,7))) for j in range(m)]
 if f in (5,7):stocks[0].update(quantity=None,length_mm=mm(trim+max(lens)*2))
 return canonicalize(ProblemIn(stocks=stocks,parts=[dict(code=f'P{i}',material=r.choice(mats),length_mm=mm(l),quantity=d[i]) for i,l in enumerate(lens)],rules=dict(kerf_mm=mm(k),head_trim_mm=mm(h),tail_trim_mm=mm(t),min_remnant_mm=mm(r.choice([0,1,2,5,9,30]))),objectives=r.sample(list(GOALS),r.randint(1,6)),constraints=[] if f%3==0 else [dict(type='max_pieces_per_pattern',value=r.randint(1,5))]))
def patterns(cp):
 d=tuple(p['d'] for p in cp['parts']);r=cp['rules'];k=r['k'];out=[]
 if sum(d)>10 or len(d)>8 or len(cp['stocks'])>8:raise OracleLimit('tiny_oracle_domain')
 for j,s in enumerate(cp['stocks']):
  if s['avail']==0:continue
  for a in itertools.product(*(range(q+1) if p['material']==s['material'] else range(1) for p,q in zip(cp['parts'],d))):
   n=sum(a)
   if not 1<=n<=cp['constraints'].get('max_pieces_per_pattern',sum(d)):continue
   net=sum(x*p['l'] for x,p in zip(a,cp['parts']));free=s['L']-r['h']-r['t']-k*(bool(r['h'])+bool(r['t']))-net-k*(n-1)
   if free<0:continue
   rem=max(0,free-k);rem=rem if r['rmin'] and rem>=r['rmin'] else 0
   out.append((j,a,dict(zip(GOALS,(1,s['cost'],s['L'],s['L']-net-rem,rem,1)))))
 return out
def oracle(cp, state_limit=100000, seconds=2):
    """Find the first minimum (objective key, pattern path) within the tiny domain."""
    deadline = time.monotonic() + seconds
    ps = patterns(cp)
    demand = tuple(p['d'] for p in cp['parts'])
    total = sum(demand)
    initial = tuple(total if s['avail'] is None else min(total, s['avail'])
                    for s in cp['stocks'])
    objectives = cp['objectives']
    distinct = 'distinct_patterns' in objectives
    costs = [key(cp, v) for _, _, v in ps]
    reused = [tuple(0 if o == 'distinct_patterns' else value
                    for o, value in zip(objectives, cost)) for cost in costs]
    bits = [1 << idx for idx in range(len(ps))] if distinct else []
    states = 0

    def check_budget():
        if states > state_limit or time.monotonic() > deadline:
            raise OracleLimit('oracle_resource_limit')

    @lru_cache(None)
    def transitions(remaining):
        # Every completion must supply the first outstanding part. Bars can
        # be reordered without affecting quotas, feasibility, or any objective.
        if not any(remaining):
            return 0, ()
        anchor = next(i for i, x in enumerate(remaining) if x)
        live = 0
        choices = []
        for idx, (j, counts, _) in enumerate(ps):
            if idx % 128 == 0:
                check_budget()
            if any(x > y for x, y in zip(counts, remaining)):
                continue
            # A pattern not serving this anchor may still recur later.
            if distinct:
                live |= bits[idx]
            if counts[anchor]:
                rest = tuple(y - x for x, y in zip(counts, remaining))
                choices.append((idx, j, rest))
        return live, tuple(choices)

    @lru_cache(None)
    def visit(remaining, available, used):
        nonlocal states
        states += 1
        check_budget()
        if not any(remaining):
            return (0,) * len(objectives), ()
        best = None
        for idx, j, rest in transitions(remaining)[1]:
            if not available[j]:
                continue
            stock = list(available)
            stock[j] -= 1
            # Residual demand decreases componentwise. A signature exceeding
            # it is permanently unusable. Its first charge stays in the prefix.
            next_used = (used | bits[idx]) & transitions(rest)[0] if distinct else 0
            suffix = visit(rest, tuple(stock), next_used)
            if suffix is None:
                continue
            cost = reused[idx] if distinct and used & bits[idx] else costs[idx]
            candidate = (tuple(x + y for x, y in zip(cost, suffix[0])),
                         (idx, *suffix[1]))
            if best is None or candidate < best:
                best = candidate
        check_budget()
        return best

    try:
        result = visit(demand, initial, 0)
        plan = None if result is None else [
            (ps[i][0], ps[i][1], q) for i, q in sorted(Counter(result[1]).items())]
        check_budget()
        return dict(states=states, patterns=len(ps),
                    key=None if result is None else result[0], plan=plan)
    finally:
        visit.cache_clear()
        transitions.cache_clear()

def transform(cp,kind):
 c=copy.deepcopy(cp)
 if kind=='scale3':
  for x in c['rules']:c['rules'][x]*=3
  for s in c['stocks']:
   for x in ('L','W','C'):s[x]*=3
  for p in c['parts']:
   for x in ('l','w'):p[x]*=3
 elif kind=='rename':
  for i,p in enumerate(c['parts']):p['code']=f'P{999-i:04d}'
  for i,s in enumerate(c['stocks']):s['code']=f'S{999-i:04d}'
  c['parts'].sort(key=lambda p:(p['material'],-p['l'],p['code']));c['stocks'].sort(key=lambda s:(s['material'],-s['L'],s['code']))
 elif kind=='zero_stock':
  c['stocks'].append({**c['stocks'][0],'code':'ZERO','avail':0});c['stocks'].sort(key=lambda s:(s['material'],-s['L'],s['code']))
 elif kind=='expand_stock':
  for s in c['stocks']:s['avail']=None
 else:raise ValueError(kind)
 c['hash']=problem_hash(c);return c
def relation(cp,a,b,kind):
 if kind=='expand_stock':return a is None or b is not None and b<=a
 if a is not None and kind=='scale3':a=tuple(v*3 if o in ('total_stock_length','scrap_length','reusable_remnant') else v for o,v in zip(cp['objectives'],a))
 return a==b
def check_plan(cp,plan):
 from optimization import exact_plan_guard as g,physical,verifier
 if plan is None:return None,None
 checked=g.check(cp,plan,time.monotonic()+2,publication=True)
 if checked is None:raise AssertionError('compact_invalid')
 pub={'units':'0.01mm','patterns':[dict(stock=cp['stocks'][j]['code'],repetitions=q,segments=physical.layout(cp,j,a)) for j,a,q in checked.plan]};rep=verifier.verify_plan(cp,pub)
 if not rep['valid'] or rep['objective_values']!=checked.values:raise AssertionError('physical_verification_mismatch')
 return key(cp,checked.values),pub
def evaluate(cp,budget,engine='I',reference=None,incumbent=None):
 from optimization import exact_resilient_runtime as i,exact_resilient_evidence as ev,exact_adaptive_evidence as he,exact_streaming_evidence as se
 if engine=='J':from optimization import exact_lab_runtime as i
 start=time.monotonic();cpu=time.process_time();out=i.solve(cp,budget,incumbent);wall=time.monotonic()-start;cpu=time.process_time()-cpu
 plan=out.get('plan');v,pub=check_plan(cp,plan);findings=[];proof=[]
 if out.get('levels_proven',0)!=0 or out.get('status') not in ('feasible','unknown'):findings.append('unexpected_product_authority')
 if reference is not None:
  opt=reference['key']
  if v is None and opt is not None:findings.append('feasible_missed')
  if v is not None and opt is None:findings.append('false_feasible')
  if v is not None and opt is not None:
   if v<opt:findings.append('oracle_contradiction')
   elif v>opt:findings.append('quality_gap')
 b=ev.bounds(cp,time.monotonic()+1)
 if reference and reference['key'] is not None and b and b['infeasible_relaxation']:findings.append('false_shortage_bound')
 if pub:
  for mod in (ev,he):
   e=mod.assess(cp,pub)
   if e:
    n=e['research_levels'];proof.append([mod.__name__,n])
    if reference and reference['key'] is not None and v[:n]!=reference['key'][:n]:findings.append('false_proof_prefix')
  for w in out.get('research_witnesses',{}).values():
   if se.replay(cp,w,time.monotonic()+.5) is None:findings.append('witness_abstained')
 if incumbent is not None:
  old,_=check_plan(cp,incumbent)
  if old is not None and (v is None or v>old):findings.append('incumbent_lost')
 if wall>budget+.05:findings.append('soft_deadline_overrun')
 return dict(engine=engine,key=v,plan=plan,findings=findings,wall_s=wall,cpu_s=cpu,peak_rss_mib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024,proofs=proof,reason=out.get('stop_reason'))
def minimize(cp,predicate,limit=80):
 cp=copy.deepcopy(cp);attempts=changes=0
 while attempts<limit:
  proposals=[]
  for i,p in enumerate(cp['parts']):
   if p['d']>1:
    c=copy.deepcopy(cp);c['parts'][i]['d']=max(1,p['d']//2);proposals.append(c)
   if len(cp['parts'])>1:
    c=copy.deepcopy(cp);c['parts'].pop(i);proposals.append(c)
  if len(cp['stocks'])>1:
   for j in range(len(cp['stocks'])):
    c=copy.deepcopy(cp);c['stocks'].pop(j);proposals.append(c)
  for c in proposals:
   if attempts>=limit:return cp,dict(attempts=attempts,changes=changes,local_minimal=False)
   c['hash']=problem_hash(c);attempts+=1
   if predicate(c):cp=c;changes+=1;break
  else:return cp,dict(attempts=attempts,changes=changes,local_minimal=True)
 return cp,dict(attempts=attempts,changes=changes,local_minimal=False)
def main():
 p=argparse.ArgumentParser();p.add_argument('--start',type=int,default=0);p.add_argument('--count',type=int,default=100);p.add_argument('--budget',type=float,default=.08);p.add_argument('--engine',choices=('I','J'),default='I');p.add_argument('--output',type=Path,required=True);a=p.parse_args()
 os.sched_setaffinity(0,{min(os.sched_getaffinity(0))});resource.setrlimit(resource.RLIMIT_AS,(768*1024**2,)*2)
 with a.output.open('x') as f:
  for seed in range(a.start,a.start+a.count):
   cp=case(seed)
   try:row=dict(seed=seed,canonical=cp,oracle=oracle(cp));row['result']=evaluate(cp,a.budget,a.engine,row['oracle'])
   except OracleLimit as e:row=dict(seed=seed,canonical=cp,abstain=str(e))
   except Exception as e:row=dict(seed=seed,canonical=cp,error=type(e).__name__+': '+str(e))
   f.write(json.dumps(row,separators=(',',':'))+'\n');f.flush()
if __name__=='__main__':main()
