"""Independent full paired acceptance: frozen/candidate fingerprints,
exact input, full physical plan recheck, quality + wall + CPU + peak RSS.
No change to TASK015K timing/RSS tolerances and no production activation.
"""
import argparse,json,math
from pathlib import Path
from collections import Counter
from scripts.profile_exact_k_final import fixture
from scripts.adversarial_lab import check_plan
from optimization import exact_resilient_evidence as ev

def evaluate(root):
    fp=json.loads((root/'fingerprints.json').read_text());expected=json.loads((root/'expected_pairs.json').read_text());rows=[]
    if not expected or len(expected)!=len(set(expected)):raise ValueError('invalid expected pairs')
    actual={p.stem[:-2] for p in root.glob('*_[JK].json')};allpairs=sorted(actual|set(expected))
    for name in allpairs:
        row={'pair':name,'quality':'incomplete','time':'unmeasured','cpu':'unmeasured','memory':'unmeasured'}
        try:
            if name not in expected:raise ValueError('unexpected pair')
            a,b=[json.loads((root/f'{name}_{e}.json').read_text()) for e in ('J','K')];cp=fixture(a['case']);fields=('case','canonical_hash','budget','cpu','limit_bytes','python','parts','pieces','rss_method');assert all(a[x]==b[x] for x in fields) and a['canonical_hash']==cp['hash'] and name.startswith(a['case']+'_')
            assert a['engine']=='J' and b['engine']=='K' and a['source_sha256']==fp['J'] and b['source_sha256']==fp['K'] and a['limit_bytes']==768*1024**2
            for r in (a,b):
                assert r['levels']==0 and r['status'] in ('feasible','unknown') and (r['status']=='feasible')==(r.get('plan') is not None)==(r['key'] is not None)
                assert all(type(r.get(x)) in (int,float) and math.isfinite(r[x]) and r[x]>=0 for x in ('wall_s','cpu_s','rss_mib','budget'))
                key,_=check_plan(cp,r.get('plan'));assert (None if key is None else list(key))==r['key']
            x,y=a['key'],b['key'];shortage=None
            if x is None and y is None:
                shortage=ev.bounds(cp);q='independent_shortage' if shortage and shortage.get('infeasible_relaxation') else 'both_unknown'
            elif x is None:q='new_plan'
            elif y is None:q='lost_plan'
            else:q='same' if x==y else 'better' if y<x else 'regression'
            row.update(case=a['case'],quality=q,time='pass' if b['wall_s']<=a['wall_s']+max(.005,a['wall_s']*.02) and b['wall_s']<=a['budget']+.05 else 'regression',cpu='pass' if b['cpu_s']<=a['cpu_s']+max(.005,a['cpu_s']*.02) else 'regression',memory='pass' if b['rss_mib']<=a['rss_mib']+max(2,a['rss_mib']*.02) else 'regression',J_key=x,K_key=y,shortage=shortage,**{f'{e}_{f}':r[f] for e,r in [('J',a),('K',b)] for f in ('wall_s','cpu_s','rss_mib')})
        except (ValueError,OSError,AssertionError,TypeError,KeyError,IndexError,ArithmeticError,MemoryError) as ex:row['reason']=type(ex).__name__
        rows.append(row)
    counts={k:dict(Counter(r[k] for r in rows)) for k in ('quality','time','cpu','memory')};gates={k:('PASS' if counts[k] and not set(counts[k])-({'same','better','new_plan','independent_shortage'} if k=='quality' else {'pass'}) else 'BLOCKED') for k in counts}
    # An all-shortage run is not useful quality acceptance.
    if not any(x in counts['quality'] for x in ('same','better','new_plan')):gates['quality']='BLOCKED'
    return {'pairs':len(rows),'counts':counts,'gates':gates,'activation':'BLOCKED','rows':rows}
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--pairs',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args();r=evaluate(a.pairs);a.output.write_text(json.dumps(r,indent=2));print({k:v for k,v in r.items() if k!='rows'});raise SystemExit(0 if all(x=='PASS' for x in r['gates'].values()) else 1)
