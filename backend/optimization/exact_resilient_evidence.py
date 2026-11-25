"""Independent finite-stock threshold-cover bounds for additive primary goals.
No solver imports. Each row is a relaxation: every feasible pattern supplies
at most the asserted capacity of volume or threshold-count. Fractional stock
cover is solved exactly; round UP integral purchase objectives. Never use a
failed primal construction as proof of infeasibility.
"""
from collections import defaultdict
from fractions import Fraction
import time
from .exact_runtime import snapshot, AdmissionError
from .verifier import verify_plan


def _cover(need,offers):
    cost=Fraction(0)
    for cap,avail,c in sorted((x for x in offers if x[0]>0 and x[1]!=0),key=lambda x:Fraction(x[2],x[0])):
        q=Fraction(need,cap)
        if avail is not None:q=min(q,avail)
        cost+=q*c;need-=q*cap
        if need<=0:return (cost.numerator+cost.denominator-1)//cost.denominator
    return None


def bounds(cp,deadline=None):
    """O(types*offers) threshold relaxations, exact integer arithmetic.
    A single threshold can show shortage missed by aggregate volume.
    Each material takes its maximum valid bound before summing across materials.
    """
    ps=defaultdict(list);ss=defaultdict(list)
    for p in cp['parts']:ps[p['material']].append(p)
    for s in cp['stocks']:
        if s['avail']!=0:ss[s['material']].append(s)
    totals=dict.fromkeys(('stock_count','material_cost','total_stock_length'),0);details=[];remnant_upper=0;face_possible=bool(cp['parts']);face=dict.fromkeys(('stock_count','material_cost','total_stock_length','scrap_length','distinct_patterns'),0)
    for mat,parts in sorted(ps.items()):
        stocks=ss[mat];r=cp['rules'];largest=max((s['W'] for s in stocks),default=0)
        for p in parts:
            raw=max(0,largest-p['l']-r['k']);remnant_upper+=p['d']*raw if r['rmin'] and raw>=r['rmin'] else 0
            if not r['rmin'] or raw<r['rmin']:face_possible=False
        # If all per-piece maxima are strictly positive, attaining their sum
        # forces every bar to contain exactly one piece in longest stock.
        N=sum(p['d'] for p in parts);remaining=N;cost=0
        for s in sorted((s for s in stocks if s['W']==largest),key=lambda s:s['cost']):
            q=remaining if s['avail'] is None else min(remaining,s['avail']);cost+=q*s['cost'];remaining-=q
            if not remaining:break
        if remaining:face_possible=False
        face['stock_count']+=N;face['material_cost']+=cost;face['total_stock_length']+=N*max((s['L'] for s in stocks),default=0);face['distinct_patterns']+=len(parts)
        floor=dict.fromkeys(totals,0);witness={};d=sum(p['w']*p['d'] for p in parts);maxp=cp['constraints'].get('max_pieces_per_pattern',sum(p['d'] for p in parts))
        def checks():
            yield ('volume',0,d,[s['C'] for s in stocks])
            counts=defaultdict(int)
            for p in parts:counts[p['w']]+=p['d']
            demand=0
            for threshold,q in sorted(counts.items(),reverse=True):
                demand+=q;yield ('threshold',threshold,demand,[min(maxp,s['C']//threshold) for s in stocks])
        for kind,threshold,need,caps in checks():
            if deadline is not None and time.monotonic()>=deadline:return None
            for o in totals:
                coeff=[1 if o=='stock_count' else s['cost'] if o=='material_cost' else s['L'] for s in stocks]
                b=_cover(need,[(z,s['avail'],c) for z,s,c in zip(caps,stocks,coeff)])
                if b is None:return {'infeasible_relaxation':True,'material':mat,'kind':kind,'threshold':threshold,'required':need,'product_proof':False}
                if b>floor[o]:floor[o]=b;witness[o]={'kind':kind,'threshold':threshold,'required':need,'lower':b}
        for o in totals:totals[o]+=floor[o]
        details.append({'material':mat,'bounds':floor,'witness':witness})
    face['scrap_length']=face['total_stock_length']-sum(p['l']*p['d'] for p in cp['parts'])-remnant_upper
    return {'infeasible_relaxation':False,'bounds':totals,'remnant_upper':remnant_upper,'remnant_face_bounds':face if face_possible else None,'materials':details,'product_proof':False}


def assess(cp,published,deadline=None):
    try:local=snapshot(cp)
    except (AdmissionError,MemoryError):return None
    b=bounds(local,deadline);report=verify_plan(local,published)
    if b is None:return None
    if not report['valid'] or b['infeasible_relaxation']:return None
    v=report['objective_values'];proven=[]
    for o in local['objectives']:
        if o=='reusable_remnant':
            if v[o]!=b['remnant_upper']:break
        elif local['objectives'][0]=='reusable_remnant' and proven and b['remnant_face_bounds'] is not None:
            if o not in b['remnant_face_bounds'] or v[o]!=b['remnant_face_bounds'][o]:break
        elif o not in b['bounds'] or v[o]!=b['bounds'][o]:break
        proven.append(o)
    return {**b,'canonical_hash':local['hash'],'values':v,'proven_prefix':proven,'research_levels':len(proven)}
