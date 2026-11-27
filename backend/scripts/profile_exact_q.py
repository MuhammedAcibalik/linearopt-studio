"""Synthetic fixed-pattern kernel qualification (not an API/Worker benchmark).

Run from the repository backend directory: python -m scripts.profile_exact_q
--output /path/to/receipt.json. Optional SciPy is a test-only oracle.
"""
import argparse
import json
import os
from pathlib import Path
import platform
import random
import resource
from statistics import median
import time

from optimization import exact_k_runtime as legacy, exact_plan_guard as guard
from optimization import exact_q_refinement as q, physical, verifier
from optimization.canonical import ProblemIn, canonicalize, objective_key


def verify(cp, plan):
    c=guard.check(cp,plan,time.monotonic()+20,publication=True)
    if c is None:
        raise ValueError('invalid candidate')
    published={'units':'0.01mm','patterns':[{'stock':cp['stocks'][j]['code'],
        'repetitions':r,'segments':physical.layout(cp,j,a)} for j,a,r in c.plan]}
    report=verifier.verify_plan(cp,published)
    if not report['valid'] or report['objective_values']!=c.values:
        raise ValueError('product geometry mismatch')
    return c


def make_case(name):
    if name in ('finite-split','cost-prefix','already-best'):
        objs=['stock_count','total_stock_length','material_cost'] if name=='finite-split' else ['material_cost','total_stock_length','stock_count']
        cp=canonicalize(ProblemIn(stocks=[dict(code='long',length_mm=120,unit_cost=10),
            dict(code='scarce',length_mm=60,quantity=3,unit_cost=1),dict(code='middle',length_mm=80,unit_cost=4)],
            parts=[dict(code='A',length_mm=40,quantity=1000000)],objectives=objs,
            rules=dict(kerf_mm=2,head_trim_mm=2,tail_trim_mm=2)))
        idx={s['code']:j for j,s in enumerate(cp['stocks'])}
        plan=[(idx['long'],(1,),1000000)]
        if name=='already-best':
            plan=[(idx['scarce'],(1,),3),(idx['middle'],(1,),999997)]
        return cp,plan,objs
    n=80 if name=='wide-80x200' else 1000
    rng=random.Random(150150+n)
    stocks=[dict(code='fallback',material='A',length_mm=200,unit_cost=30)]
    for i in range(199):
        stocks.append(dict(code=f'S{i:03d}',material='A',length_mm=rng.randint(45,180),
            unit_cost=rng.randint(1,24),quantity=rng.randint(200,1600) if i%5 else None))
    parts=[dict(code=f'P{i:04d}',material='A',length_mm=rng.randint(15,100),
                quantity=2500 if n==80 else 1000) for i in range(n)]
    objs=['material_cost','total_stock_length','stock_count']
    cp=canonicalize(ProblemIn(stocks=stocks,parts=parts,objectives=objs,
        rules=dict(kerf_mm=2,head_trim_mm=2,tail_trim_mm=2,min_remnant_mm=20)))
    j=next(j for j,s in enumerate(cp['stocks']) if s['code']=='fallback')
    plan=[(j,tuple(int(k==i) for k in range(n)),p['d']) for i,p in enumerate(cp['parts'])]
    return cp,plan,objs


