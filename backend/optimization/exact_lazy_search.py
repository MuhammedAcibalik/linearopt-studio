"""Memory-bounded lazy pattern-multiplicity DFS. Research fallback only.
No pre-enumerated universe. Completeness when exhaustion succeeds follows
from canonical (first residual index, stock identity, sparse counts) order.
"""
from fractions import Fraction
from collections import Counter
import time
from . import exact_engine as legacy, exact_multiplicity as mult, exact_plan_guard as guard, physical
from .canonical import objective_key

# State memory accounting only; not a universe or physical-quantity ceiling.
STACK_BYTES=32*1024*1024


def solve(cp,time_limit,incumbent=None):
    start=time.monotonic();end=start+time_limit;parts=cp['parts'];stocks=cp['stocks'];n=len(parts);obj=cp['objectives']
    best=None;key=None;reason=None;complete=False;nodes=0;generated=0;depth=0
    def checkpoint():
        if time.monotonic()>=end:raise mult.SearchStop('search_time_limit')
    def keep(plan):
        nonlocal best,key
        if plan is None:return
        checked=guard.check(cp,plan,end,publication=True)
        if checked is not None:
            k=objective_key(obj,checked.values)
            if key is None or k<key:best,key=checked.plan,k
    path=[];stack=[]
    try:
        keep(incumbent)
        if best is None and time.monotonic()<end:
            keep(legacy.construct(cp,start+time_limit*.20))
        compatible=[tuple(i for i,p in enumerate(parts) if p['material']==s['material'] and p['w']<=s['C']) for s in stocks]
        mats={}
        for i,p in enumerate(parts):mats.setdefault(p['material'],[[],[]])[0].append(i)
        for j,s in enumerate(stocks):
            if s['material'] in mats and s['avail']!=0:mats[s['material']][1].append(j)
        # Conservative state estimate: vectors, tuple refs/ints, cursor trail.
        depth_limit=max(1,min(guard.MAX_ROWS,STACK_BYTES//(4096+192*n+96*len(stocks))))
        def bound(R,A):
            v=dict.fromkeys(obj,0)
            for ids,js in mats.values():
                weight=sum(parts[i]['w']*R[i] for i in ids);pieces=sum(R[i] for i in ids)
                if not pieces:continue
                avail=[j for j in js if A[j] is None or A[j]>0]
                if not avail:return None
                if all(A[j] is not None for j in avail) and sum(stocks[j]['C']*A[j] for j in avail)<weight:return None
                if any(R[i] and not any(parts[i]['w']<=stocks[j]['C'] for j in avail) for i in ids):return None
                if 'stock_count' in v:
                    cap=max(stocks[j]['C'] for j in avail);v['stock_count']+=-(-weight//cap)
                for name,field in [('material_cost','cost'),('total_stock_length','L')]:
                    if name in v:
                        f=min(Fraction(stocks[j][field],stocks[j]['C']) for j in avail)*weight;v[name]+=-(-f.numerator//f.denominator)
                # Every nonempty bar consumes at least one piece. Each bar's
                # remnant <= stock length; the normalized bound is negative.
                if 'reusable_remnant' in v:v['reusable_remnant']-=pieces*max(stocks[j]['L'] for j in avail)
            return tuple(v[o] for o in obj)
        def branches(R,A,prev):
            nonlocal generated
            pivot=next(i for i,r in enumerate(R) if r)
            for j,entries in legacy._patterns_with(cp,pivot,R,A,compatible,end):
                checkpoint();sig=(pivot,j,entries)
                if prev is not None and sig<=prev:continue
                generated+=1;cap=min(R[i]//a for i,a in entries)
                if A[j] is not None:cap=min(cap,A[j])
                a=[0]*n
                for i,x in entries:a[i]=x
                a=tuple(a);coeff=physical.additive_coeffs(cp,j,a)
                for q in range(cap,0,-1):
                    checkpoint();yield sig,j,a,q,tuple(1 if o=='distinct_patterns' else (-coeff[o] if o=='reusable_remnant' else coeff[o])*q for o in obj)
        def options(R,A,prev,acc):
            nonlocal nodes,depth
            checkpoint();nodes+=1;depth=max(depth,len(path))
            if not any(R):
                if key is None or acc<key:keep(list(path))
                return None
            lb=bound(R,A)
            if lb is None or (key is not None and tuple(x+y for x,y in zip(acc,lb))>=key):return None
            if len(path)>=depth_limit:raise mult.SearchStop('search_state_budget')
            return branches(R,A,prev)
        R=tuple(p['d'] for p in parts);A=tuple(s['avail'] for s in stocks);acc=(0,)*len(obj)
        cur=options(R,A,None,acc)
        if cur is not None:stack.append((R,A,acc,cur))
        while stack:
            checkpoint();R,A,acc,cur=stack[-1];choice=next(cur,None)
            if choice is None:
                stack.pop()
                if path:path.pop()
                continue
            sig,j,a,q,coeff=choice;RR=tuple(r-c*q for r,c in zip(R,a));AA=list(A)
            if AA[j] is not None:AA[j]-=q
            AA=tuple(AA);vv=tuple(x+y for x,y in zip(acc,coeff));path.append((j,a,q));child=options(RR,AA,sig,vv)
            if child is None:path.pop()
            else:stack.append((RR,AA,vv,child))
        complete=True
    except (mult.SearchStop,legacy._SearchStop,guard.PlanStop,MemoryError) as exc:reason=str(exc) or 'search_memory_error'
    finally:stack.clear();path.clear()
    out={'engine':'lo-exact-lazy/0.1.0-research','status':'feasible' if best is not None else 'unknown','search_complete':complete,'levels_proven':0,'stop_reason':reason,'nodes':nodes,'patterns_visited':generated,'max_search_depth':depth,'duration_s':time.monotonic()-start}
    if best is not None:out['plan']=best
    return out
