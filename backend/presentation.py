"""Public API projections. Stored solver documents are never response schemas.

New fields are private until explicitly classified here. Opaque solver text,
unlabelled vectors and price-dependent fingerprints require cost:read, even
when a particular run happens to have a nonfinancial primary objective.
"""
from copy import deepcopy
from hashlib import sha256
from decimal import Decimal, InvalidOperation
from uuid import NAMESPACE_URL, uuid5

PHYSICAL_OBJECTIVES = frozenset({"stock_count", "total_stock_length", "scrap_length",
                                 "distinct_patterns", "reusable_remnant"})
OBJECTIVES = PHYSICAL_OBJECTIVES | {"material_cost"}
KPI_FIELDS = "stock_count pieces total_stock_length parts_length scrap_length reusable_remnant utilization scrap_pct distinct_patterns units"
METRIC_FIELDS = "n parts_len leftover remnant leftover_scrap kerf trim scrap L"
CHECKS = frozenset({"segment contiguity", "material balance", "trim & kerf policy", "part lengths",
                   "material compatibility", "exact demand", "stock availability", "leftover classification",
                   "registered constraints", "objective recomputation"})
EVENT_MESSAGES = {"PRESOLVE": "Preparing optimization", "INCUMBENT": "Verified feasible plan",
                  "RUNNING": "Solver running", "ATTEMPT": "Solver attempt finished",
                  "VERIFYING": "Verifying plan", "RECOVERED": "Job recovered"}


def pick(doc, fields):
    doc = doc or {}
    return {k: deepcopy(doc[k]) for k in fields.split() if k in doc}


def organization(doc):
    return pick(doc, "id name kind plan created_by created_at")


def membership(doc):
    return pick(doc, "id org_id user_id email role created_at name")


def invitation(doc):
    return pick(doc, "id org_id email role status invited_by created_at")


def stock_id(material, row, index):
    """Legacy identifiers depend only on public identity/position, never on prices."""
    return row.get("id") or str(uuid5(NAMESPACE_URL, f"linearopt:material:{material['id']}:stock:{index}"))


def stock_priced(row, legacy=False):
    if row.get("unit_cost") is None:
        return False
    if not legacy:
        return True
    # Older writers filled omitted prices with zero, losing the distinction.
    try:
        amount = Decimal(str(row["unit_cost"]))
        return amount.is_finite() and amount > 0
    except InvalidOperation:
        return False


def stock_price_coverage(stocks, legacy=False):
    available = [row for row in stocks if row.get("quantity") != 0]
    priced = sum(stock_priced(row, legacy) for row in available)
    return "missing" if not priced else "complete" if priced == len(available) else "partial"


def job_price_coverage(doc):
    coverage = doc.get("pricing_status")
    return coverage or stock_price_coverage((doc.get("input") or {}).get("stocks", []), legacy=True)


def material(doc, p):
    out = pick(doc, "id org_id code description family base_unit supplier status version created_at updated_at")
    out["stock_lengths"] = []
    for i, s in enumerate(doc.get("stock_lengths", [])):
        row = {**pick(s, "length_mm quantity"), "id": stock_id(doc, s, i)}
        if p.can("cost:read") and stock_priced(s, legacy=not s.get("price_entered")):
            row["unit_cost"] = s["unit_cost"]
        out["stock_lengths"].append(row)
    return out


def problem(doc, financial, legacy_prices=False):
    out = pick(doc, "currency" if financial else "")
    out["stocks"] = [pick(s, "code material length_mm quantity" +
                          (" unit_cost" if financial and stock_priced(s, legacy_prices) else ""))
                     for s in doc.get("stocks", [])]
    out["parts"] = [pick(s, "code material length_mm quantity") for s in doc.get("parts", [])]
    out["rules"] = pick(doc.get("rules"), "kerf_mm head_trim_mm tail_trim_mm min_remnant_mm")
    out["constraints"] = [pick(c, "type value") for c in doc.get("constraints", [])]
    out["objectives"] = [o for o in doc.get("objectives", []) if o in OBJECTIVES]
    return out


def kpis(doc, financial, pricing_status=None):
    out = pick(doc, KPI_FIELDS)
    if financial:
        if pricing_status is not None:
            out["pricing_status"] = pricing_status
        if pricing_status in (None, "complete"):
            out.update(pick(doc, "material_cost currency cost_units"))
    return out


def plan(doc, financial):
    out = pick(doc, "units")
    out["patterns"] = [cutting_pattern(pattern, financial) for pattern in doc.get("patterns", [])]
    return out


def cutting_pattern(pattern, financial):
    pat = pick(pattern, "id stock material stock_length repetitions counts")
    pat["segments"] = [pick(s, "kind start length part") for s in pattern.get("segments", [])]
    pat["metrics"] = pick(pattern.get("metrics"), METRIC_FIELDS + (" cost" if financial else ""))
    return pat


