"""Freeze TASK 018-P04-R qualification inputs before tuning and run an isolated arm."""
import argparse
from functools import partial
from hashlib import sha256
from importlib.util import find_spec
import itertools
import json
from multiprocessing import active_children
from pathlib import Path
from random import Random
import sys
from time import monotonic, process_time

from benchmark_p04 import P02_MATRIX, P03_MATRIX, raw_problem, write_json

P04_MATRIX = "fb3babad4e01d68381f3202b8aec86c4f1a4bdfc19909befa0d30a4ec5feccbc"
PRIOR_SHA = "fe413c0ac61497f5def431d3690699768c59a81b"

# Name, seed, rows, distinct lengths per material, material count, pieces,
# stock variants per material, finite variants, objectives, budget, kerf/trim/remnant.
SPECS = (
    ("single-diverse-stock", 88031, 180, 167, 1, 21743, 1, 0, ("stock_count",), 5, (3.6, 7, 13, 0)),
    ("single-grouped-kerf", 88121, 480, 9, 1, 47981, 1, 0, ("stock_count", "scrap_length"), 5, (4.4, 11, 15, 0)),
    ("stock-with-remnants", 88211, 198, 41, 1, 14311, 4, 0, ("stock_count", "reusable_remnant"), 5, (2.8, 6, 14, 310)),
    ("finite-purchase-mix", 88301, 246, 54, 2, 29129, 8, 7, ("material_cost", "total_stock_length", "stock_count"), 5, (3.8, 9, 21, 0)),
    ("code-sensitive-support", 88339, 281, 13, 1, 18517, 40, 39, ("material_cost", "stock_count", "distinct_patterns"), 5, (3.1, 11, 17, 280)),
    ("short-exact-clearance", 88427, 100, 21, 2, 8003, 4, 3, ("stock_count", "scrap_length"), 3, (5, 15, 25, 120)),
    ("short-finite-purchase", 88549, 172, 49, 2, 18031, 15, 14, ("material_cost", "stock_count", "scrap_length"), 5, (2.6, 8, 11, 260)),
    ("mixed-residual-accounting", 88589, 310, 73, 3, 31417, 4, 3, ("total_stock_length", "scrap_length", "reusable_remnant"), 5, (4.1, 13, 19, 560)),
    ("grouped-stock-support", 88657, 794, 8, 2, 83021, 3, 2, ("stock_count", "distinct_patterns"), 5, (3.5, 9, 17, 140)),
    ("wide-stock-lattice", 88799, 1780, 5, 1, 217031, 1, 0, ("stock_count",), 30, (2, 16, 12, 0)),
    ("wide-additive-purchase", 88801, 1560, 21, 2, 187111, 4, 3, ("material_cost", "total_stock_length", "stock_count"), 30, (2.9, 10, 20, 0)),
    ("finite-stock-shortage", 88861, 128, 37, 2, 14009, 3, 3, ("stock_count", "material_cost"), 5, (3, 6, 23, 0)),
)

PERFORMANCE = (
    ("F12-1", 8, "hub", 0.05), ("F12-2", 10, "hub", 0.1), ("F12-3", 15, "hub", 0.05),
    ("mill-1800x200k", 30, "execution", 8), ("scale-2000", 30, "hub", 12.5),
    ("scale-2000", 120, "hub", 15), ("stocks200cost", 30, "hub", 1), ("held-cost-1800", 30, "execution", None),
)
FEATURES = {
    "budget": ["budget"], "memory": ["memory"], "collection": ["collection"],
    "tie": ["tie"], "primal": ["primal"],
}