def lp_oracle(cp, plan, objectives):
    """Independent transportation LP; numerical evidence only, not product proof."""
    import numpy as np
    import scipy
    from scipy.optimize import linprog
    from scipy.sparse import coo_matrix, csr_matrix, vstack
    m=len(cp['stocks']); n=len(plan)
    edges=[(i,j) for i,(_,a,_) in enumerate(plan) for j,s in enumerate(cp['stocks'])
           if s['avail']!=0 and physical.fits(cp,j,a)]
    cols=np.arange(len(edges)); one=np.ones(len(edges)); ir=[i for i,j in edges]; jr=[j for i,j in edges]
    ae=coo_matrix((one,(ir,cols)),shape=(n,len(edges))).tocsr()
    be=np.array([r for _,_,r in plan]); total=int(be.sum())
    au=coo_matrix((one,(jr,cols)),shape=(m,len(edges))).tocsr()
    bu=np.array([total if s['avail'] is None else s['avail'] for s in cp['stocks']])
    answer=[]; x=None; started=time.monotonic()
    for o in objectives:
        if o=='stock_count':
            answer.append(total);continue
        f='cost' if o=='material_cost' else 'L'
        cost=np.array([cp['stocks'][j][f] for i,j in edges],dtype=np.float64)
        res=linprog(cost,A_ub=au,b_ub=bu,A_eq=ae,b_eq=be,bounds=(0,None),method='highs')
        if not res.success:
            raise RuntimeError('independent LP did not complete')
        x=np.rint(res.x).astype(np.int64)
        if np.max(np.abs(res.x-x))>1e-4:
            raise RuntimeError('LP oracle returned a non-integral representative')
        value=int(sum(int(c)*int(v) for c,v in zip(cost,x)))
        if abs(res.fun-value)>max(1e-4,abs(value)*1e-10):
            raise RuntimeError('LP oracle objective mismatch')
        answer.append(value)
        ae=vstack([ae,csr_matrix(cost.reshape(1,-1))],format='csr');be=np.append(be,value)
    if x is not None:
        candidate=[(j,plan[i][1],int(v)) for (i,j),v in zip(edges,x) if v]
        c=verify(cp,candidate)
        if list(objective_key(objectives,c.values))!=answer:
            raise RuntimeError('LP exact geometry objective mismatch')
    return {'scipy':scipy.__version__,'edges':len(edges),'key':answer,'wall_s':time.monotonic()-started}


def run(name,repeats,oracle):
    cp,plan,objs=make_case(name);before=verify(cp,plan); measurements={'legacy':[],'candidate':[]}; keys={}
    for i in range(repeats):
        order=('legacy','candidate') if i%2==0 else ('candidate','legacy')
        for arm in order:
            fn=legacy.shorten_stock if arm=='legacy' else q.purchase_candidate
            t=time.monotonic(); c=time.process_time(); proposed=fn(cp,before,t+2)
            result=guard.check(cp,proposed,t+2,publication=True) if proposed is not None else before
            elapsed=time.monotonic()-t; cpu=time.process_time()-c
            if result is None or objective_key(objs,result.values)>objective_key(objs,before.values):
                raise RuntimeError('candidate regression')
            verified=verify(cp,result.plan); key=list(objective_key(objs,verified.values))
            if arm in keys and keys[arm]!=key:
                raise RuntimeError('non-deterministic candidate')
            keys[arm]=key;measurements[arm].append({'wall_s':elapsed,'cpu_s':cpu,'proposed':proposed is not None})
    independent=lp_oracle(cp,before.plan,objs) if oracle and name!='wide-1000x200' else None
    if independent and independent['key']!=keys['candidate']:
        raise RuntimeError('independent objective mismatch')
    return {'name':name,'canonical_hash':cp['hash'],'part_types':len(cp['parts']),'stock_types':len(cp['stocks']),
        'pieces':sum(p['d'] for p in cp['parts']),'objectives':objs,'before':list(objective_key(objs,before.values)),
        'keys':keys,'measurements':measurements,'median_wall_s':{a:median(x['wall_s'] for x in r) for a,r in measurements.items()},
        'median_cpu_s':{a:median(x['cpu_s'] for x in r) for a,r in measurements.items()},'independent_lp':independent}


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--output',type=Path,required=True);parser.add_argument('--repeats',type=int,default=12)
    parser.add_argument('--no-lp',action='store_true');args=parser.parse_args()
    if not 1<=args.repeats<=100:raise ValueError('invalid repeats')
    affinity=sorted(os.sched_getaffinity(0));os.sched_setaffinity(0,{affinity[0]})
    cases=[]
    for name in ('finite-split','cost-prefix','already-best','wide-80x200','wide-1000x200'):
        item=run(name,args.repeats,not args.no_lp);cases.append(item)
        print(name,item['keys'],item['median_wall_s'],flush=True)
    root=Path('/sys/fs/cgroup');limits={}
    for name in ('cpu.max','memory.max','memory.swap.max'):
        if (root/name).exists():limits[name]=(root/name).read_text().strip()
    report={'scope':'synthetic fixed-pattern kernel; not end-to-end or global proof','python':platform.python_version(),
        'platform':platform.system(),'affinity':sorted(os.sched_getaffinity(0)),'cgroup_limits':limits,
        'whole_process_ru_maxrss_kib':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,'repeats':args.repeats,'cases':cases}
    args.output.write_text(json.dumps(report,indent=2)+'\n')


if __name__=='__main__':main()
