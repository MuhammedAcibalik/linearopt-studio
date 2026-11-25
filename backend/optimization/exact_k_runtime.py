"""Opt-in K research facade. Do not activate blocked K1 as product default.
Run frozen J first, keep verified incumbent, use surplus budget for bounded
exact master and support work. Existing hard process limit is still required.
"""
from collections import Counter
from math import isfinite
import time
from . import (exact_lab_runtime as baseline,exact_runtime as rt,
               exact_plan_guard as guard,exact_portfolio as portfolio,
               exact_engine,exact_k_master as master,exact_k_support as support,
               exact_k_conflicts as conflicts,exact_k_evidence as evidence)
from .exact_k_budget import Budget,Stop
ENGINE_VERSION='lo-exact-k/0.1.0-research'


def recover(cp,sol,seed,budget):
    """Floor rational multiplicities, repair residual demand. Neither rounding
    nor restricted-pool exhaustion claims a global integer proof."""
    if sol['phase']:return None,{'status':'phase_one_nonzero'}
    R=[p['d'] for p in cp['parts']];A=[s['avail'] for s in cp['stocks']];rows=Counter();pool=[]
    for (j,a),x in zip(sol['basis'],sol['x']):
        budget.tick(len(R)+1)
        if j<0:continue
        pool.append((j,a));q=x.numerator//x.denominator
        if not q:continue
        for i,c in enumerate(a):R[i]-=q*c
        if A[j] is not None:A[j]-=q
        rows[j,a]+=q
    if any(r<0 for r in R) or any(a is not None and a<0 for a in A):return None,{'status':'invalid_fractional_recovery'}
    if not any(R):return [(j,a,q) for (j,a),q in sorted(rows.items())],{'status':'integral_master'}
    if seed:pool.extend((j,a) for j,a,_ in seed.plan)
    # Short residual recovery on the pooled columns first. If the pool cannot
    # repair the residual, use the incumbent-preserving constructive fallback.
    used=sum(rows.values());bars=(seed.values['stock_count']-used if seed and cp['objectives'][0]=='stock_count' else min(64,sum(R)))
    repair,meta=conflicts.reconstruct(cp,R,A,pool,bars,budget) if 0<bars<=64 else (None,{'status':'residual_depth_admission'})
    if repair is None:
        budget.tick();local=portfolio.private_snapshot(cp)
        for p,r in zip(local['parts'],R):p['d']=r
        for s,q in zip(local['stocks'],A):s['avail']=q
        repair=exact_engine.construct(local,budget.end)
    if repair is None:return None,meta
    for j,a,q in repair:rows[j,tuple(a)]+=q
    return [(j,a,q) for (j,a),q in sorted(rows.items())],meta


