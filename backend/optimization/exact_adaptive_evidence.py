"""Independent exact-integer capacity/lattice research assessment for 015H.

No imports from the new solver. Verify published geometry with repository
verifier. Not registered with product certification and no certificate grant.
"""
from math import gcd
from collections import defaultdict
from .exact_runtime import snapshot, AdmissionError
from .verifier import verify_plan


def bounds(cp):
    """Compute unconditional stock floor and conditional length floor.

    At most K bars can supply no more than K largest available capacities.
    Each material's floor is independent; if their sum is attained, each is
    attained. With fixed K_m, all lengths are in the affine stock lattice
    K_m L_0 + gcd(L_s-L_0) Z. Padded demand plus K_m(L_s-C_s) is a necessary
    length. All stocks share the same canonical trim/kerf shift.
    """
    demand=defaultdict(lambda:[0,0]);offers=defaultdict(list)
    for p in cp['parts']:
        demand[p['material']][0]+=p['d']*p['w'];demand[p['material']][1]+=p['d']
    for s in cp['stocks']:
        if s['avail']!=0:offers[s['material']].append(s)
    count=length=volume=0;details=[];shift=cp['stocks'][0]['L']-cp['stocks'][0]['C']
    for mat,(D,N) in sorted(demand.items()):
        stock=sorted(offers[mat],key=lambda s:-s['C']);remain=D;K=0
        floor=(N+cp['constraints'].get('max_pieces_per_pattern',N)-1)//cp['constraints'].get('max_pieces_per_pattern',N)
        for s in stock:
            q=max(0,(remain+s['C']-1)//s['C'],floor-K)
            if s['avail'] is not None:q=min(q,s['avail'])
            K+=q;remain-=q*s['C']
            if remain<=0 and K>=floor:break
        if remain>0 or K<floor or not stock:return None
        anchor=min(s['L'] for s in stock);g=gcd(*(s['L']-anchor for s in stock));base=anchor*K
        target=max(base,D+shift*K)
        L=base if not g else base+(target-base+g-1)//g*g
        if L<target:return None
        details.append({'material':mat,'count_lower':K,'conditional_length_lower':L,'lattice_step':g})
        count+=K;length+=L;volume+=D
    return {'count_lower':count,'conditional_length_lower':length,'padded_demand':volume,'shift':shift,'materials':details}


def assess(cp,published):
    try:local=snapshot(cp)
    except (AdmissionError,MemoryError):return None
    report=verify_plan(local,published)
    if not report['valid']:return None
    b=bounds(local)
    if b is None:return None
    v=report['objective_values'];obj=local['objectives'];levels=0;proven=[]
    # Only a consecutive lexicographic prefix can be claimed.
    if obj[:1]==['stock_count'] and v['stock_count']==b['count_lower']:
        levels=1;proven=['stock_count']
        if obj[1:2]==['total_stock_length'] and v['total_stock_length']==b['conditional_length_lower']:
            levels=2;proven.append('total_stock_length')
            slack=v['total_stock_length']-b['shift']*v['stock_count']-b['padded_demand']
            rmin=local['rules']['rmin'];no_remnant=(rmin==0 or slack<rmin)
            if no_remnant and v['reusable_remnant']==0:
                for o in obj[2:]:
                    if o not in ('scrap_length','reusable_remnant'):break
                    if o=='scrap_length' and v[o]!=v['total_stock_length']-sum(p['l']*p['d'] for p in local['parts']):break
                    levels+=1;proven.append(o)
            b['aggregate_slack']=slack
    return {**b,'canonical_hash':local['hash'],'values':v,'proven_prefix':proven,'research_levels':levels,'product_proof':False}
