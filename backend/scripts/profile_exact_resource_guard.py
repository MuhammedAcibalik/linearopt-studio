"""Compare the same frozen candidate's D/E validation CPU and allocations.
Tracemalloc samples are separate from timings; they do not measure total RSS.
Linux standalone only. Baseline source must be pristine TASK 015D.
"""
import argparse, hashlib, importlib.util, json, os, resource, statistics, sys, time, tracemalloc
from pathlib import Path


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--baseline-module',type=Path,required=True);p.add_argument('--case',choices=['held-unique-600','held-unique-1800','held-triad-1800'],required=True);p.add_argument('--repeat',type=int,default=4);p.add_argument('--cpu',type=int,default=min(os.sched_getaffinity(0)));a=p.parse_args()
    os.sched_setaffinity(0,{a.cpu});resource.setrlimit(resource.RLIMIT_AS,(768*1024**2,)*2)
    sys.path[:0]=[str(Path(__file__).resolve().parents[1]),str(Path(__file__).resolve().parent)]
    from profile_exact_wide import fixture
    from optimization import exact_runtime, exact_wide, exact_plan_guard as new, physical, verifier
    name='optimization._frozen_015d_guard';spec=importlib.util.spec_from_file_location(name,a.baseline_module);old=importlib.util.module_from_spec(spec);sys.modules[name]=old;spec.loader.exec_module(old)
    cp=fixture(a.case);r=exact_runtime.solve(cp,30);plan=r['plan'];sparse=exact_wide._sparse(plan)
    pub={'units':'0.01mm','patterns':[dict(stock=cp['stocks'][j]['code'],repetitions=q,segments=physical.layout(cp,j,v)) for j,v,q in plan]}
    report=verifier.verify_plan(cp,pub);assert report['valid'];expected=report['objective_values']
    funcs={'D-dense':lambda:old.check(cp,plan,time.monotonic()+30,publication=True),
           'E-dense':lambda:new.check(cp,plan,time.monotonic()+30,publication=True),
           'E-sparse':lambda:new.check_sparse(cp,0,sparse,time.monotonic()+30,publication=True)}
    runs=[];allocation=[]
    def validate(result,variant):
        assert result.values==expected
        assert result.segments==sum(len(p['segments']) for p in pub['patterns'])
        if variant!='E-sparse':assert result.plan==plan
    for n in range(a.repeat):
        order=list(funcs) if n%2==0 else list(reversed(funcs))
        for v in order:
            start=time.monotonic();cpu=time.process_time();checked=funcs[v]();cpu_s=time.process_time()-cpu;wall=time.monotonic()-start
            validate(checked,v);runs.append(dict(repeat=n+1,variant=v,cpu_s=cpu_s,wall_s=wall));del checked
    for v,f in funcs.items():
        tracemalloc.start();checked=f();cur,peak=tracemalloc.get_traced_memory();tracemalloc.stop();validate(checked,v);allocation.append(dict(variant=v,peak_allocated_bytes=peak,retained_bytes=cur));del checked
    print(json.dumps(dict(case=a.case,hash=cp['hash'],plan_sha256=hashlib.sha256(json.dumps(plan,separators=(',',':')).encode()).hexdigest(),dense_cells=len(plan)*len(cp['parts']),sparse_entries=sum(len(k) for k in sparse),runs=runs,allocation=allocation,median_cpu_s={v:statistics.median(x['cpu_s'] for x in runs if x['variant']==v) for v in funcs},python=sys.version.split()[0],cpu=a.cpu,as_limit=768*1024**2)))
if __name__=='__main__':main()
