"""Reproduce TASK 015I research with one CPU and 768 MiB RLIMIT_AS."""
import argparse, hashlib, json, os, resource, sys, time
from pathlib import Path
from random import Random
from decimal import Decimal
from optimization.canonical import canonicalize, ProblemIn, objective_key, problem_hash
from optimization import exact_resilient_runtime as i, exact_adaptive_runtime as h, exact_resilient_evidence as evidence, exact_adaptive_evidence as h_evidence, physical, verifier
from profile_exact_adaptive import fixture as base_fixture


def fixture(case):
    if case.startswith('protect-'):return base_fixture(case[8:])
    if case=='stocks200cost':
        cp=base_fixture('stocks200-short');cp['objectives']=['material_cost','stock_count','total_stock_length','scrap_length','distinct_patterns'];cp['hash']=problem_hash(cp);return cp
    if case=='shortage':
        return canonicalize(ProblemIn(stocks=[dict(code='S',length_mm=4000,quantity=None,unit_cost=1),dict(code='L',length_mm=6000,quantity=3,unit_cost=2)],parts=[dict(code='P',length_mm=4100,quantity=4),dict(code='Q',length_mm=500,quantity=100)],rules={'kerf_mm':4,'head_trim_mm':10},objectives=['material_cost','stock_count']))
    r=Random({'cost40':151001,'cost400':151002,'cost2000':151003,'scarce100':151004,'zero400':151005,'length100':151006,'remnant100':151007,'cardinality100':151008,'multi400':151009,'rare400':151010}[case])
    if case not in ('scarce100','rare400'):
        n={'cost40':40,'cost400':400,'cost2000':2000,'zero400':400,'length100':100,'remnant100':100,'cardinality100':100,'multi400':400}[case]
        mats=['A','B','C','D'] if case=='multi400' else ['A'];stocks=[]
        for mat in mats:
            for j,(length,qty,cost) in enumerate([(5650,2500,220),(5900,None,280),(6100,2200,350),(6250,None,800)]):
                if case=='zero400' and j==0:cost=0
                stocks.append(dict(code=f'{mat}{j}',material=mat,length_mm=length,quantity=qty,unit_cost=Decimal(cost)/100))
        lengths=r.sample(range(26000,76001),n) if n==2000 else [100*x for x in r.sample(range(260,760),n)]
        qty=[r.randint(5,85) if n==2000 else r.randint(90,330) if n>=400 else r.randint(600,1400) for _ in lengths]
        if case=='cardinality100':lengths=[100*x for x in r.sample(range(950,1700),n)]
        objs={'length100':['total_stock_length','stock_count','scrap_length','distinct_patterns'],'remnant100':['reusable_remnant','material_cost','stock_count','distinct_patterns']}.get(case,['material_cost','stock_count','total_stock_length','scrap_length','reusable_remnant','distinct_patterns'])
        return canonicalize(ProblemIn(stocks=stocks,parts=[dict(code=f'P{j}',material=mats[j%len(mats)],length_mm=Decimal(l)/100,quantity=q) for j,(l,q) in enumerate(zip(lengths,qty))],rules={'kerf_mm':Decimal('3.25') if n==2000 else 4,'head_trim_mm':10,'tail_trim_mm':0,'min_remnant_mm':200},objectives=objs,constraints=[{'type':'max_pieces_per_pattern','value':4}] if case=='cardinality100' else []))
    n=100 if case=='scarce100' else 400
    lengths=r.sample(range(270,600),n//2)+r.sample(range(4100,5450),n//2)
    qty=[r.randint(5,30) for _ in lengths[:n//2]]+[r.randint(10,25) for _ in lengths[n//2:]]
    long_need=sum(qty[n//2:]);stocks=[dict(code='SHORT',length_mm=4000,quantity=None,unit_cost=1),dict(code='MEDIUM',length_mm=5500,quantity=long_need//2,unit_cost=4),dict(code='LONG',length_mm=6250,quantity=long_need-long_need//2,unit_cost=6)]
    return canonicalize(ProblemIn(stocks=stocks,parts=[dict(code=f'P{j}',length_mm=l,quantity=q) for j,(l,q) in enumerate(zip(lengths,qty))],rules={'kerf_mm':4,'head_trim_mm':10,'min_remnant_mm':200},objectives=['material_cost','stock_count','total_stock_length','distinct_patterns']))


def run(cp,budget,engine,case):
    start=time.monotonic();cpu=time.process_time();r=(i if engine=='I' else h).solve(cp,budget);wall=time.monotonic()-start;cpu=time.process_time()-cpu;rss=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024
    plan=r.get('plan');values=proof=oldproof=plan_hash=None;valid=False;verification_s=None
    if case=='shortage':proof=evidence.bounds(cp)
    if plan is not None:
        t=time.monotonic();pub={'units':'0.01mm','patterns':[dict(stock=cp['stocks'][j]['code'],repetitions=q,segments=physical.layout(cp,j,a)) for j,a,q in plan]};report=verifier.verify_plan(cp,pub);assert report['valid'],report;values=report['objective_values'];valid=True;proof=evidence.assess(cp,pub);oldproof=h_evidence.assess(cp,pub);verification_s=time.monotonic()-t;plan_hash=hashlib.sha256(json.dumps(plan,separators=(',',':')).encode()).hexdigest()
    return {'case':case,'engine':engine,'budget':budget,'parts':len(cp['parts']),'pieces':sum(p['d'] for p in cp['parts']),'hash':cp['hash'],'solver_s':wall,'cpu_s':cpu,'rss_mib':rss,'verification_s':verification_s,'valid':valid,'values':values,'key':None if values is None else objective_key(cp['objectives'],values),'evidence':proof,'h_evidence':oldproof,'plan_hash':plan_hash,'plan':plan,'result':{k:v for k,v in r.items() if k!='plan'},'canonical':cp,'python':sys.version.split()[0],'affinity':sorted(os.sched_getaffinity(0)),'address_limit_bytes':768*1024**2,'source_sha256':{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in Path(i.__file__).parent.glob('exact_resilient*.py')}}

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--case',required=True);p.add_argument('--budget',type=float,default=5);p.add_argument('--engine',choices=('H','I'),default='I');p.add_argument('--cpu',type=int,default=min(os.sched_getaffinity(0)));p.add_argument('--output',type=Path,required=True);a=p.parse_args();os.sched_setaffinity(0,{a.cpu});resource.setrlimit(resource.RLIMIT_AS,(768*1024**2,)*2)
    r=run(fixture(a.case),a.budget,a.engine,a.case)
    with a.output.open('x') as f:json.dump(r,f)
    print(json.dumps({k:r[k] for k in ['case','engine','valid','solver_s','cpu_s','rss_mib','key','values','verification_s','result']}),flush=True)
