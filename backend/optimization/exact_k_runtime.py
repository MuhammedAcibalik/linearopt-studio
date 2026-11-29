"""Opt-in K research facade. Do not activate blocked K1 as product default.
Run frozen J first, keep verified incumbent, use surplus budget for bounded
exact master and support work. Existing hard process limit is still required.
"""
from collections import Counter
from math import isfinite
import time
from . import (exact_lab_runtime as baseline,exact_runtime as rt,
               exact_plan_guard as guard,exact_portfolio as portfolio,
               exact_engine,exact_k_sparse_master as master,exact_k_support as support,
               exact_k_conflicts as conflicts,exact_k_evidence as evidence)
from .exact_k_budget import Budget,Stop
ENGINE_VERSION='lo-exact-k/0.2.0-research'


def recover(cp,sol,seed,budget,*,fractional_sparse=False,defer_dense=False):
    """Floor rational multiplicities, repair residual demand. Neither rounding
    nor restricted-pool exhaustion claims a global integer proof."""
    if sol['phase']:return None,{'status':'phase_one_nonzero'}
    if sol['basis'] is None:
        # On an integral sparse basis, materialize only the positive rows at
        # the compatibility boundary; otherwise keep the dual and abstain.
        if any(x.denominator!=1 for x in sol['x']):
            if fractional_sparse:
                from .exact_q_refinement import recover_sparse_fractional
                return recover_sparse_fractional(cp,sol,budget,exact_engine.construct,defer_dense=defer_dense)
            return None,{'status':'sparse_fractional_basis'}
        n=len(cp['parts']);rows=[]
        if sum(j>=0 and x>0 for (j,a),x in zip(sol['basis_sparse'],sol['x']))*n>guard.MAX_DENSE_CELLS:return None,{'status':'publication_admission'}
        for (j,a),x in zip(sol['basis_sparse'],sol['x']):
            if j<0 or not x:continue
            budget.tick(n+1);v=[0]*n
            for i,c in a:v[i]=c
            rows.append((j,tuple(v),int(x)))
        return rows,{'status':'integral_sparse_master'}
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


def shorten_stock(cp,checked,end):
    """Fast whole-row stock substitution on the count/length prefix.
    Strictly reduces length with identical counts and repetitions. No split,
    no change to physical demand, no new pattern-universe exploration. The
    final compact guard recomputes all six values before retention.
    """
    if cp['objectives'][:2]!=['stock_count','total_stock_length']:return None
    n=len(cp['parts']);plan=checked.plan;stocks=cp['stocks']
    if len(plan)*n>100_000 or len(stocks)<2 or len(stocks)>32:return None
    if len(plan)*len(stocks)>10_000:return None
    usage=[0]*len(stocks)
    for j,a,q in plan:usage[j]+=q
    available=[None if s['avail'] is None else s['avail']-usage[j] for j,s in enumerate(stocks)]
    offer=sorted(range(len(stocks)),key=lambda j:(stocks[j]['L'],stocks[j]['cost'],j));parts=cp['parts'];rows=[];moved=False
    for j,a,q in plan:
        if time.monotonic()>=end:return None
        s=stocks[j];eligible=[k for k in offer if stocks[k]['L']<s['L'] and stocks[k]['material']==s['material'] and (available[k] is None or available[k]>=q)]
        if eligible:
            load=sum(parts[i]['w']*c for i,c in enumerate(a) if c)
            k=next((k for k in eligible if stocks[k]['C']>=load),None)
            if k is not None:
                if available[j] is not None:available[j]+=q
                if available[k] is not None:available[k]-=q
                j=k;moved=True
        rows.append((j,a,q))
    return rows if moved else None

def adaptive_search(local, ledger, budget, until):
    from . import exact_r_policy as routing

    remaining = budget.limit - budget.work
    record = {"name": "adaptive_search", "route": "none", "candidate": "not_run"}
    started = time.monotonic()
    try:
        route, decision = routing.eligible_search(local, ledger.best, until, remaining)
        record["decision"] = decision
        if route is not None:
            record["route"] = route
            phase = routing.phase_budget(until, remaining)
            if route == "master":
                basis = master.master(local, local["objectives"][0], phase, sparse_output=True)
                record["pivots"] = basis["pivots"]
                plan, recovery = recover(local, basis, ledger.best, phase,
                                         fractional_sparse=True, defer_dense=True)
                record["recovery"] = recovery
            else:
                checked, _ = support.reduce(local, ledger.best, phase)
                plan = checked.plan
            record["candidate"], _ = ledger.offer(plan, "adaptive_" + route, cutoff=phase.end)
    except (Stop, guard.PlanStop, MemoryError, ArithmeticError, ValueError, TypeError, KeyError, IndexError):
        record["candidate"] = "kernel_stopped"
    record["wall_s"] = time.monotonic() - started
    return record