def matches_job_input(job):
    result = job.get("result") or {}
    stored = job.get("problem_hash") or (job.get("canonical") or {}).get("hash")
    if "problem_hash" in result:
        reported = result["problem_hash"]
        if not isinstance(reported, str) or not reported:
            return False
    else:
        reported = None
    # Historical verified results may predate one of the two fingerprints.
    return not stored or not reported or stored == reported


def published_plan(job):
    result = job.get("result") or {}
    return (job.get("state") == "COMPLETED"
            and result.get("status") in ("FEASIBLE_NOT_PROVEN", "GLOBAL_OPTIMAL")
            and (result.get("verification") or {}).get("valid") is True
            and matches_job_input(job))


def result_revision(job, org_id, job_id, total):
    if total and published_plan(job):
        solution_hash = (job.get("result") or {}).get("solution_hash")
        identity = org_id, job_id, job.get("execution_generation") or 0, job.get("completed_at"), total, solution_hash
        return sha256(repr(identity).encode()).hexdigest()[:24]
    return None


def proof_receipt(doc):
    """Current receipts originate only at the checked execution/storage boundary.

    Historical records are immutable. Their old flags must not be promoted into
    today's independent guarantee just because the API reads an old document.
    Database/current application writers remain part of the trusted boundary;
    the offline checker validates the actual certificate against its snapshot.
    """
    c = doc.get("certification") or {}
    if not isinstance(c, dict) or c.get("version") not in ("lo-certifier/1.0", "lo-certifier/1.1") or not isinstance(c.get("certificates"), list) or not c["certificates"]:
        return False
    n, levels, guarantee = len(doc.get("objectives", [])), c.get("levels_proven"), c.get("guarantee")
    if type(levels) is not int or not 0 <= levels <= n:
        return False
    if doc.get("status") == "GLOBAL_OPTIMAL":
        return guarantee == "independent_global" and levels == n and n > 0
    if doc.get("status") == "PROVEN_INFEASIBLE":
        return guarantee == "independent_infeasibility" and levels == 0
    return guarantee in {"independent_global", "independent_prefix", "independent_infeasibility", "unproven"}


def result_status(doc, fallback=None):
    status = doc.get("status", fallback)
    if not proof_receipt(doc):
        return "FEASIBLE_NOT_PROVEN" if status == "GLOBAL_OPTIMAL" else "UNKNOWN" if status == "PROVEN_INFEASIBLE" else status
    return status


def result(doc, financial, compact=False, *, pricing_status=None):
    out = pick(doc, "hub schema_version cut_policy mode status best_solver fallback_activated")
    current = proof_receipt(doc)
    out["status"] = result_status(doc)
    if not current and doc.get("status") in ("GLOBAL_OPTIMAL", "PROVEN_INFEASIBLE"):
        out["legacy_solver_reported_status"] = doc["status"]
        out["certification"] = {"version": "legacy", "guarantee": "legacy_solver_report", "levels_proven": 0}
    # Stored-job endpoints supply pricing coverage. Standalone solver-result
    # projections retain the technical evidence and their existing interface.
    priced = financial and pricing_status in (None, "complete")
    allowed = OBJECTIVES if priced else PHYSICAL_OBJECTIVES
    out["objectives"] = [o for o in doc.get("objectives", []) if o in OBJECTIVES]
    if "kpis" in doc:
        out["kpis"] = kpis(doc["kpis"], financial, pricing_status)
    if doc.get("plan") is not None:
        out["plan"] = plan(doc["plan"], priced)
    if doc.get("verification") is not None:
        v = doc["verification"]
        out["verification"] = pick(v, "verifier valid")
        out["verification"]["checks"] = [c for c in v.get("checks", []) if c in CHECKS]
        out["verification"]["objective_values"] = {k: deepcopy(value) for k, value in
                                                    v.get("objective_values", {}).items() if k in allowed}
        if financial:
            out["verification"].update(pick(v, "errors"))
    if "objective_vector" in doc:
        out["objective_vector"] = []
        for objective in doc["objective_vector"]:
            if objective.get("key") not in OBJECTIVES:
                continue
            entry = pick(objective, "key proven")
            if not current:
                entry["proven"] = False
            if objective["key"] in allowed:
                entry.update(pick(objective, "value"))
            elif not financial:
                entry["restricted"] = True
            # Keep the original lexicographic positions; hiding a higher-priority
            # financial goal must not imply unconditional physical optimality.
            out["objective_vector"].append(entry)
    if current and (doc.get("bounds") or {}).get("objective") in allowed:
        out["bounds"] = pick(doc["bounds"], "objective lower upper gap normalization")
    if current and "certified_bounds" in doc:
        out["certified_bounds"] = {k: deepcopy(v) for k, v in doc["certified_bounds"].items() if k in allowed}
    if "timings" in doc:
        out["timings"] = pick(doc["timings"], "total_s presolve_s first_feasible_s")
    if current:
        c = doc["certification"]
        out["certification"] = pick(c, "version guarantee levels_proven")
        if financial:
            fields = "method"
            if priced:
                fields += " conditional_bounds"
            if not compact and (priced or "material_cost" not in out["objectives"]):
                fields += " level_records certificates rejected_evidence"
            out["certification"].update(pick(c, fields))
            if not priced and c.get("conditional_bounds"):
                out["certification"]["conditional_bounds"] = [
                    deepcopy(bound) for bound in c["conditional_bounds"]
                    if bound["objective"] in allowed
                    and all(key in allowed for key in out["objectives"][:len(bound["prefix"])])
                ]
    if "attempts" in doc:
        safe = "solver name version duration_s outcome solver_reported_status proof_trust verified nodes peak_rss_mb cpu_s memory_cap_mb first_feasible_s injected"
        protected = "levels_proven solver_reported_levels reported_objective_rejected lower_bound basis reason model lp_bound objective error verification_errors"
        out["attempts"] = [pick(a, safe + (" " + protected if priced and not compact else "")) for a in doc["attempts"]]
    if financial:
        out.update(pick(doc, "problem_hash solution_hash proof_basis limitations diagnostics"))
        if not current:
            out.pop("proof_basis", None)
            if (doc.get("bounds") or {}).get("objective") in allowed:
                out["legacy_solver_reported_bounds"] = pick(doc["bounds"], "objective lower upper gap")
        if "strategy" in doc:
            strategy = doc["strategy"]
            out["strategy"] = pick(strategy, "selected rationale stop_reason")
            out["strategy"]["incompatible"] = [pick(a, "solver reason") for a in strategy.get("incompatible", [])]
            out["strategy"]["unavailable"] = [pick(a, "solver reason") for a in strategy.get("unavailable", [])]
    elif doc.get("diagnostics"):
        out["diagnostics"] = ["Optimization details require financial permission"]
    return out


