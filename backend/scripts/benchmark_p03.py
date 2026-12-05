"""Reproducible P03 research matrices and single-process Solver Hub receipts."""
import argparse
from collections import Counter
import cProfile
import hashlib
import json
import os
from pathlib import Path
import platform
import pstats
from random import Random
import resource
import time
import tracemalloc

from pydantic import ValidationError

from optimization import certification, hub, verifier
from optimization.canonical import ProblemIn, canonicalize, objective_key


P02_SHA256 = "158d184fab2f2ee30cab2426e772666e9e5fc45b7634f32c4dafb28c80ab73f9"
# Frozen before candidate development. Lengths are mm, prices are cents in the model.
FAMILIES = (
    ("development", "single-dense", 31801, 160, 24_000, (51, 27, 26, 23), "single", (3, 0, 0, 0), ("stock_count",)),
    ("development", "single-diverse", 31802, 210, 12_000, (), "single", (3, 2, 2, 0), ("stock_count",)),
    ("development", "finite-cost", 31803, 160, 9_000, (230, 450, 850, 1030, 1650), "finite", (3, 5, 5, 180), ("material_cost", "stock_count", "scrap_length")),
    ("development", "mixed-remnant", 31804, 170, 8_001, (230, 470, 910, 1290), "mixed", (3, 0, 6, 280), ("stock_count", "reusable_remnant")),
    ("development", "long-tail", 31805, 150, 35_000, (510, 670, 1200, 1920, 2380, 2900), "single", (4, 2, 2, 160), ("stock_count", "scrap_length")),
    ("held-out", "complementary", 31931, 188, 31_200, (521, 473, 327, 269, 201), "short", (2, 0, 0, 0), ("stock_count",)),
    ("held-out", "kerf-lattice", 31932, 220, 37_401, (480, 960, 1440, 1920, 2400), "single", (4, 7, 9, 250), ("stock_count",)),
    ("held-out", "finite-mixed", 31933, 216, 14_003, (310, 720, 940, 1210, 1740), "mixed", (3, 5, 7, 280), ("material_cost", "stock_count", "reusable_remnant")),
    ("held-out", "sparse-lengths", 31934, 340, 19_001, (), "single", (3, 0, 0, 0), ("stock_count",)),
    ("held-out", "repeated-threshold", 31935, 121, 18_303, (349, 499, 647, 784, 844), "short", (0, 0, 0, 185), ("stock_count",)),
    ("scale", "scale-1800", 32001, 1800, 200_000, (800, 1000, 1250, 1400, 1850, 2500), "single", (3, 0, 0, 0), ("stock_count",)),
    ("scale", "scale-2000", 32002, 2000, 250_000, (305, 605, 1010, 1295, 1570, 2110), "single", (3, 2, 5, 0), ("stock_count",)),
    ("scale", "scale-2500", 32003, 2500, 300_000, (480, 960, 1440, 1920, 2400), "single", (3, 0, 7, 0), ("stock_count",)),
)


