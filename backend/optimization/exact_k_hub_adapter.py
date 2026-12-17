"""Research-only adapter for the actual TASK014 Hub child contract.
No auto registration, network, deployment or product proof authority.
The existing Hub must still independently publish/verify/certify every plan.
"""
import time
from . import exact_k_runtime as runtime,exact_runtime as rt,exact_plan_guard as guard
from .canonical import objective_key
from .solver_process import (EXACT_Q_RESEARCH_MODE, EXACT_R_RESEARCH_MODE, EXACT_S_RESEARCH_MODE,
                             EXACT_T_RESEARCH_MODE, EXACT_U_RESEARCH_MODE, EXACT_UNIFIED_RESEARCH_MODE,
                             EXACT_P03_RESEARCH_MODE, EXACT_P04_RESEARCH_MODE, EXACT_P04R_RESEARCH_MODE,
                             EXACT_P04R2_RESEARCH_MODE, EXACT_P06_RESEARCH_MODE, EXACT_P06R_RESEARCH_MODE,
                             EXACT_021_RESEARCH_MODE, EXACT_021R_RESEARCH_MODE, EXACT_021R2_RESEARCH_MODE,
                             EXACT_021R3_RESEARCH_MODE, EXACT_AMI_RESEARCH_MODE, EXACT_AMI2_RESEARCH_MODE, CLOSURE_MODE, exact_research_mode)
ENGINE_VERSION='lo-exact-k-adapter/0.1.0-research'
Q_ENGINE_VERSION='lo-exact-k-adapter/0.2.0-q-research'
R_ENGINE_VERSION='lo-exact-k-adapter/0.3.0-r-research'
S_ENGINE_VERSION='lo-exact-k-adapter/0.4.1-s-research'
T_ENGINE_VERSION='lo-exact-k-adapter/0.5.0-t-research'
U_ENGINE_VERSION='lo-exact-k-adapter/0.6.0-u-research'
UNIFIED_ENGINE_VERSION='lo-exact-k-adapter/0.7.0-unified-research'
P03_ENGINE_VERSION='lo-exact-k-adapter/0.8.0-p03-research'
P04_ENGINE_VERSION='lo-exact-k-adapter/0.9.0-p04-research'
P04R_ENGINE_VERSION='lo-exact-k-adapter/0.10.0-p04r-research'
P04R2_ENGINE_VERSION='lo-exact-k-adapter/0.11.0-p04r2-research'
P06_ENGINE_VERSION='lo-exact-k-adapter/0.12.0-p06-research'
P06R_ENGINE_VERSION='lo-exact-k-adapter/0.13.0-p06r-research'
TASK021_ENGINE_VERSION='lo-exact-k-adapter/0.14.0-021-research'
CLOSURE_ENGINE_VERSION='lo-exact-k-adapter/ami-closure'
AMI2_ENGINE_VERSION='lo-exact-k-adapter/0.19.1-ami2-research'
AMI_ENGINE_VERSION='lo-exact-k-adapter/0.18.0-ami-research'
TASK021R3_ENGINE_VERSION='lo-exact-k-adapter/0.17.0-021r3-research'
TASK021R2_ENGINE_VERSION='lo-exact-k-adapter/0.16.0-021r2-research'
TASK021R_ENGINE_VERSION='lo-exact-k-adapter/0.15.0-021r-research'
SUPPORTED_OBJECTIVES=rt.OBJECTIVES
HUB_SEGMENT_BUDGET=100_000
PURCHASE_OUTCOMES = frozenset({"retained", "no_candidate", "equal", "rejected_invalid",
                               "rejected_worse", "kernel_stopped"})

