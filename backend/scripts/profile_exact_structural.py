"""TASK 015B frozen matrix; fresh Linux processes, fixed affinity and RLIMIT_AS."""
import argparse, hashlib, importlib.util, json, os, resource, subprocess, sys, time
from pathlib import Path
from random import Random
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from optimization import exact_engine, exact_multiplicity, exact_structural, physical, verifier
from optimization.canonical import ProblemIn,canonicalize,objective_key
CASES={
 'scarce-200k':('development',5), 'pair-300':('development',1), 'mixed-20':('development',1),
 'remnant-small':('development',1), 'repeat-3':('protection',5),
 'held-pair-600':('holdout',5),'held-pair-1800':('holdout',5),'held-finite-mix':('holdout',5),
 'held-pair-infeasible':('holdout',1),'held-material-30':('holdout',5),'held-remnant-lex':('holdout',1),
 'held-duplicate-codes':('holdout',1),'held-general-600':('holdout',1),'held-distinct-finite':('holdout',1),
 'held-ordinary':('holdout',1),'held-huge-qty':('holdout',1),
 'held-group-600':('holdout',5),'held-group-1800':('holdout',5)}
VARIANTS=('legacy','v1','structural','fallback')
def make(ls,qs,stock,obj,*,rules=None,maxp=None,mats=None,smats=None):
 return canonicalize(ProblemIn(stocks=[dict(code=f'S{i}',length_mm=l,quantity=q,unit_cost=c,material=smats[i] if smats else 'DEFAULT') for i,(l,q,c) in enumerate(stock)],parts=[dict(code=f'P{i}',length_mm=l,quantity=q,material=mats[i] if mats else 'DEFAULT') for i,(l,q) in enumerate(zip(ls,qs))],rules=rules or {},objectives=obj,constraints=[] if maxp is None else [dict(type='max_pieces_per_pattern',value=maxp)]))