def job(doc, p, compact=False, *, include_input=True):
    financial = p.can("cost:read")
    coverage = job_price_coverage(doc) if financial else None
    out = pick(doc, "id org_id name project_id created_by mode solvers time_limit_s state attempt cancel_requested "
                    "created_at updated_at queued_at started_at completed_at result_status stage")
    if p.can("project:read"):
        out.update(pick(doc, "sale_binding"))
    if financial:
        out.update(pick(doc, "problem_hash"))
    if include_input and "input" in doc:
        out["input"] = problem(doc["input"], financial, legacy_prices="pricing_status" not in doc)
    if doc.get("result") is not None:
        stored = doc["result"] if matches_job_input(doc) else {"status": "UNKNOWN"}
        out["result"] = result(stored, financial, compact, pricing_status=coverage)
        if out["result"].get("status"):
            out["result_status"] = out["result"]["status"]
    elif "result_status" in doc:
        out["result_status"] = result_status({}, doc["result_status"])
    if "events" in doc:
        out["events"] = []
        for event in doc["events"]:
            e = pick(event, "at stage solver" + (" message" if financial else "")
                     + (" objective" if coverage == "complete" else ""))
            if not financial:
                e["message"] = EVENT_MESSAGES.get(e.get("stage"), "Job progress updated")
            out["events"].append(e)
    return out


def job_summary(doc, p):
    r = (doc.get("result") or {}) if matches_job_input(doc) else {"status": "UNKNOWN"}
    out = pick(doc, "id name state result_status mode created_at")
    out["result_status"] = result_status(r, doc.get("result_status"))
    out.update(best_solver=r.get("best_solver"), duration_s=(r.get("timings") or {}).get("total_s"))
    out["kpis"] = kpis(r["kpis"], p.can("cost:read"), job_price_coverage(doc)) if r.get("kpis") else None
    return out


def project(doc, p, jobs=None):
    out = pick(doc, "id org_id name description category tags notes status version owner_id created_at updated_at")
    if jobs is not None:
        out["jobs"] = [job_summary(j, p) for j in jobs]
    return out


def worker_metrics(doc):
    """Operational allowlist; even platform admins do not inherit tenant financial access."""
    out = pick(doc, "id running processed slots started_at last_tick claim_success claim_conflict capacity_deferred lease_renewal_failure recovered retry_exhausted orphan_processes peak_execution_rss_bytes peak_hub_rss_bytes peak_solver_children_rss_bytes peak_cgroup_memory_bytes worker_rss_bytes queue_depth oldest_queued_at oldest_queued_age_s last_seen resource_domain")
    if "active_executions" in doc:
        out["active_executions"] = [pick(e, "job_id org_id generation") for e in doc["active_executions"] if isinstance(e, dict)]
    return out
