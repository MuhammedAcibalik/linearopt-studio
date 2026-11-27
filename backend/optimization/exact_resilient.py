"""015I: cost-aware, cardinality-aware, multiplicity-preserving primal route.
No external solver. All proposals must pass the unchanged publication guard.
Local DP exact when completed; global search is heuristic.
"""
from collections import Counter
from fractions import Fraction
from math import gcd
from random import Random
import time
from . import exact_adaptive as h, exact_plan_guard as guard, exact_multiplicity as mult
from .canonical import objective_key

ENGINE_VERSION='lo-exact-resilient/0.1.0-research'


def bounded_fill(w,d,C,slots,order,end,*,memory=h.DP_BYTES,stats=None,ascending=None):
    """Cardinality-layered bounded subset sum, binary chunks, exact trace.
    Scratch admission uses actual bitset size and layer/trace count, never
    number of possible patterns. Fall back safely when representation is large.
    """
    h.checkpoint(end)
    ids=[i for i in order if d[i] and w[i]<=C]
    if not ids or slots<=0:return ()
    smallest=min(w[i] for i in ids)
    if slots>=C//smallest or slots>=sum(d[i] for i in ids):
        return h.fill(w,d,C,slots,ids,end,memory=memory,stats=stats,coarse=True,ascending=ascending)
    g=gcd(*(w[i] for i in ids));cap=C//g;slots=min(slots,C//smallest)
    unit=256+(cap+1)//4
    def fallback():
        if stats is not None:stats['cardinality_fallbacks']=stats.get('cardinality_fallbacks',0)+1
        return h._greedy(w,d,C,slots,ids,end)
    if unit>h.DP_LATTICE_BYTES or (slots+10)*unit>memory:return fallback()
    # Every trace entry stores only the previously reachable layer, and the
    # direction of the 0/1 update prevents reusing the same binary chunk.
    mask=(1<<(cap+1))-1; layers=[1]+[0]*slots;trace=[];entries=0
    for i in ids:
        left=min(d[i],slots,cap//(w[i]//g));b=1
        while left:
            h.checkpoint(end);q=min(left,b);left-=q;b*=2;shift=q*(w[i]//g)
            changes={}
            for k in range(slots,q-1,-1):
                if not layers[k-q]:continue
                before=layers[k];after=before|((layers[k-q]<<shift)&mask)
                if before!=after:
                    entries+=1
                    if (entries+slots+10)*unit>memory:return fallback()
                    changes[k]=before;layers[k]=after
            if changes:trace.append((i,q,shift,changes))
            if any(x.bit_length()==cap+1 for x in layers):break
        if any(x.bit_length()==cap+1 for x in layers):break
    k=max(range(slots+1),key=lambda k:layers[k].bit_length());v=layers[k].bit_length()-1;a=Counter()
    for i,q,shift,changes in reversed(trace):
        h.checkpoint(end)
        if k in changes and not (changes[k]>>v)&1:
            a[i]+=q;k-=q;v-=shift
    if k or v:raise ArithmeticError('cardinality_trace')
    if stats is not None:stats['cardinality_fills']=stats.get('cardinality_fills',0)+1
    return tuple(sorted(a.items()))


def stock_order(cp,js,seed):
    st=cp['stocks'];o=cp['objectives'][0]
    if o=='material_cost':
        keys=(lambda j:(Fraction(st[j]['cost'],st[j]['C']),st[j]['cost'],-st[j]['C'],j),
              lambda j:(st[j]['cost'], -st[j]['C'],j),lambda j:(-st[j]['C'],st[j]['cost'],j))
    elif o=='total_stock_length':
        keys=(lambda j:(st[j]['L'],j),lambda j:(-st[j]['C'],j),lambda j:(st[j]['cost'],st[j]['L'],j))
    elif o=='reusable_remnant' or o=='scrap_length':
        keys=(lambda j:(-st[j]['C'],j),lambda j:(st[j]['L'],j),lambda j:(Fraction(st[j]['cost'],st[j]['C']),j))
    else:
        keys=(lambda j:(-st[j]['C'],j),lambda j:(st[j]['L'],j),lambda j:(Fraction(st[j]['cost'],st[j]['C']),j))
    return sorted(js,key=keys[seed%len(keys)])



def forced_singleton_supply(cp,ids,js):
    """If threshold pieces fit only finite offers, at most one per bar,
    and required quantity equals those offers, all such bars are mandatory.
    Return the widest safe forced set; no inference for other cases.
    """
    if not ids or not js:
        return None
    stocks, parts = cp['stocks'], cp['parts']
    largest = max(stocks[j]['C'] for j in js)
    if largest >= 2 * max(parts[i]['w'] for i in ids):
        return None

    counts = Counter()
    for i in ids:
        counts[parts[i]['w']] += parts[i]['d']
    ordered = sorted(js, key=lambda j: -stocks[j]['C'])
    demand = supply = position = 0
    best = None
    for threshold, quantity in sorted(counts.items(), reverse=True):
        # This offer remains eligible below the threshold, so the one-piece
        # condition cannot become true again.
        if largest >= 2 * threshold:
            break
        demand += quantity
        while position < len(ordered) and stocks[ordered[position]]['C'] >= threshold:
            available = stocks[ordered[position]]['avail']
            if available is None:
                return best
            supply += available
            position += 1
        if position and supply == demand:
            best = threshold, frozenset(ordered[:position])
    return best

def construct(cp,ids,js,seed,end,stats):
    """Different stock orders and batch sizes; no expansion by demand quantity.
    Large parts are anchored before exhausting their last compatible offer.
    All stock quotas are hard constraints; failure is not infeasibility.
    """
    w=[p['w'] for p in cp['parts']];R=[0]*len(w)
    for i in ids:R[i]=cp['parts'][i]['d']
    total=sum(R);initial=R.copy();active=list(ids);rows=Counter();rng=Random(seed)
    order_variant = seed % 4
    if order_variant == 0:
        active.sort(key=lambda i: (-w[i], i))
    maxp=cp['constraints'].get('max_pieces_per_pattern',total);asc=sorted((w[i],i) for i in ids)
    ordered=stock_order(cp,js,seed);remaining=[s['avail'] for s in cp['stocks']]
    forced=forced_singleton_supply(cp,ids,js)
    if forced is not None:
        threshold,required=forced
        ordered=sorted(required,key=lambda j:((-1 if seed%2==0 else 1)*cp['stocks'][j]['C'],j))+[j for j in ordered if j not in required]
        stats['forced_supply_attempts']=stats.get('forced_supply_attempts',0)+1
    # Later offers have not yet been consumed by this construction.
    later_capacities = [0] * len(ordered)
    largest_later = 0
    for pos in range(len(ordered) - 1, -1, -1):
        later_capacities[pos] = largest_later
        j = ordered[pos]
        if remaining[j] != 0:
            largest_later = max(largest_later, cp['stocks'][j]['C'])
    for j,later in zip(ordered,later_capacities):
        C=cp['stocks'][j]['C']
        while total and remaining[j]!=0:
            h.checkpoint(end);order=[i for i in active if w[i]<=C]
            if not order:break
            if order_variant == 1:
                order.sort(key=lambda i: (-R[i], -w[i], i))
            elif order_variant == 2:
                rng.shuffle(order)
            elif order_variant == 3:
                order.sort(key=lambda i: (-Fraction(R[i], initial[i]), i))
            anchor=next((i for i in order if forced is not None and j in forced[1] and w[i]>=forced[0]),None)
            if forced is not None and j in forced[1] and anchor is None:break
            if anchor is None:anchor=next((i for i in order if later and w[i]>later),None)
            if anchor is not None:
                R[anchor]-=1
                try:tail=bounded_fill(w,R,C-w[anchor],maxp-1,order,end,stats=stats,ascending=asc)
                finally:R[anchor]+=1
                merged=Counter(dict(tail));merged[anchor]+=1;a=tuple(sorted(merged.items()))
            else:
                a=bounded_fill(w,R,C,maxp,order,end,stats=stats,ascending=asc)
            if not a:break
            q=min(R[i]//c for i,c in a)
            if remaining[j] is not None:q=min(q,remaining[j])
            if seed%5 in (3,4) and total>=400:q=max(1,q//(2 if seed%5==3 else 4))
            for i,c in a:R[i]-=c*q;total-=c*q
            if remaining[j] is not None:remaining[j]-=q
            if any(not R[i] for i,_ in a):active=[i for i in active if R[i]]
            rows[j,a]+=q;stats['pattern_decisions']=stats.get('pattern_decisions',0)+1
            if len(rows)>guard.MAX_ROWS or len(rows)*len(w)>guard.MAX_DENSE_CELLS:raise mult.SearchStop('publication_admission')
    return rows if not total else None


def search(cp,end,best=None, *, verify_candidate=None, prioritize_unit_cost=False):
    key=None if best is None else objective_key(cp['objectives'],best.values);stats={};reason='search_time_limit';g=h.groups(cp)
    if any(not js for _,js in g):return best,{'stop_reason':'no_compatible_stock_offer'}
    seed=0;stale=0
    try:
        while time.monotonic()<end:
            rows=Counter();ok=True
            trial_seed = seed ^ 1 if prioritize_unit_cost and seed < 2 else seed
            for ids,js in g:
                a=construct(cp,ids,js,trial_seed,end,stats)
                if a is None:ok=False;break
                rows.update(a)
            seed+=1;stats['attempts']=seed
            if ok:
                candidate_key=objective_key(cp['objectives'],h._metrics(cp,rows))
                if key is None or candidate_key<key:
                    plan=h._dense(rows,len(cp['parts']),end)
                    checked=(verify_candidate(plan,end) if verify_candidate is not None else guard.check(cp,plan,end,publication=True))
                    if checked is not None and (key is None or objective_key(cp['objectives'],checked.values)<key):
                        best=checked;key=objective_key(cp['objectives'],checked.values);stale=0
                        stats['improvements']=stats.get('improvements',0)+1;continue
            stale+=1
            if best is not None and stale>=24:reason='restart_stagnation';break
    except (mult.SearchStop,guard.PlanStop,MemoryError) as exc:reason='search_memory_error' if isinstance(exc,MemoryError) else str(exc)
    return best,{**stats,'stop_reason':reason}


def reassign(cp,best,end):
    """Optimize stock assignment of FIXED pattern contents, without per-bar expansion.

    For a pattern of n pieces, a synthetic single piece of length sum(l)+
    (n-1)*k has exactly the same physical fit and remnant for every stock.
    Scrap differs by the constant (n-1)*k, summed over all fixed repetitions.
    Therefore the existing exact integer transportation solver is valid for
    additive prefix objectives. Distinct support is NOT additive and never
    certified by this operation. Full original-plan guard decides acceptance.
    """
    from . import exact_allocation as allocation
    if best is None:return best,{'reassignment':'no_incumbent'}
    objs=cp['objectives'];prefix=objs[:objs.index('distinct_patterns')] if 'distinct_patterns' in objs else objs
    if not prefix:return best,{'reassignment':'nonadditive_primary'}
    n=len(cp['parts']);stock=cp['stocks'];k=cp['rules']['k'];rows=Counter()
    for j,a,q in best.plan:
        h.checkpoint(end);rows[tuple((i,c) for i,c in enumerate(a) if c)]+=q
    # Admit using actual projected storage, not physical count or universe.
    if len(rows)*len(stock)>allocation.MAX_EDGES or len(rows)**2>allocation.MAX_OUTPUT_CELLS:
        return best,{'reassignment':'transport_resource_admission'}
    signatures=list(rows);parts=[];eligible=[]
    for idx,a in enumerate(signatures):
        h.checkpoint(end);load=sum(cp['parts'][i]['w']*c for i,c in a);mat=cp['parts'][a[0][0]]['material']
        parts.append({'code':f'P{idx}','material':mat,'l':load-k,'w':load,'d':rows[a]})
        eligible.append([j for j,s in enumerate(stock) if s['avail']!=0 and s['material']==mat and s['C']>=load])
    sub={**cp,'parts':parts,'objectives':prefix,'constraints':{'max_pieces_per_pattern':1}}
    out=allocation.solve(sub,eligible,end)
    if not out.get('plan'):return best,{'reassignment':out.get('stop_reason','no_candidate')}
    result=Counter()
    for j,a,q in out['plan']:
        h.checkpoint(end)
        for i,c in enumerate(a):
            if c:result[j,signatures[i]]+=c*q
    candidate=guard.check(cp,h._dense(result,n,end),end,publication=True)
    if candidate is not None and objective_key(objs,candidate.values)<objective_key(objs,best.values):
        return candidate,{'reassignment':'improved','conditional_transport_complete':out.get('search_complete',False)}
    return best,{'reassignment':'no_improvement'}


def max_remnant_candidate(cp,end):
    """Exact primary upper-bound construction in the unlimited-longest domain.
    Splitting a bar into singleton patterns can only increase reusable remnant
    with unlimited compatible longest stock. Never applies to other primaries.
    All widths are exact integers; each part type is assigned in batches.
    """
    if cp['objectives'][0]!='reusable_remnant' or not cp['rules']['rmin']:return None
    rows=Counter();st=cp['stocks'];parts=cp['parts'];k=cp['rules']['k'];rmin=cp['rules']['rmin']
    for ids,js in h.groups(cp):
        h.checkpoint(end)
        if not js:return None
        C=max(st[j]['C'] for j in js);longest=[j for j in js if st[j]['C']==C]
        unlimited=[j for j in longest if st[j]['avail'] is None]
        if not unlimited or any(C-parts[i]['w']-k<rmin for i in ids):return None
        tail=cp['objectives'][1:];cost_first='material_cost' in tail and ('distinct_patterns' not in tail or tail.index('material_cost')<tail.index('distinct_patterns'))
        if cost_first:
            order=sorted(longest,key=lambda j:(st[j]['cost'],st[j]['avail'] is not None,j))
        else:order=[min(unlimited,key=lambda j:(st[j]['cost'],j))]
        av={j:st[j]['avail'] for j in order};pos=0
        for i in ids:
            need=parts[i]['d']
            while need:
                h.checkpoint(end);j=order[pos];q=need if av[j] is None else min(need,av[j]);need-=q
                if q:rows[j,((i,1),)]+=q
                if av[j] is not None:
                    av[j]-=q
                    if not av[j]:pos+=1
    return guard.check(cp,h._dense(rows,len(parts),end),end,publication=True)


def compress_support(cp,best,end):
    """Conditional local support reduction, not global support optimality.
    If A+B=2C for same stock, transfer q repetitions from each to 2q of C.
    Keep ALL five additive values exactly equal; reduce only pattern support.
    No material, capacity or quantity can change. Every accepted candidate
    is independently checked on the original model. Time-bounded pair scan.
    """
    if best is None:return best,{'support_moves':0}
    rows=Counter()
    for j,a,q in best.plan:rows[j,tuple((i,c) for i,c in enumerate(a) if c)]+=q
    old=best;accepted=0;examined=0
    try:
        while time.monotonic()<end:
            moved=False;keys=sorted(rows)
            for x,(j,a) in enumerate(keys):
                h.checkpoint(end)
                if moved:break
                for y in range(x+1,len(keys)):
                    h.checkpoint(end);k,b=keys[y]
                    if k!=j:break
                    qa,qb=rows[j,a],rows[j,b]
                    # If repeats differ and average is not already present,
                    # support cannot shrink. Build only sparse vectors.
                    c=Counter(dict(a));c.update(dict(b));examined+=1
                    if any(v%2 for v in c.values()):continue
                    avg=tuple(sorted((idx,v//2) for idx,v in c.items()));sig=(j,avg)
                    if qa!=qb and sig not in rows:continue
                    q=min(qa,qb);proposal=rows.copy();proposal[j,a]-=q;proposal[j,b]-=q;proposal[sig]+=2*q
                    if not proposal[j,a]:del proposal[j,a]
                    if not proposal[j,b]:del proposal[j,b]
                    if len(proposal)>=len(rows):continue
                    metrics=h._metrics(cp,proposal)
                    if any(metrics[o]!=old.values[o] for o in metrics if o!='distinct_patterns'):continue
                    candidate=guard.check(cp,h._dense(proposal,len(cp['parts']),end),end,publication=True)
                    if candidate is None or any(candidate.values[o]!=old.values[o] for o in metrics if o!='distinct_patterns') or candidate.values['distinct_patterns']>=old.values['distinct_patterns']:continue
                    old=candidate;rows=proposal;accepted+=1;moved=True;break
            if not moved:break
    except (mult.SearchStop,guard.PlanStop,MemoryError):pass
    return old,{'support_moves':accepted,'pairs_examined':examined,'global_support_proof':False}
