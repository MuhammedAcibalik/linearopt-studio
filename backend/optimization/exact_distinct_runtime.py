"""Opt-in TASK 015G: fixed-count/length support minimization, research only."""
import time
from math import isfinite
from . import exact_universe, exact_plan_guard as guard, exact_distinct_prefix as support
from .exact_runtime import snapshot, AdmissionError, MAX_BUDGET_S
from .canonical import objective_key


def solve(cp,time_limit,incumbent=None):
    if type(time_limit) not in (int,float) or not isfinite(time_limit) or not 0<=time_limit<=MAX_BUDGET_S:raise ValueError('invalid_solver_budget')
    start=time.monotonic();end=start+time_limit
    base=exact_universe.solve(cp,max(0,end-time.monotonic()),incumbent)
    if not isinstance(cp,dict) or cp.get('objectives')!=['stock_count','total_stock_length','scrap_length','reusable_remnant','distinct_patterns'] or not base.get('plan') or not base.get('research_witnesses') or time.monotonic()>=end:return base
    try:
        local=snapshot(cp);old=guard.check(local,base['plan'],end,publication=True)
        witness=base['research_witnesses'].get('conditional_witness')
        if old is None or witness is None or old.values['distinct_patterns']<=1:return base
        left=end-time.monotonic();reserve=min(.05,left*.1)
        result=support.analyze(local,witness,old.values['stock_count'],old.values['total_stock_length'],old.values['distinct_patterns']-1,end-reserve)
        best=old
        if result.get('plan') is not None:
            checked=guard.check(local,result['plan'],end,publication=True)
            if checked is not None and objective_key(local['objectives'],checked.values)<objective_key(local['objectives'],old.values):best=checked
        evidence={k:v for k,v in result.items() if k!='plan'}
        return {**base,'engine':'lo-exact-distinct/0.1.0-research','plan':best.plan,'duration_s':time.monotonic()-start,'distinct_research':evidence,'levels_proven':0,'search_complete':False}
    except (AdmissionError,guard.PlanStop,MemoryError,ValueError,TypeError,KeyError,IndexError,ArithmeticError):return base
