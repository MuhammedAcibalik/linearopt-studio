"""015I opt-in router. Preserve H stock-count route; add alternate primal path.
No product proof authority, process isolation remains caller responsibility.
"""
import time
from math import isfinite
from . import exact_adaptive_runtime as previous, exact_resilient as new, exact_plan_guard as guard, exact_runtime as old, exact_streaming as streaming
from .canonical import objective_key

ENGINE_VERSION='lo-exact-resilient-runtime/0.1.0-research'
SHORT_COST_BUDGET_S = .15


def route(cp):
    if not cp['parts'] or streaming.eligible(cp):return False
    if cp['objectives'][0]=='stock_count':return False
    if cp['objectives'][0] not in ('material_cost','total_stock_length','scrap_length','reusable_remnant'):return False
    # Keep exact singleton and grouped established domains; they are better
    # served by the existing portfolio. This is routing, not admission failure.
    for ids,js in new.h.groups(cp):
        if not js:return False
    if 'distinct_patterns' not in cp['objectives']:
        g=new.h.groups(cp);maxp=cp['constraints'].get('max_pieces_per_pattern')
        if all(maxp==1 or 2*min(cp['parts'][i]['w'] for i in ids)>max(cp['stocks'][j]['C'] for j in js) for ids,js in g):return False
        if all(len({cp['parts'][i]['w'] for i in ids})<=new.mult.MAX_PARTS for ids,js in g):return False
    return True


def solve(cp,time_limit,incumbent=None):
    start=time.monotonic()
    if type(time_limit) not in (int,float) or not isfinite(time_limit) or not 0<=time_limit<=old.MAX_BUDGET_S:raise ValueError('invalid_solver_budget')
    end=start+time_limit
    try:local=old.snapshot(cp)
    except (old.AdmissionError,MemoryError):return {'engine':ENGINE_VERSION,'status':'unknown','levels_proven':0,'search_complete':False,'stop_reason':'invalid_or_unavailable_snapshot'}
    if not route(local):
        now=time.monotonic()
        return previous._solve_snapshot(local,now,end,max(0,end-now),incumbent)
    best=None;metrics={};reason='search_time_limit';search_end=end-min(.25,time_limit*.1)
    # Start with the batched unit-cost construction when only a fraction of a
    # second remains and there is no incumbent to improve.
    short_cost_start = (
        incumbent is None
        and local['objectives'][0] == 'material_cost'
        and len(local['stocks']) > 1
        and time_limit <= SHORT_COST_BUDGET_S
    )
    try:
        if incumbent is not None:
            try:best=guard.check(local,incumbent,search_end,publication=True)
            except guard.PlanStop:pass
        if not short_cost_start and time.monotonic()<search_end:
            b=previous.solve(local,min(.25,max(0,(search_end-time.monotonic())*.1)),None if best is None else best.plan)
            metrics['previous_stop']=b.get('stop_reason')
            if b.get('plan') is not None:
                checked=guard.check(local,b['plan'],search_end,publication=True)
                if checked is not None and (best is None or objective_key(local['objectives'],checked.values)<objective_key(local['objectives'],best.values)):best=checked
        if time.monotonic()<search_end and local['objectives'][0]=='reusable_remnant':
            candidate=new.max_remnant_candidate(local,search_end)
            if candidate is not None and (best is None or objective_key(local['objectives'],candidate.values)<objective_key(local['objectives'],best.values)):
                best=candidate;metrics['remnant_extremal_candidate']=True
        unique_extremal=metrics.get('remnant_extremal_candidate') and all(sum(local['stocks'][j]['C']==max(local['stocks'][k]['C'] for k in js) for j in js)==1 for ids,js in new.h.groups(local))
        if unique_extremal:
            # In this domain maximum remnant forces unique singleton stock
            # assignment; no additional heuristic search can improve it.
            reason='unique_remnant_face'
        if not unique_extremal and time.monotonic()<search_end:
            best,metrics['resilient']=new.search(
                local, search_end-min(.5,time_limit*.1), best,
                prioritize_unit_cost=short_cost_start,
            )
            reason=metrics['resilient']['stop_reason']
        if not unique_extremal and best is not None and time.monotonic()<search_end:
            best,metrics['reassignment']=new.reassign(local,best,search_end)
        if not unique_extremal and best is not None and 'distinct_patterns' in local['objectives'] and time.monotonic()<search_end:
            best,metrics['support']=new.compress_support(local,best,search_end)
        if best is None and time.monotonic()<search_end:
            b=previous.solve(local,max(0,search_end-time.monotonic()))
            if b.get('plan') is not None:best=guard.check(local,b['plan'],end,publication=True)
    except (new.mult.SearchStop,guard.PlanStop,MemoryError,ValueError,TypeError,KeyError,IndexError,ArithmeticError) as exc:reason='search_memory_error' if isinstance(exc,MemoryError) else 'runtime_candidate_stopped'
    out={'engine':ENGINE_VERSION,'status':'feasible' if best is not None else 'unknown','levels_proven':0,'search_complete':False,'canonical_hash':local['hash'],'stop_reason':reason,'duration_s':time.monotonic()-start,'research_metrics':metrics}
    if best is not None:
        guard.record_final(local,best)
        out['plan']=best.plan
    return out
