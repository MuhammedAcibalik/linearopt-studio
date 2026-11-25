"""TASK 015C unified opt-in research entry point. No production routing."""
import time
from math import isfinite
from . import exact_fill_core as core, exact_wide as wide, exact_multiplicity as mult, physical
from .canonical import objective_key


def solve(cp,time_limit,incumbent=None):
    if not isinstance(time_limit,(int,float)) or not isfinite(time_limit) or time_limit<0:raise ValueError('invalid time_limit')
    start=time.monotonic();end=start+time_limit
    obj=set(cp['objectives'])
    invariant='distinct_patterns' not in obj and (cp['rules']['rmin']==0 or not obj&{'scrap_length','reusable_remnant'})
    # Do not spend an experimental pre-pass on proven 015B special domains
    # or a secondary objective that the volume floor does not determine.
    j=wide._domain(cp)
    widths={p['w'] for p in cp['parts']}
    structural=(j is not None and (len(widths)<=mult.MAX_PARTS or cp['constraints'].get('max_pieces_per_pattern',10**18)<=2 or 3*min(widths)>cp['stocks'][j]['C']))
    if not invariant or structural or not core.eligible(cp):return wide.solve(cp,max(0,end-time.monotonic()),incumbent)
    r=core.solve(cp,time_limit*.45)
    # Compare independently of proposal order. Preserve caller incumbent.
    # Core validates its own candidate before returning, so preserve it even
    # if the outer budget expires before a second pass. Publication remains
    # the independent verifier's responsibility.
    best=r.get('plan');key=None if best is None else objective_key(cp['objectives'],physical.objective_values(cp,best))
    try:
        for plan in (incumbent,):
            if plan is None:continue
            valid=mult._verify_raw(cp,plan,end)
            if valid is None:continue
            v=objective_key(cp['objectives'],physical.objective_values(cp,valid))
            if key is None or v<key:best,key=valid,v
        # For one stock, count fixes cost and length; if remnants disabled,
        # count also fixes scrap and reusable remnant is identically zero.
        if r.get('volume_floor_reached') and invariant and best is not None:
            return {**r,'plan':best,'duration_s':time.monotonic()-start,'all_objectives_implied_by_count':True}
        if time.monotonic()<end:
            candidate=wide.solve(cp,max(0,end-time.monotonic()),best)
            if candidate.get('plan') is not None:
                v=objective_key(cp['objectives'],physical.objective_values(cp,candidate['plan']))
                if key is None or v<=key:
                    return {**candidate,'full_fill_attempt':{k:v for k,v in r.items() if k!='plan'},'duration_s':time.monotonic()-start}
    except (mult.SearchStop,MemoryError):pass
    result={**r,'status':'feasible' if best is not None else 'unknown','search_complete':False,'levels_proven':0,'duration_s':time.monotonic()-start}
    result.pop('plan',None)
    if best is not None:result['plan']=best
    return result