def fixture(case):
 if case=='scarce-200k':return make([8,4],[100000,100000],[(10,100000,1),(9,None,20),(5,None,2)],['material_cost','total_stock_length','stock_count'],maxp=1)
 if case in ('pair-300','held-pair-600','held-pair-1800'):
  n,t={'pair-300':(300,50000),'held-pair-600':(600,100000),'held-pair-1800':(1800,200000)}[case]; rng=Random(n+12033)
  a=[rng.randint(34,49) for _ in range(n//2)]; q=[t//n+int(i<(t//2)%(n//2)) for i in range(n//2)]
  perm=list(zip(a+[100-x for x in a],q+q));rng.shuffle(perm)
  return make([x for x,_ in perm],[y for _,y in perm],[(100,None,7)],['stock_count','total_stock_length','scrap_length'])
 if case=='mixed-20':return make([6,4]*20,[400,400]*20,[(10,None,1)]*20,['stock_count','distinct_patterns'],mats=[f'M{i}' for i in range(20) for _ in range(2)],smats=[f'M{i}' for i in range(20)])
 if case=='remnant-small':return make([7,1],[15,20],[(10,None,1),(20,12,3)],['reusable_remnant','material_cost','stock_count'],rules={'min_remnant_mm':'1'})
 if case=='repeat-3':return make([6,4,3],[3000,5000,6000],[(10,None,1)],['stock_count','distinct_patterns'])
 if case=='held-finite-mix':
  rng=Random(32871); n=48; ls=[rng.randint(5,30) for _ in range(n)]; q=[rng.randint(900,2100) for _ in range(n)]
  return make(ls,q,[(31,18000,2),(32,22000,3),(16,14000,1),(35,None,12)],['material_cost','scrap_length','total_stock_length'],maxp=1,rules={'kerf_mm':'0.01','min_remnant_mm':'2'})
 if case=='held-pair-infeasible':return make([41,59],[1000,1000],[(100,999,1)],['stock_count','material_cost'])
 if case=='held-material-30':
  rng=Random(77149);ls=[];qs=[];stocks=[];mats=[];smats=[]
  for i in range(30):
   material=f'M{i}'; a=rng.randint(55,75);n=rng.randint(400,1000)
   ls.extend([a,100-a]);qs.extend([n,n]);stocks.append((100,None,rng.randint(1,5)));mats.extend([material]*2);smats.append(material)
  return make(ls,qs,stocks,['stock_count','distinct_patterns','material_cost'],mats=mats,smats=smats)
 if case=='held-remnant-lex':return make([4,6,9],[17,11,9],[(20,12,4),(14,None,1)],['material_cost','reusable_remnant','distinct_patterns'],rules={'kerf_mm':'0.25','head_trim_mm':'0.5','min_remnant_mm':'2'})
 if case=='held-duplicate-codes':return make([60,60,40,40],[13,17,20,10],[(100,30,0),(100,None,4)],['stock_count','material_cost','distinct_patterns'])
 if case=='held-general-600':return make([200+i%301 for i in range(600)],[100000//600+int(i<100000%600) for i in range(600)],[(1000,None,1)],['stock_count','scrap_length'])
 if case=='held-distinct-finite':return make([5,7],[30,50],[(9,0,0),(10,None,6),(9,20,4)],['stock_count','material_cost','distinct_patterns'],maxp=1)
 if case=='held-ordinary':return make([47,31,22,19],[4600,1700,2900,2100],[(100,None,1)],['stock_count','scrap_length','distinct_patterns'])
 if case in ('held-group-600','held-group-1800'):
  n,t={'held-group-600':(600,100000),'held-group-1800':(1800,200000)}[case];m=n//3;each=t//3
  q=[each//m+int(i<each%m) for i in range(m)]
  return make([2]*m+[3]*m+[5]*m,q*3,[(10,None,1)],['stock_count','scrap_length'])
 if case=='held-huge-qty':return make([2],[10**12],[(10,None,0)],['material_cost','stock_count','scrap_length'])
 raise KeyError(case)
def v1_module():
 path=Path(os.environ.get('TASK015_V1_SOURCE',str(Path(exact_multiplicity.__file__).with_name('exact_multiplicity_v1.py'))))
 spec=importlib.util.spec_from_file_location('optimization.exact_multiplicity_v1',path);module=importlib.util.module_from_spec(spec);sys.modules[spec.name]=module;spec.loader.exec_module(module);return module
def measure(case,variant,budget,cpu):
 os.sched_setaffinity(0,{cpu}); resource.setrlimit(resource.RLIMIT_AS,(768*1024**2,768*1024**2))
 cp=fixture(case); module=exact_engine if variant=='legacy' else v1_module() if variant=='v1' else exact_structural
 t,c=time.monotonic(),time.process_time();r=(module.solve_with_fallback(cp,budget) if variant=='fallback' else module.solve(cp,budget)); elapsed=time.monotonic()-t;cpu_s=time.process_time()-c;rss=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024
 valid=None;key=None;vals=None
 if 'plan' in r:
  published={'units':'0.01mm','patterns':[dict(stock=cp['stocks'][j]['code'],repetitions=q,segments=physical.layout(cp,j,a)) for j,a,q in r['plan']]}
  report=verifier.verify_plan(cp,published);valid=report['valid'];vals=report['objective_values'];key=objective_key(cp['objectives'],vals) if valid else None
  if not valid: raise AssertionError(report['errors'])
 from platform import python_version
 return dict(case=case,corpus=CASES[case][0],variant=variant,budget_s=budget,python=python_version(),cpu=cpu,as_limit=768*1024**2,
  canonical_hash=cp['hash'],parts=len(cp['parts']),pieces=sum(p['d'] for p in cp['parts']),objectives=cp['objectives'],status=r['status'],
  search_complete=r.get('search_complete',r['status'] in ('optimal','infeasible')),levels_proven=r.get('levels_proven'),wall_s=elapsed,cpu_s=cpu_s,rss_mib=rss,
  verified=valid,key=key,values=vals,diagnostics={k:v for k,v in r.items() if k not in ('plan','lower_bound')},source_sha256=hashlib.sha256(Path(module.__file__).read_bytes()).hexdigest())
def main():
 p=argparse.ArgumentParser();p.add_argument('--case',action='append',choices=CASES);p.add_argument('--repeat',type=int,default=2);p.add_argument('--output',type=Path);p.add_argument('--child',choices=VARIANTS);p.add_argument('--cpu',type=int,default=min(os.sched_getaffinity(0)));p.add_argument('--budget',type=float);a=p.parse_args()
 if a.child:print(json.dumps(measure(a.case[0],a.child,a.budget,a.cpu)));return
 with a.output.open('x') as f:
  for name in a.case or CASES:
   _,budget=CASES[name];budget=a.budget or budget
   for rep in range(a.repeat):
    variants=VARIANTS if name=='held-general-600' else VARIANTS[:3]
    for v in variants if rep%2==0 else reversed(variants):
     cmd=[sys.executable,__file__,'--case',name,'--child',v,'--budget',str(budget),'--cpu',str(a.cpu)]
     try:
      res=subprocess.run(cmd,capture_output=True,text=True,timeout=budget+12,check=True);row=json.loads(res.stdout)
     except (subprocess.TimeoutExpired,subprocess.CalledProcessError,ValueError) as ex:
      row=dict(case=name,variant=v,budget_s=budget,error=str(ex))
     row['repeat']=rep+1;f.write(json.dumps(row)+'\n');f.flush(); print(name,rep+1,v,row.get('status'),row.get('key'),round(row.get('wall_s',0),4),flush=True)
if __name__=='__main__':main()
