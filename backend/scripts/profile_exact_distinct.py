"""Reproduce TASK 015G stress plan and independent research proof; Linux."""
import argparse,json,os,resource,sys,time,subprocess
from pathlib import Path
sys.path[:0]=[str(Path(__file__).resolve().parents[1]),str(Path(__file__).resolve().parent)]
from profile_exact_universe import fixture
from replay_exact_universe_stress import check
from optimization import exact_distinct_runtime, exact_distinct_prefix, exact_distinct_evidence, physical,verifier


def child(a):
    os.sched_setaffinity(0,{a.cpu});resource.setrlimit(resource.RLIMIT_AS,(768*1024**2,)*2)
    cp=fixture(a.case);t=time.monotonic();cpu=time.process_time();r=exact_distinct_runtime.solve(cp,a.budget);solve_s=time.monotonic()-t;solve_cpu=time.process_time()-cpu
    plan=r['plan'];pub={'units':'0.01mm','patterns':[dict(stock=cp['stocks'][j]['code'],repetitions=q,segments=physical.layout(cp,j,v)) for j,v,q in plan]};p=verifier.verify_plan(cp,pub);assert p['valid'],p
    row={'case':a.case,'variant':'G','canonical':cp,'budget':a.budget,'repeat':a.repeat,'plan':plan,'values':p['objective_values'],'witnesses':r['research_witnesses'],'solver_s':solve_s,'solver_cpu_s':solve_cpu,'solver_research':r.get('distinct_research'),'product_levels_proven':r['levels_proven']}
    t1=time.monotonic();prefix=check(row,json.loads((a.witness_dir/(a.case+'_remnant_bound.json')).read_text()));prefix_s=time.monotonic()-t1
    t2=time.monotonic();support=exact_distinct_evidence.verify_exclusion(cp,r['research_witnesses']['conditional_witness'],p['objective_values']['stock_count'],p['objective_values']['total_stock_length'],7,time.monotonic()+10);replay_s=time.monotonic()-t2
    assert prefix['verified_prefix_levels']==4 and support['verified'] and support['lower_bound']==p['objective_values']['distinct_patterns']==8
    row.update(prefix_replay=prefix,distinct_replay={k:v for k,v in support.items() if k!='plan'},prefix_replay_s=prefix_s,distinct_replay_s=replay_s,all_s=time.monotonic()-t,all_cpu_s=time.process_time()-cpu,peak_rss_mib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024,research_levels_proven=5,python=sys.version.split()[0],cpu=a.cpu,address_limit_bytes=768*1024**2)
    print(json.dumps(row))


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--case',choices=['short','long']);p.add_argument('--budget',type=float,default=5);p.add_argument('--repeat',type=int,default=2);p.add_argument('--cpu',type=int,default=min(os.sched_getaffinity(0)));p.add_argument('--witness-dir',type=Path,required=True);p.add_argument('--output',type=Path);p.add_argument('--child',action='store_true');a=p.parse_args()
    if a.child:child(a)
    else:
        with a.output.open('x') as out:
            for budget in (5,30,120):
                for rep in range(1,a.repeat+1):
                    for case in (('short','long') if rep%2 else ('long','short')):
                        cmd=[sys.executable,__file__,'--child','--case',case,'--budget',str(budget),'--repeat',str(rep),'--cpu',str(a.cpu),'--witness-dir',str(a.witness_dir)]
                        r=json.loads(subprocess.run(cmd,check=True,capture_output=True,text=True,timeout=budget+25).stdout);out.write(json.dumps(r)+'\n');out.flush();print(case,budget,rep,r['values']['distinct_patterns'],round(r['solver_s'],4),round(r['all_s'],4),round(r['peak_rss_mib'],2),flush=True)
