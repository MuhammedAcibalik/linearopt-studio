"""Frozen standalone TASK 015C benchmark. Linux, one CPU, 768 MiB AS per process."""
import argparse,hashlib,json,os,resource,subprocess,sys,time
from pathlib import Path
from random import Random
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from optimization import exact_wide, exact_wide_evidence, exact_structural, exact_engine, physical, verifier
from optimization.canonical import objective_key
from profile_exact_structural import make,fixture as previous_fixture

CASES={
 'dev-random-300':('development',1), 'dev-planted-600':('development',3),
 'held-unique-600':('holdout',3), 'held-unique-1800':('holdout',5),
 'held-triad-1800':('holdout',5), 'held-bimodal-600':('holdout',3),
 'held-trim-600':('holdout',3), 'held-maxp-300':('holdout',2),
 'held-finite-200':('holdout',2), 'held-small-length-600':('holdout',3),
 'protect-group-600':('protection',3),'protect-pair-600':('protection',2),
 'protect-scarce-200k':('protection',1),'protect-repeat-3':('protection',2),
 'protect-general-600':('protection',3),
 'held-dual-supply':('evidence',1),
}
VARIANTS=('previous','wide','batch-only','without-repair','legacy')

def fixture(name):
 if name.startswith('protect-'):
  return previous_fixture({'protect-group-600':'held-group-600','protect-pair-600':'held-pair-600','protect-scarce-200k':'scarce-200k','protect-repeat-3':'repeat-3','protect-general-600':'held-general-600'}[name])
 if name=='held-dual-supply':return make([51,50,49],[20000,20000,10000],[(100,1000,2),(90,None,1)],['stock_count','material_cost'])
 if name in ('dev-planted-600','held-triad-1800'):
  n=600 if name=='dev-planted-600' else 1800; rng=Random(70536 if n==600 else 821792);cap=100000
  used=set();ls=[];qs=[]
  while len(ls)<n:
   a=rng.randrange(26000,33000);b=rng.randrange(33001,36000);c=cap-a-b
   if len({a,b,c})!=3 or {a,b,c}&used:continue
   used.update((a,b,c));ls.extend((a,b,c));q=rng.randrange(90,225);qs.extend((q,q,q))
  return make(ls,qs,[(cap,None,5)],['stock_count','scrap_length','distinct_patterns'])
 cases={'dev-random-300':(300,88761,2000,4900,50000), 'held-unique-600':(600,78219,1700,5200,100000),
  'held-unique-1800':(1800,816917,1800,6000,200000),'held-bimodal-600':(600,900178,1800,8200,100000),
  'held-trim-600':(600,771041,200,4500,100000),'held-maxp-300':(300,37011,500,3200,50000),
  'held-finite-200':(200,43918,2000,4800,20000),'held-small-length-600':(600,238291,30,1400,100000)}
 n,seed,lo,hi,total=cases[name];rng=Random(seed);ls=rng.sample(range(lo,hi),n)
 if name=='held-bimodal-600':ls=rng.sample(range(1800,3100),n//2)+rng.sample(range(5100,8200),n//2)
 qs=[total//n]*n
 for i in range(total%n):qs[i]+=1
 rules={'kerf_mm':'4','head_trim_mm':'50','tail_trim_mm':'50','min_remnant_mm':'200'} if name=='held-trim-600' else {}
 stock=(10000,10000 if name=='held-finite-200' else None,10)
 obj=['stock_count','scrap_length','reusable_remnant'] if name=='held-trim-600' else ['stock_count','scrap_length']
 return make(ls,qs,[stock],obj,rules=rules,maxp=3 if name=='held-maxp-300' else None)


def measure(name,variant,budget,cpu):
 os.sched_setaffinity(0,{cpu});resource.setrlimit(resource.RLIMIT_AS,(768*1024**2,768*1024**2))
 cp=fixture(name);start=time.monotonic();c=time.process_time()
 if variant=='previous':r=exact_structural.solve_with_fallback(cp,budget)
 elif variant=='legacy':r=exact_engine.solve(cp,budget)
 else:r=exact_wide.solve(cp,budget,complements=variant!='batch-only',repair=variant not in ('batch-only','without-repair'))
 wall=time.monotonic()-start;cpu_s=time.process_time()-c;rss=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024
 valid=key=vals=pub=None;vt=time.monotonic()
 if 'plan' in r:
  pub={'units':'0.01mm','patterns':[dict(stock=cp['stocks'][j]['code'],repetitions=q,segments=physical.layout(cp,j,a)) for j,a,q in r['plan']]}
  v=verifier.verify_plan(cp,pub);valid=v['valid'];vals=v['objective_values'];key=objective_key(cp['objectives'],vals) if valid else None
  if not valid:raise AssertionError(v['errors'])
 verify_s=time.monotonic()-vt;bt=time.monotonic();cert=checked=None
 try:
  cert=exact_wide_evidence.propose(cp,bt+.25);checked=exact_wide_evidence.check(cp,cert,pub)
 except ValueError:pass
 return dict(case=name,corpus=CASES[name][0],variant=variant,budget_s=budget,python=sys.version.split()[0],cpu=cpu,as_limit=768*1024**2,canonical_hash=cp['hash'],parts=len(cp['parts']),unique_widths=len({p['w'] for p in cp['parts']}),pieces=sum(p['d'] for p in cp['parts']),objectives=cp['objectives'],status=r['status'],verified=valid,key=key,values=vals,wall_s=wall,cpu_s=cpu_s,rss_mib=rss,external_verify_s=verify_s,evidence_s=time.monotonic()-bt,witness=cert,witness_check=checked,diagnostics={k:v for k,v in r.items() if k!='plan'})


def main():
 p=argparse.ArgumentParser();p.add_argument('--case',action='append',choices=CASES);p.add_argument('--variant',action='append',choices=VARIANTS);p.add_argument('--repeat',type=int,default=2);p.add_argument('--output',type=Path);p.add_argument('--child',choices=VARIANTS);p.add_argument('--cpu',type=int,default=min(os.sched_getaffinity(0)));p.add_argument('--budget',type=float);a=p.parse_args()
 if a.child:print(json.dumps(measure(a.case[0],a.child,a.budget,a.cpu)));return
 with a.output.open('x') as f:
  for name in a.case or CASES:
   budget=a.budget or CASES[name][1];variants=a.variant or ('previous','wide')
   for rep in range(a.repeat):
    for v in variants if rep%2==0 else reversed(variants):
     cmd=[sys.executable,__file__,'--case',name,'--child',v,'--budget',str(budget),'--cpu',str(a.cpu)]
     try:
      res=subprocess.run(cmd,capture_output=True,text=True,timeout=budget+15,check=True);row=json.loads(res.stdout)
     except (subprocess.TimeoutExpired,subprocess.CalledProcessError,ValueError) as ex:row=dict(case=name,variant=v,budget_s=budget,error=str(ex),stderr=getattr(ex,'stderr',None))
     row['repeat']=rep+1;f.write(json.dumps(row)+'\n');f.flush();print(name,rep+1,v,row.get('status'),row.get('key'),round(row.get('wall_s',0),4),flush=True)
if __name__=='__main__':main()
