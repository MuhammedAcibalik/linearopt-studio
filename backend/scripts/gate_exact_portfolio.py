"""Fail-closed comparison gate for paired, independently verified J/K lab rows.
A missing plan in both arms is NOT proof of infeasibility. No deployment action.
"""
import argparse,json,math
from pathlib import Path
from collections import Counter


def classify(a,b):
    fields=('case','canonical_hash','budget','cpu','limit_bytes','python','parts','pieces')
    if any(f not in a or f not in b or a[f]!=b[f] for f in fields):return 'incomparable'
    if a.get('engine')!='J' or b.get('engine')!='K':return 'incomparable'
    for r in (a,b):
        if r.get('levels')!=0 or r.get('status') not in ('feasible','unknown'):return 'invalid_authority'
        key=r.get('key');plan=r.get('plan')
        if (key is None)!=(plan is None) or (r['status']=='feasible')!=(plan is not None):return 'invalid_envelope'
        if key is not None and (type(key) is not list or not key or any(type(v) is not int for v in key)):return 'invalid_envelope'
        if any(type(r.get(f)) not in (int,float) or not math.isfinite(r[f]) or r[f]<0 for f in ('wall_s','cpu_s','rss_mib')):return 'invalid_metrics'
    x,y=a['key'],b['key']
    if x is None:return 'both_unknown' if y is None else 'new_plan'
    if y is None:return 'lost_plan'
    if len(x)!=len(y):return 'incomparable'
    return 'same' if x==y else 'better' if y<x else 'quality_regression'


def evaluate(root):
    rows=[];files=sorted(root.glob('*_J.json'))
    for p in files:
        q=p.with_name(p.name.replace('_J.json','_K.json'))
        if not q.is_file():rows.append({'pair':p.stem,'classification':'incomplete'});continue
        a,b=json.loads(p.read_text()),json.loads(q.read_text());c=classify(a,b)
        rows.append({'pair':p.stem,'case':a['case'],'classification':c,'J_key':a.get('key'),'K_key':b.get('key'),'J_wall_s':a.get('wall_s'),'K_wall_s':b.get('wall_s'),'J_cpu_s':a.get('cpu_s'),'K_cpu_s':b.get('cpu_s'),'J_rss_mib':a.get('rss_mib'),'K_rss_mib':b.get('rss_mib'),'same_plan':a.get('plan_hash') is not None and a.get('plan_hash')==b.get('plan_hash')})
    for q in sorted(root.glob('*_K.json')):
        if not q.with_name(q.name.replace('_K.json','_J.json')).is_file():rows.append({'pair':q.stem,'classification':'incomplete'})
    counts=dict(Counter(r['classification'] for r in rows));bad=set(counts)-{'same','better','new_plan','both_unknown'}
    return {'pairs':len(rows),'counts':counts,'quality_gate':'PASS' if rows and not bad and any(c in counts for c in ('same','better','new_plan')) else 'BLOCKED','scope':'paired lab results only; physical verification performed by producer; not production admission','rows':rows}

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--pairs',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args();r=evaluate(a.pairs);a.output.write_text(json.dumps(r,indent=2));print(r['quality_gate'],r['counts']);raise SystemExit(0 if r['quality_gate']=='PASS' else 1)
