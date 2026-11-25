"""Frozen-plan A/B validation microbenchmark: same plan and canonical input.

Linux only. No external solver. Compare original 015C guard from a pristine
source snapshot against the current compact guard. Generates a plan once and
excludes that generation from timed validation. Not a production benchmark.
"""
import argparse,importlib.util,json,os,resource,statistics,sys,time
from pathlib import Path


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--baseline-module',type=Path,required=True);p.add_argument('--case',choices=['held-unique-600','held-unique-1800'],required=True);p.add_argument('--repeat',type=int,default=4);p.add_argument('--cpu',type=int,default=min(os.sched_getaffinity(0)));a=p.parse_args()
    os.sched_setaffinity(0,{a.cpu});resource.setrlimit(resource.RLIMIT_AS,(768*1024**2,)*2)
    sys.path[:0]=[str(Path(__file__).resolve().parents[1]),str(Path(__file__).resolve().parent)]
    from profile_exact_wide import fixture
    from optimization import exact_runtime,exact_multiplicity,physical,verifier
    name='optimization._frozen_015c_reference';spec=importlib.util.spec_from_file_location(name,a.baseline_module);old=importlib.util.module_from_spec(spec);sys.modules[name]=old;spec.loader.exec_module(old)
    cp=fixture(a.case);r=exact_runtime.solve(cp,5);plan=r['plan']
    published={'units':'0.01mm','patterns':[dict(stock=cp['stocks'][j]['code'],repetitions=q,segments=physical.layout(cp,j,v)) for j,v,q in plan]}
    assert verifier.verify_plan(cp,published)['valid'];runs=[]
    import hashlib
    signature=hashlib.sha256(json.dumps(plan,separators=(',',':')).encode()).hexdigest()
    for n in range(a.repeat):
        for v in ('C','D') if n%2==0 else ('D','C'):
            f=old._verify_raw if v=='C' else exact_multiplicity._verify_raw
            started=time.process_time();checked=f(cp,plan,time.monotonic()+10);cpu_s=time.process_time()-started
            assert checked==plan
            runs.append({'repeat':n+1,'variant':v,'cpu_s':cpu_s})
    print(json.dumps({'case':a.case,'canonical_hash':cp['hash'],'plan_sha256':signature,'patterns':len(plan),'dense_cells':len(plan)*len(cp['parts']),'python':sys.version.split()[0],'cpu':a.cpu,'as_limit':768*1024**2,'runs':runs,'median_cpu_s':{v:statistics.median(x['cpu_s'] for x in runs if x['variant']==v) for v in ('C','D')}}))
if __name__=='__main__':main()
