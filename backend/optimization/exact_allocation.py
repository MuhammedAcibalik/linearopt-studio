"""Exact lexicographic integer transportation for one-piece-per-bar domains.

Pure Python successive shortest augmenting paths with exact tuple costs. No
external solver, no big-M scalarization. Each augmentation moves a whole
integer quantity. This is an internal research solver, not a proof checker.
"""
from dataclasses import dataclass
from heapq import heappop, heappush
from collections import Counter
import time
from . import exact_multiplicity as mult, physical
from .canonical import objective_key

MAX_EDGES=12000
MAX_OUTPUT_CELLS=4_000_000

@dataclass(slots=True)
class Edge:
    to:int
    rev:int
    cap:int
    cost:tuple


def _check(deadline):
    if time.monotonic()>=deadline:
        raise mult.SearchStop('search_time_limit')


def _add(a,b): return tuple(x+y for x,y in zip(a,b))
def _sub(a,b): return tuple(x-y for x,y in zip(a,b))
def _neg(a): return tuple(-x for x in a)


def _cost(cp,i,j):
    p,s,r=cp['parts'][i],cp['stocks'][j],cp['rules']
    # One-piece physical balance: final separation kerf consumes up to k.
    raw=max(0,s['W']-p['l']-r['k'])
    rem=raw if r['rmin']>0 and raw>=r['rmin'] else 0
    return objective_key(cp['objectives'],{'stock_count':1,'material_cost':s['cost'],
        'total_stock_length':s['L'],'scrap_length':s['L']-p['l']-rem,'reusable_remnant':rem})


def _dense(cp,assignment,deadline):
    n=len(cp['parts'])
    if len(assignment)*n>MAX_OUTPUT_CELLS: raise mult.SearchStop('allocation_output_limit')
    result=[]
    for (j,i),q in sorted(assignment.items()):
        _check(deadline)
        if q:
            a=[0]*n;a[i]=1;result.append((j,tuple(a),q))
    return result


def solve(cp,eligible,deadline,incumbent=None):
    """Called only after singleton geometry and additive objectives are checked."""
    parts,stocks=cp['parts'],cp['stocks']; n,m=len(parts),len(stocks)
    total=sum(p['d'] for p in parts); z=(0,)*len(cp['objectives'])
    result={'method':'lexicographic-allocation','search_complete':False,'augmentations':0,'allocation_edges':sum(map(len,eligible))}
    seed=None
    try:
        # Nested eligibility (one material, capacity threshold): shortest
        # compatible available stock is a feasible greedy allocation whenever
        # a feasible assignment exists. This is ONLY an incumbent, not a cost
        # optimum. Larger pieces first; each move is batched.
        stock_remaining=[total if s['avail'] is None else s['avail'] for s in stocks]
        assignment=Counter()
        for i in sorted(range(n),key=lambda i:(-parts[i]['w'],i)):
            remaining=parts[i]['d']
            for j in sorted(eligible[i],key=lambda j:(stocks[j]['C'],j)):
                _check(deadline)
                q=min(remaining,stock_remaining[j]);remaining-=q;stock_remaining[j]-=q
                if q: assignment[j,i]+=q
                if not remaining:break
            if remaining:
                # Do not derive infeasibility from this heuristic in isolation;
                # flow exhaustion below is the authoritative solver claim.
                assignment=None;break
        if assignment is not None:
            seed=_dense(cp,assignment,deadline)
            seed=mult._verify_raw(cp,seed,deadline)
        if incumbent is not None:
            valid=mult._verify_raw(cp,incumbent,deadline)
            if valid is not None and (seed is None or objective_key(cp['objectives'],physical.objective_values(cp,valid))<objective_key(cp['objectives'],physical.objective_values(cp,seed))): seed=valid
        if result['allocation_edges']>MAX_EDGES: raise mult.SearchStop('allocation_edge_limit')
        # DAG initial shortest paths (source->stock->part->sink). Negative
        # normalized remnant costs are allowed; potentials make reduced costs
        # lexicographically nonnegative before Dijkstra.
        source=0; stock0=1; part0=1+m; sink=1+m+n; N=sink+1
        g=[[] for _ in range(N)]
        def edge(u,v,cap,cost):
            a=Edge(v,len(g[v]),cap,cost);b=Edge(u,len(g[u]),0,_neg(cost))
            g[u].append(a);g[v].append(b);return a
        for j,s in enumerate(stocks): edge(source,stock0+j,min(total,s['avail']) if s['avail'] is not None else total,z)
        pot=[z]*N; refs=[]
        for i,ids in enumerate(eligible):
            _check(deadline)
            p=parts[i]; costs=[]
            for j in ids:
                _check(deadline)
                c=_cost(cp,i,j);costs.append(c)
                a=edge(stock0+j,part0+i,p['d'],c);refs.append((j,i,a))
            pot[part0+i]=min(costs)
            edge(part0+i,sink,p['d'],z)
        pot[sink]=min(pot[part0:sink]);sent=0
        while sent<total:
            _check(deadline)
            d=[None]*N; prev=[None]*N;d[source]=z; heap=[(z,source)]
            while heap:
                _check(deadline)
                du,u=heappop(heap)
                if d[u]!=du:continue
                for k,e in enumerate(g[u]):
                    if not e.cap:continue
                    reduced=_add(e.cost,_sub(pot[u],pot[e.to]))
                    if reduced<z: raise mult.SearchStop('allocation_invalid_potential')
                    nd=_add(du,reduced)
                    if d[e.to] is None or nd<d[e.to]:
                        d[e.to]=nd;prev[e.to]=(u,k);heappush(heap,(nd,e.to))
            if d[sink] is None:
                if seed is not None: raise mult.SearchStop('candidate_validation_mismatch')
                return {**result,'status':'infeasible','search_complete':True}
            # Updating unreachable vertices by max finite distance preserves
            # global nonnegative residual costs (no edge from reachable to
            # unreachable has positive residual capacity).
            high=max(x for x in d if x is not None)
            pot=[_add(p,high if v is None else v) for p,v in zip(pot,d)]
            q=total-sent;v=sink
            while v!=source:
                u,k=prev[v];q=min(q,g[u][k].cap);v=u
            v=sink
            while v!=source:
                u,k=prev[v];e=g[u][k];e.cap-=q;g[v][e.rev].cap+=q;v=u
            sent+=q;result['augmentations']+=1
        # Independently re-evaluate the residual dual feasibility invariant
        # for EVERY remaining arc, not just arcs visited in the last Dijkstra.
        for u,arcs in enumerate(g):
            _check(deadline)
            for e in arcs:
                if e.cap and _add(e.cost,_sub(pot[u],pot[e.to]))<z:
                    raise mult.SearchStop('allocation_invalid_potential')
        assignment={(j,i):g[a.to][a.rev].cap for j,i,a in refs if g[a.to][a.rev].cap}
        plan=_dense(cp,assignment,deadline);valid=mult._verify_raw(cp,plan,deadline)
        if valid is None:raise mult.SearchStop('candidate_validation_mismatch')
        if seed is not None and objective_key(cp['objectives'],physical.objective_values(cp,seed))<objective_key(cp['objectives'],physical.objective_values(cp,valid)):
            raise mult.SearchStop('candidate_validation_mismatch')
        return {**result,'status':'optimal','search_complete':True,'plan':valid}
    except (mult.SearchStop,MemoryError) as exc:
        return {**result,'status':'feasible' if seed is not None else 'unknown',
                'stop_reason':str(exc) or 'search_memory_error',**({'plan':seed} if seed is not None else {})}