def fixture(spec):
    name, seed, rows, classes, materials, pieces, variants, finite, goals, budget, rules = spec
    rng = Random(seed)
    lengths = [rng.sample(range(320, 2920, 13), classes) for _ in range(materials)]
    demand = [pieces // rows + (i < pieces % rows) for i in range(rows)]
    rng.shuffle(demand)
    parts = [dict(code=f"P{i:04}", material=f"M{i % materials}",
                  length_mm=lengths[i % materials][(i // materials) % classes], quantity=n)
             for i, n in enumerate(demand)]
    stocks = [dict(code=f"S{m:02}-{i:02}", material=f"M{m}",
                   length_mm=6000 + i * 19 + m * 31,
                   unit_cost=96 + (i * 7 + m * 13) % 37,
                   quantity=(2 if finite == variants else pieces // (materials * max(12, variants * 5)))
                   if i < finite else None)
              for m in range(materials) for i in range(variants)]
    constraints = [{"type": "max_pieces_per_pattern", "value": 4}] if budget == 3 else []
    return dict(id=name, seed=seed, mode="exact", qualified_budgets=[budget],
                problem=dict(parts=parts, stocks=stocks, objectives=list(goals), constraints=constraints, currency="TRY",
                             rules=dict(zip(("kerf_mm", "head_trim_mm", "tail_trim_mm", "min_remnant_mm"), rules))))


def verify_digest(path, digest):
    if sha256(path.read_bytes()).hexdigest() != digest:
        raise ValueError(f"Frozen matrix differs: {path.name}")


def freeze(args):
    for path, digest in ((args.p02_matrix, P02_MATRIX), (args.p03_matrix, P03_MATRIX), (args.p04_matrix, P04_MATRIX)):
        verify_digest(path, digest)
    permutations = [list(x) for x in itertools.permutations("BCD")]
    write_json(args.output, {
        "format": "lo-p04r-frozen/1",
        "frozen_baselines": {"p02_matrix": P02_MATRIX, "p03_matrix": P03_MATRIX,
                             "p04_matrix": P04_MATRIX, "p04_source_sha": PRIOR_SHA},
        "synthetic": True,
        "cases": [fixture(spec) for spec in SPECS],
        "protocol": {
            "critical_cases": ["finite-assembly", "separated-short"],
            "critical_budget_s": 5,
            "historical_cases": ["mono-batch", "finite-assembly", "separated-short", "remnant-orders"],
            "historical_orders": [["B", "C"], ["C", "B"]],
            "quality_orders": (permutations * 2)[:10],
            "held_out_orders": [permutations[i] for i in (0, 3, 4)],
            "performance_orders": [["C", "D"], ["D", "C"], ["C", "D"], ["D", "C"], ["C", "D"]],
            "performance_cases": list(PERFORMANCE),
            "quality": {
                "minimize_normalized_lexicographic_vectors": True,
                "median": "observed upper middle after lexicographic sorting; never mix objectives between samples",
                "feasibility": "no lost plan, false infeasibility, physical or replay failure",
                "proof": "no lost independent prefix or weaker certified lower bound for the same valid fixed prefix",
                "median_gate": "D must equal or improve the better observed median of B and C on each case",
                "worst_gate": "D worst must be no worse than the worse observed B or C worst",
                "variability": "B/B and C/C use all unordered same-arm independent runs; normalized unequal-vector fraction is the prespecified reference disagreement rate",
                "pairs": "frequency D worse than the better same-block reference must not exceed the larger B/B or C/C disagreement rate; every loss must be within the total reference quality envelope",
                "missing_receipt": "open",
                "historical_records": "report first and repeat runs separately, never overwrite earlier negative evidence",
            },
            "resource": "Linux v2, 4 vCPU, 9 GiB, zero swap, pinned Python and native dependencies, one serial trial at a time",
        },
    })


def trace_proofs():
    """Observe proof and child CPU overlap in a separate diagnostic run."""
    from optimization import certification

    observed = {"early": [], "pricing": []}
    old_farley = certification._farley_candidate
    baseline = monotonic()

    def cpu_usage():
        return int(next(line.split()[1] for line in Path("/sys/fs/cgroup/cpu.stat").read_text().splitlines()
                        if line.startswith("usage_usec ")))

    def probe(cp, initial, key, duals, purchase, end, cancelled, **kwargs):
        started = monotonic()
        cpu, usage = process_time(), cpu_usage()
        children = active_children()
        outcome = old_probe(cp, initial, key, duals, purchase, end, cancelled, **kwargs)
        observed["early"].append({
            "offset_s": started-baseline, "wall_s": monotonic()-started,
            "parent_cpu_s": process_time()-cpu, "cgroup_cpu_s": (cpu_usage()-usage)/1e6,
            "running_children_before": len(children), "finished_children_during": sum(p.exitcode is not None for p in children),
            "objective_vector": list(key), "proof_levels": outcome["levels_proven"] if outcome else None,
            "primary_lower": outcome.get("primary_lower") if outcome else None,
        })
        return outcome

    def farley(cp, objective, profits, separated, integer_pricing, checkpoint=lambda: None):
        source = sha256(json.dumps([cp["hash"], objective, profits, separated, integer_pricing],
                                  separators=(",", ":")).encode()).hexdigest()
        started = monotonic()
        try:
            return old_farley(cp, objective, profits, separated, integer_pricing, checkpoint)
        finally:
            observed["pricing"].append({"witness": source, "objective": objective, "offset_s": started-baseline,
                                         "wall_s": monotonic()-started})

    if find_spec("optimization.exact_p04") is not None:
        from optimization import exact_p04

        old_probe = exact_p04.incumbent_proof
        exact_p04.incumbent_proof = probe
    certification._farley_candidate = farley
    return observed


def measure(args):
    for path, digest in ((args.p03_matrix, P03_MATRIX), (args.p04_matrix, P04_MATRIX), (args.new_matrix, args.frozen_hash)):
        verify_digest(path, digest)
    sys.path[:0] = [str(args.source), str(args.source / "scripts"), str(args.p03_scripts)]
    from benchmark_p03 import cgroup_snapshot, measured
    from execution_process import arm_subreaper
    from profile_certified_gap import fixture_006c
    from profile_exact_engine import measure as measure_execution

    caps = cgroup_snapshot()
    assert tuple(caps.get(k) for k in ("cpu.max", "memory.max", "memory.swap.max")) == ("400000 100000", "9663676416", "0")
    if args.scope == "execution":
        arm_subreaper()
        result = measure_execution(args.case, args.budget, args.round, canonical=fixture_006c(args.case))
    else:
        observed = trace_proofs() if args.trace else None
        cases = [c for path in (args.p03_matrix,args.p04_matrix,args.new_matrix)
                 for c in json.loads(path.read_bytes())["cases"] if c["id"] == args.case]
        if args.case == "stocks200cost":
            cases.append(dict(id=args.case, mode="portfolio", qualified_budgets=[30],
                              problem=json.loads(args.stocks.read_bytes())["raw"]))
        if args.case in ("mill-1800x200k", "held-cost-1800"):
            cp = fixture_006c(args.case)
            raw = raw_problem(cp)
            from optimization.canonical import ProblemIn, canonicalize
            assert canonicalize(ProblemIn.model_validate(raw)) == cp
            cases.append(dict(id=args.case, mode="exact", qualified_budgets=[30], problem=raw))
        assert len(cases) == 1 and args.budget in cases[0]["qualified_budgets"]
        if args.feature:
            from optimization import hub
            hub.run = partial(hub.run, quality_features=frozenset(FEATURES[args.feature]))
        result = measured(cases[0], args.arm, args.budget, False,
                          ["exact","highs"] if args.case == "stocks200cost" else None)
        if observed is not None:
            result["proof_trace"] = observed
    result.update(source_sha=args.revision, arm=args.arm, order=args.round, scope=args.scope,
                  case=args.case, budget_s=args.budget, feature=args.feature, cgroup_after=cgroup_snapshot())
    assert not args.output.exists()
    write_json(args.output, result)
    print(args.arm, args.case, args.budget, args.round, args.feature or "full",
          result.get("hub_wall_s", result.get("wall_s")), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--freeze", action="store_true")
    for name in ("p02-matrix","p03-matrix","p04-matrix","new-matrix","stocks","source","p03-scripts","output"):
        parser.add_argument("--"+name,type=Path)
    parser.add_argument("--frozen-hash")
    parser.add_argument("--case")
    parser.add_argument("--scope", choices=("hub","execution"), default="hub")
    parser.add_argument("--trace", action="store_true")
    parser.add_argument("--feature", choices=tuple(FEATURES))
    parser.add_argument("--budget", type=int)
    parser.add_argument("--round", type=int)
    parser.add_argument("--arm")
    parser.add_argument("--revision")
    args = parser.parse_args()
    (freeze if args.freeze else measure)(args)


if __name__ == "__main__":
    main()