def solve(cp,time_limit,incumbent=None,*,work_limit=12_000_000):
    start=time.monotonic()
    if type(time_limit) not in (int,float) or not isfinite(time_limit) or not 0<=time_limit<=rt.MAX_BUDGET_S:raise ValueError('invalid_solver_budget')
    if type(work_limit) is not int or not 0<=work_limit<=100_000_000:raise ValueError('invalid_work_limit')
    end=start+time_limit;trace=[];witnesses=[];reason='invalid_or_unavailable_snapshot';ledger=None;legacy={};budget=Budget(end,work_limit)
    def result():
        out={'engine':ENGINE_VERSION,'status':'feasible' if ledger and ledger.best is not None else 'unknown','levels_proven':0,'search_complete':False,'canonical_hash':ledger.cp['hash'] if ledger else None,'duration_s':time.monotonic()-start,'stop_reason':reason,'k_metrics':{'work':budget.work,'limit':budget.limit,'phases':trace},'k_research_witnesses':witnesses}
        if ledger and ledger.best is not None:out['plan']=ledger.best.plan
        if ledger and ledger.source=='baseline':out.update(legacy)
        return out
    try:
        local=rt.snapshot(cp);ledger=portfolio.Ledger(local,end)
    except (rt.AdmissionError,guard.PlanStop,MemoryError):return result()
    if incumbent is not None:
        try:ledger.retain(incumbent,'incumbent')
        except (guard.PlanStop,MemoryError,TypeError,ValueError,ArithmeticError):pass
    # Keep enough time for the final independent compact verification. The
    # reserve is not a hard timing guarantee. Never preempt the old baseline
    # merely to allocate a fixed new research slice.
    reserve=min(.08,time_limit*.04);search_end=end-reserve
    try:
        t=time.monotonic();raw=baseline.solve(portfolio.private_snapshot(local),max(0,end-t),None if ledger.best is None else ledger.private_best().plan)
        if type(raw) is dict and raw.get('plan') is not None and raw.get('canonical_hash')==local['hash']:
            action=ledger.retain(raw['plan'],'baseline')
            if action=='retained':
                for key in ('research_witnesses','distinct_research'):
                    if type(raw.get(key)) is dict:
                        if key=='research_witnesses':
                            legacy[key]={name:w for name,w in raw[key].items() if name in ('count_witness','conditional_witness') and type(w) is dict and w.get('hash')==local['hash'] and w.get('format')=='implicit-master-research/v1'}
                        elif raw[key].get('product_levels_proven')==0:legacy[key]=raw[key]
        trace.append({'name':'baseline','wall_s':time.monotonic()-t,'winner':ledger.source});reason='baseline_returned'
    except (guard.PlanStop,MemoryError,ValueError,TypeError,KeyError,IndexError,ArithmeticError):reason='baseline_stopped'
    # New phases spend only time not used by baseline. Work limit shared.
    # Existing exact witnesses are retained when the plan is unchanged.
    # Do not repeat an exact purchase-prefix proof if capacity/lattice already
    # establishes it. This is a scheduling decision only, not proof authority.
    needed=True
    if ledger.best and local['parts'] and local['objectives'][0]=='stock_count':
        try:
            b=evidence.capacity_bounds(local)
            v=ledger.best.values
            needed=not (b and v['stock_count']==b['count_lower'] and (local['objectives'][1:2]!=['total_stock_length'] or v['total_stock_length']==b['conditional_length_lower']) and local['objectives'][1:2]!=['material_cost'])
        except (MemoryError,ArithmeticError,ValueError):pass
    # No additional master if baseline already used nearly all the time.
    if needed and time.monotonic()<min(search_end,start+time_limit*.85) and local['parts'] and local['objectives'][0] in evidence.KINDS:
        t=time.monotonic();rec={'name':'master'};budget.end=search_end
        try:
            sol=master.master(local,local['objectives'][0],budget);rec.update(pivots=sol['pivots'],rows=sol['rows'],fractional_value=str(sol['value']),phase_one=str(sol['phase']))
            if sol['witness'] is not None:witnesses.append(sol['witness'])
            plan,meta=recover(local,sol,ledger.best,budget);rec['recovery']=meta
            rec['candidate']=ledger.retain(plan,'master')
            if ledger.best and local['objectives'][:2] in (['stock_count','total_stock_length'],['stock_count','material_cost']) and sol['witness']:
                # This witness is conditional even if the count is not optimal.
                # Independent assess only uses it when the count is proven.
                sol2=master.master(local,local['objectives'][1],budget,ledger.best.values['stock_count'])
                if sol2['witness'] is not None:witnesses.append(sol2['witness'])
                plan,meta=recover(local,sol2,ledger.best,budget);rec['conditional_candidate']=ledger.retain(plan,'conditional_master')
        except (Stop,guard.PlanStop,MemoryError,ValueError,TypeError,KeyError,IndexError,ArithmeticError) as ex:rec['stop']='work_or_resource_limit' if isinstance(ex,Stop) else 'kernel_stopped'
        rec['wall_s']=time.monotonic()-t;trace.append(rec)
    if ledger.best and 'distinct_patterns' in local['objectives'] and time.monotonic()<min(search_end,start+time_limit*.85):
        t=time.monotonic();budget.end=min(search_end,t+min(.1,time_limit*.05))
        try:
            plan,meta=support.reduce(local,ledger.best,budget)
            trace.append({'name':'support','wall_s':time.monotonic()-t,**meta,'candidate':ledger.retain(plan.plan,'support')})
        except (Stop,guard.PlanStop,MemoryError,ValueError,TypeError,KeyError,IndexError,ArithmeticError):trace.append({'name':'support','stop':'kernel_stopped'})
    return result()
