"""K4: bounded exact residual reconstruction on an explicit restricted pool.
Only completed impossible states are memoized. Neither pool exhaustion nor
resource exhaustion proves infeasibility in the original pattern universe.
"""
from collections import Counter,defaultdict
from .exact_k_budget import Stop
from . import physical


def reconstruct(cp, residual, supply, pool, bars, budget, *, length=None):
    n=len(residual);m=len(supply);by_part=defaultdict(list);cols=[];memo=set();nodes=hits=0
    for j,a in sorted(set((j,tuple(a)) for j,a in pool)):
        budget.tick(n+1)
        if not physical.fits(cp,j,a) or any(c>r for c,r in zip(a,residual)):continue
        sparse=tuple((i,c) for i,c in enumerate(a) if c);idx=len(cols);cols.append((j,a,sparse))
        for i,c in sparse:by_part[i].append(idx)
    # Each state represents precisely the remaining quantities, available
    # stock and objective budget. Every branch consumes >=1 physical piece.
    # Bounded residual depth avoids recursion over large multiplicities.
    if bars>64:return None,{'status':'residual_depth_admission','nodes':0,'conflict_hits':0}
    def visit(R,A,K,L):
        nonlocal nodes,hits
        budget.tick(n+m+1);nodes+=1
        if not any(R):return ()
        if K<=0 or (L is not None and L<=0):return None
        state=(R,A,K,L)
        if state in memo:hits+=1;return None
        ids=[i for i,r in enumerate(R) if r];i=min(ids,key=lambda k:len(by_part[k]))
        options=[]
        for idx in by_part[i]:
            budget.tick();j,a,sparse=cols[idx]
            if A[j]==0 or (L is not None and cp['stocks'][j]['L']>L):continue
            hi=min(K,min(R[k]//c for k,c in sparse))
            if A[j] is not None:hi=min(hi,A[j])
            if L is not None:hi=min(hi,L//cp['stocks'][j]['L'])
            if hi:options.append((idx,hi))
        for idx,hi in options:
            j,a,sparse=cols[idx]
            for q in range(hi,0,-1):
                budget.tick();rr=list(R);aa=list(A)
                for k,c in sparse:rr[k]-=q*c
                if aa[j] is not None:aa[j]-=q
                tail=visit(tuple(rr),tuple(aa),K-q,None if L is None else L-q*cp['stocks'][j]['L'])
                if tail is not None:return ((j,a,q),)+tail
        # Memory admission is based on state dimensions; dropping the memo is
        # safe (only causes extra work). Never write a conflict after Stop.
        if len(memo)*(n+m+12)*40<4*1024**2:memo.add(state)
        return None
    try:
        answer=visit(tuple(residual),tuple(supply),bars,length)
        if answer is None:return None,{'status':'restricted_pool_exhausted','nodes':nodes,'conflict_hits':hits,'conflicts':len(memo)}
        rows=Counter()
        for j,a,q in answer:rows[j,a]+=q
        return [(j,a,q) for (j,a),q in sorted(rows.items())],{'status':'candidate','nodes':nodes,'conflict_hits':hits,'conflicts':len(memo)}
    except (Stop,MemoryError,RecursionError):return None,{'status':'resource_stop','nodes':nodes,'conflict_hits':hits,'conflicts':len(memo)}
