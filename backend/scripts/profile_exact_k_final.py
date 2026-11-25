"""Offline K6/K7 paired measurements. One CPU, Linux 768 MiB address limit."""
import argparse,json,os,resource,time,hashlib,sys
from pathlib import Path
from optimization import exact_lab_runtime as j,exact_k_runtime as k,exact_k_master as m,exact_k_evidence as e,exact_plan_guard as g
from optimization.exact_k_budget import Budget,Stop
from optimization.canonical import ProblemIn,canonicalize
from scripts.adversarial_lab import check_plan
from scripts.adversarial_process import fixture as old_fixture

def fixture(name):
    if name.startswith('master-'):
        n=int(name.split('-')[1]);return canonicalize(ProblemIn(stocks=[dict(code='S',length_mm=1000,quantity=10000,unit_cost=1),dict(code='L',length_mm=1100,quantity=None,unit_cost=2)],parts=[dict(code=f'P{i}',length_mm=10*(i+1),quantity=100+i%7) for i in range(n)],objectives=['stock_count','total_stock_length','distinct_patterns']))
    if name=='kernel-support':
        return canonicalize(ProblemIn(stocks=[dict(code='S',length_mm=100,quantity=100,unit_cost=1)],parts=[dict(code='A',length_mm=20,quantity=8),dict(code='B',length_mm=10,quantity=8)],objectives=['stock_count','total_stock_length','scrap_length','reusable_remnant','distinct_patterns']))
    if name.startswith('longtail-'):
        from random import Random
        from decimal import Decimal
        n=int(name.split('-')[1]);rng=Random(151900+n);N=1000000 if n==400 else 2000000
        widths=rng.sample(range(18000,110000),n);qty=[1+rng.randrange(50) for _ in range(n)];qty[0]+=N-sum(qty)
        return canonicalize(ProblemIn(stocks=[dict(code=f'S{j}',length_mm=L,quantity=3000 if j==0 else None,unit_cost=1+j) for j,L in enumerate((5650,5900,6100,6250))],parts=[dict(code=f'P{i}',length_mm=Decimal(w)/100,quantity=q) for i,(w,q) in enumerate(zip(widths,qty))],rules=dict(kerf_mm=Decimal('3.25'),head_trim_mm=10,min_remnant_mm=200),objectives=['stock_count','total_stock_length','scrap_length','reusable_remnant','distinct_patterns']))
    return old_fixture(name)

def run(name,engine,budget,cpu):
    os.sched_setaffinity(0,{cpu});resource.setrlimit(resource.RLIMIT_AS,(768*1024**2,)*2)
    cgroup=Path('/sys/fs/cgroup')
    resources={
        'affinity':sorted(os.sched_getaffinity(0)),
        'address_limits':list(resource.getrlimit(resource.RLIMIT_AS)),
        'cpu_max':(cgroup/'cpu.max').read_text().strip(),
        'memory_max':(cgroup/'memory.max').read_text().strip(),
        'swap_max':(cgroup/'memory.swap.max').read_text().strip(),
        'threads':{name:os.environ.get(name) for name in ('OPENBLAS_NUM_THREADS','OMP_NUM_THREADS','MKL_NUM_THREADS')},
    }
    cp=fixture(name);start=time.monotonic();t=time.process_time();raw={};direct=None
    if engine=='M':
        b=Budget(start+budget,100_000_000)
        try:
            sol=m.master(cp,cp['objectives'][0],b);direct={'pivots':sol['pivots'],'rows':sol['rows'],'value':str(sol['value']),'phase':str(sol['phase']),'work':b.work}
            if sol['witness']:raw['k_research_witnesses']=[sol['witness']]
            if not sol['phase']:
                p,meta=k.recover(cp,sol,None,b);raw['plan']=p;direct['recovery']=meta
        except Stop as ex:direct={'stop':str(ex),'work':b.work}
    else:raw=(j if engine=='J' else k).solve(cp,budget)
    wall=time.monotonic()-start;cpu_s=time.process_time()-t;ru_rss=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024
    # Linux VmHWM measures this post-exec address space; ru_maxrss can
    # inherit a pre-exec parent high-water value. Record both, do not
    # mix measurement methods between the two arms.
    rss=float(next(line.split()[1] for line in Path("/proc/self/status").read_text().splitlines() if line.startswith("VmHWM:")))/1024
    p=raw.get('plan');start=time.monotonic();key,pub=check_plan(cp,p);rep=[e.replay(cp,w,Budget(time.monotonic()+3,30_000_000)) for w in raw.get('k_research_witnesses',[])];assess=e.assess(cp,pub,raw.get('k_research_witnesses',[]),Budget(time.monotonic()+3,30_000_000)) if pub else None
    return dict(case=name,engine=engine,budget=budget,canonical_hash=cp['hash'],parts=len(cp['parts']),pieces=sum(x['d'] for x in cp['parts']),wall_s=wall,cpu_s=cpu_s,rss_mib=rss,ru_maxrss_mib=ru_rss,rss_method="proc_VmHWM",verification_s=time.monotonic()-start,key=key,plan=p,plan_hash=None if p is None else hashlib.sha256(json.dumps(p,separators=(',',':')).encode()).hexdigest(),status=raw.get('status','direct'),levels=raw.get('levels_proven',0),metrics=raw.get('k_metrics'),direct=direct,replay=rep,assessment=assess,reason=raw.get('stop_reason'),cpu=cpu,limit_bytes=768*1024**2,python=sys.version.split()[0],resources=resources,source_sha256={x.name:hashlib.sha256(x.read_bytes()).hexdigest() for x in Path(k.__file__).parent.glob('*.py')})
if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('--case',required=True);a.add_argument('--engine',choices=['J','K','M'],required=True);a.add_argument('--budget',type=float,default=5);a.add_argument('--cpu',type=int,default=min(os.sched_getaffinity(0)));a.add_argument('--output',type=Path,required=True);a=a.parse_args();r=run(a.case,a.engine,a.budget,a.cpu);a.output.write_text(json.dumps(r,separators=(',',':')));print(r['case'],r['engine'],round(r['wall_s'],4),r['key'],r['rss_mib'],r['direct'],flush=True)
