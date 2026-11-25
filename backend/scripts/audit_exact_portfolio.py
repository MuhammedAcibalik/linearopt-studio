"""Diagnostic route snapshot counts, plus independent paired held-out oracle audit."""
import argparse,json,time,os,resource
from pathlib import Path
from collections import Counter
from optimization import exact_runtime as rt,exact_distinct_runtime as g,exact_lab_runtime as j,exact_portfolio as k
from scripts.adversarial_lab import case,oracle,OracleLimit,check_plan
from scripts.adversarial_process import fixture

def counts():
    orig_rt,orig_g=rt.snapshot,g.snapshot
    out=[]
    for name in ('cost40','protect-40-short','protect-4-short','proportional-40'):
        cp=fixture(name)
        for label,mod in (('J',j),('K',k)):
            n=[0];secs=[0.]
            def wrapped(original):
                def call(cp):
                    t=time.process_time();n[0]+=1
                    try:return original(cp)
                    finally:secs[0]+=time.process_time()-t
                return call
            rt.snapshot=wrapped(orig_rt);g.snapshot=wrapped(orig_g)
            try:
                r=mod.solve(cp,5);v,_=check_plan(cp,r.get('plan'))
                out.append(dict(case=name,engine=label,snapshot_calls=n[0],snapshot_cpu_s=secs[0],key=v,metrics=r.get('portfolio_metrics')))
            finally:rt.snapshot=orig_rt;g.snapshot=orig_g
    return out

def heldout(path):
    with path.open('x') as f:
        for seed in range(61000,61180):
            cp=case(seed);row={'seed':seed,'canonical_hash':cp['hash']}
            try:ref=oracle(cp)
            except OracleLimit:
                row['abstained']=True;f.write(json.dumps(row)+'\n');continue
            row['oracle']=ref['key']
            for label,mod in (('J',j),('K',k)):
                start=time.monotonic();r=mod.solve(cp,.15);wall=time.monotonic()-start;v,_=check_plan(cp,r.get('plan'));row[label]={'key':v,'wall_s':wall,'levels':r.get('levels_proven'),'status':r.get('status')}
            f.write(json.dumps(row)+'\n');f.flush()

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('mode',choices=['counts','heldout']);p.add_argument('--output',type=Path,required=True);a=p.parse_args();os.sched_setaffinity(0,{max(os.sched_getaffinity(0))});resource.setrlimit(resource.RLIMIT_AS,(768*1024**2,)*2)
    if a.mode=='counts':a.output.write_text(json.dumps(counts(),indent=2))
    else:heldout(a.output)
