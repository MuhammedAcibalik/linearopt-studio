"""TASK 015K1: opt-in orchestration, not a new proof authority.

One validated canonical reference and absolute monotonic deadline. Preserve
established mathematical kernels, isolate their input containers, and only
retain independently checked plans. Existing legacy G is delegated intact.
Caller still owns hard deadline, cancellation and address-space limits.
"""
from dataclasses import dataclass
from math import isfinite
import time
from . import (exact_runtime as rt, exact_plan_guard as guard,
               exact_lab_runtime as j, exact_resilient_runtime as i,
               exact_adaptive_runtime as h, exact_distinct_runtime as g,
               exact_adaptive as adaptive, exact_resilient as resilient,
               exact_multiplicity as mult)
from .canonical import objective_key

ENGINE_VERSION = 'lo-exact-portfolio/0.1.0-research'
_RECOVERABLE = (guard.PlanStop, mult.SearchStop, MemoryError, ValueError,
                TypeError, KeyError, IndexError, ArithmeticError)


def private_snapshot(cp):
    """Copy a previously validated canonical snapshot (all leaves immutable)."""
    return {**cp, 'rules': dict(cp['rules']), 'constraints': dict(cp['constraints']),
            'objectives': list(cp['objectives']), 'stocks': [dict(s) for s in cp['stocks']],
            'parts': [dict(p) for p in cp['parts']]}


@dataclass(slots=True)
class Ledger:
    cp: dict
    end: float
    best: guard.CheckedPlan | None = None
    key: tuple | None = None
    source: str | None = None
    check_s: float = 0.0
    checks: int = 0

    def offer(self, plan, source, cutoff=None):
        """Never overwrite a checked candidate on error or a non-improving key."""
        if plan is None:
            return 'no_candidate', None
        # Identity of immutable, normalized rows is sufficient to recognize a
        # previously checked plan without rescanning millions of dense cells.
        if self.best is not None and type(plan) in (list,tuple) and len(plan)==len(self.best.plan) and all(a is b for a,b in zip(plan,self.best.plan)):
            return 'equal', self.private_best()
        started = time.monotonic()
        try:
            self.checks += 1
            checked = guard.check(self.cp, plan, self.end if cutoff is None else min(self.end,cutoff), publication=True)
            if checked is None:
                return 'rejected_invalid', None
            key = objective_key(self.cp['objectives'], checked.values)
            if self.key is not None and key >= self.key:
                return ('equal' if key == self.key else 'rejected_worse'), checked
            self.best, self.key, self.source = checked, key, source
            return 'retained', self.private_best()
        finally:
            self.check_s += time.monotonic() - started

    def retain(self, plan, source):
        return self.offer(plan, source)[0]

    def private_best(self):
        if self.best is None:
            return None
        b = self.best
        # guard normalizes rows to tuples of ints; only list/dict are mutable.
        return guard.CheckedPlan(list(b.plan), dict(b.values), b.segments, b.max_row_segments)


def select(cp):
    if cp['parts'] and cp['objectives'][0] == 'distinct_patterns':
        return 'proportional_then_legacy'
    if i.route(cp):
        return 'resilient'
    if h.route(cp):
        return 'adaptive'
    return 'legacy'


