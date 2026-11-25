"""Recheck F plans and independently replay previous remnant witness.
The remnant witness was proposed by the earlier external reference study;
this script calls no external solver. It does not use a total-slack shortcut.
"""
import argparse, json, time, sys
from pathlib import Path
from itertools import product
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from optimization import exact_streaming_evidence as evidence,physical,verifier


def dot(a,b):return sum(x*y for x,y in zip(a,b,strict=True))


def check(r,c):
    cp=r['canonical'];K=r['values']['stock_count'];L=r['values']['total_stock_length'];k=cp['rules']['k'];rm=cp['rules']['rmin']
    assert cp['hash']==c['canonical_hash'] and c['conditional_count']==K and c['conditional_length_mm']*100==L
    assert all(x%100==0 for x in [k,rm,cp['rules']['h'],cp['rules']['t'],*[p['l'] for p in cp['parts']]])
    assert all(s['L']%5000==0 and s['avail'] is not None for s in cp['stocks'])
    plan=r['plan'];pub={'units':'0.01mm','patterns':[dict(stock=cp['stocks'][j]['code'],repetitions=q,segments=physical.layout(cp,j,a)) for j,a,q in plan]}
    rep=verifier.verify_plan(cp,pub);assert rep['valid'] and rep['objective_values']==r['values']
    first=evidence.replay(cp,r['witnesses']['count_witness'],time.monotonic()+5);second=evidence.replay(cp,r['witnesses']['conditional_witness'],time.monotonic()+5)
    assert first and second and first['bound']==K==second['fixed_count'] and second['bound']==L
    y=c['duals'];z=c['stock_duals'];scale=c['scale'];n=len(cp['parts']);d=[p['d'] for p in cp['parts']]
    assert len(y)==n+2 and len(z)==len(cp['stocks']) and type(scale) is int and scale>0 and all(type(v) is int for v in [*y,*z]) and all(v<=0 for v in z)
    count=0
    for j,s in enumerate(cp['stocks']):
        if s['avail']==0:continue
        # Independent cartesian enumeration and physical length calculation.
        w=[p['l']+k for p in cp['parts']];capacity=s['L']-cp['rules']['h']-cp['rules']['t']-k*(bool(cp['rules']['h'])+bool(cp['rules']['t']))+k
        for a in product(*(range(min(p['d'],capacity//wi)+1) if p['material']==s['material'] else range(1) for p,wi in zip(cp['parts'],w))):
            num=sum(a);load=dot(w,a)
            if not num or load>capacity or num>cp['constraints'].get('max_pieces_per_pattern',sum(d)):continue
            count+=1;rem=max(0,capacity-load-k);coef=-(rem//100) if rem>=rm else 0
            assert dot(y[:n],a)+y[n]+y[n+1]*(s['L']//5000)+z[j]<=coef*scale
    assert count==c['patterns_checked']==first['patterns_checked']==second['patterns_checked']
    numer=dot(y,d+[K,L//5000])+dot(z,[s['avail'] for s in cp['stocks']]);upper=(-numer)//scale
    assert 0<=upper<rm//100 and upper==c['integer_upper_mm']
    assert r['values']['reusable_remnant']==0 and r['values']['scrap_length']==L-sum(p['l']*p['d'] for p in cp['parts'])
    return {'case':r['case'],'budget':r['budget'],'repeat':r['repeat'],'hash':cp['hash'],'count_witness':first,'length_witness':second,'remnant_upper_mm':upper,'remnant_witness_origin':'previous independent reference study','verified_prefix_levels':4,'product_levels':0,'distinct_patterns':r['values']['distinct_patterns'],'distinct_optimum_proven':False}


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--runs',type=Path,required=True);p.add_argument('--witness-dir',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    result=[check(r,json.loads((a.witness_dir/(r['case']+'_remnant_bound.json')).read_text())) for r in map(json.loads,a.runs.read_text().splitlines()) if r['variant']=='F']
    a.output.write_text(json.dumps(result,indent=2));print(len(result),'replayed prefix proofs; no product proof authority')
