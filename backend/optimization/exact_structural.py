"""Opt-in TASK 015B structural exact search. No product proof authority.

Material separation, singleton assignment, homogeneous and pair-only packing.
Independent material groups have disjoint stock and part identities. General
small groups use exact_multiplicity; unsupported groups never imply infeasibility.
"""
from collections import Counter
from math import isfinite
import time
from . import exact_multiplicity as mult, physical, exact_plan_guard as guard
from .canonical import objective_key, problem_hash

ENGINE_VERSION = "lo-exact-structural/0.2.0-research"


def _check(deadline):
    if time.monotonic() >= deadline:
        raise mult.SearchStop("search_time_limit")


def _one(cp, i):
    a = [0] * len(cp["parts"])
    a[i] = 1
    return tuple(a)


def _singleton_key(cp, i, j):
    """Exact one-piece objective key without allocating/scanning a dense row.

    Same physical formula as the singleton allocation domain. No changed
    objective, approximation or stock ranking. Distinct-pattern indicator is 1.
    """
    p,s,r=cp['parts'][i],cp['stocks'][j],cp['rules'];q=p['d']
    raw=max(0,s['W']-p['l']-r['k'])
    rem=raw if r['rmin']>0 and raw>=r['rmin'] else 0
    return objective_key(cp['objectives'],{'stock_count':q,'material_cost':s['cost']*q,
        'total_stock_length':s['L']*q,'scrap_length':(s['L']-p['l']-rem)*q,
        'reusable_remnant':rem*q,'distinct_patterns':1}),j


def _checked(cp, plan, deadline):
    try:return guard.check(cp,plan,deadline)
    except guard.PlanStop as exc:raise mult.SearchStop(str(exc)) from None


