"""Resource-only A/B: same D runtime interface, same inputs and per-child limits.
No external solver or product Worker. Isolated Linux subprocesses; AB/BA order.
"""
import argparse, hashlib, json, os, resource, statistics, subprocess, sys, time
from pathlib import Path
from random import Random

CASES={'held-unique-600':3,'held-unique-1800':5,'held-triad-1800':5,
       'held-trim-600':3,'protect-group-600':3,'protect-scarce-200k':1,
       'protect-repeat-3':2,'held-finite-200':2,'core-600':3,'core-1800':5,
       'held-bimodal-600':3,'held-maxp-300':2,'held-small-length-600':3,
       'protect-pair-600':2,'dev-random-300':1,
       'singleton-many-600':5,'singleton-many-1800':5,'unseen-unique-700':5,
       'unseen-unique-1500':5,'protect-finite-mix':5,'protect-material-30':2}

def child(backend,case,budget,cpu,variant):
    os.sched_setaffinity(0,{cpu});resource.setrlimit(resource.RLIMIT_AS,(768*1024**2,)*2)
    sys.path[:0]=[str(backend),str(backend/'scripts')]
    from profile_exact_wide import fixture
    from optimization import exact_runtime, physical, verifier
    from optimization.canonical import objective_key
    if case.startswith('core-'):
        sys.path.insert(0,str(backend/'tests'))
        from test_exact_fill_core import modular_fixture
        groups=int(case.split('-')[1])//3
        cp=modular_fixture(groups,seed=39177+groups,kerf=4,head=10,tail=12)
    elif case.startswith('singleton-many-'):
        from profile_exact_structural import make
        n=int(case.split('-')[-1]);rng=Random(721784+n)
        ls=rng.sample(range(1800,6000),n);qs=[rng.randrange(50,250) for _ in ls]
        stock=[(6400+50*i,None,rng.randrange(1,100)) for i in range(32)]
        cp=make(ls,qs,stock,['material_cost','reusable_remnant','scrap_length','total_stock_length','distinct_patterns','stock_count'],maxp=1,rules={'kerf_mm':'4','head_trim_mm':'50','tail_trim_mm':'10','min_remnant_mm':'200'})
    elif case.startswith('unseen-unique-'):
        from profile_exact_structural import make
        n=int(case.split('-')[-1]);rng=Random(98761013+n)
        ls=rng.sample(range(650,6500),n);qs=[rng.randrange(7,210) for _ in ls]
        cp=make(ls,qs,[(10000,None,9)],['stock_count','scrap_length','distinct_patterns'],rules={'kerf_mm':'0.25','head_trim_mm':'2','tail_trim_mm':'1'})
    elif case in ('protect-finite-mix','protect-material-30'):
        from profile_exact_structural import fixture as prior
        cp=prior({'protect-finite-mix':'held-finite-mix','protect-material-30':'held-material-30'}[case])
    else:cp=fixture(case)
    start=time.monotonic();c=time.process_time();r=exact_runtime.solve(cp,budget);wall=time.monotonic()-start;cpu_s=time.process_time()-c
    rss=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024
    key=valid=vals=vtime=phash=rows=None;plan_bytes=b''
    if r.get('plan') is not None:
        plan=r['plan'];vstart=time.monotonic()
        pub={'units':'0.01mm','patterns':[dict(stock=cp['stocks'][j]['code'],repetitions=q,segments=physical.layout(cp,j,a)) for j,a,q in plan]}
        rep=verifier.verify_plan(cp,pub);valid=rep['valid'];assert valid,rep['errors'];vals=rep['objective_values'];key=objective_key(cp['objectives'],vals);vtime=time.monotonic()-vstart
        plan_bytes=json.dumps(plan,separators=(',',':')).encode();phash=hashlib.sha256(plan_bytes).hexdigest();rows=len(plan)
    result=dict(case=case,variant=variant,budget_s=budget,hash=cp['hash'],wall_s=wall,cpu_s=cpu_s,rss_mib=rss,status=r['status'],key=key,values=vals,valid=valid,product_geometry_s=vtime,plan_sha256=phash,patterns=rows,plan_json_bytes=len(plan_bytes),runtime_metrics=r.get('runtime_metrics'),reported=r.get('solver_reported_status'),stop_reason=r.get('stop_reason'),levels_proven=r['levels_proven'],python=sys.version.split()[0],cpu=cpu,as_limit=768*1024**2)
    print(json.dumps(result))

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--case',action='append',choices=CASES);p.add_argument('--baseline-backend',type=Path);p.add_argument('--backend',type=Path,default=Path(__file__).resolve().parents[1]);p.add_argument('--child',choices=['D','E']);p.add_argument('--cpu',type=int,default=min(os.sched_getaffinity(0)));p.add_argument('--budget',type=float);p.add_argument('--repeat',type=int,default=2);p.add_argument('--output',type=Path);a=p.parse_args()
    if a.child:return child(a.backend,a.case[0],a.budget,a.cpu,a.child)
    if not a.baseline_backend or not a.output:p.error('baseline and output required')
    with a.output.open('x',encoding='utf8') as out:
        for case in a.case or CASES:
            for n in range(a.repeat):
                for v in ('D','E') if n%2==0 else ('E','D'):
                    b=a.budget or CASES[case];path=a.baseline_backend if v=='D' else a.backend
                    try:
                        r=json.loads(subprocess.run([sys.executable,__file__,'--child',v,'--backend',str(path),'--case',case,'--budget',str(b),'--cpu',str(a.cpu)],capture_output=True,text=True,timeout=b+20,check=True).stdout)
                    except (subprocess.SubprocessError,ValueError) as exc:r=dict(case=case,variant=v,error=type(exc).__name__)
                    r['repeat']=n+1;out.write(json.dumps(r)+'\n');out.flush();print(case,v,n+1,r.get('key'),r.get('wall_s'),r.get('rss_mib'),flush=True)
if __name__=='__main__':main()
