"""Exact full-fill subproblem: lazy sparse hypergraph, forced integer repeats,
small-component rational elimination. Research only; failure is not proof of
infeasibility of the original cutting-stock problem.
"""
from collections import Counter, deque
from fractions import Fraction
import time
from . import exact_wide as wide, exact_multiplicity as mult, physical
from .canonical import objective_key

ENGINE_VERSION='lo-exact-fill-core/0.1.0-research'
MAX_EDGES=50000
MAX_COMPONENT=32


def eligible(cp):
    j=wide._domain(cp)
    if j is None:return False
    w=[p['w'] for p in cp['parts']];C=cp['stocks'][j]['C']
    # All full bars contain at most three pieces in this domain. Keep original
    # codes distinct; duplicate-width cases stay with existing grouping.
    return (len(w)==len(set(w)) and (cp['constraints'].get('max_pieces_per_pattern',10**18)<=3 or 4*min(w)>C)
            and sum(p['w']*p['d'] for p in cp['parts'])%C==0)


def _edges(w,R,C,maxp,deadline):
    idx=sorted(range(len(w)),key=w.__getitem__); by={w[i]:i for i in idx};pos={i:k for k,i in enumerate(idx)}
    out=[]
    def add(indices):
        a=Counter(indices)
        if all(c<=R[i] for i,c in a.items()):
            out.append(tuple(sorted(a.items())))
            if len(out)>MAX_EDGES:raise mult.SearchStop('full_fill_edge_limit')
    for p,i in enumerate(idx):
        wide._check(deadline)
        if w[i]==C:add((i,))
        if maxp>=2:
            j=by.get(C-w[i])
            if j is not None and pos[j]>=p:add((i,j))
        if maxp>=3:
            for z in range(p,len(idx)):
                if z%128==0:wide._check(deadline)
                j=idx[z]
                if w[i]+2*w[j]>C:break
                k=by.get(C-w[i]-w[j])
                if k is not None and pos[k]>=z:add((i,j,k))
    return out


def _unique_linear(vertices,ids,edges,R,deadline):
    """Solve a small full-column-rank integer multiplicity system exactly.

    Overdetermined systems checked for consistency; free variables are not
    arbitrarily assigned. No float enters the elimination.
    """
    if len(vertices)>MAX_COMPONENT or len(ids)>MAX_COMPONENT or len(ids)>len(vertices):return None
    n=len(ids);m=len(vertices);col={e:k for k,e in enumerate(ids)};row={i:k for k,i in enumerate(vertices)}
    A=[[Fraction(0) for _ in range(n)]+[Fraction(R[i])] for i in vertices]
    for e in ids:
        for i,q in edges[e]:A[row[i]][col[e]]=Fraction(q)
    p=0;pivots=[]
    for j in range(n):
        wide._check(deadline)
        k=next((r for r in range(p,m) if A[r][j]),None)
        if k is None:return None
        A[p],A[k]=A[k],A[p];a=A[p][j];A[p]=[v/a for v in A[p]]
        for r in range(m):
            if r!=p and A[r][j]:
                a=A[r][j];A[r]=[x-a*y for x,y in zip(A[r],A[p])]
        pivots.append(p);p+=1
    if any(not any(r[:-1]) and r[-1] for r in A):return None
    x=[A[pivots[j]][-1] for j in range(n)]
    if any(v<0 or v.denominator!=1 for v in x):return None
    result={e:int(v) for e,v in zip(ids,x) if v}
    if any(sum(dict(edges[e]).get(i,0)*q for e,q in result.items())!=R[i] for i in vertices):return None
    return result


def _resolve(edges,R,deadline):
    R=list(R);adj=[set() for _ in R];active=set(range(len(edges)));solution=Counter();forced=0;linear=0
    for e,a in enumerate(edges):
        for i,_ in a:adj[i].add(e)
    queue=deque(i for i,q in enumerate(R) if q and len(adj[i])<=1)
    def remove(e):
        if e not in active:return
        active.remove(e)
        for i,_ in edges[e]:
            adj[i].remove(e)
            if R[i] and len(adj[i])<=1:queue.append(i)
    while queue:
        wide._check(deadline);i=queue.popleft()
        if not R[i]:continue
        if not adj[i]:return None,forced,linear
        if len(adj[i])!=1:continue
        e=next(iter(adj[i]));a=edges[e];coef=dict(a)[i];q,rem=divmod(R[i],coef)
        if rem or not q or any(R[j]<q*c for j,c in a):return None,forced,linear
        solution[e]+=q;forced+=1
        for j,c in a:R[j]-=q*c
        remove(e)
        for j,_ in a:
            for other in tuple(adj[j]):
                if any(R[k]<c for k,c in edges[other]):remove(other)
    # Independent connected components of the remaining equations. A component
    # with a unique rational solution needs no combinatorial branching.
    seen=set()
    for i,q in enumerate(R):
        if not q or i in seen:continue
        wide._check(deadline);vertices={i};ids=set();todo=[i]
        while todo:
            j=todo.pop()
            for e in adj[j]-ids:
                ids.add(e)
                for k,_ in edges[e]:
                    if k not in vertices:vertices.add(k);todo.append(k)
                if len(vertices)>MAX_COMPONENT or len(ids)>MAX_COMPONENT:return None,forced,linear
        seen.update(vertices)
        result=_unique_linear(sorted(vertices),sorted(ids),edges,R,deadline)
        if result is None:return None,forced,linear
        solution.update(result);linear+=1
    # Verify complete demand from the original equations outside this routine.
    return solution,forced,linear


def solve(cp,time_limit):
    started=time.monotonic();deadline=started+max(0,time_limit);stats={};reason=None
    def out(status,plan=None):
        r={'engine':ENGINE_VERSION,'status':status,'search_complete':False,'levels_proven':0,'duration_s':time.monotonic()-started,'stop_reason':reason,**stats}
        if plan is not None:r['plan']=plan
        return r
    if not eligible(cp):return out('incompatible')
    try:
        j=wide._domain(cp);s=cp['stocks'][j];w=[p['w'] for p in cp['parts']];R=[p['d'] for p in cp['parts']];C=s['C'];m=cp['constraints'].get('max_pieces_per_pattern',3)
        floor=sum(a*q for a,q in zip(w,R))//C
        if s['avail'] is not None and floor>s['avail']:reason='stock_floor_exceeds_supply';return out('unknown')
        edges=_edges(w,R,C,min(3,m),deadline);stats['full_fill_edges']=len(edges)
        solution,forced,linear=_resolve(edges,R,deadline);stats.update(forced_patterns=forced,linear_components=linear)
        if solution is None:reason='full_fill_unresolved';return out('unknown')
        rows=Counter({edges[e]:q for e,q in solution.items()});plan=wide._dense(rows,len(w),j,deadline)
        valid=mult._verify_raw(cp,plan,deadline)
        if valid is None or sum(q for _,_,q in valid)!=floor:raise mult.SearchStop('full_fill_validation_mismatch')
        stats['volume_floor_reached']=True
        # Exact equality proves count, not a distinct-pattern or remnant goal.
        stats['stock_count_floor']=floor
        return out('feasible',valid)
    except (mult.SearchStop,MemoryError) as exc:
        reason=str(exc) or 'search_memory_error';return out('unknown')