def _local(cp, deadline, incumbent=None, full_deadline=None):
    """Exact only on explicit structural domains. Otherwise bounded search."""
    parts, stocks, obj = cp["parts"], cp["stocks"], cp["objectives"]
    active = [j for j, s in enumerate(stocks) if s["avail"] != 0]
    eligible = []
    for i,p in enumerate(parts):
        _check(deadline)
        ids = [j for j in active if p["w"] <= stocks[j]["C"]]
        if not ids:
            return {"status":"infeasible", "search_complete":True, "method":"missing-compatible-stock"}
        eligible.append(ids)
    maxp = cp["constraints"].get("max_pieces_per_pattern", 10**18)
    minw = min(p["w"] for p in parts)
    singleton = maxp == 1 or all(2*minw > stocks[j]["C"] for j in active)
    if singleton and all(len(ids)==1 or all(stocks[j]["avail"] is None for j in ids) for ids in eligible):
        plan, use = [], Counter()
        for i, ids in enumerate(eligible):
            _check(deadline)
            q = parts[i]["d"]
            j=ids[0] if len(ids)==1 else min(ids,key=lambda j:_singleton_key(cp,i,j))
            a = _one(cp,i)
            use[j]+=q
            if stocks[j]["avail"] is not None and use[j]>stocks[j]["avail"]:
                return {"status":"infeasible","search_complete":True,"method":"singleton-assignment"}
            plan.append((j,a,q))
        return {"status":"optimal","search_complete":True,"method":"singleton-assignment","plan":plan}
    if singleton and "distinct_patterns" not in obj:
        from . import exact_allocation
        return exact_allocation.solve(cp, eligible, deadline, incumbent)
    # With fixed stock, length, count and positive cost are monotone in bars.
    # When remnants are disabled, scrap = stock length - fixed demand length.
    # The remnant objective is then identically zero. Distinct patterns are NOT
    # monotone in bars and are deliberately excluded.
    equivalent = "distinct_patterns" not in obj and (cp["rules"]["rmin"] == 0 or not ({"scrap_length","reusable_remnant"}&set(obj)))
    if len(active)==1 and equivalent:
        j=active[0]; stock=stocks[j]; C=stock["C"]
        rows=Counter()
        if len(parts)==1:
            q=parts[0]["d"]; m=min(maxp,C//parts[0]["w"])
            full,rest=divmod(q,m)
            if full: rows[(m,)]+=full
            if rest: rows[(rest,)]+=1
            method="homogeneous"
        elif maxp<=2 or 3*minw>C:
            # Maximum-cardinality matching on threshold graph: if the heaviest
            # cannot pair with lightest, it cannot pair at all. Otherwise an
            # optimal matching can pair those two by exchange. Batch equal
            # individual decisions using remaining multiplicities.
            ids=sorted(range(len(parts)),key=lambda i:(parts[i]["w"],i))
            q=[p["d"] for p in parts]; lo,hi=0,len(ids)-1
            def add(i,k,n):
                if not n: return
                a=[0]*len(parts); a[i]+=1
                if k is not None: a[k]+=1
                rows[tuple(a)]+=n
            while lo<hi:
                _check(deadline)
                i,k=ids[lo],ids[hi]
                if not q[i]: lo+=1; continue
                if not q[k]: hi-=1; continue
                if maxp<2 or parts[i]["w"]+parts[k]["w"]>C:
                    add(k,None,q[k]); q[k]=0; hi-=1
                else:
                    n=min(q[i],q[k]); add(i,k,n); q[i]-=n; q[k]-=n
            if lo==hi:
                i=ids[lo]; n=q[i]//2 if maxp>=2 and 2*parts[i]["w"]<=C else 0
                add(i,i,n); add(i,None,q[i]-2*n)
            method="threshold-pairing"
        else:
            method=None
        if method:
            if stock["avail"] is not None and sum(rows.values())>stock["avail"]:
                return {"status":"infeasible","search_complete":True,"method":method}
            return {"status":"optimal","search_complete":True,"method":method,
                    "plan":[(j,a,q) for a,q in rows.items()]}
    # Lossless aggregation is allowed only for additive objectives and exact
    # equal lengths. Keep the original small-domain path unmodified.
    if len(parts)>mult.MAX_PARTS:
        from . import exact_grouping as grouping
        grouped=grouping.group(cp,deadline)
        if grouped is not None:
            sub,members=grouped
            seed=None if incumbent is None else grouping.collapse(incumbent,members)
            r=mult.solve(sub,max(0,deadline-time.monotonic())*.80,seed)
            out={**r,"method":"equal-width-multiplicity","grouped_parts":len(members)}
            if "plan" in r:
                out.pop("plan",None)
                # Expansion and verification require some time. Timeout or
                # memory cutoff must not upgrade an unexpanded candidate.
                try:
                    candidate=grouping.expand(cp,members,r["plan"],deadline)
                    checked=_checked(cp,candidate,deadline)
                    if checked is None or objective_key(cp["objectives"],checked.values)!=objective_key(sub["objectives"],physical.objective_values(sub,r["plan"])):
                        raise mult.SearchStop("aggregation_validation_mismatch")
                    out["plan"]=checked.plan
                except (mult.SearchStop,MemoryError) as exc:
                    return {**out,"status":"unknown","search_complete":False,"stop_reason":str(exc) or "search_memory_error"}
            return out
    r=mult.solve(cp,max(0,(full_deadline if full_deadline is not None else deadline)-time.monotonic()),incumbent)
    return {**r,"method":"multiplicity"}


def solve(cp, time_limit, incumbent=None):
    """Explicit research entry; bounded work, no new certificate format."""
    started=time.monotonic()
    if not isinstance(time_limit,(int,float)) or not isfinite(time_limit) or time_limit<0:
        raise ValueError("time_limit must be finite and nonnegative")
    deadline=started+time_limit
    if (not cp["objectives"] or set(cp["objectives"])-mult.SUPPORTED_OBJECTIVES or
        set(cp["constraints"])-mult.SUPPORTED_CONSTRAINTS or len(cp["parts"])>2000 or len(cp["stocks"])>200):
        return {"status":"incompatible","engine":ENGINE_VERSION,"levels_proven":0,"search_complete":False}
    methods=[]; best=None; best_key=None; all_complete=True; reason=None; combined=[]
    def result(status,complete=False):
        out={"status":status,"engine":ENGINE_VERSION,"search_complete":complete,"levels_proven":0,
             "duration_s":time.monotonic()-started,"components":methods,"stop_reason":reason}
        if best is not None and status in ("optimal","feasible"): out["plan"]=best
        return out
    try:
        _check(deadline)
        if incumbent is not None:
            best=mult._verify_raw(cp,incumbent,deadline)
            if best is not None: best_key=objective_key(cp["objectives"],physical.objective_values(cp,best))
        mats={}
        for i,p in enumerate(cp["parts"]): mats.setdefault(p["material"], [[],[]])[0].append(i)
        for j,s in enumerate(cp["stocks"]):
            if s["material"] in mats: mats[s["material"]][1].append(j)
        groups=list(mats.values())
        for index,(ids,ss) in enumerate(groups):
            _check(deadline)
            if not ss:
                if best is not None: raise mult.SearchStop("candidate_validation_mismatch")
                return result("infeasible",True)
            local={**cp,"parts":[cp["parts"][i] for i in ids],"stocks":[cp["stocks"][j] for j in ss]}
            local["hash"]=problem_hash(local)
            smap={s:j for j,s in enumerate(ss)}
            seed=None if best is None else [(smap[s],tuple(a[i] for i in ids),q) for s,a,q in best if s in smap]
            # Equal share of remaining wall budget; unused shares roll forward.
            now=time.monotonic()
            share=(deadline-now)/(len(groups)-index)
            identity=(len(groups)==1 and len(ids)==len(cp["parts"]) and len(ss)==len(cp["stocks"]))
            # The single-material multiplicity solver already validates each
            # incumbent before retaining it. For split/structural methods
            # reserve time to reconstruct and validate the original plan.
            stop=now+share*.90
            r=_local(local,stop,seed,deadline if identity else None)
            methods.append({"parts":len(ids),"stock_types":len(ss),"method":r["method"],"status":r["status"],
                            "complete":r.get("search_complete",False),"nodes":r.get("nodes"),
                            "max_search_depth":r.get("max_search_depth"),"augmentations":r.get("augmentations"),
                            "allocation_edges":r.get("allocation_edges"),"grouped_parts":r.get("grouped_parts"),"stop_reason":r.get("stop_reason")})
            if identity and r["method"]=="multiplicity":
                # local canonical snapshot is the original snapshot. Reuse
                # its internally validated incumbent without rechecking after
                # its deadline; the external verifier still owns publication.
                reason=r.get("stop_reason")
                if r.get("plan") is not None:
                    k=objective_key(cp["objectives"],physical.objective_values(cp,r["plan"]))
                    if best_key is None or k<=best_key:
                        best=r["plan"]
                    elif r.get("search_complete"):
                        reason="candidate_validation_mismatch"
                        return result("feasible")
                if r["status"] in ("incompatible","unknown","infeasible") and best is not None:
                    if r["status"]=="infeasible":reason="candidate_validation_mismatch"
                    return result("feasible")
                return {**result(r["status"],bool(r.get("search_complete"))),
                        **{k:r[k] for k in ("nodes","max_search_depth","branches","first_feasible_s","best_incumbent_s","lower_bound") if k in r}}
            if r["status"]=="infeasible" and r.get("search_complete"):
                if best is not None: raise mult.SearchStop("candidate_validation_mismatch")
                return result("infeasible",True)
            if "plan" not in r:
                reason=r.get("stop_reason") or "component_without_plan"
                if seed is None:
                    return result("feasible" if best is not None else ("incompatible" if r["status"]=="incompatible" else "unknown"))
                r={**r,"plan":seed,"search_complete":False}
            valid=mult._verify_raw(local,r["plan"],deadline)
            if valid is None: raise mult.SearchStop("candidate_validation_mismatch")
            if seed is not None and objective_key(local["objectives"],physical.objective_values(local,seed))<objective_key(local["objectives"],physical.objective_values(local,valid)):
                if r.get("search_complete"): raise mult.SearchStop("candidate_validation_mismatch")
                valid=seed
            all_complete &= bool(r.get("search_complete"))
            from .exact_plan_guard import MAX_ROWS, MAX_DENSE_CELLS
            if len(combined)+len(valid)>MAX_ROWS or (len(combined)+len(valid))*len(cp["parts"])>MAX_DENSE_CELLS:
                raise mult.SearchStop("dense_cell_limit")
            if identity:
                # Canonical ids and stock indices are unchanged. Reuse the
                # already normalized rows, rather than clone a dense matrix.
                _check(deadline)
                combined=valid
            else:
                for j,a,q in valid:
                    _check(deadline)
                    dense=[0]*len(cp["parts"])
                    for i,v in zip(ids,a): dense[i]=v
                    combined.append((ss[j],tuple(dense),q))
        checked=_checked(cp,combined,deadline)
        if checked is None: raise mult.SearchStop("candidate_validation_mismatch")
        valid=checked.plan
        key=objective_key(cp["objectives"],checked.values)
        if best_key is None or key<=best_key: best,best_key=valid,key
        elif all_complete: raise mult.SearchStop("candidate_validation_mismatch")
        return result("optimal" if all_complete else "feasible",all_complete)
    except (mult.SearchStop,MemoryError) as exc:
        reason=str(exc) or "search_memory_error"
        return result("feasible" if best is not None else "unknown")


def solve_with_fallback(cp,time_limit,incumbent=None):
    """Explicit opt-in fallback; never runs a second full solver budget."""
    from . import exact_engine
    started=time.monotonic()
    r=solve(cp,time_limit,incumbent)
    if r["status"] not in ("incompatible","unknown"):
        return r
    if not set(cp["objectives"])<=exact_engine.SUPPORTED_OBJECTIVES or not set(cp["constraints"])<=exact_engine.SUPPORTED_CONSTRAINTS:
        return r
    deadline=started+time_limit
    try:
        seed=None if incumbent is None else mult._verify_raw(cp,incumbent,deadline)
        left=deadline-time.monotonic()
        if left<=0:return r
        old=exact_engine.solve(cp,left,seed)
        # Published proof authority remains external. Do not trust raw old
        # search-level claims in this experimental entry point.
        return {**old,"research_fallback":True,"levels_proven":0,
                "duration_s":time.monotonic()-started,
                "research_attempt":{"status":r["status"],"stop_reason":r.get("stop_reason")}}
    except (mult.SearchStop,MemoryError):return r
