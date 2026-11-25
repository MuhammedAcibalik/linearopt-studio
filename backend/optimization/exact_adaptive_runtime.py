"""Opt-in 015H runtime. Preserve existing G on its established domain.

High-dimensional stock-count-first multi-stock jobs receive a short guarded
legacy incumbent pass, then bounded implicit primal construction. Product
status and proof authority are unchanged. Caller must enforce process limits.
"""
import time
from math import isfinite
from . import exact_adaptive as adaptive, exact_distinct_runtime as previous
from . import exact_runtime as old, exact_streaming as streaming, exact_plan_guard as guard

ENGINE_VERSION='lo-exact-adaptive-runtime/0.1.0-research'


def route(cp):
    if not cp['parts'] or cp['objectives'][0]!='stock_count' or sum(s['avail']!=0 for s in cp['stocks'])<=1 or streaming.eligible(cp):return False
    # Preserve established exact singleton-allocation domains and lossless
    # small equal-width aggregation rather than spend their budget on a new
    # heuristic. These are method selections, not global input limits.
    if 'distinct_patterns' not in cp['objectives']:
        g=adaptive.groups(cp);maxp=cp['constraints'].get('max_pieces_per_pattern')
        if all(js and (maxp==1 or 2*min(cp['parts'][i]['w'] for i in ids)>max(cp['stocks'][j]['C'] for j in js)) for ids,js in g):return False
        if all(len({cp['parts'][i]['w'] for i in ids})<=adaptive.mult.MAX_PARTS for ids,js in g) and len(cp['parts'])>adaptive.mult.MAX_PARTS:return False
    return True


def solve(cp,time_limit,incumbent=None):
    start=time.monotonic()
    if type(time_limit) not in (int,float) or not isfinite(time_limit) or not 0<=time_limit<=old.MAX_BUDGET_S:
        raise ValueError('invalid_solver_budget')
    end=start+time_limit
    try:local=old.snapshot(cp)
    except (old.AdmissionError,MemoryError):
        return {'engine':ENGINE_VERSION,'status':'unknown','levels_proven':0,'search_complete':False,'stop_reason':'invalid_or_unavailable_snapshot'}
    return _solve_snapshot(local,start,end,time_limit,incumbent)


def _solve_snapshot(local,start,end,time_limit,incumbent):
    """Use a private, already validated snapshot from the enclosing router."""
    if not route(local):return previous.solve(local,max(0,end-time.monotonic()),incumbent)
    best=None;metrics={};reason='search_time_limit'
    # Research reserve for final checking; actual process containment remains
    # in existing Worker. A checked plan is immutable for subsequent proposals.
    reserve=min(.25,time_limit*.1);search_end=end-reserve
    try:
        if incumbent is not None:
            try:best=guard.check(local,incumbent,search_end,publication=True)
            except guard.PlanStop:pass
        if time.monotonic()<search_end:
            base=old.solve(local,min(.25,max(0,(search_end-time.monotonic())*.15)),None if best is None else best.plan)
            metrics['legacy_stop']=base.get('stop_reason')
            if base.get('plan') is not None:
                checked=guard.check(local,base['plan'],search_end,publication=True)
                if checked is not None:
                    from .canonical import objective_key
                    if best is None or objective_key(local['objectives'],checked.values)<objective_key(local['objectives'],best.values):best=checked
        if time.monotonic()<search_end:
            best,metrics['adaptive']=adaptive.solve(local,search_end,best)
            reason=metrics['adaptive']['stop_reason']
        # If the new path cannot find even one valid candidate, allow the old
        # lazy/structural portfolio the remaining budget; do not label infeasible.
        if best is None and time.monotonic()<search_end:
            r=previous.solve(local,max(0,search_end-time.monotonic()))
            if r.get('plan') is not None:best=guard.check(local,r['plan'],end,publication=True)
            metrics['legacy_fallback']=r.get('stop_reason')
    except (guard.PlanStop,MemoryError,ValueError,TypeError,IndexError,KeyError,ArithmeticError) as exc:
        reason='search_memory_error' if isinstance(exc,MemoryError) else 'runtime_candidate_stopped'
    out={'engine':ENGINE_VERSION,'status':'feasible' if best is not None else 'unknown','levels_proven':0,'search_complete':False,'canonical_hash':local['hash'],'stop_reason':reason,'duration_s':time.monotonic()-start,'research_metrics':metrics}
    if best is not None:
        guard.record_final(local,best)
        out['plan']=best.plan
    return out