def make_case(spec):
    group, name, seed, rows, quantity, lengths, stock_kind, rules, objectives = spec
    rng = Random(seed)
    weights = [rng.randint(1, (1000 if name == "long-tail" and i < 12 else 12)) for i in range(rows)]
    total = sum(weights)
    demands = [1 + (quantity - rows) * w // total for w in weights]
    for i in range(quantity - sum(demands)):
        demands[i] += 1
    materials = ("STEEL", "AL") if stock_kind == "mixed" else ("STEEL",)
    stocks = []
    for material in materials:
        if stock_kind in ("mixed", "finite"):
            stocks.append(dict(code=f"{material}-S4800", material=material, length_mm=4800,
                               quantity=max(12, quantity // 12), unit_cost=74))
        length = {"single-dense": 100}.get(name, 1000 if stock_kind == "short" else 6000)
        stocks.append(dict(code=f"{material}-S{length}", material=material, length_mm=length, unit_cost=105))
    parts = []
    for i, demand in enumerate(demands):
        length = lengths[i % len(lengths)] if lengths else rng.randint(21500, 274300) / 100
        parts.append(dict(code=f"{name}-{i:04}", material=materials[i % len(materials)],
                          length_mm=length, quantity=demand))
    problem = dict(stocks=stocks, parts=parts, objectives=list(objectives),
                   rules=dict(zip(("kerf_mm", "head_trim_mm", "tail_trim_mm", "min_remnant_mm"), rules)))
    return dict(id=name, group=group, seed=seed, problem=problem, mode="exact",
                time_limit_s=30 if group == "scale" else 10,
                qualified_budgets=[30, 120] if group == "scale" else [10])


def encoded(value):
    return (json.dumps(value, ensure_ascii=True, sort_keys=True, indent=2) + "\n").encode()


def freeze(matrix_path):
    raw = matrix_path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if digest != P02_SHA256:
        raise ValueError("frozen P02 matrix does not match")
    cases = [dict(c, group="historical", qualified_budgets=[c["time_limit_s"]])
             for c in json.loads(raw)["cases"]]
    return {"format": "lo-p03-matrix/1", "p02_sha256": digest, "cases": cases + list(map(make_case, FAMILIES))}


def cgroup_snapshot():
    root = Path("/sys/fs/cgroup")
    return {name: (root / name).read_text().strip() for name in (
        "cpu.max", "memory.max", "memory.swap.max", "memory.peak", "memory.events")
        if (root / name).is_file()}


def measured(case, label, budget, instrument=False, solvers=None):
    raw = case["problem"]
    try:
        cp = canonicalize(ProblemIn.model_validate(raw))
    except ValidationError as error:
        return dict(label=label, id=case["id"], budget_s=budget, outcome="contract_reject",
                    validation=[{"loc": list(e["loc"]), "type": e["type"]} for e in error.errors()])
    events = []
    start = time.monotonic()
    cpu = time.process_time()
    children = resource.getrusage(resource.RUSAGE_CHILDREN)
    before = cgroup_snapshot()
    if instrument:
        profiler = cProfile.Profile()
        tracemalloc.start()
        profiler.enable()
    outcome = hub.run(cp, mode=case["mode"], requested=solvers, time_limit=budget,
                      on_event=lambda e: events.append(dict(e, hub_s=round(time.monotonic() - start, 6))))
    wall = time.monotonic() - start
    own_cpu = time.process_time() - cpu
    child = resource.getrusage(resource.RUSAGE_CHILDREN)
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024
    profile = None
    if instrument:
        profiler.disable()
        _, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        stats = pstats.Stats(profiler)
        profile = {"python_tracemalloc_peak_bytes": peak, "cprofile": [
            {"location": name[0].split("/backend/")[-1], "line": name[1], "function": name[2],
             "calls": times[1], "cpu_or_wall_self_s": times[2], "cumulative_s": times[3]}
            for name, times in sorted(stats.stats.items(), key=lambda item: -item[1][3])[:45]]}
    result = outcome.get("plan")
    physical = verifier.verify_plan(cp, result) if result is not None else None
    proof = dict(outcome.get("certification", {}))
    checks = []
    for witness in proof.get("certificates", []):
        try:
            checks.append(certification.check_certificate(cp, witness))
        except certification.Uncertified:
            raise AssertionError("emitted certificate rejected by replay")
    if physical is not None and not physical["valid"]:
        raise AssertionError("invalid physical plan")
    prefix = proof.get("levels_proven", 0)
    if outcome["status"] == "GLOBAL_OPTIMAL" and prefix != len(cp["objectives"]):
        raise AssertionError("missing independently proven objective")
    if outcome["status"] == "PROVEN_INFEASIBLE" and not proof.get("infeasible"):
        raise AssertionError("infeasibility is unproven")
    # The raw result keeps certificates and measured attempts, but plans are
    # independently checked here and in the product receipts to limit IO.
    keys = ("strategy", "timings", "attempts", "status", "kpis", "bounds", "proof_basis", "best_solver")
    values = physical["objective_values"] if physical is not None else None
    return dict(label=label, id=case["id"], budget_s=budget, hash=cp["hash"], outcome="measured",
                metrics={k: outcome.get(k) for k in keys}, proof=proof, checks=checks,
                geometry=dict(parts=len(cp["parts"]), physical_pieces=sum(p["d"] for p in cp["parts"]),
                              classes=[list(k) + [v] for k, v in sorted(Counter(
                                  {(p["material"], p["l"]): sum(q["d"] for q in cp["parts"]
                                   if q["material"] == p["material"] and q["l"] == p["l"])
                                   for p in cp["parts"]}).items())], stocks=cp["stocks"], rules=cp["rules"],
                              objectives=cp["objectives"]),
                physical_valid=physical["valid"] if physical is not None else None, objective_values=values,
                objective_vector=objective_key(cp["objectives"], values) if values is not None else None,
                patterns=len(result["patterns"]) if result is not None else None,
                hub_wall_s=wall, hub_process_cpu_s=own_cpu,
                reaped_child_cpu_s=child.ru_utime + child.ru_stime - children.ru_utime - children.ru_stime,
                hub_process_highwater_rss_bytes=rss, child_process_max_rss_bytes=child.ru_maxrss * 1024,
                cgroup_before=before, cgroup_after=cgroup_snapshot(), events=events,
                instrumentation=profile, source=os.environ.get("LINEAROPT_BENCHMARK_SHA"),
                kernel=platform.release(), python=platform.python_version())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--matrix", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--freeze", action="store_true", help="validate P02 matrix and generate frozen combined matrix")
    parser.add_argument("--case")
    parser.add_argument("--budget", type=int)
    parser.add_argument("--label", default="baseline")
    parser.add_argument("--instrument", action="store_true")
    parser.add_argument("--solvers", nargs="+")
    args = parser.parse_args()
    if args.freeze:
        data = freeze(args.matrix)
    else:
        data = json.loads(args.matrix.read_bytes())
        items = [c for c in data["cases"] if c["id"] == args.case]
        if len(items) != 1:
            parser.error("pick one case from the frozen matrix")
        case = items[0]
        budget = args.budget if args.budget is not None else case["time_limit_s"]
        if budget not in case["qualified_budgets"]:
            parser.error("budget is outside the frozen matrix")
        data = measured(case, args.label, budget, args.instrument, args.solvers)
    args.output.write_bytes(encoded(data))
    print(f"{args.label} {args.case or 'frozen'} {data.get('outcome', len(data.get('cases', [])))}", flush=True)


if __name__ == "__main__":
    main()
