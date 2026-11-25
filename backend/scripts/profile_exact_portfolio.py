"""Opt-in paired J/K measurement. Linux subprocess, one CPU, fixed RLIMIT_AS."""
import argparse, hashlib, json, os, resource, time, sys
from pathlib import Path
from optimization import exact_lab_runtime as j, exact_runtime as rt
from scripts.adversarial_lab import check_plan
from scripts.adversarial_process import fixture


def run(name,engine,budget,cpu):
    os.sched_setaffinity(0,{cpu});resource.setrlimit(resource.RLIMIT_AS,(768*1024**2,)*2)
    cp=fixture(name);start=time.monotonic();t=time.process_time()
    if engine=='K':
        from optimization import exact_portfolio as k
        solver=k
    else:solver=j
    out=solver.solve(cp,budget)
    wall=time.monotonic()-start;cpu_s=time.process_time()-t;rss=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024
    p=out.get('plan');start=time.monotonic();key,_=check_plan(cp,p);verification_s=time.monotonic()-start
    return dict(case=name,engine=engine,budget=budget,canonical_hash=cp['hash'],parts=len(cp['parts']),pieces=sum(x['d'] for x in cp['parts']),wall_s=wall,cpu_s=cpu_s,rss_mib=rss,verification_s=verification_s,key=key,plan_hash=None if p is None else hashlib.sha256(json.dumps(p,separators=(',',':')).encode()).hexdigest(),plan=p,status=out['status'],levels=out['levels_proven'],metrics=out.get('portfolio_metrics'),research_witnesses=out.get('research_witnesses'),distinct_research=out.get('distinct_research'),reason=out.get('stop_reason'),cpu=cpu,limit_bytes=768*1024**2,python=sys.version.split()[0],source_sha256={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in Path(solver.__file__).parent.glob('exact_*.py')})

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--case',required=True);parser.add_argument('--engine',choices=['J','K'],required=True);parser.add_argument('--budget',type=float,default=5);parser.add_argument('--cpu',type=int,default=min(os.sched_getaffinity(0)));parser.add_argument('--output',type=Path,required=True);a=parser.parse_args()
    r=run(a.case,a.engine,a.budget,a.cpu)
    with a.output.open('x') as f:json.dump(r,f,separators=(',',':'))
    print(r['case'],r['engine'],round(r['wall_s'],4),r['key'],r['rss_mib'],flush=True)
