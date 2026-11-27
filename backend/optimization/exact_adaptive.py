"""TASK 015H: high-dimensional, multiplicity-preserving primal optimization.

A bounded subset-sum lattice replaces exhaustive pattern enumeration in this
route. Exact maximum load for the admitted local DP, NOT exact global packing.
No dependency on an external solver, no fixed number of eligible part types.
Scratch memory is metered; if the lattice is too large, use safe greedy fill.
"""
from collections import Counter
from bisect import bisect_right
from math import gcd
from random import Random
import time

from . import exact_plan_guard as guard, exact_multiplicity as mult
from .canonical import objective_key

ENGINE_VERSION = 'lo-exact-adaptive/0.1.0-research'
# Bound the actual local DP representation, not the size of the pattern universe.
DP_BYTES = 16 * 1024**2
DP_LATTICE_BYTES = 512 * 1024


def checkpoint(end):
    if time.monotonic() >= end:
        raise mult.SearchStop('search_time_limit')


def _greedy(w, demand, capacity, slots, order, end):
    a = []
    for i in order:
        checkpoint(end)
        q = min(demand[i], capacity // w[i], slots)
        if q:
            a.append((i, q)); capacity -= q*w[i]; slots -= q
        if not slots or not capacity:
            break
    return tuple(sorted(a))


def fill(w, demand, capacity, slots, order, end, *, memory=DP_BYTES, stats=None, coarse=False, ascending=None):
    """Return a feasible local pattern. Binary grouping is lossless.

    In the nonbinding cardinality domain and if DP finishes, maximum feasible
    load is attained. Reaching the exact capacity permits early termination.
    Trace budget exhaustion/large lattice/restrictive slots use a safe greedy
    candidate; no infeasibility or global bound is derived from that fallback.
    """
    checkpoint(end)
    ids = [i for i in order if demand[i] and w[i] <= capacity]
    if not ids or slots <= 0:
        return ()
    widths=[w[i] for i in ids]; g=gcd(*widths); cap=capacity//g; smallest=min(widths)
    # For primal construction only: conservative adaptive lattice rounding.
    # Rounding UP the widths and DOWN the capacity can omit patterns but cannot
    # admit an infeasible pattern. The exact physical quantities never change.
    approximate = coarse and cap>8192
    if approximate:
        g=max(g,(capacity+8191)//8192);cap=capacity//g
        if stats is not None:stats['coarse_fills']=stats.get('coarse_fills',0)+1
    # CPython stores 30-bit digits in 4 bytes on the qualified platform.
    # Conservative allowance for the mask, live bigint temporaries and trace.
    unit = 256 + (cap+1)//4
    def fallback():
        if stats is not None: stats['greedy_fills'] = stats.get('greedy_fills',0)+1
        return _greedy(w,demand,capacity,slots,ids,end)
    if unit > DP_LATTICE_BYTES or 8*unit > memory or (
            slots < capacity // smallest and slots < sum(demand[i] for i in ids)):
        return fallback()
    top=cap+1; mask=(1<<top)-1; bits=1;trace=[];full=False
    for i in ids:
        checkpoint(end)
        width=(w[i]+g-1)//g; left=min(demand[i],cap//width); b=1
        while left:
            checkpoint(end)
            q=min(left,b);left-=q;b*=2;shift=q*width
            nxt=bits | ((bits << shift) & mask)
            if nxt!=bits:
                if (len(trace)+9)*unit > memory:
                    return fallback()
                trace.append((i,q,shift,bits));bits=nxt
                if bits.bit_length()==top:full=True;break
        if full:break
    v=bits.bit_length()-1; a={}
    for i,q,shift,prev in reversed(trace):
        checkpoint(end)
        if (prev >> v)&1:
            continue
        a[i]=a.get(i,0)+q;v-=shift
    if v != 0:
        raise ArithmeticError('subset_sum_trace')
    if approximate:
        free=capacity-sum(w[i]*q for i,q in a.items());remaining_slots=slots-sum(a.values())
        for i in (ids if free>=smallest and remaining_slots else ()):
            checkpoint(end);q=min(demand[i]-a.get(i,0),free//w[i],remaining_slots)
            if q:a[i]=a.get(i,0)+q;free-=q*w[i];remaining_slots-=q
            if not free or not remaining_slots:break
        # Safe one-piece exchanges use the original 0.01 mm units. They
        # improve the coarse proposal without changing piece cardinality.
        if free:
            ascending=ascending if ascending is not None else sorted((w[i],i) for i in ids)
            for _ in range(4):
                checkpoint(end);move=None;gain=0
                for i,q in list(a.items()):
                    if not q:continue
                    pos=bisect_right(ascending,(w[i]+free,len(w)))-1
                    while pos>=0 and ascending[pos][0]>w[i]+gain:
                        width,j=ascending[pos]
                        if demand[j]>a.get(j,0):move=(i,j);gain=width-w[i];break
                        pos-=1
                    if gain==free:break
                if not move:break
                i,j=move;a[i]-=1;a[j]=a.get(j,0)+1;free-=gain
                if not free:break
    if stats is not None: stats['dp_fills']=stats.get('dp_fills',0)+1
    return tuple(sorted((i,q) for i,q in a.items() if q))

def groups(cp):
    mats={}
    for i,p in enumerate(cp['parts']): mats.setdefault(p['material'],[[],[]])[0].append(i)
    for j,s in enumerate(cp['stocks']):
        if s['avail']!=0 and s['material'] in mats: mats[s['material']][1].append(j)
    return list(mats.values())


def largest_quota(cp, ids, stocks):
    """Necessary count floor and maximum-capacity stock mix at that count.

    No packing sufficiency claim. max_pieces is a second necessary condition.
    Finite supply is respected; unlimited types need no fictitious global cap.
    """
    demand=sum(cp['parts'][i]['d'] for i in ids)
    volume=sum(cp['parts'][i]['w']*cp['parts'][i]['d'] for i in ids)
    maxp=cp['constraints'].get('max_pieces_per_pattern',demand)
    need_count=(demand+maxp-1)//maxp
    remaining=volume; quota=[0]*len(cp['stocks']); count=0
    for j in sorted(stocks,key=lambda j:(-cp['stocks'][j]['C'],j)):
        s=cp['stocks'][j]
        q=max(0,(remaining+s['C']-1)//s['C'],need_count-count)
        if s['avail'] is not None:q=min(q,s['avail'])
        quota[j]=q; remaining-=q*s['C'];count+=q
        if remaining<=0 and count>=need_count:return quota,volume
    return None,volume


def quota_variant(cp, stocks, largest, volume, rng, end):
    """Try stock exchanges that preserve count and necessary capacity.

    A bounded subset-sum over savings for one receiving stock; no assertion
    that all stock mixes or the shortest feasible mix have been enumerated.
    """
    q=list(largest);st=cp['stocks']; spare=sum(q[j]*st[j]['C'] for j in stocks)-volume
    if spare<=0:return q
    receivers=list(stocks);rng.shuffle(receivers)
    for sink in receivers:
        checkpoint(end)
        room=sum(q) if st[sink]['avail'] is None else st[sink]['avail']-q[sink]
        if room<=0:continue
        donors=[j for j in stocks if q[j] and st[j]['C']>st[sink]['C']]
        rng.shuffle(donors)
        if not donors:continue
        widths=[st[j]['C']-st[sink]['C'] for j in donors];d=[min(q[j],room) for j in donors]
        # Ignore count constraint only for local search, then check receiving
        # stock room before applying. If it fails, try a legal single exchange.
        a=fill(widths,d,spare,sum(d),list(range(len(d))),end)
        if sum(n for _,n in a)>room:
            a=_greedy(widths,d,spare,room,list(range(len(d))),end)
        for k,n in a:
            q[donors[k]]-=n;q[sink]+=n;spare-=n*widths[k]
    return q


def pack(cp, ids, stocks, quota, seed, end, stats):
    """Primal construction with balanced residual demand and batch repetitions.

    Work depends on logical patterns, not one object per physical piece.
    Sparse rows are bounded by the existing *publication* resource contract.
    On exhaustion/expiry, caller retains its previously validated incumbent.
    """
    w=[p['w'] for p in cp['parts']];idset=set(ids);R=[p['d'] if i in idset else 0 for i,p in enumerate(cp['parts'])]
    total=sum(R);initial=R.copy();n=len(ids);rng=Random(seed);rows=Counter();A=list(quota)
    active=list(ids);ascending=sorted((w[i],i) for i in ids)
    order_stocks=sorted(stocks,key=lambda j:(-cp['stocks'][j]['C'],j),reverse=bool(seed%2))
    maxp=cp['constraints'].get('max_pieces_per_pattern',total)
    fine=max(cp['stocks'][j]['C'] for j in stocks)//gcd(*(w[i] for i in ids))>8192
    div=((1,1,2,3,5,10) if fine else (1,2,3,5,7,10))[seed%6]
    for pos,j in enumerate(order_stocks):
        C=cp['stocks'][j]['C']
        later_cap=max((cp['stocks'][k]['C'] for k in order_stocks[pos+1:] if A[k] is None or A[k]>0),default=0)
        while total and (A[j] is None or A[j]>0):
            checkpoint(end)
            order=[i for i in active if w[i]<=C]
            if not order:break
            rng.shuffle(order)
            if seed%3==0:
                bucket=max(1,total//n//8);order.sort(key=lambda i:R[i]//bucket,reverse=True)
            elif seed%3==1:
                order.sort(key=lambda i:R[i]/initial[i]+rng.random()*.3,reverse=True)
            # A part that cannot fit any remaining stock offer must be
            # assigned here. Anchor the largest such type in this candidate.
            # Skip the anchor when this is the final stock: all types are
            # equally constrained and the balanced subset DP is preferable.
            anchor=next((i for i in active if later_cap and w[i]>later_cap and w[i]<=C),None)
            if anchor is not None:
                R[anchor]-=1
                try:tail=fill(w,R,C-w[anchor],maxp-1,order,end,stats=stats,coarse=(seed%6!=5),ascending=ascending)
                finally:R[anchor]+=1
                merged=Counter(dict(tail));merged[anchor]+=1;a=tuple(sorted(merged.items()))
                stats['scarce_anchors']=stats.get('scarce_anchors',0)+1
            else:a=fill(w,R,C,maxp,order,end,stats=stats,coarse=(seed%6!=5),ascending=ascending)
            if not a:break
            reps=min(R[i]//q for i,q in a)
            if A[j] is not None:reps=min(reps,A[j])
            if total>=400:reps=max(1,reps//div)
            for i,q in a:R[i]-=q*reps;total-=q*reps
            if any(R[i]==0 for i,_ in a):active=[i for i in active if R[i]]
            if A[j] is not None:A[j]-=reps
            rows[j,a]+=reps;stats['pattern_decisions']=stats.get('pattern_decisions',0)+1
            if len(rows)>guard.MAX_ROWS or len(rows)*len(w)>guard.MAX_DENSE_CELLS:
                raise mult.SearchStop('publication_admission')
    return rows if not total else None


def _dense(rows,n,end):
    if len(rows)>guard.MAX_ROWS or len(rows)*n>guard.MAX_DENSE_CELLS:
        raise mult.SearchStop('publication_admission')
    plan=[]
    for (j,a),q in sorted(rows.items()):
        checkpoint(end);counts=[0]*n
        for i,c in a:counts[i]=c
        plan.append((j,tuple(counts),q))
    return plan


def _metrics(cp,rows):
    """Cheap proposal ranking only. Every winning plan goes through guard."""
    r=cp['rules'];st=cp['stocks'];w=[p['w'] for p in cp['parts']];l=[p['l'] for p in cp['parts']]
    v=dict.fromkeys(('stock_count','material_cost','total_stock_length','scrap_length','reusable_remnant','distinct_patterns'),0)
    for (j,a),q in rows.items():
        s=st[j];net=sum(l[i]*c for i,c in a);slack=s['C']-sum(w[i]*c for i,c in a)
        rem=max(0,slack-r['k']);rem=rem if r['rmin'] and rem>=r['rmin'] else 0
        v['stock_count']+=q;v['material_cost']+=s['cost']*q;v['total_stock_length']+=s['L']*q
        v['reusable_remnant']+=rem*q;v['scrap_length']+=(s['L']-net-rem)*q;v['distinct_patterns']+=1
    return v


def solve(cp, deadline, incumbent=None, *, verify_candidate=None):
    """Optimize stock-count-first primal plans within a single deadline.

    Candidate construction is deliberately heuristic; no optimality authority.
    Return the best validated incumbent after resource stop or search expiry.
    """
    best=incumbent;key=None;stats={};reason=None
    if best is not None:key=objective_key(cp['objectives'],best.values)
    begin=time.monotonic();n=len(cp['parts']);g=groups(cp)
    # Supply floor is used only to generate candidates; evidence is separate.
    targets=[largest_quota(cp,ids,js) for ids,js in g]
    seed=0;stagnation=0
    if any(not js for _,js in g):return best,{'engine':ENGINE_VERSION,'duration_s':time.monotonic()-begin,'stop_reason':'no_compatible_stock_offer'}
    try:
        while time.monotonic()<deadline:
            rows=Counter();valid=True
            for (ids,js),(largest,volume) in zip(g,targets):
                checkpoint(deadline)
                if not js:valid=False;break
                fine = bool(js) and max(cp['stocks'][j]['C'] for j in js)//gcd(*(cp['parts'][i]['w'] for i in ids))>8192
                if largest is not None and seed%4!=3 and not (seed==0 and fine):
                    quota=quota_variant(cp,js,largest,volume,Random(seed),deadline) if seed%4!=(2 if fine else 1) else largest
                else:quota=[s['avail'] if j in js else 0 for j,s in enumerate(cp['stocks'])]
                candidate=pack(cp,ids,js,quota,seed,deadline,stats)
                if candidate is None:valid=False;break
                rows.update(candidate)
            seed+=1;stats['attempts']=seed
            if valid:
                k=objective_key(cp['objectives'],_metrics(cp,rows))
                if key is None or k<key:
                    plan=_dense(rows,n,deadline)
                    checked=(verify_candidate(plan,deadline) if verify_candidate is not None else guard.check(cp,plan,deadline,publication=True))
                    if checked is not None:
                        actual=objective_key(cp['objectives'],checked.values)
                        if key is None or actual<key:
                            best,key=checked,actual;stats['improvements']=stats.get('improvements',0)+1;stagnation=0
                            stats.setdefault('first_new_verified_s',time.monotonic()-begin);stats['best_verified_s']=time.monotonic()-begin
                            continue
            stagnation+=1
            # Stop futile repeated *heuristic* restarts, not a pattern count
            # ceiling. At least one valid plan is retained. Budget is still
            # available to the caller for other solver strategies.
            if best is not None and stagnation>=24:
                reason='restart_stagnation';break
    except (mult.SearchStop,guard.PlanStop,MemoryError) as exc:
        reason='search_memory_error' if isinstance(exc,MemoryError) else str(exc)
    return best,{'engine':ENGINE_VERSION,'duration_s':time.monotonic()-begin,'stop_reason':reason or 'search_time_limit',**stats}