def solve(cp,time_limit,incumbent=None,*,work_limit=12_000_000,policy="latency"):
    start=time.monotonic()
    if type(time_limit) not in (int,float) or not isfinite(time_limit) or not 0<=time_limit<=rt.MAX_BUDGET_S:raise ValueError('invalid_solver_budget')
    if policy not in ('latency','research','purchase-refinement','adaptive-memory','anytime-primal','unified'):raise ValueError('invalid_policy')
    if type(work_limit) is not int or not 0<=work_limit<=100_000_000:raise ValueError('invalid_work_limit')
    end=start+time_limit;trace=[];witnesses=[];reason='invalid_or_unavailable_snapshot';ledger=None;legacy={};budget=Budget(end,work_limit)
    def result():
        out={'engine':ENGINE_VERSION,'status':'feasible' if ledger and ledger.best is not None else 'unknown','levels_proven':0,'search_complete':False,'canonical_hash':ledger.cp['hash'] if ledger else None,'duration_s':time.monotonic()-start,'stop_reason':reason,'k_metrics':{'work':budget.work,'limit':budget.limit,'phases':trace,'policy':policy},'k_research_witnesses':witnesses}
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
        t=time.monotonic()
        with guard.capture(local) as receipt:
            baseline_input=portfolio.private_snapshot(local)
            seed=None if ledger.best is None else ledger.private_best().plan
            raw=baseline.solve(baseline_input,max(0,end-time.monotonic()),seed)
            del baseline_input,seed
        checked=guard.receipt_for(receipt,local,raw.get('plan')) if type(raw) is dict else None
        receipt.clear()
        if type(raw) is dict and raw.get('plan') is not None and raw.get('canonical_hash')==local['hash']:
            if checked is not None:
                from .canonical import objective_key
                key=objective_key(local['objectives'],checked.values)
                if ledger.key is None or key<ledger.key:
                    ledger.best,ledger.key,ledger.source=checked,key,'baseline';action='retained'
                else:action='equal' if key==ledger.key else 'rejected_worse'
            else:action=ledger.retain(raw['plan'],'baseline')
            if action=='retained':
                for key in ('research_witnesses','distinct_research'):
                    if type(raw.get(key)) is dict:
                        if key=='research_witnesses':
                            legacy[key]={name:w for name,w in raw[key].items() if name in ('count_witness','conditional_witness') and type(w) is dict and w.get('hash')==local['hash'] and w.get('format')=='implicit-master-research/v1'}
                        elif raw[key].get('product_levels_proven')==0:legacy[key]=raw[key]
        trace.append({'name':'baseline','wall_s':time.monotonic()-t,'winner':ledger.source,'receipt_reused':checked is not None});reason='baseline_returned'
        # Release the nonwinning response/receipt before additional work.
        raw=None;checked=None
    except (guard.PlanStop,MemoryError,ValueError,TypeError,KeyError,IndexError,ArithmeticError):reason='baseline_stopped'
    # New phases spend only time not used by baseline. Work limit shared.
    # Existing exact witnesses are retained when the plan is unchanged.
    # Do not repeat an exact purchase-prefix proof if capacity/lattice already
    # establishes it. This is a scheduling decision only, not proof authority.
    # No speculative postprocessing on time-saturated jobs or on an already
    # completed specialized research face. A reported proof is NEVER trusted
    # as product authority; this only prevents redundant speculative work.
    adaptive = policy in ('adaptive-memory', 'anytime-primal', 'unified') and time_limit >= 5
    purchase = policy in ('purchase-refinement', 'adaptive-memory', 'anytime-primal', 'unified')
    if ledger.best is not None and (policy == 'latency' or purchase):
        purchase_action = None
        # A cheap, proven-direction substitution is allowed only with unused
        # time, and is itself bounded to a short slice. No speculative LP.
        if time.monotonic()<min(search_end,start+time_limit*.85):
            try:
                cut=min(search_end,time.monotonic()+.005)
                candidate=shorten_stock(local,ledger.best,cut)
                if candidate is not None and time.monotonic()<cut:
                    action,_=ledger.offer(candidate,'stock_substitution',cutoff=cut)
                    if action=='retained':trace.append({'name':'stock_substitution','candidate':action})
            except (guard.PlanStop,MemoryError,ValueError,ArithmeticError,TypeError,IndexError,KeyError):pass
        # Q is separately opt-in; preserve the historical short-budget route.
        # Do not take time from the baseline or use the final check reserve.
        if purchase and time_limit>=5:
            now=time.monotonic()
            cut=min(search_end,start+time_limit*.85,now+min(.20,time_limit*.025))
            if cut-now>=.02:
                try:
                    from .exact_q_refinement import purchase_candidate
                    candidate=purchase_candidate(local,ledger.best,cut)
                    action,_=ledger.offer(candidate,'purchase_refinement',cutoff=cut)
                    purchase_action = action
                    trace.append({'name':'purchase_refinement','candidate':action,'wall_s':time.monotonic()-now})
                except (guard.PlanStop,MemoryError,ValueError,ArithmeticError,TypeError,IndexError,KeyError):
                    trace.append({'name':'purchase_refinement','stop':'kernel_stopped'})
        if adaptive and purchase_action != 'retained':
            until = min(search_end, start + time_limit*.85)
            decision = adaptive_search(local, ledger, budget, until)
            trace.append(decision)
            if (policy in ('anytime-primal', 'unified') and decision["candidate"] != "retained"
                    and local["objectives"][0] == "stock_count" and until - time.monotonic() >= .04):
                from .exact_s_primal import repair_neighborhood

                phase = Budget(min(until, time.monotonic() + .12), min(50_000, budget.limit-budget.work))
                record = {"name": "primal_neighborhood", "candidate": "not_run"}
                try:
                    plan, outcome = repair_neighborhood(local, ledger.best, phase)
                    record["outcome"] = outcome
                    record["candidate"], _ = ledger.offer(plan, "primal_neighborhood", cutoff=phase.end)
                except (Stop, guard.PlanStop, MemoryError, ArithmeticError, ValueError):
                    record["outcome"] = "resource_stop"
                trace.append(record)
        if policy == 'unified' and time_limit >= 5:
            now = time.monotonic()
            until = min(search_end, start + time_limit * .85, now + .15)
            remaining = min(120_000, budget.limit - budget.work)
            if until - now >= .025 and remaining > 0:
                from .exact_residual_exchange import improve

                phase = Budget(until - .02, remaining)
                record = {'name': 'residual_exchange', 'candidate': 'not_run'}
                try:
                    plan = improve(local, ledger.best, phase)
                    record['candidate'], _ = ledger.offer(plan, 'residual_exchange', cutoff=until)
                except (Stop, guard.PlanStop, MemoryError, ArithmeticError, ValueError):
                    record['outcome'] = 'resource_stop'
                finally:
                    budget.work += phase.work
                trace.append(record)
        if (policy == "unified" and time_limit >= 5 and len(local["parts"]) <= 12
                and len(local["stocks"]) <= 8 and local["objectives"][0] != "distinct_patterns"):
            now = time.monotonic()
            until = min(search_end, start + time_limit * .85, now + .3)
            if until - now >= .06:
                from .exact_arc_model import solve_research

                graph = solve_research(local, until - .025, node_limit=2500, arc_limit=12000)
                step = {"name": "compressed_arc_flow", "nodes": graph.get("nodes", 0),
                        "arcs": graph.get("arcs", 0), "candidate": "no_candidate"}
                try:
                    step["candidate"], _ = ledger.offer(graph["plan"], "compressed_arc_flow", cutoff=until)
                except (guard.PlanStop, MemoryError):
                    step["candidate"] = "resource_stop"
                trace.append(step)
        return result()
    if time.monotonic()>=min(search_end,start+time_limit*.85):return result()
    if ledger.best is not None and (legacy.get('distinct_research',{}).get('complete') or legacy.get('research_witnesses') or (trace and ledger.best.values['distinct_patterns']==1)):
        return result()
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
            plan,meta=recover(local,sol,ledger.best,budget,fractional_sparse=purchase and time_limit>=5,defer_dense=adaptive);rec['recovery']=meta
            rec['candidate']=ledger.retain(plan,'master')
            if ledger.best and local['objectives'][:2] in (['stock_count','total_stock_length'],['stock_count','material_cost']) and sol['witness']:
                # This witness is conditional even if the count is not optimal.
                # Independent assess only uses it when the count is proven.
                sol2=master.master(local,local['objectives'][1],budget,ledger.best.values['stock_count'])
                if sol2['witness'] is not None:witnesses.append(sol2['witness'])
                plan,meta=recover(local,sol2,ledger.best,budget,fractional_sparse=purchase and time_limit>=5,defer_dense=adaptive);rec['conditional_recovery']=meta;rec['conditional_candidate']=ledger.retain(plan,'conditional_master')
        except (Stop,guard.PlanStop,MemoryError,ValueError,TypeError,KeyError,IndexError,ArithmeticError) as ex:rec['stop']='work_or_resource_limit' if isinstance(ex,Stop) else 'kernel_stopped'
        rec['wall_s']=time.monotonic()-t;trace.append(rec)
    if ledger.best and 'distinct_patterns' in local['objectives'] and len(ledger.best.plan)>len(local['parts'])+len(local['stocks'])+1 and time.monotonic()<min(search_end,start+time_limit*.85):
        t=time.monotonic();budget.end=min(search_end,t+min(.1,time_limit*.05))
        try:
            plan,meta=support.reduce(local,ledger.best,budget)
            trace.append({'name':'support','wall_s':time.monotonic()-t,**meta,'candidate':ledger.retain(plan.plan,'support')})
        except (Stop,guard.PlanStop,MemoryError,ValueError,TypeError,KeyError,IndexError,ArithmeticError):trace.append({'name':'support','stop':'kernel_stopped'})
    return result()
