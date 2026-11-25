"""Held-out runtime + exact oracle + optional independent HiGHS comparisons."""
import argparse,json,time,os,resource
from pathlib import Path
from optimization import exact_lab_runtime as j,exact_k_runtime as k,exact_k_evidence as e
from optimization.exact_k_budget import Budget
from scripts import adversarial_lab as lab,adversarial_highs as highs

def run(output,n=120):
    with open(output,'x') as f:
        for seed in range(92000,92000+n):
            cp=lab.case(seed);row={'seed':seed,'hash':cp['hash'],'findings':[]}
            try:ref=lab.oracle(cp,seconds=1);row['oracle']=ref['key']
            except lab.OracleLimit as ex:row['oracle_abstention']=str(ex);f.write(json.dumps(row)+'\n');f.flush();continue
            for name,solver in [('J',j),('K',k)]:
                t=time.monotonic();out=solver.solve(cp,.2);wall=time.monotonic()-t;key,pub=lab.check_plan(cp,out.get('plan'));row[name]={'key':key,'wall_s':wall,'status':out['status'],'proof_authority':out['levels_proven']}
                if out['levels_proven'] or out['search_complete']:row['findings'].append(name+'_invalid_authority')
                if key!=ref['key']:row['findings'].append(name+'_oracle_gap')
                if name=='K' and pub:
                    proof=e.assess(cp,pub,out.get('k_research_witnesses',[]),Budget(time.monotonic()+.5,2_000_000));row['K']['proof']=proof
                    if proof and (ref['key'] is None or key[:proof['research_levels']]!=ref['key'][:proof['research_levels']]):row['findings'].append('false_proof')
            if seed<92020:
                h=highs.reference(cp,budget=1);row['highs']=h
                if h['status'] in ('optimal_reported','infeasible') and h['key']!=(None if ref['key'] is None else list(ref['key'])):row['findings'].append('highs_oracle_gap')
            f.write(json.dumps(row)+'\n');f.flush()
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--output',type=Path,required=True);p.add_argument('--count',type=int,default=120);p.add_argument('--cpu',type=int,default=min(os.sched_getaffinity(0)));a=p.parse_args();os.sched_setaffinity(0,{a.cpu});resource.setrlimit(resource.RLIMIT_AS,(768*1024**2,)*2);run(a.output,a.count)