def version():
    return {EXACT_Q_RESEARCH_MODE: Q_ENGINE_VERSION, EXACT_R_RESEARCH_MODE: R_ENGINE_VERSION,
            EXACT_S_RESEARCH_MODE: S_ENGINE_VERSION, EXACT_T_RESEARCH_MODE: T_ENGINE_VERSION, EXACT_U_RESEARCH_MODE: U_ENGINE_VERSION,
            EXACT_UNIFIED_RESEARCH_MODE: UNIFIED_ENGINE_VERSION, EXACT_P03_RESEARCH_MODE: P03_ENGINE_VERSION,
            EXACT_P04_RESEARCH_MODE: P04_ENGINE_VERSION,
            EXACT_P04R_RESEARCH_MODE: P04R_ENGINE_VERSION, EXACT_P04R2_RESEARCH_MODE: P04R2_ENGINE_VERSION,
            EXACT_P06_RESEARCH_MODE: P06_ENGINE_VERSION, EXACT_P06R_RESEARCH_MODE: P06R_ENGINE_VERSION,
            EXACT_021_RESEARCH_MODE: TASK021_ENGINE_VERSION,
            EXACT_021R_RESEARCH_MODE: TASK021R_ENGINE_VERSION,
            EXACT_021R2_RESEARCH_MODE: TASK021R2_ENGINE_VERSION,
            EXACT_021R3_RESEARCH_MODE: TASK021R3_ENGINE_VERSION,
            EXACT_AMI_RESEARCH_MODE: AMI_ENGINE_VERSION,
            EXACT_AMI2_RESEARCH_MODE: AMI2_ENGINE_VERSION,
            CLOSURE_MODE: CLOSURE_ENGINE_VERSION}.get(
        exact_research_mode(), ENGINE_VERSION)


def q_diagnostics(phases):
    """Keep fixed outcome labels and counters, without publishing research receipts."""
    purchase = "not_run"
    sparse_recoveries = 0
    for phase in phases:
        if phase.get("name") == "purchase_refinement":
            outcome = phase.get("candidate", phase.get("stop"))
            if outcome in PURCHASE_OUTCOMES:
                purchase = outcome
        elif phase.get("name") == "master":
            sparse_recoveries += sum(
                phase.get(stage, {}).get("status") == "sparse_fractional_recovered"
                for stage in ("recovery", "conditional_recovery")
            )
    return {"q_purchase_outcome": purchase, "q_sparse_recoveries": sparse_recoveries}

def hub_admitted(cp,plan):
    # Same coarse admission as TASK014 hub._evaluate. Geometry and demand
    # remain the Hub verifier's responsibility; this is just early admission.
    if type(plan) not in (tuple,list) or len(plan)>20_000:return False
    if len(plan)*len(cp['parts'])>guard.MAX_DENSE_CELLS:return False
    segments=0
    for j,a,q in plan:
        if type(j) is not int or not 0<=j<len(cp['stocks']) or type(q) is not int or q<=0 or type(a) not in (tuple,list) or len(a)!=len(cp['parts']):return False
        segments+=2*sum(a)+6
        if segments>HUB_SEGMENT_BUDGET:return False
    return True

def solve(cp, time_limit, incumbent=None, *, legacy_fallback=False):
    engine = version()
    inherits_p04_routing = engine in (P04_ENGINE_VERSION, P04R_ENGINE_VERSION, P04R2_ENGINE_VERSION,
                                     P06_ENGINE_VERSION, P06R_ENGINE_VERSION, TASK021_ENGINE_VERSION,
                                     TASK021R_ENGINE_VERSION, TASK021R2_ENGINE_VERSION, TASK021R3_ENGINE_VERSION, AMI_ENGINE_VERSION, AMI2_ENGINE_VERSION, CLOSURE_ENGINE_VERSION)
    if engine != P03_ENGINE_VERSION and not inherits_p04_routing:
        return _solve(cp, time_limit, incumbent, engine)
    from . import exact_p03, sparse_plan

    deadline = time.monotonic() + time_limit
    plan, decision = exact_p03.improve(cp, incumbent, time_limit)
    if plan is not None:
        return {"engine": engine, "status": "feasible", "levels_proven": 0,
                "search_complete": False, "plan": plan, "stop_reason": "p03_grouped_candidate", "p03": decision}
    if isinstance(incumbent, sparse_plan.SparsePlan):
        incumbent = incumbent.dense()
    remaining = max(0, deadline - time.monotonic())
    if inherits_p04_routing and legacy_fallback:
        from . import exact_engine

        if engine == CLOSURE_ENGINE_VERSION:
            raw = exact_engine.solve(cp, remaining, incumbent, skip_unreachable_leaves=True)
        else:
            raw = exact_engine.solve(cp, remaining, incumbent)
        plan = raw.get("plan")
        result = {"status": "unknown", "levels_proven": 0,
                  "search_complete": False, "stop_reason": raw.get("stop_reason") or "p04_work_bounded_exact"}
        if plan is not None and hub_admitted(cp, plan):
            result.update(status="feasible", plan=plan)
        result.update({key: raw[key] for key in ("nodes", "patterns_generated", "first_feasible_s") if key in raw})
    else:
        result = _solve(cp, remaining, incumbent, UNIFIED_ENGINE_VERSION)
    result.update(engine=engine, p03=decision)
    return result