def solve(cp, time_limit, incumbent=None):
    start = time.monotonic()
    if type(time_limit) not in (int, float) or not isfinite(time_limit) or not 0 <= time_limit <= rt.MAX_BUDGET_S:
        raise ValueError('invalid_solver_budget')
    end = start + time_limit
    ledger = None
    trace = []
    route = 'not_admitted'
    reason = 'invalid_or_unavailable_snapshot'
    research = {}
    admission_s = 0.0

    def result():
        out = {'engine': ENGINE_VERSION, 'status': 'feasible' if ledger and ledger.best is not None else 'unknown',
               'levels_proven': 0, 'search_complete': False, 'stop_reason': reason,
               'canonical_hash': ledger.cp['hash'] if ledger else None,
               'duration_s': time.monotonic()-start,
               'portfolio_metrics': {'route': route, 'admission_s': admission_s,
                    'candidate_checks': ledger.checks if ledger else 0,
                    'candidate_check_s': ledger.check_s if ledger else 0.,
                    'winner': ledger.source if ledger else None, 'phases': trace}}
        if ledger and ledger.best is not None:
            out['plan'] = ledger.best.plan
        # Only established legacy research witnesses tied to the retained
        # plan are forwarded. They remain untrusted evidence, not proof.
        if ledger and ledger.source == 'legacy':
            out.update(research)
        return out

    try:
        local = rt.snapshot(cp)
        admission_s = time.monotonic()-start
        ledger = Ledger(local, end)
    except (rt.AdmissionError, MemoryError):
        return result()

    def phase(name, until, invoke, *, facade=False):
        """Absolute phase cutoff; final independent check uses job deadline.
        A bounded stage cannot mutate canonical reference or retained plan.
        No unchecked status, objective value or metrics grant authority.
        """
        nonlocal reason
        now = time.monotonic()
        until = min(until, end)
        if now >= until:
            return None
        record = {'name': name, 'budget_s': until-now}
        response = None
        try:
            work = private_snapshot(local)
            seed = ledger.private_best()
            raw = invoke(work, until, seed)
            if facade:
                if type(raw) is not dict:
                    raise TypeError('invalid_solver_reply')
                response = raw
                if raw.get('plan') is not None and raw.get('canonical_hash') != local['hash']:
                    record['candidate'] = 'rejected_snapshot_mismatch'
                    reason = record['candidate']
                    return None
                plan = raw.get('plan')
                reported = raw.get('stop_reason')
            else:
                if raw is None:
                    plan, reported = None, None
                else:
                    candidate, meta = raw
                    if candidate is not None and type(candidate) is not guard.CheckedPlan:
                        raise TypeError("invalid_checked_candidate")
                    plan = None if candidate is None else candidate.plan
                    reported = meta.get('stop_reason') if type(meta) is dict else None
            # Reason is diagnostic only; never forward arbitrary exception text.
            record['candidate'] = ledger.retain(plan, name)
            if record['candidate']=='equal' and ledger.source==name:
                record['candidate']='retained_during_phase'
            if type(reported) is str and reported in _REASONS:
                record['kernel_stop'] = reported
                reason = reported
            else:
                reason = record['candidate']
        except _RECOVERABLE as exc:
            reason = 'phase_memory_error' if isinstance(exc, MemoryError) else 'phase_contract_or_resource_stop'
            record['candidate'] = reason
        finally:
            record['wall_s'] = time.monotonic()-now
            trace.append(record)
        return response

    if incumbent is not None:
        try:
            ledger.retain(incumbent, 'incumbent')
        except _RECOVERABLE:
            pass
    if time.monotonic() >= end:
        reason = 'search_time_limit'
        return result()

    try:
        route = select(local)
    except (MemoryError, ValueError, TypeError, KeyError, IndexError, ArithmeticError):
        reason = 'route_admission_stopped'
        return result()

    # Legacy compatibility reserve is deliberately small; new H/I paths keep
    # their original outer reserve. External hard limit is still mandatory.
    outer_reserve = min(.25, time_limit*.10)
    search_end = end-outer_reserve
    def legacy(work, until, seed):
        return g.solve(work, max(0,until-time.monotonic()), None if seed is None else seed.plan)
    def original(work, until, seed):
        return rt.solve(work, max(0,until-time.monotonic()), None if seed is None else seed.plan)
    def run_legacy(until):
        response = phase('legacy', until, legacy, facade=True)
        if response and ledger.source == 'legacy' and response.get('canonical_hash') == local['hash']:
            # Legacy proof replay consumes these, never portfolio metadata.
            w = response.get('research_witnesses')
            if type(w) is dict:
                bound = {name: value for name,value in w.items() if name in ('count_witness','conditional_witness') and type(value) is dict and value.get('format')=='implicit-master-research/v1' and value.get('hash')==local['hash']}
                if bound:research['research_witnesses']=bound
            d=response.get('distinct_research')
            if type(d) is dict and d.get('product_levels_proven')==0:
                research['distinct_research']=d

    if route == 'proportional_then_legacy':
        phase('proportional', min(search_end,start+min(.15,time_limit*.15)),
              lambda work,until,seed:j.proportional(work,until))
        if ledger.source == 'proportional' or (trace and trace[-1]['name']=='proportional' and trace[-1]['candidate']=='equal'):
            reason = 'proportional_support_floor'
            return result()
        run_legacy(end-min(.025,time_limit*.05))
    elif route == 'legacy':
        run_legacy(end-min(.025,time_limit*.05))
    elif route == 'adaptive':
        now = time.monotonic()
        phase('initial', now+min(.25,max(0,(search_end-now)*.15)), original, facade=True)
        phase('adaptive', search_end, lambda work,until,seed:adaptive.solve(work,until,seed,verify_candidate=lambda plan,cutoff:ledger.offer(plan,'adaptive',min(until,cutoff))[1]))
        if ledger.best is None:
            run_legacy(search_end)
    else:
        now = time.monotonic()
        phase('initial',now+min(.25,max(0,(search_end-now)*.10)),legacy,facade=True)
        if local['objectives'][0] == 'reusable_remnant':
            phase('remnant',search_end,lambda work,until,seed:(resilient.max_remnant_candidate(work,until),{}))
        unique = ledger.source == 'remnant' and all(
            sum(local['stocks'][s]['C']==max(local['stocks'][k]['C'] for k in js) for s in js)==1
            for ids,js in adaptive.groups(local))
        if unique:
            reason = 'unique_remnant_face'
        else:
            phase('resilient',search_end-min(.5,time_limit*.1),lambda work,until,seed:resilient.search(work,until,seed,verify_candidate=lambda plan,cutoff:ledger.offer(plan,'resilient',min(until,cutoff))[1]))
            if ledger.best is not None:
                phase('reassign',search_end,lambda work,until,seed:resilient.reassign(work,seed,until))
                if 'distinct_patterns' in local['objectives']:
                    phase('support',search_end,lambda work,until,seed:resilient.compress_support(work,seed,until))
            if ledger.best is None:
                run_legacy(search_end)
    return result()


_REASONS = frozenset(('search_time_limit','search_state_budget','search_memory_error',
    'pattern_universe_limit','dense_cell_limit','allocation_edge_limit','allocation_output_limit',
    'aggregation_output_limit','pattern_row_limit','restart_stagnation','no_compatible_stock_offer',
    'unique_remnant_face','proportional_support_floor','fallback_stopped','publication_geometry_limit',
    'runtime_candidate_stopped','invalid_canonical_snapshot','invalid_or_unavailable_snapshot'))
