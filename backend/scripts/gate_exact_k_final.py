"""Fail-closed lab gate. Same canonical input, CPU, budget and source hashes.
Time/RSS tolerance is measurement noise allowance, NOT a guarantee.
No deployment or product certification authority.
"""
import argparse,json,math
from collections import Counter
from pathlib import Path
from scripts.profile_exact_k_final import fixture
from optimization import exact_resilient_evidence as ev


def evaluate(root):
    rows=[];names={p.stem[:-2] for p in root.glob('*_[JK].json')}
    for name in sorted(names):
        jp=root/(name+'_J.json');kp=root/(name+'_K.json')
        if not jp.is_file() or not kp.is_file():rows.append({'pair':name,'quality':'incomplete','time':'unmeasured','memory':'unmeasured'});continue
        a,b=json.loads(jp.read_text()),json.loads(kp.read_text());fields=('case','canonical_hash','budget','cpu','limit_bytes','python','parts','pieces','source_sha256')
        comparable=all(f in a and f in b and a[f]==b[f] for f in fields)
        envelope=all(r.get('levels')==0 and r.get('status') in ('feasible','unknown') and (r['key'] is not None)==(r.get('plan') is not None)==(r['status']=='feasible') and all(type(r.get(f)) in (int,float) and math.isfinite(r[f]) and r[f]>=0 for f in ('wall_s','cpu_s','rss_mib')) for r in (a,b))
        x,y=a['key'],b['key'];shortage=None
        if not comparable or not envelope:q='invalid_or_incomparable'
        elif x is None and y is None:
            shortage=ev.bounds(fixture(a['case']));q='independent_shortage' if shortage and shortage.get('infeasible_relaxation') else 'both_unknown'
        elif x is None:q='new_plan'
        elif y is None:q='lost_plan'
        else:q='same' if x==y else 'better' if y<x else 'regression'
        t='pass' if comparable and envelope and b['wall_s']<=a['wall_s']+max(.005,a['wall_s']*.02) and b['wall_s']<=a['budget']+.05 else 'regression'
        m='pass' if comparable and envelope and b['rss_mib']<=a['rss_mib']+max(2,a['rss_mib']*.02) else 'regression'
        rows.append({'pair':name,'case':a['case'],'quality':q,'time':t,'memory':m,'J_key':x,'K_key':y,'J_wall_s':a['wall_s'],'K_wall_s':b['wall_s'],'J_cpu_s':a['cpu_s'],'K_cpu_s':b['cpu_s'],'J_rss_mib':a['rss_mib'],'K_rss_mib':b['rss_mib'],'shortage_witness':shortage})
    q=Counter(r['quality'] for r in rows);t=Counter(r['time'] for r in rows);m=Counter(r['memory'] for r in rows)
    quality='PASS' if rows and not set(q)-{'same','better','new_plan','independent_shortage'} and any(x in q for x in ('same','better','new_plan')) else 'BLOCKED';timing='PASS' if rows and set(t)=={'pass'} else 'BLOCKED';memory='PASS' if rows and set(m)=={'pass'} else 'BLOCKED'
    return {'pairs':len(rows),'quality_counts':dict(q),'time_counts':dict(t),'memory_counts':dict(m),'quality_gate':quality,'time_gate':timing,'memory_gate':memory,'activation':'BLOCKED','activation_reason':'research only; qualified Worker/CI/staging and historical K1 regression not cleared','rows':rows}
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--pairs',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args();out=evaluate(a.pairs);a.output.write_text(json.dumps(out,indent=2));print({k:v for k,v in out.items() if k!='rows'});raise SystemExit(0 if all(out[x]=='PASS' for x in ('quality_gate','time_gate','memory_gate')) else 1)