def _solve(cp,time_limit,incumbent,engine):
    start=time.monotonic()
    policy = {Q_ENGINE_VERSION: 'purchase-refinement', R_ENGINE_VERSION: 'adaptive-memory',
              S_ENGINE_VERSION: 'anytime-primal', T_ENGINE_VERSION: 'anytime-primal', U_ENGINE_VERSION: 'anytime-primal',
              UNIFIED_ENGINE_VERSION: 'unified'}.get(engine, 'latency')
    out=runtime.solve(cp,time_limit,incumbent,policy=policy);p=out.get('plan')
    # Keep adapter envelope narrow: no unverified research witnesses or
    # search completion claims cross this boundary. No solver proof authority.
    result={'engine':engine,'status':'unknown','levels_proven':0,'search_complete':False,'stop_reason':'adapter_no_candidate'}
    phases = out.get("k_metrics", {}).get("phases", ())
    if engine in (Q_ENGINE_VERSION, R_ENGINE_VERSION, S_ENGINE_VERSION, T_ENGINE_VERSION, U_ENGINE_VERSION, UNIFIED_ENGINE_VERSION):
        result.update(q_diagnostics(phases))
    if engine in (R_ENGINE_VERSION, S_ENGINE_VERSION, T_ENGINE_VERSION, U_ENGINE_VERSION, UNIFIED_ENGINE_VERSION):
        r = next((p for p in phases if p.get("name") == "adaptive_search"), {})
        result.update(r_route=r.get("route", "none"), r_decision=r.get("decision", "not_run"),
                      r_candidate=r.get("candidate", "not_run"),
                      r_compact_recovered=r.get("recovery", {}).get("status") == "sparse_fractional_recovered")
    if engine in (S_ENGINE_VERSION, T_ENGINE_VERSION, U_ENGINE_VERSION, UNIFIED_ENGINE_VERSION):
        s = next((p for p in phases if p.get("name") == "primal_neighborhood"), {})
        result.update(s_candidate=s.get("candidate", "not_run"), s_neighborhood=s.get("outcome", "not_run"))
    if engine == UNIFIED_ENGINE_VERSION:
        exchange = next((p for p in phases if p.get("name") == "residual_exchange"), {})
        result["residual_candidate"] = exchange.get("candidate", "not_run")
        graph = next((p for p in phases if p.get("name") == "compressed_arc_flow"), {})
        result.update(arc_candidate=graph.get("candidate", "not_run"),
                      arc_nodes=graph.get("nodes", 0), arc_arcs=graph.get("arcs", 0))
    try:
        if p is not None and out.get('canonical_hash')==cp.get('hash') and hub_admitted(cp,p):
            result.update(status='feasible',plan=p,stop_reason={Q_ENGINE_VERSION: 'adapter_q_candidate', R_ENGINE_VERSION: 'adapter_r_candidate', S_ENGINE_VERSION: 'adapter_s_candidate', T_ENGINE_VERSION: 'adapter_t_candidate', U_ENGINE_VERSION: 'adapter_u_candidate', UNIFIED_ENGINE_VERSION: 'adapter_unified_candidate'}.get(engine, 'adapter_candidate'))
            return result
        if incumbent is not None and time.monotonic()<start+time_limit:
            local=rt.snapshot(cp);checked=guard.check(local,incumbent,start+time_limit,publication=True)
            if checked and hub_admitted(local,checked.plan):result.update(status='feasible',plan=checked.plan,stop_reason='adapter_incumbent_retained')
        if 'plan' not in result and p is not None:result['stop_reason']='adapter_publication_admission'
    except (rt.AdmissionError,guard.PlanStop,MemoryError,ArithmeticError,TypeError,ValueError,KeyError,IndexError):pass
    return result
