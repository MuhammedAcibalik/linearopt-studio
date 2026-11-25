"""TASK 015F opt-in runtime: a materialization threshold is not a terminal stop.
Preserve 015E's validated plan, use remaining original deadline only.
Never grants independent proof or changes production routing.
"""
import time
from math import isfinite
from . import exact_runtime as old, exact_plan_guard as guard, exact_streaming as master, exact_lazy_search as lazy
from .canonical import objective_key


def solve(cp,time_limit,incumbent=None):
    start=time.monotonic()
    if type(time_limit) not in (int,float) or not isfinite(time_limit) or not 0<=time_limit<=old.MAX_BUDGET_S:raise ValueError('invalid_solver_budget')
    end=start+time_limit
    # Validate before exposing the new kernel to any data. Use the old facade
    # unchanged on ordinary jobs. Its already validated output is a fallback.
    base=old.solve(cp,max(0,end-time.monotonic()),incumbent)
    trigger=base.get('stop_reason')=='pattern_universe_limit' or (base.get('plan') is None and base.get('solver_reported_status') in ('incompatible','unknown'))
    if not trigger or base.get('canonical_hash') is None:return base
    if time.monotonic()>=end:
        return {**base,'stop_reason':'search_time_limit','fallback_trigger':base.get('stop_reason') or 'no_candidate'}
    best=base.get('plan');key=None;attempts=[];reason='search_time_limit';evidence={}
    try:
        local=old.snapshot(cp)
        if best is not None:
            checked=guard.check(local,best,end,publication=True)
            if checked is None:return base
            key=objective_key(local['objectives'],checked.values);best=checked.plan
        def retain(r):
            nonlocal best,key,reason
            reason=r.get('stop_reason');attempts.append({k:r[k] for k in ('engine','status','stop_reason','duration_s','nodes','max_search_depth','master_iterations','pricing_nodes','conditional_iterations','conditional_pricing_nodes','lp_value') if k in r})
            if r.get('plan') is not None:
                v=guard.check(local,r['plan'],end,publication=True)
                if v is not None:
                    candidate=objective_key(local['objectives'],v.values)
                    if key is None or candidate<key:best,key=v.plan,candidate
            for k in ('count_witness','conditional_witness'):
                if k in r:evidence[k]=r[k]
        left=end-time.monotonic();reserve=min(.25,time_limit*.10)
        if left>reserve and master.eligible(local):
            retain(master.solve(local,left-reserve,best))
        # If the implicit path reached any feasible plan, do not consume the
        # whole original budget on an unqualified extra exact search. If the
        # path is incompatible or incomplete without a plan, continue lazy.
        left=end-time.monotonic()-reserve
        if left>0 and (not attempts or best is None or attempts[-1]['status']=='unknown'):retain(lazy.solve(local,left,best))
    except (old.AdmissionError,guard.PlanStop,MemoryError,ValueError,TypeError,KeyError,IndexError,ArithmeticError) as exc:
        reason='search_memory_error' if isinstance(exc,MemoryError) else 'fallback_stopped'
    out={**base,'engine':'lo-exact-universe/0.1.0-research','status':'feasible' if best is not None else 'unknown','levels_proven':0,'search_complete':False,'solver_reported_complete':False,'solver_reported_status':'feasible' if best is not None else 'unknown','stop_reason':reason,'duration_s':time.monotonic()-start,'fallback_trigger':base.get('stop_reason') or 'no_candidate','fallback_attempts':attempts,'research_witnesses':evidence}
    if best is not None:out['plan']=best
    else:out.pop('plan',None)
    return out
