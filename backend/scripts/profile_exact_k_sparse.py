import argparse,json,resource,os,time,sys
from optimization import exact_k_master as old,exact_k_sparse_master as new,exact_k_evidence as ev,exact_k_runtime as kr
from optimization.exact_k_budget import Budget,Stop
from optimization.canonical import ProblemIn,canonicalize
from scripts.profile_exact_k_final import fixture
from scripts.adversarial_lab import check_plan
from pathlib import Path

def run(name,engine,seconds):
    os.sched_setaffinity(0,{min(os.sched_getaffinity(0))});resource.setrlimit(resource.RLIMIT_AS,(768*1024**2,)*2)
    if name.startswith('singleton-'):
        n=int(name.split('-')[1]);cp=canonicalize(ProblemIn(stocks=[dict(code='U',length_mm=6250,quantity=None,unit_cost=2),dict(code='F',length_mm=6300,quantity=100,unit_cost=3)],parts=[dict(code=f'P{i}',length_mm=3200+i,quantity=50) for i in range(n)],objectives=['stock_count','material_cost','distinct_patterns']))
    else:cp=fixture(name)
    start=time.monotonic();cpu=time.process_time();b=Budget(start+seconds,100_000_000);r={'case':name,'engine':engine,'budget':seconds,'hash':cp['hash'],'parts':len(cp['parts'])}
    try:
        sol=(old if engine=='dense' else new).master(cp,'stock_count',b);r.update(value=str(sol['value']),phase=str(sol['phase']),pivots=sol['pivots'],rows=sol['rows'],inverse_nnz=sol.get('peak_inverse_nnz'),witness=sol['witness'])
    except Stop as ex:r.update(stop=str(ex));sol=None
    r.update(wall_s=time.monotonic()-start,cpu_s=time.process_time()-cpu,rss_mib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024,work=b.work)
    if sol and sol['witness']:
        t=time.monotonic();r['replay']=ev.replay(cp,sol['witness'],Budget(t+3,100_000_000));r['replay_s']=time.monotonic()-t
        if name.startswith('singleton-'):
            p,meta=kr.recover(cp,sol,None,Budget(time.monotonic()+5,100_000_000));r['recovered_key']=check_plan(cp,p)[0] if p else None;r['recovery']=meta
    return r
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--case',required=True);p.add_argument('--engine',choices=['dense','sparse'],required=True);p.add_argument('--budget',type=float,default=5);p.add_argument('--output',type=Path,required=True);a=p.parse_args();r=run(a.case,a.engine,a.budget);a.output.write_text(json.dumps(r));print({k:v for k,v in r.items() if k!='witness'},flush=True)
