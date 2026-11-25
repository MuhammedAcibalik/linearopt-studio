"""Reproduce the independent pricing, metamorphic, and counterexample campaigns."""
import argparse,json,random,time
from pathlib import Path
from scripts import adversarial_lab as lab
from scripts.adversarial_process import fixture,run

def pricing():
 from optimization import exact_streaming as st
 r=random.Random(714);checks=0;bad=[]
 for seed in range(3000):
  cp=lab.case(100000+seed);d=[p['d'] for p in cp['parts']];profits=[[r.randint(-10,10) for _ in d] for _ in range(2)]
  for j,s in enumerate(cp['stocks']):
   if s['avail']==0:continue
   ps=[a for k,a,v in lab.patterns(cp) if k==j];expected=min(ps,key=lambda a:(-sum(x*y for x,y in zip(a,profits[0])),-sum(x*y for x,y in zip(a,profits[1])),a)) if ps else None
   got,_=st.price(cp,j,d,profits,time.monotonic()+1);checks+=1
   if got!=expected:bad.append(dict(seed=seed,j=j,profits=profits,got=got,expected=expected,canonical=cp))
 return dict(checks=checks,bad=bad)
def metamorphic():
 rows=[]
 for seed in range(60):
  cp=lab.case(60000+seed)
  try:a=lab.oracle(cp)
  except lab.OracleLimit:continue
  for kind in ['scale3','rename','zero_stock','expand_stock']:
   c=lab.transform(cp,kind)
   try:b=lab.oracle(c)
   except lab.OracleLimit:continue
   rows.append(dict(seed=seed,kind=kind,hash=c['hash'],oracle_relation=lab.relation(cp,a['key'],b['key'],kind),oracle_key=b['key'],result=lab.evaluate(c,.15,'J',b)))
 return rows
def shrink():
 from optimization import exact_lab_runtime as j
 cp=fixture('proportional-40')
 def predicate(c):
  ref=j.proportional(c,time.monotonic()+.1)
  if ref is None:return False
  v=lab.evaluate(c,.12,'I');return v['key'] is not None and v['key'][0]>ref[0].values['distinct_patterns']
 if not predicate(cp):return dict(abstain='timing_sensitive_counterexample_not_reproduced')
 c,m=lab.minimize(cp,predicate,limit=45)
 return dict(original_parts=len(cp['parts']),minimized_parts=len(c['parts']),meta=m,canonical=c,I=[lab.evaluate(c,.12,'I') for _ in range(2)],J=[lab.evaluate(c,.12,'J') for _ in range(2)])
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('campaign',choices=('pricing','metamorphic','shrink','process'));p.add_argument('--output',type=Path,required=True);a=p.parse_args()
 with a.output.open('x') as f:
  if a.campaign=='process':
   for args in [(f'proportional-{n}',e,.5,'none') for n in (40,100,400,2000) for e in ('I','J')]+[('proportional-40','J',.5,x) for x in ('crash','hang','cancel','memory')]:f.write(json.dumps(run(*args))+'\n');f.flush()
  else:json.dump(dict(pricing=pricing,metamorphic=metamorphic,shrink=shrink)[a.campaign](),f)
