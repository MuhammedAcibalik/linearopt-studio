"""Matched standalone TASK 015C/D boundary benchmark (Linux, one CPU, 768 MiB)."""
import argparse,json,os,resource,statistics,subprocess,sys,time
from pathlib import Path
CASES={'held-unique-600':3,'held-unique-1800':5,'held-triad-1800':5,'held-trim-600':3,'protect-group-600':3,'protect-scarce-200k':1,'protect-repeat-3':2,'held-finite-200':2,'core-600':3,'core-1800':5}

def child(backend,case,variant,budget,cpu):
    os.sched_setaffinity(0,{cpu});resource.setrlimit(resource.RLIMIT_AS,(768*1024**2,)*2)
    sys.path[:0]=[str(backend),str(backend/'scripts')]
    from profile_exact_wide import fixture
    from optimization import exact_intelligence,physical,verifier,exact_multiplicity
    from optimization.canonical import objective_key
    if case.startswith('core-'):
        sys.path.insert(0,str(backend/'tests'))
        from test_exact_fill_core import modular_fixture
        groups=int(case.split('-')[1])//3
        cp=modular_fixture(groups,seed=39177+groups,kerf=4,head=10,tail=12)
    else:cp=fixture(case)
    if variant=='D':
        from optimization import exact_runtime
        solve=exact_runtime.solve
    else:solve=exact_intelligence.solve
    start=time.monotonic();c=time.process_time();r=solve(cp,budget);wall=time.monotonic()-start;cpu_s=time.process_time()-c
    rss=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024
    key=valid=vtime=None;times=[]
    if r.get('plan') is not None:
        plan=r['plan'];vstart=time.monotonic()
        pub={'units':'0.01mm','patterns':[dict(stock=cp['stocks'][j]['code'],repetitions=q,segments=physical.layout(cp,j,a)) for j,a,q in plan]}
        rep=verifier.verify_plan(cp,pub);valid=rep['valid'];assert valid,rep['errors'];key=objective_key(cp['objectives'],rep['objective_values']);vtime=time.monotonic()-vstart
        for _ in range(5):
            st=time.process_time();assert exact_multiplicity._verify_raw(cp,plan,time.monotonic()+10) is not None;times.append(time.process_time()-st)
    print(json.dumps(dict(case=case,variant=variant,budget_s=budget,hash=cp['hash'],wall_s=wall,cpu_s=cpu_s,rss_mib=rss,status=r['status'],key=key,valid=valid,product_geometry_s=vtime,raw_check_cpu_s=statistics.median(times) if times else None,patterns=len(r['plan']) if r.get('plan') is not None else None,runtime_metrics=r.get('runtime_metrics'),python=sys.version.split()[0],cpu=cpu,as_limit=768*1024**2)))

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--case',action='append',choices=CASES);p.add_argument('--baseline-backend',type=Path);p.add_argument('--backend',type=Path,default=Path(__file__).resolve().parents[1]);p.add_argument('--child',choices=['C','D']);p.add_argument('--cpu',type=int,default=min(os.sched_getaffinity(0)));p.add_argument('--budget',type=float);p.add_argument('--repeat',type=int,default=2);p.add_argument('--output',type=Path);a=p.parse_args()
    if a.child:return child(a.backend,a.case[0],a.child,a.budget,a.cpu)
    if not a.baseline_backend or not a.output:p.error('baseline and output required')
    with a.output.open('x',encoding='utf8') as out:
        for case in a.case or CASES:
            for n in range(a.repeat):
                for v in ('C','D') if n%2==0 else ('D','C'):
                    b=a.budget or CASES[case];path=a.baseline_backend if v=='C' else a.backend
                    try:
                        r=json.loads(subprocess.run([sys.executable,__file__,'--child',v,'--backend',str(path),'--case',case,'--budget',str(b),'--cpu',str(a.cpu)],capture_output=True,text=True,timeout=b+20,check=True).stdout)
                    except (subprocess.SubprocessError,ValueError) as exc:r=dict(case=case,variant=v,error=type(exc).__name__)
                    r['repeat']=n+1;out.write(json.dumps(r)+'\n');out.flush();print(case,v,n+1,r.get('key'),r.get('wall_s'),flush=True)
if __name__=='__main__':main()
