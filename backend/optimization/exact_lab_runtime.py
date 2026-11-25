"""015J research-only repair: proportional-demand support floor.
All other goals delegate unchanged to 015I. No product certificate authority.
"""
import time
from math import gcd,isqrt,isfinite
from . import exact_resilient_runtime as previous, exact_runtime as base, exact_plan_guard as guard
from .canonical import objective_key
ENGINE_VERSION='lo-exact-lab/0.1.0-research'

def proportional(cp,end):
    """If distinct is primary, every material needs >=1 stock/count signature.
    For one signature in a material, repeats q must divide every demand;
    pattern counts are forced d_i/q. Enumerate divisors, feasible stock offers,
    and all secondary objectives exactly. Material groups are disjoint.
    No claim when computation is interrupted or one-signature domain fails.
    """
    if not cp['parts'] or cp['objectives'][0]!='distinct_patterns':return None
    groups={}
    for i,p in enumerate(cp['parts']):groups.setdefault(p['material'],[]).append(i)
    r=cp['rules'];k=r['k'];n=len(cp['parts']);rows=[];checks=0
    def stop():
        if time.monotonic()>=end:raise guard.PlanStop('proportional_deadline')
    for mat,ids in groups.items():
        stop();ps=[cp['parts'][i] for i in ids];g=gcd(*(p['d'] for p in ps));N=sum(p['d'] for p in ps);W=sum(p['w']*p['d'] for p in ps);net=sum(p['l']*p['d'] for p in ps)
        maxp=cp['constraints'].get('max_pieces_per_pattern',N);offers=[(j,s) for j,s in enumerate(cp['stocks']) if s['material']==mat and s['avail']!=0 and W<=s['C']*g and N<=maxp*g]
        if not offers:return None
        best=None
        def consider(q):
            nonlocal best,checks
            for j,s in offers:
                stop();checks+=1
                if (s['avail'] is not None and q>s['avail']) or W>s['C']*q or N>maxp*q:continue
                # Given d/q, full raw remnant and scrap are exact integers.
                count=N//q;left=s['C']-W//q;final=min(k,left);raw=left-final;rem=raw if r['rmin'] and raw>=r['rmin'] else 0
                vals={'stock_count':q,'material_cost':s['cost']*q,'total_stock_length':s['L']*q,'scrap_length':s['L']*q-net-rem*q,'reusable_remnant':rem*q,'distinct_patterns':1}
                z=(objective_key(cp['objectives'],vals),j,q)
                if best is None or z<best:best=z
        # Avoid divisor search entirely if no single support can fit at gcd.
        # For all admitted offers, ceil(max(load/count requirements)) is
        # necessary; skip divisors below this floor, never skip a feasible one.
        lower=min(max((W+s['C']-1)//s['C'],(N+maxp-1)//maxp) for _,s in offers)
        consider(g)
        for x in range(1,isqrt(g)+1):
            stop()
            if g%x:continue
            if x>=lower and x!=g:consider(x)
            y=g//x
            if y>=lower and y!=x and y!=g:consider(y)
        if best is None:return None
        _,j,q=best;a=[0]*n
        for i in ids:a[i]=cp['parts'][i]['d']//q
        rows.append((j,tuple(a),q))
    checked=guard.check(cp,rows,end,publication=True)
    if checked is None:return None
    return checked,{'materials':len(groups),'divisor_stock_checks':checks,'support_floor':len(groups),'domain_complete':True}

def solve(cp,time_limit,incumbent=None):
    start=time.monotonic()
    if type(time_limit) not in (int,float) or not isfinite(time_limit) or not 0<=time_limit<=base.MAX_BUDGET_S:raise ValueError('invalid_solver_budget')
    end=start+time_limit
    # Unchanged paths remain untouched. Validation still belongs to 015I.
    if type(cp) is not dict or type(cp.get('objectives')) is not list or cp['objectives'][:1]!=['distinct_patterns']:
        return previous.solve(cp,max(0,end-time.monotonic()),incumbent)
    try:
        local=base.snapshot(cp)
        result=proportional(local,min(end,start+min(.15,time_limit*.15)))
        if result is not None:
            checked,meta=result
            # The exact conditional optimum dominates every valid incumbent.
            # Still compare a supplied incumbent defensively before return.
            if incumbent is not None:
                old=guard.check(local,incumbent,end,publication=True)
                if old and objective_key(local['objectives'],old.values)<objective_key(local['objectives'],checked.values):
                    return previous.solve(cp,max(0,end-time.monotonic()),incumbent)
            return {'engine':ENGINE_VERSION,'status':'feasible','plan':checked.plan,'levels_proven':0,'search_complete':False,'canonical_hash':local['hash'],'stop_reason':'proportional_support_floor','research_metrics':meta,'duration_s':time.monotonic()-start}
    except (base.AdmissionError,guard.PlanStop,MemoryError,ValueError,TypeError,ArithmeticError):pass
    return previous.solve(cp,max(0,end-time.monotonic()),incumbent)
