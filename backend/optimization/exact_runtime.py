"""Hardened opt-in facade for TASK 015D. No network, I/O or deployment actions.

Only trusted Worker code should invoke it. The caller owns OS isolation,
transport and independent product certification. Never returns proof authority.
"""
import time
from math import isfinite
from .canonical import problem_hash, objective_key
from . import exact_intelligence, exact_plan_guard as guard, exact_multiplicity as mult

ENGINE_VERSION = 'lo-exact-runtime/0.2.0-research'
MAX_BUDGET_S = 3600
MAX_DEMAND = 2000*10**12  # canonical presolve can merge original rows
OBJECTIVES = frozenset({'stock_count','material_cost','total_stock_length','scrap_length','reusable_remnant','distinct_patterns'})


class AdmissionError(ValueError):
    pass


def _require(ok):
    if not ok:raise AdmissionError('invalid_canonical_snapshot')


def _integer(v,lo,hi):
    _require(type(v) is int and lo<=v<=hi)


def _string(v,lo=1,hi=64):
    _require(type(v) is str and lo<=len(v)<=hi)


def _record(v,keys):
    _require(type(v) is dict and len(v)==len(keys) and all(type(k) is str for k in v) and v.keys()==keys)


def snapshot(cp):
    """Validate and copy a plain canonical snapshot before invoking any solver.

    Hash integrity is not authentication. Authentication/tenant scope stays
    at the existing API/JobStore/Worker boundary. No validation of credentials.
    """
    _record(cp,{'schema','policy','scale','currency','rules','stocks','parts','objectives','constraints','hash'})
    _require(cp['schema']=='lo-canonical/1.0' and cp['policy']=='lo-cut/1.0')
    _string(cp['schema']);_string(cp['policy']);_integer(cp['scale'],100,100);_string(cp['currency'],3,3)
    _string(cp['hash'],64,64);_require(all(c in '0123456789abcdef' for c in cp['hash']))
    obj=cp['objectives'];_require(type(obj) is list and 1<=len(obj)<=6)
    _require(all(type(o) is str and o in OBJECTIVES for o in obj) and len(set(obj))==len(obj))
    constraints=cp['constraints'];_require(type(constraints) is dict and len(constraints)<=1 and all(type(x) is str and x=='max_pieces_per_pattern' for x in constraints))
    if constraints:_integer(constraints['max_pieces_per_pattern'],1,MAX_DEMAND)
    r=cp['rules'];_record(r,{'k','h','t','rmin'})
    for field,hi in [('k',10000),('h',10000000),('t',10000000),('rmin',100000000)]:_integer(r[field],0,hi)
    k,h,t=(r[x] for x in ('k','h','t'))
    stocks=cp['stocks'];parts=cp['parts']
    _require(type(stocks) is list and 1<=len(stocks)<=200 and type(parts) is list and len(parts)<=2000)
    sc=set();pc=set();total=0;last=None
    for s in stocks:
        _record(s,{'code','material','L','W','C','avail','cost'})
        _string(s['code']);_string(s['material']);_integer(s['L'],1,100000000);_integer(s['W'],1,100000000);_integer(s['C'],1,100010000);_integer(s['cost'],0,100000000000)
        if s['avail'] is not None:_integer(s['avail'],0,10**12)
        _require(s['W']==s['L']-(h+k if h else 0)-(t+k if t else 0) and s['C']==s['W']+k and s['code'] not in sc)
        order=(s['material'],-s['L'],s['code']);_require(last is None or last<order);last=order;sc.add(s['code'])
    last=None
    for p in parts:
        _record(p,{'code','material','l','w','d'});_string(p['code']);_string(p['material']);_integer(p['l'],1,100000000);_integer(p['w'],1,100010000);_integer(p['d'],1,MAX_DEMAND)
        _require(p['w']==p['l']+k and p['code'] not in pc);total+=p['d'];_require(total<=MAX_DEMAND)
        order=(p['material'],-p['l'],p['code']);_require(last is None or last<order);last=order;pc.add(p['code'])
    # Copy all mutable containers; the solver cannot modify the caller's data.
    out={**cp,'rules':dict(r),'objectives':list(obj),'constraints':dict(constraints),'stocks':[dict(s) for s in stocks],'parts':[dict(p) for p in parts]}
    _require(problem_hash(out)==out['hash']);return out


