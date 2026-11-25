"""TASK 015C: compressed high-diversity primal search, no external solver.

Single active stock, stock-count-first only. These are primal heuristics,
not exhaustive search. Sparse pattern batches are retained until publication.
"""
from bisect import bisect_left, bisect_right
from collections import Counter
from itertools import combinations_with_replacement
from heapq import nsmallest
from math import isfinite
import time

from . import exact_multiplicity as mult, exact_structural, physical
from .canonical import objective_key
from . import exact_plan_guard as guard

ENGINE_VERSION = 'lo-exact-wide/0.2.0-research'
MAX_ROWS = 20000
MAX_REPAIR_PIECES = 18
MAX_REPAIR_STATES = 4096


def _check(deadline):
    if time.monotonic() >= deadline:
        raise mult.SearchStop('search_time_limit')


def _domain(cp):
    active = [j for j,s in enumerate(cp['stocks']) if s['avail'] != 0]
    if (not cp['parts'] or len(active)!=1 or cp['objectives'][0:1]!=['stock_count']
            or set(cp['objectives'])-mult.SUPPORTED_OBJECTIVES
            or set(cp['constraints'])-mult.SUPPORTED_CONSTRAINTS
            or not 1<=len(cp['parts'])<=2000):
        return None
    j=active[0]; s=cp['stocks'][j]
    if any(p['material']!=s['material'] or not 0<p['w']<=s['C'] or p['d']<=0 for p in cp['parts']):
        return None
    return j


def _sparse(plan):
    out=Counter()
    for _,a,q in plan:
        out[tuple((i,c) for i,c in enumerate(a) if c)]+=q
    return out


def _dense(rows,n,stock,deadline):
    if len(rows)>MAX_ROWS: raise mult.SearchStop('pattern_row_limit')
    from .exact_plan_guard import MAX_DENSE_CELLS
    if len(rows)*n>MAX_DENSE_CELLS: raise mult.SearchStop('dense_cell_limit')
    plan=[]
    for a,q in sorted(rows.items()):
        _check(deadline)
        if q<=0: continue
        counts=[0]*n
        for i,c in a: counts[i]=c
        plan.append((stock,tuple(counts),q))
    return plan


def _add(groups,pattern,slack,slots,q):
    if q:
        groups[pattern,slack,slots]+=q
        if len(groups)>MAX_ROWS: raise mult.SearchStop('pattern_row_limit')


