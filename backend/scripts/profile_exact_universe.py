"""Reproducible E/F isolated Linux comparisons. Synthetic inputs only."""
import argparse, hashlib, json, os, resource, subprocess, sys, time
from pathlib import Path


def fixture(name):
    from optimization.canonical import canonicalize,ProblemIn
    if name in ('short','long'):
        qty=[19850,19849,19850,19849] if name=='short' else [19849,19850,19849,19850]
        return canonicalize(ProblemIn(stocks=[dict(code=f'{name}-{l}',material=name,length_mm=l,quantity=1557) for l in [5650,5900,6100,6250]],parts=[dict(code=f'P{l}',material=name,length_mm=l,quantity=q) for l,q in zip([327,419,487,581],qty)],rules={'kerf_mm':4,'head_trim_mm':10 if name=='short' else 50,'tail_trim_mm':0 if name=='short' else 46,'min_remnant_mm':200},objectives=['stock_count','total_stock_length','scrap_length','reusable_remnant','distinct_patterns']))
    if name.startswith('held-f-'):
        data={
            'held-f-cost':([173,291,447,683],[23019,25031,19473,16071],[(5650,1900,12),(5900,1700,13),(6100,None,15),(6250,900,14)],['material_cost','stock_count','scrap_length']),
            'held-f-six':([215,311,389,503,629,761],[9701,10533,10191,10023,11167,10189],[(5650,1500,0),(5900,1500,0),(6100,1500,0),(6250,1500,0)],['stock_count','total_stock_length','scrap_length']),
            'held-f-wide-universe':([97,151,211,307],[30007,30009,30011,30013],[(5650,1100,0),(5900,1100,0),(6100,1100,0),(6250,1100,0)],['stock_count','total_stock_length','scrap_length','reusable_remnant']),
            'held-f-nine':([89,137,191,263,331,407,487,563,661],[1013,1199,1097,997,1061,1277,1051,1103,1087],[(5650,400,0),(5900,400,0),(6100,400,0),(6250,400,0)],['stock_count','total_stock_length','scrap_length','distinct_patterns'])}
        lengths,d,stocks,obj=data[name]
        return canonicalize(ProblemIn(stocks=[dict(code=f'S{i}',length_mm=l,quantity=q,unit_cost=c) for i,(l,q,c) in enumerate(stocks)],parts=[dict(code=f'P{i}',length_mm=l,quantity=q) for i,(l,q) in enumerate(zip(lengths,d))],rules={'kerf_mm':4,'head_trim_mm':10,'min_remnant_mm':200},objectives=obj))
    from profile_exact_wide import fixture as old_fixture
    if name.startswith('core-'):
        sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tests'))
        from test_exact_fill_core import modular_fixture
        groups=int(name.split('-')[1])//3
        return modular_fixture(groups,seed=39177+groups,kerf=4,head=10,tail=12)
    return old_fixture(name)


def child(name,budget,variant,cpu):
    os.sched_setaffinity(0,{cpu});resource.setrlimit(resource.RLIMIT_AS,(768*1024**2,)*2)
    sys.path[:0]=[str(Path(__file__).resolve().parents[1])]
    from optimization import exact_runtime,exact_universe,exact_streaming_evidence,physical,verifier
    from optimization.canonical import objective_key
    cp=fixture(name);start=time.monotonic();c=time.process_time();r=(exact_runtime if variant=='E' else exact_universe).solve(cp,budget);wall=time.monotonic()-start;cpu_s=time.process_time()-c;rss=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024
    plan=r.get('plan');values=key=phash=proofs=None
    if plan is not None:
        pub={'units':'0.01mm','patterns':[dict(stock=cp['stocks'][j]['code'],repetitions=q,segments=physical.layout(cp,j,a)) for j,a,q in plan]}
        report=verifier.verify_plan(cp,pub);assert report['valid'],report
        values=report['objective_values'];key=objective_key(cp['objectives'],values);phash=hashlib.sha256(json.dumps(plan,separators=(',',':')).encode()).hexdigest()
    if r.get('research_witnesses'):
        proofs={k:exact_streaming_evidence.replay(cp,w,time.monotonic()+2) for k,w in r['research_witnesses'].items()}
        # The first two checked bounds are proof candidates in this local test;
        # use them only after equality with the physically verified plan.
        if values and proofs.get('count_witness') and proofs.get('conditional_witness'):
            a=proofs['count_witness'];b=proofs['conditional_witness']
            if a['bound']==values['stock_count']==b['fixed_count'] and b['bound']==values['total_stock_length']:
                shift=cp['stocks'][0]['L']-cp['stocks'][0]['C'];slack=values['total_stock_length']-values['stock_count']*shift-sum(p['w']*p['d'] for p in cp['parts'])
                proofs['derived_fixed_prefix']={'slack_units':slack,'remnant_zero_for_all_prefix_plans':cp['rules']['rmin']==0 or slack<cp['rules']['rmin']+cp['rules']['k']}
    print(json.dumps({'case':name,'variant':variant,'budget':budget,'hash':cp['hash'],'canonical':cp,'status':r['status'],'stop_reason':r.get('stop_reason'),'fallback_trigger':r.get('fallback_trigger'),'attempts':r.get('fallback_attempts'),'wall_s':wall,'cpu_s':cpu_s,'rss_mib':rss,'plan':plan if name in ('short','long') or name.startswith('held-f-') else None,'plan_sha256':phash,'values':values,'key':key,'proofs':proofs,'witnesses':r.get('research_witnesses'),'levels_proven':r['levels_proven'],'cpu':cpu,'address_limit_bytes':768*1024**2,'python':sys.version.split()[0]}))


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--child',choices=['E','F']);p.add_argument('--case',action='append');p.add_argument('--budget',type=float,action='append');p.add_argument('--cpu',type=int,default=min(os.sched_getaffinity(0)));p.add_argument('--repeat',type=int,default=2);p.add_argument('--output',type=Path);a=p.parse_args()
    if a.child:return child(a.case[0],a.budget[0],a.child,a.cpu)
    if not a.output:p.error('output required')
    with a.output.open('x',encoding='utf8') as out:
        for case in a.case or ['short','long']:
            for budget in a.budget or [5,30,120]:
                for rep in range(a.repeat):
                    for v in ('E','F') if rep%2==0 else ('F','E'):
                        try:r=json.loads(subprocess.run([sys.executable,__file__,'--child',v,'--case',case,'--budget',str(budget),'--cpu',str(a.cpu)],capture_output=True,text=True,timeout=budget+15,check=True).stdout)
                        except subprocess.SubprocessError as exc:r={'case':case,'variant':v,'budget':budget,'error':str(exc)}
                        r['repeat']=rep+1;out.write(json.dumps(r)+'\n');out.flush();print(case,budget,rep+1,v,r.get('key'),r.get('wall_s'),r.get('rss_mib'),r.get('stop_reason'),flush=True)
if __name__=='__main__':main()
