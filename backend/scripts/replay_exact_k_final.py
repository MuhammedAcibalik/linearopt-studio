"""Re-run the exact G four-measure input, and replay its independent 5/5 proof.
The original stock/part codes and canonical hash are mandatory; a similar
physical fixture with renamed codes cannot reuse the old remnant witness.
Never grants product proof status.
"""
import argparse,json,time,os,resource
from pathlib import Path
from scripts.profile_exact_universe import fixture
from scripts.replay_exact_universe_stress import check
from optimization import exact_k_runtime as exact_portfolio, exact_distinct_evidence,physical,verifier

def replay(group,witness,budget):
    cp=fixture(group);assert cp['hash']==witness['canonical_hash']
    start=time.monotonic();out=exact_portfolio.solve(cp,budget);solver_s=time.monotonic()-start
    plan=out['plan'];pub={'units':'0.01mm','patterns':[dict(stock=cp['stocks'][j]['code'],repetitions=q,segments=physical.layout(cp,j,a)) for j,a,q in plan]}
    report=verifier.verify_plan(cp,pub);assert report['valid'];assert out['levels_proven']==0
    values=report['objective_values'];w=out['research_witnesses'];start=time.monotonic()
    r=check({'case':group,'budget':budget,'repeat':1,'canonical':cp,'plan':plan,'values':values,'witnesses':w},witness)
    d=exact_distinct_evidence.verify_exclusion(cp,w['conditional_witness'],values['stock_count'],values['total_stock_length'],values['distinct_patterns']-1,time.monotonic()+10)
    assert r['verified_prefix_levels']==4 and d['verified'] and d['lower_bound']==values['distinct_patterns']==8
    return {'group':group,'hash':cp['hash'],'values':values,'research_levels':5,'product_levels':0,'prefix':r,'support':{k:v for k,v in d.items() if k!='plan'},'solver_s':solver_s,'replay_s':time.monotonic()-start,'plan':plan,'witnesses':w}

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--witness-dir',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args();rows=[]
    os.sched_setaffinity(0,{min(os.sched_getaffinity(0))});resource.setrlimit(resource.RLIMIT_AS,(768*1024**2,)*2)
    for g in ('short','long'):
        for rep in (1,2):
            w=json.loads((a.witness_dir/f'{g}_remnant_bound.json').read_text());rows.append(replay(g,w,5))
    a.output.write_text(json.dumps(rows,indent=2));print('replayed',len(rows),'5/5 research proofs')
