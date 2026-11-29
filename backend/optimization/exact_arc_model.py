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


def solve_research(cp, deadline, *, clock=None, node_limit=af.MAX_NODES, arc_limit=af.MAX_ARCS):
    """Propose an integer-replayed plan using the existing pinned HiGHS runtime."""
    import time

    import highspy
    import numpy as np

    clock = time.monotonic if clock is None else clock
    result = {"status": "unknown", "plan": None, "levels_proven": 0,
              "search_complete": False, "native_levels": 0}

    def checkpoint():
        if clock() >= deadline:
            raise af.GraphLimit("arc_deadline")

    def require_ok(status):
        if status != highspy.HighsStatus.kOk:
            raise af.GraphLimit("arc_native_status")

    try:
        graph = af.build(cp, checkpoint, node_limit=node_limit, arc_limit=arc_limit)
        flow_model = model(cp, graph, checkpoint)
        num_cols = len(flow_model.columns)
        result.update(nodes=graph.nodes, arcs=num_cols)
        if not num_cols:
            return result

        highs = highspy.Highs()
        require_ok(highs.setOptionValue("output_flag", False))
        require_ok(highs.setOptionValue("threads", 1))
        require_ok(highs.setOptionValue("random_seed", 0))
        require_ok(highs.setOptionValue("mip_rel_gap", 0.0))
        require_ok(highs.setOptionValue("mip_abs_gap", 0.0))
        empty_indices = np.empty(0, dtype=np.int32)
        require_ok(highs.addRows(len(flow_model.lower), np.array(flow_model.lower, dtype=np.float64),
                                 np.array(flow_model.upper, dtype=np.float64), 0, empty_indices,
                                 empty_indices, np.empty(0, dtype=np.float64)))

        starts, indices, values = [], [], []
        for i, column in enumerate(flow_model.columns):
            if i % 64 == 0:
                checkpoint()
            starts.append(len(indices))
            for row, value in column:
                indices.append(row)
                values.append(value)
        require_ok(highs.addCols(num_cols, np.zeros(num_cols), np.zeros(num_cols),
                                 np.full(num_cols, flow_model.flow_upper, dtype=np.float64), len(indices),
                                 np.array(starts, dtype=np.int32), np.array(indices, dtype=np.int32),
                                 np.array(values, dtype=np.float64)))
        columns = np.arange(num_cols, dtype=np.int32)
        require_ok(highs.changeColsIntegrality(num_cols, columns,
                                               np.full(num_cols, highspy.HighsVarType.kInteger, dtype=np.uint8)))

        previous = {}
        for objective in cp["objectives"]:
            if objective not in flow_model.costs:
                break
            checkpoint()
            coefficients = np.array(flow_model.costs[objective], dtype=np.float64)
            require_ok(highs.changeColsCost(num_cols, columns, coefficients))
            require_ok(highs.setOptionValue("time_limit", max(0.001, deadline - clock())))
            highs.run()  # A time-limited solve may still have a usable incumbent.
            solution = highs.getSolution()
            if not solution.value_valid or any(not np.isfinite(v) or abs(v-round(v)) > 1e-7
                                                for v in solution.col_value):
                break
            flow = [int(round(v)) for v in solution.col_value]
            exact_values = verify_flow(flow_model, flow)
            if any(exact_values[key] != value for key, value in previous.items()):
                break
            plan = af.decompose(cp, graph, flow, checkpoint)
            result.update(status="feasible", plan=plan, normalized_additive_values=exact_values)
            if highs.getModelStatus() != highspy.HighsModelStatus.kOptimal:
                break
            result["native_levels"] += 1
            value = exact_values[objective]
            previous[objective] = value
            nonzero = np.flatnonzero(coefficients).astype(np.int32)
            require_ok(highs.addRow(value, value, len(nonzero), nonzero, coefficients[nonzero]))
    except (af.GraphLimit, MemoryError, ValueError):
        pass
    return result
