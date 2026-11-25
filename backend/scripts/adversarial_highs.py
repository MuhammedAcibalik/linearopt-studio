"""Optional lab-only HiGHS via SciPy MILP. Exact tiny oracle remains authority.
Run with OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1. Never imported by solver.
"""
import argparse,json,time,os,resource
from pathlib import Path
from scripts import adversarial_lab as lab

def reference(cp,budget=2):
 import numpy as np
 from scipy.optimize import milp,Bounds,LinearConstraint
 ps=lab.patterns(cp);n=len(ps);total=sum(p['d'] for p in cp['parts']);deadline=time.monotonic()+budget
 if not n:return {'status':'infeasible' if total else 'optimal','key':None if total else [0]*len(cp['objectives'])}
 rows=[];lo=[];hi=[]
 def add(row,l,u):rows.append(row);lo.append(l);hi.append(u)
 for i,p in enumerate(cp['parts']):add([a[i] for j,a,v in ps]+[0]*n,p['d'],p['d'])
 for j,s in enumerate(cp['stocks']):
  if s['avail'] is not None:add([int(j==k) for k,a,v in ps]+[0]*n,0,s['avail'])
 ub=[min(cp['parts'][i]['d']//q for i,q in enumerate(a) if q) for j,a,v in ps]
 for p in range(n):
  row=[0]*(2*n);row[p]=1;row[n+p]=-ub[p];add(row,-np.inf,0)
  row=[0]*(2*n);row[p]=-1;row[n+p]=1;add(row,-np.inf,0)
 vals=[]
 for o in cp['objectives']:
  left=deadline-time.monotonic()
  if left<=0:return {'status':'timeout','key':None,'prefix':vals}
  c=([0]*n+[1]*n) if o=='distinct_patterns' else [(-1 if o=='reusable_remnant' else 1)*v[o] for j,a,v in ps]+[0]*n
  result=milp(np.array(c,dtype=float),integrality=np.ones(2*n),bounds=Bounds(np.zeros(2*n),np.array(ub+[1]*n,dtype=float)),constraints=LinearConstraint(np.array(rows,dtype=float),lo,hi),options={'time_limit':left,'mip_rel_gap':0})
  if result.status==2 and not vals:return {'status':'infeasible','key':None}
  if result.status!=0:return {'status':'abstain','key':None,'prefix':vals,'highs_status':int(result.status)}
  x=[round(float(v)) for v in result.x]
  if any(abs(float(v)-q)>1e-5 for v,q in zip(result.x,x)):return {'status':'numeric_abstain','key':None}
  plan=[(j,a,x[p]) for p,(j,a,v) in enumerate(ps) if x[p]];verified,_=lab.check_plan(cp,plan)
  val=sum(a*b for a,b in zip(c,x));vals.append(val)
  if tuple(vals)!=verified[:len(vals)]:raise AssertionError('highs_geometry_or_prefix_mismatch')
  add(c,val,val)
 return {'status':'optimal_reported','key':vals,'plan':plan}
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--count',type=int,default=40);p.add_argument('--output',type=Path,required=True);a=p.parse_args();os.sched_setaffinity(0,{min(os.sched_getaffinity(0))});resource.setrlimit(resource.RLIMIT_AS,(768*1024**2,)*2)
 with a.output.open('x') as f:
  for seed in range(50000,50000+a.count):
   cp=lab.case(seed)
   try:
    oracle=lab.oracle(cp);r=reference(cp);row=dict(seed=seed,hash=cp['hash'],oracle=oracle['key'],highs=r,agreement=(r['status'] in ('optimal_reported','infeasible') and r['key']==(None if oracle['key'] is None else list(oracle['key']))))
   except lab.OracleLimit as exc:row=dict(seed=seed,abstain=str(exc))
   except Exception as exc:row=dict(seed=seed,error=type(exc).__name__+': '+str(exc))
   f.write(json.dumps(row)+'\n');f.flush()
