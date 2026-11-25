"""Reproduce TASK 015H local research benchmark, one CPU and 768 MiB.
Run from repository root: PYTHONPATH=backend python backend/scripts/profile_exact_adaptive.py --case 400-short --budget 5 --engine H --cpu 0
"""
import argparse, hashlib, json, os, resource, sys, time
from random import Random
from pathlib import Path
from decimal import Decimal
from optimization.canonical import canonicalize, ProblemIn, objective_key
from optimization import exact_adaptive_runtime as h, exact_distinct_runtime as g, exact_adaptive_evidence as evidence, physical, verifier


def fixture(case):
    mode,group=case.split('-'); n=int(mode) if mode.isdigit() else None
    if mode in ('random400','stocks200','multi400'):
        rng=Random({'random400':150801,'stocks200':150802,'multi400':150803}[mode]);n=400;ns=200 if mode=='stocks200' else 12
        lengths=rng.sample(range(28000,62501),n);qty=[rng.randint(60,330) for _ in lengths];mats=['M'+str(i%4) if mode=='multi400' else group for i in range(n)]
        # Large but finite stock offers. Nonuniform fine lengths, unequal
        # demand and actual stock size diversity, not mirror constructions.
        stocks=[dict(code=f'S{i:03}',material='M'+str(i%4) if mode=='multi400' else group,length_mm=Decimal(460000+i*997)/100,quantity=100 if ns==200 else 1800,unit_cost=Decimal(100+i)/100) for i in range(ns)]
        return canonicalize(ProblemIn(stocks=stocks,parts=[dict(code=f'R{i:04}',material=m,length_mm=Decimal(l)/100,quantity=q) for i,(l,q,m) in enumerate(zip(lengths,qty,mats))],rules={'kerf_mm':Decimal('3.25'),'head_trim_mm':Decimal('12.5'),'tail_trim_mm':Decimal('17.25'),'min_remnant_mm':Decimal('225.5')},constraints=[dict(type='max_pieces_per_pattern',value=18)],objectives=['stock_count','total_stock_length','scrap_length','reusable_remnant','distinct_patterns']))
    if n==4:
        lengths=[327,419,487,581];qty=[19850,19849,19850,19849] if group=='short' else [19849,19850,19849,19850]
    elif n==40:
        lengths=sorted(b+o for b in [327,419,487,581] for o in [-43,-29,-17,-9,-2,2,9,17,29,43]);missing={417,583} if group=='short' else {325,489};qty=[1985-int(l in missing) for l in lengths]
    else:
        # Symmetric exact lengths, equal demand on mirror pairs. Same total
        # physical demand and net volume across 100, 400, 2000 unique widths.
        # Fine lattice variants intentionally use 0.01 mm precision.
        n={'fine':400,'huge':2000}.get(mode,n)
        step=50 if n<=400 and mode!='fine' else (17 if mode=='fine' else 8)
        lengths=[Decimal(45350+(2*i-n+1)*step)/100 for i in range(n)]
        half=n//2;base,remainder=divmod(79398//2,half);a=[base+int(i<remainder) for i in range(half)];qty=a+a[::-1]
    return canonicalize(ProblemIn(stocks=[dict(code=f'{group}-{l}',material=group,length_mm=l,quantity=1557) for l in [5650,5900,6100,6250]],parts=[dict(code=f'P{i:04}',material=group,length_mm=l,quantity=q) for i,(l,q) in enumerate(zip(lengths,qty))] if n!=40 else [dict(code=f'P{l}',material=group,length_mm=l,quantity=q) for l,q in zip(lengths,qty)],rules={'kerf_mm':4,'head_trim_mm':10 if group=='short' else 50,'tail_trim_mm':0 if group=='short' else 46,'min_remnant_mm':200},objectives=['stock_count','total_stock_length','scrap_length','reusable_remnant','distinct_patterns']))


def run(cp,budget,engine,case,rep):
    before=time.monotonic();cpu=time.process_time();r=(h if engine=='H' else g).solve(cp,budget);wall=time.monotonic()-before;cpu_s=time.process_time()-cpu;rss=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024
    plan=r.get('plan');values=None;proof=None;verification_s=None;plan_hash=None;valid=False
    if plan is not None:
        t=time.monotonic();pub={'units':'0.01mm','patterns':[dict(stock=cp['stocks'][j]['code'],repetitions=q,segments=physical.layout(cp,j,a)) for j,a,q in plan]};report=verifier.verify_plan(cp,pub);valid=report['valid'];assert valid,report
        values=report['objective_values'];proof=evidence.assess(cp,pub);verification_s=time.monotonic()-t;plan_hash=hashlib.sha256(json.dumps(plan,separators=(',',':')).encode()).hexdigest()
    source={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in Path(h.__file__).parent.glob('exact_adaptive*.py')};return {'source_sha256':source,'case':case,'engine':engine,'budget':budget,'repeat':rep,'parts':len(cp['parts']),'pieces':sum(p['d'] for p in cp['parts']),'hash':cp['hash'],'solver_s':wall,'cpu_s':cpu_s,'rss_mib':rss,'verification_s':verification_s,'valid':valid,'values':values,'key':None if values is None else objective_key(cp['objectives'],values),'evidence':proof,'plan_hash':plan_hash,'plan':plan,'result':{k:v for k,v in r.items() if k!='plan'},'canonical':cp,'python':sys.version.split()[0],'affinity':sorted(os.sched_getaffinity(0)),'address_limit_bytes':768*1024**2}


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--case',required=True);p.add_argument('--budget',type=float,default=5);p.add_argument('--engine',choices=('G','H'),default='H');p.add_argument('--cpu',type=int,default=min(os.sched_getaffinity(0)));p.add_argument('--repeat',type=int,default=1);p.add_argument('--output',type=Path);p.add_argument('--input',type=Path);a=p.parse_args()
    os.sched_setaffinity(0,{a.cpu});resource.setrlimit(resource.RLIMIT_AS,(768*1024**2,)*2)
    cp=json.loads(a.input.read_text()) if a.input else fixture(a.case);r=run(cp,a.budget,a.engine,a.case,a.repeat)
    if a.output:
        with a.output.open('x') as f:json.dump(r,f)
    print(json.dumps({k:v for k,v in r.items() if k not in ('plan','canonical')}),flush=True)
