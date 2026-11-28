"""Integer arc-flow model, research only; native statuses carry no proof.

Build a sparse equality/inequality system independent of a native backend.
Demand, flow conservation and finite stock quotas are explicit rows. Additive
lexicographic objective coefficients are exact integers. No distinct-pattern
objective is modeled by an arc relaxation.
"""
from dataclasses import dataclass
from . import exact_arc_flow as af


@dataclass(frozen=True, slots=True)
class Model:
    columns: tuple
    lower: tuple
    upper: tuple
    costs: dict
    flow_upper: int


def model(cp, graph, checkpoint=lambda:None):
    pieces=sum(p['d'] for p in cp['parts'])
    # Floating-point native solvers need safe total objective magnitudes.
    if pieces*max([1,*[s['L'] for s in cp['stocks']],*[s['cost'] for s in cp['stocks']]])>=2**52:
        raise af.GraphLimit('arc_native_integer_domain')
    n=len(cp['parts'])
    endpoints={node for _,source,sink in graph.endpoints for node in (source,sink)}
    balance={v:i+n for i,v in enumerate(v for v in range(graph.nodes) if v not in endpoints)}
    rows=n+len(balance)
    quota={}
    lower=[p['d'] for p in cp['parts']]+[0]*len(balance)
    upper=list(lower)
    for j,_,_ in graph.endpoints:
        if cp['stocks'][j]['avail'] is not None:
            quota[j]=rows
            rows+=1
            lower.append(0)
            upper.append(min(pieces,cp['stocks'][j]['avail']))
    terminal={sink for _,_,sink in graph.endpoints}
    cols=[]
    costs={o:[] for o in ('stock_count','material_cost','total_stock_length','scrap_length','reusable_remnant')}
    for e,(tail,head,i,q,j,rem) in enumerate(graph.arcs):
        if e%64==0:checkpoint()
        col=[]
        if i>=0 and q:col.append((i,q))
        if tail in balance:col.append((balance[tail],-1))
        if head in balance:col.append((balance[head],1))
        end=head in terminal
        if end and j in quota:col.append((quota[j],1))
        cols.append(tuple(col))
        stock=cp['stocks'][j]
        # Scrap equals bar length - net part length - retained remnant.
        # Negative intermediate coefficients are legitimate.
        costs['stock_count'].append(int(end))
        costs['material_cost'].append(stock['cost'] if end else 0)
        costs['total_stock_length'].append(stock['L'] if end else 0)
        costs['scrap_length'].append(stock['L']-rem if end else -cp['parts'][i]['l']*q)
        costs['reusable_remnant'].append(-rem if end else 0)
    return Model(tuple(cols),tuple(lower),tuple(upper),{o:tuple(c) for o,c in costs.items()},pieces)


def verify_flow(model, flow):
    if len(flow)!=len(model.columns) or any(type(q) is not int or not 0<=q<=model.flow_upper for q in flow):
        raise ValueError('invalid_flow_domain')
    sums=[0]*len(model.lower)
    for col,q in zip(model.columns,flow):
        if q:
            for i,v in col:sums[i]+=v*q
    if any(not lo<=v<=hi for lo,v,hi in zip(model.lower,sums,model.upper)):
        raise ValueError('invalid_flow_constraints')
    return {o:sum(v*q for v,q in zip(c,flow)) for o,c in model.costs.items()}


def solve_research(cp, deadline, *, clock=None):
    """Optional SciPy MIP backend for the admitted compressed graph.

    Native optimality is only an internal search/fixation decision. It is
    never a product guarantee. Stop at distinct_patterns (non-additive),
    retain the latest integer-replayed candidate, and abstain on admission.
    """
    import time
    import numpy as np
    from scipy.optimize import milp, Bounds, LinearConstraint
    from scipy.sparse import coo_matrix
    clock=time.monotonic if clock is None else clock
    result={'status':'unknown','plan':None,'levels_proven':0,'search_complete':False,'native_levels':0}
    def checkpoint():
        if clock()>=deadline:raise af.GraphLimit('arc_deadline')
    try:
        graph=af.build(cp,checkpoint); m=model(cp,graph,checkpoint)
        result.update(nodes=graph.nodes,arcs=len(graph.arcs))
        if not graph.arcs:return result
        rr=[];cc=[];vv=[]
        for j,col in enumerate(m.columns):
            if j%64==0:checkpoint()
            for i,v in col:rr.append(i);cc.append(j);vv.append(v)
        matrix=coo_matrix((vv,(rr,cc)),shape=(len(m.lower),len(m.columns))).tocsc()
        constraints=[LinearConstraint(matrix,m.lower,m.upper)]
        fixed={}
        for o in cp['objectives']:
            if o not in m.costs:break
            checkpoint()
            c=np.array(m.costs[o],dtype=float)
            ans=milp(c,integrality=np.ones(len(c)),bounds=Bounds(0,m.flow_upper),constraints=constraints,
                     options={'time_limit':max(.001,deadline-clock()),'mip_rel_gap':0.0})
            if ans.x is None or any(not np.isfinite(v) or abs(v-round(v))>1e-7 for v in ans.x):break
            flow=[int(round(v)) for v in ans.x]; values=verify_flow(m,flow)
            if any(values[key]!=v for key,v in fixed.items()):break
            plan=af.decompose(cp,graph,flow,checkpoint)
            result.update(status='feasible',plan=plan,normalized_additive_values=values)
            if ans.status!=0:break
            result['native_levels']+=1
            fixed[o]=values[o]
            constraints.append(LinearConstraint(c,values[o],values[o]))
    except (af.GraphLimit,MemoryError,ValueError):pass
    return result
