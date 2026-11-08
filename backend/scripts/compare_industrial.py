"""Refuse mismatched comparisons; render paired synthetic JSON evidence to Markdown."""
import argparse
from collections import Counter
import json
import math
from pathlib import Path
import statistics


def key(record):
    return tuple(-v["value"] if v["key"] == "reusable_remnant" else v["value"] for v in record.get("objective_vector") or [])


def render(before, after):
    for field in ("kernel", "python", "cpu_units", "memory_limit_bytes", "affinity", "native_threads", "topology", "limited_portfolio"):
        if before.get(field) != after.get(field):
            raise ValueError("Unmatched resource/topology control: " + field)
    indexed = [{(r["name"], r["repetition"]): r for r in d["results"]} for d in (before, after)]
    if indexed[0].keys() != indexed[1].keys():
        raise ValueError("Unmatched instance/repetition set")
    for ident, a in indexed[0].items():
        b = indexed[1][ident]
        for f in ("canonical_hash", "solver_budget_s", "mode", "canonical"):
            if a[f] != b[f]:
                raise ValueError("Unmatched canonical instance, objective or budget: " + str(ident))
        if (a.get("strategy") or {}).get("selected") != (b.get("strategy") or {}).get("selected"):
            raise ValueError("Unmatched selected solver portfolio: " + str(ident))
    rows = ["| Case | Verified vector before → after (best .. worst) | Hub median / p95 / variance s² before → after | First feasible median s before → after | Primary LB/UB after |",
            "|---|---|---|---|---|"]
    memory = ["| Case | Worker / Hub / children / execution peak MiB before → after | Cgroup peak MiB before → after | Native CPU median s before → after |",
              "|---|---|---|---|"]
    timing = ["| Case | Queue/claim median s before → after | Startup first-event by s before → after | Best independently observed by s after | Initial bound by s before → after | After cert / final check / Hub cleanup median s | Proven levels by median s after |",
              "|---|---|---|---|---|---|---|"]
    def stats(rs, field):
        values = [r["timings"][field] for r in rs if r.get("timings") and r["timings"].get(field) is not None]
        values.sort()
        return f"{statistics.median(values):.4f} / {values[math.ceil(.95 * len(values))-1]:.4f} / {statistics.pvariance(values):.6f}" if values else "—"
    def median(rs, field):
        values = [r["timings"][field] for r in rs if r.get("timings") and r["timings"].get(field) is not None]
        return f"{statistics.median(values):.4f}" if values else "—"
    def vectors(rs):
        valid = sorted([r for r in rs if r.get("objective_vector")], key=key)
        if not valid:
            return "no primal"
        def values(r):
            return str([v["value"] for v in r["objective_vector"]])
        return values(valid[0]) + (" .. " + values(valid[-1]) if key(valid[0]) != key(valid[-1]) else "")
    def mem(rs):
        fields = ["hub_peak_rss_bytes", "solver_children_peak_rss_bytes", "execution_peak_rss_bytes"]
        worker = max(r["worker_sampled_peak_rss_bytes"] for r in rs) / 2**20
        return f"{worker:.1f} / " + " / ".join(f"{max((r.get('worker_metrics') or {}).get(f, 0) for r in rs) / 2**20:.1f}" for f in fields)
    def cgroup(rs):
        return f"{max((r.get('worker_metrics') or {}).get('cgroup_memory_peak_bytes', 0) or 0 for r in rs) / 2**20:.1f}"
    def cpu(rs):
        return f"{statistics.median(sum(a.get('cpu_s') or 0 for a in r['attempts']) for r in rs):.3f}"
    def boundary(rs, field):
        values = [b[field] for r in rs for b in r.get("execution_boundaries", []) if field in b]
        return f"{statistics.median(values):.4f}" if values else "—"
    names = list(dict.fromkeys(r["name"] for r in before["results"]))
    for name in names:
        rs = [[r for r in d["results"] if r["name"] == name] for d in (before, after)]
        bounds = sorted({str(r.get("bounds", {}).get("lower")) + "/" + str(r.get("bounds", {}).get("upper")) for r in rs[1] if r.get("bounds")})
        rows.append(f"| {name} | {vectors(rs[0])} → {vectors(rs[1])} | {stats(rs[0], 'total_s')} → {stats(rs[1], 'total_s')} | {median(rs[0], 'first_feasible_s')} → {median(rs[1], 'first_feasible_s')} | {', '.join(bounds) or '—'} |")
        memory.append(f"| {name} | {mem(rs[0])} → {mem(rs[1])} | {cgroup(rs[0])} → {cgroup(rs[1])} | {cpu(rs[0])} → {cpu(rs[1])} |")
        levels = {}
        for r in rs[1]:
            for i, level in enumerate(r.get("level_records") or []):
                levels.setdefault(i, []).append(level["proven_by_s"])
        proven = ", ".join(f"L{i+1}≤{statistics.median(values):.4f}" for i, values in levels.items()) or "none"
        timing.append(f"| {name} | {boundary(rs[0], 'queue_claim_s')} → {boundary(rs[1], 'queue_claim_s')} | {boundary(rs[0], 'startup_first_event_by_s')} → {boundary(rs[1], 'startup_first_event_by_s')} | {median(rs[1], 'best_incumbent_s')} | ≤{median(rs[0], 'presolve_s')} → {median(rs[1], 'first_independent_bound_s')} | {median(rs[1], 'certification_s')} / {median(rs[1], 'final_verification_s')} / {median(rs[1], 'solver_cleanup_s')} | {proven} |")
    outcomes = [{"jobs": Counter(r["job_state"] for r in d["results"]),
        "guarantees": Counter(r.get("guarantee") for r in d["results"]),
        "attempt_outcomes": Counter(a["outcome"] for r in d["results"] for a in r["attempts"]),
        "retries": sum(max(0, r["attempt"] - 1) for r in d["results"]),
        "orphans": sum((r.get("worker_metrics") or {}).get("orphans_remaining", 0) for r in d["results"])} for d in (before, after)]
    return "\n".join(rows) + "\n\n" + "\n".join(memory) + "\n\n" + "\n".join(timing) + "\n\nTiming bounds refer to independent Hub observations; first bound is the initial relaxation, stronger final bounds are verified by total Hub time. Baseline time to best is only bounded by first-feasible .. total. No primal means no upper bound/gap. A zero primary gap does not prove remaining levels. Native CPU excludes missing rusage from errored/crashed/stopped children; RSS/cgroup figures are sampled, not isolated job limits.\n\nBefore/after outcomes:\n\n```json\n" + json.dumps(outcomes, indent=2) + "\n```\n"


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("before", type=Path)
    p.add_argument("after", type=Path)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    a.output.write_text(render(json.loads(a.before.read_text()), json.loads(a.after.read_text())))