def solve(cp, time_limit, incumbent=None):
    """One deadline incl. admission and final compact verification.

    Soft cooperative time budget; existing Worker must enforce hard limits.
    Only a verified candidate can leave this facade. Internal optimal/infeasible
    claims are diagnostics, never product-level proof. No unchecked metadata.
    """
    start=time.monotonic()
    if type(time_limit) not in (int,float) or not 0<=time_limit<=MAX_BUDGET_S or not isfinite(time_limit):
        raise ValueError('invalid_solver_budget')
    end=start+time_limit; best=None;key=None;reason=None; reported='not_run'; complete=False
    metrics={}; snapshot_hash=None
    def result():
        out={'engine':ENGINE_VERSION,'status':'feasible' if best is not None else 'unknown',
             'levels_proven':0,'search_complete':False,'solver_reported_status':reported,
             'solver_reported_complete':complete,'stop_reason':reason,'duration_s':time.monotonic()-start,
             'canonical_hash':snapshot_hash,'runtime_metrics':metrics}
        if best is not None:out['plan']=best.plan
        return out
    try:
        local=snapshot(cp);snapshot_hash=local['hash'];metrics['admission_s']=time.monotonic()-start
    except AdmissionError:
        reason='invalid_canonical_snapshot';return result()
    except MemoryError:
        reason='search_memory_error';return result()
    try:
        if incumbent is not None:
            vt=time.monotonic()
            try:
                best=guard.check(local,incumbent,end,publication=True)
            except guard.PlanStop as exc:
                if str(exc)=='search_time_limit':raise
                metrics['incumbent_rejected']=True
            metrics['incumbent_check_s']=time.monotonic()-vt
            if best is not None:key=objective_key(local['objectives'],best.values)
            else:metrics['incumbent_rejected']=True
        if time.monotonic()>=end:
            reason='search_time_limit';return result()
        # Hold back bounded time for the final independent compact check. This
        # cannot promise a hard deadline when a kernel/OS stalls.
        reserve=min(.25,time_limit*.10)
        left=end-time.monotonic()-reserve
        if left<=0:
            reason='search_time_limit';return result()
        # Kernels receive a private copy; validation and retained incumbent
        # cannot be corrupted by an accidental in-place kernel mutation.
        solver_cp={**local,'rules':dict(local['rules']),'constraints':dict(local['constraints']),'objectives':list(local['objectives']),'stocks':[dict(s) for s in local['stocks']],'parts':[dict(p) for p in local['parts']]}
        st=time.monotonic();r=exact_intelligence.solve(solver_cp,max(0,end-reserve-st),None if best is None else list(best.plan));metrics['search_s']=time.monotonic()-st
        if type(r) is not dict:
            reason='invalid_solver_reply';return result()
        if r.get('status') in ('optimal','feasible','unknown','incompatible','infeasible'):reported=r['status']
        if r.get('plan') is not None:
            vt=time.monotonic();candidate=guard.check(local,r['plan'],end,publication=True);metrics['candidate_check_s']=time.monotonic()-vt
            if candidate is None:reason='candidate_validation_mismatch';return result()
            # Guard's physical recomputation is independent of the solver.
            v=objective_key(local['objectives'],candidate.values)
            if key is None or v<=key:
                best=candidate;key=v;complete=bool(r.get('search_complete') is True and reported=='optimal')
            else:reason='candidate_worse_than_incumbent'
        elif reported in ('optimal','feasible'):reason='missing_candidate'
        if reason is None and r.get('stop_reason') in ('search_time_limit','search_state_budget','search_memory_error','pattern_universe_limit','dense_cell_limit','allocation_edge_limit','allocation_output_limit','aggregation_output_limit','pattern_row_limit'):
            reason=r['stop_reason']
    except guard.PlanStop as exc:reason=str(exc)
    except mult.SearchStop:reason='solver_search_stopped'
    except MemoryError:reason='search_memory_error'
    except (ValueError,TypeError,KeyError,IndexError,ArithmeticError):reason='solver_contract_error'
    # A kernel fault remains a fault. No stacktrace or customer data enters the
    # result envelope. Unexpected programmer errors should be handled by Worker.
    return result()