def _best_fit(weights, demand, capacity, maxp, deadline, *, seed=None, order=None):
    """Best-fit on compressed identical partial bars, not individual pieces.

    Each placement consumes a batch of complete equal bars, optionally one
    partial bar. Only the touched pattern multiplicities change. For an item
    type, filling an eligible bar makes it ineligible for further copies of
    that type (unless the demand has already been met).
    """
    groups=Counter(); closed=Counter()
    min_width=min(weights,default=1)
    def add(pattern,slack,slots,q):
        if not q:return
        if slack<min_width or slots<=0:
            closed[pattern]+=q
        else:
            groups[pattern,slack,slots]+=q
        if len(groups)+len(closed)>MAX_ROWS:raise mult.SearchStop('pattern_row_limit')
    for pattern,q in (seed or {}).items():
        add(pattern,capacity-sum(weights[i]*c for i,c in pattern),maxp-sum(c for _,c in pattern),q)
    if order is None: order=sorted(range(len(weights)),key=lambda i:(-weights[i],i))
    for i in order:
        _check(deadline); w=weights[i]; q=demand[i]
        if not q: continue
        eligible=sorted((slack,slots,a) for a,slack,slots in groups if slack>=w and slots>0)
        for slack,slots,a in eligible:
            if not q: break
            _check(deadline)
            old=(a,slack,slots); count=groups.get(old,0)
            if not count: continue
            take=min(slack//w,slots)
            full=min(count,q//take)
            rem=q-full*take
            partial=min(take,rem) if full<count else 0
            if not full and not partial: continue
            del groups[old]
            add(a,slack,slots,count-full-int(bool(partial)))
            if full:
                b=Counter(dict(a)); b[i]+=take
                add(tuple(sorted(b.items())),slack-take*w,slots-take,full)
                q-=full*take
            if partial:
                b=Counter(dict(a)); b[i]+=partial
                add(tuple(sorted(b.items())),slack-partial*w,slots-partial,1)
                q-=partial
        if q:
            take=min(capacity//w,maxp)
            full,rem=divmod(q,take)
            add(((i,take),),capacity-take*w,maxp-take,full)
            if rem: add(((i,rem),),capacity-rem*w,maxp-rem,1)
    for (a,_,_),q in groups.items(): closed[a]+=q
    return closed


def _complements(weights,demand,C,maxp,deadline,*,triple_first=True):
    """Lazy exact-fill pair/triple discovery using sorted width buckets.

    No global pattern universe or physical piece expansion. Positive batches
    consume at least one limiting type (up to 2 remaining copies in triples).
    Complements are only primal candidates, never proof of optimality.
    """
    R=list(demand); rows=Counter(); by_width={}
    for i,w in enumerate(weights): by_width.setdefault(w,[]).append(i)
    widths=sorted(by_width)
    def pick(w,first,second=-1):
        for i in by_width.get(w,()):
            if R[i]>(i==first)+(i==second): return i
        return None
    def pair(i):
        j=pick(C-weights[i],i)
        return None if j is None else Counter((i,j))
    def triple(i):
        target=C-weights[i]
        # Try larger partners first; complementary width is a direct lookup.
        lo=bisect_left(widths,(target+1)//2); hi=bisect_right(widths,target-widths[0])
        for pos in range(hi-1,lo-1,-1):
            _check(deadline)
            w=widths[pos]; v=target-w
            if v not in by_width:continue
            j=pick(w,i)
            if j is None:continue
            k=pick(v,i,j)
            if k is not None:return Counter((i,j,k))
        return None
    for i in sorted(range(len(weights)),key=lambda j:(-weights[j],j)):
        while R[i]:
            _check(deadline)
            p=None
            if triple_first and maxp>=3:p=triple(i)
            if p is None and maxp>=2:p=pair(i)
            if p is None and not triple_first and maxp>=3:p=triple(i)
            if p is None:break
            q=min(R[j]//c for j,c in p.items())
            if q<=0:raise mult.SearchStop('invalid_pattern_multiplicity')
            for j,c in p.items(): R[j]-=q*c
            rows[tuple(sorted(p.items()))]+=q
            if len(rows)>MAX_ROWS:raise mult.SearchStop('pattern_row_limit')
    return rows,R


def _partition_two(weights,counts,C,maxp,deadline):
    """Exact bounded two-bin residual subproblem via subset-sum states.

    Returns one valid split or None. State cap/timeout is not infeasibility.
    Only tiny residual neighborhoods expand pieces, never the original job.
    """
    n=sum(counts.values()); total=sum(weights[i]*q for i,q in counts.items())
    if n>MAX_REPAIR_PIECES or n>2*maxp or total>2*C or n<2:return None
    pieces=[i for i,q in sorted(counts.items()) for _ in range(q)]
    states={(0,0):0}
    for pos,i in enumerate(pieces):
        _check(deadline)
        for (load,k),mask in list(states.items()):
            if k>=maxp or load+weights[i]>C:continue
            key=load+weights[i],k+1
            if key not in states:states[key]=mask|(1<<pos)
            if len(states)>MAX_REPAIR_STATES:return None
    feasible=[(load,k,mask) for (load,k),mask in states.items() if 0<k<n and n-k<=maxp and total-load<=C]
    if not feasible:return None
    _,_,mask=min(feasible,key=lambda v:(abs(total-2*v[0]),v[1],v[2]))
    a=Counter(i for pos,i in enumerate(pieces) if mask>>pos&1);b=counts-a
    return tuple(sorted(a.items())),tuple(sorted(b.items()))


def _repair(rows,weights,C,maxp,deadline,*,max_attempts=1200):
    """Exact small 2->1 / 3->2 exchanges, applied in maximal feasible batches.

    Exhaustiveness is local to a tiny subset-sum, not the whole job. A failed
    exchange does not establish global optimality or even local optimality.
    """
    rows=rows.copy(); attempts=0; moves=0; saved=0
    while attempts<max_attempts:
        _check(deadline)
        active=nsmallest(24,rows,key=lambda a:(sum(weights[i]*q for i,q in a),a))
        if not active:break
        loads={a:sum(weights[i]*q for i,q in a) for a in active}
        chosen=None
        for size in (2,3):
            for selected in combinations_with_replacement(active,size):
                _check(deadline);attempts+=1
                if attempts>max_attempts:break
                if sum(loads[a] for a in selected)>(size-1)*C:continue
                need=Counter(selected)
                if any(rows[a]<q for a,q in need.items()):continue
                counts=Counter()
                for a in selected:counts.update(dict(a))
                if sum(counts.values())>(size-1)*maxp:continue
                if size==2: out=(tuple(sorted(counts.items())),)
                else:out=_partition_two(weights,counts,C,maxp,deadline)
                if out:
                    chosen=need,out;break
            if chosen or attempts>max_attempts:break
        if chosen is None:break
        need,out=chosen; batch=min(rows[a]//q for a,q in need.items())
        for a,q in need.items():
            rows[a]-=batch*q
            if not rows[a]:del rows[a]
        for a in out:rows[a]+=batch
        moves+=1;saved+=batch
    return rows,{'repair_attempts':attempts,'repair_moves':moves,'repair_saved_bars':saved}


def _construct_sparse(weights,demand,capacity,maxp,availability,deadline):
    """Equivalent single-stock longest-first legacy construction in sparse form.

    Requires nonincreasing weights (canonical single-material order). Active
    indices preserve original tie order. Each full batch removes at least one
    residual type unless finite stock is exhausted. No dense rows are created.
    """
    R=list(demand);active=[i for i,q in enumerate(R) if q];rows=Counter()
    smallest=min(weights,default=1)
    while active:
        _check(deadline)
        if availability is not None and availability<=0:return None
        free=capacity;slots=maxp;a=[]
        for i in active:
            if free<smallest or slots<=0:break
            take=min(R[i],free//weights[i],slots)
            if take:
                a.append((i,take));free-=weights[i]*take;slots-=take
        if not a:return None
        reps=min(R[i]//c for i,c in a)
        if availability is not None:
            reps=min(reps,availability);availability-=reps
        if not reps:return None
        for i,c in a:
            R[i]-=c*reps
            if not R[i]:active.pop(bisect_left(active,i))
        rows[tuple(a)]+=reps
        if len(rows)>MAX_ROWS:raise mult.SearchStop('pattern_row_limit')
    return rows


def solve(cp,time_limit,incumbent=None,*,complements=True,repair=True):
    """New opt-in primal path; structural solver used on other domains.

    Does not claim global optimality or infeasibility. Each accepted candidate
    is validated and compared by full lexicographic key. One wall deadline.
    """
    if not isinstance(time_limit,(int,float)) or not isfinite(time_limit) or time_limit<0:raise ValueError('invalid time_limit')
    start=time.monotonic();end=start+time_limit;j=_domain(cp)
    # Preserve all previously qualified special-case structural paths.
    widths={p['w'] for p in cp['parts']}
    structural = (j is not None and (len(widths)<=mult.MAX_PARTS or
                  (cp['constraints'].get('max_pieces_per_pattern',10**18)<=2 or
                   3*min(widths)>cp['stocks'][j]['C'])))
    if j is None or len(cp['parts'])<=mult.MAX_PARTS or structural:
        r=exact_structural.solve_with_fallback(cp,max(0,end-time.monotonic()),incumbent)
        return {**r,'wide_path':False}
    best=None;best_sparse=None;key=None;events=[];reason=None
    # Split stages using one wall deadline. Keep already validated candidates.
    stock=cp['stocks'][j];weights=[p['w'] for p in cp['parts']];demand=[p['d'] for p in cp['parts']]
    C=stock['C'];maxp=cp['constraints'].get('max_pieces_per_pattern',C//min(weights))
    first=None
    def accept(name,rows=None,*,raw=None):
        nonlocal best,best_sparse,key,first
        if rows is not None and stock['avail'] is not None and sum(rows.values())>stock['avail']:return
        try:
            checked=guard.check_sparse(cp,j,rows,end) if rows is not None else guard.check(cp,raw,end)
        except guard.PlanStop as exc:
            raise mult.SearchStop(str(exc)) from None
        if checked is None:
            if name=='incumbent':return
            raise mult.SearchStop('candidate_validation_mismatch')
        k=objective_key(cp['objectives'],checked.values); _check(end)
        if key is None or k<key:
            # Sparse validation is independent; dense conversion is only a
            # representation change. The outer runtime still validates it.
            plan=sorted(_dense(rows,len(weights),j,end)) if rows is not None else checked.plan
            _check(end)
            best,key=plan,k
            best_sparse=rows if rows is not None else None
            elapsed=time.monotonic()-start
            if first is None:first=elapsed
            events.append({'method':name,'key':list(k),'at_s':elapsed,'patterns':len(plan)})
    try:
        if incumbent is not None:accept('incumbent',raw=incumbent)
        # Prioritize a cheap complete plan; each candidate has its own slice.
        for name,stop in [('batch-best-fit',start+time_limit*.36),('exact-complements',start+time_limit*.72)]:
            if name=='exact-complements' and not complements:continue
            try:
                if name=='batch-best-fit': rows=_best_fit(weights,demand,C,maxp,stop)
                else:
                    seed,rest=_complements(weights,demand,C,maxp,stop)
                    rows=_best_fit(weights,rest,C,maxp,stop,seed=seed)
                accept(name,rows)
            except mult.SearchStop as exc:
                reason=str(exc)
        if repair and best is not None:
            try:
                rows,stats=_repair(best_sparse if best_sparse is not None else _sparse(best),weights,C,maxp,start+time_limit*.90)
                accept('exact-residual-repair',rows)
            except mult.SearchStop as exc:reason=str(exc);stats={}
        else:stats={}
        # When no plan has been found or time remains, compare against a
        # constructive baseline, not an additional full time-budget run.
        if time.monotonic()<start+time_limit*.94:
            if all(a>=b for a,b in zip(weights,weights[1:])):
                rows=_construct_sparse(weights,demand,C,maxp,stock['avail'],start+time_limit*.94)
                if rows is not None:accept('legacy-construct',rows)
            else:
                # The original path is retained for noncanonical internal inputs.
                from . import exact_engine
                candidate=exact_engine.construct(cp,start+time_limit*.94)
                if candidate is not None:accept('legacy-construct',raw=candidate)
    except (mult.SearchStop,MemoryError) as exc:reason=str(exc) or 'search_memory_error';stats={}
    out={'engine':ENGINE_VERSION,'status':'feasible' if best is not None else 'unknown','wide_path':True,
         'search_complete':False,'levels_proven':0,'duration_s':time.monotonic()-start,
         'first_feasible_s':first,'improvements':events,'stop_reason':reason,**stats}
    if best is not None:out['plan']=best
    return out
