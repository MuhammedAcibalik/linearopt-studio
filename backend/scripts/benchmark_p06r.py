"""P06-R qualification runner, 12-case final held-out matrix generator, and programmatic auditor."""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import heapq
from itertools import combinations
import json
import math
import multiprocessing as mp
from pathlib import Path
import platform
from random import Random
import resource
from statistics import median
import sys
import time

FROZEN_INPUTS = {
    "case-matrix.json": "158d184fab2f2ee30cab2426e772666e9e5fc45b7634f32c4dafb28c80ab73f9",
    "LinearOpt_TASK018_P03_Benchmark_Matrix.json": "59a5a8dda7897ca9b1b39dfbd4125e3d88c0e01864a2e7dcdf0fa4f800499414",
    "p04-matrix.json": "fb3babad4e01d68381f3202b8aec86c4f1a4bdfc19909befa0d30a4ec5feccbc",
    "p04r-frozen-heldout.json": "9fa0ac5aef95733888693801ea8cad56e5108d6a7566fb33c1754c7e806cc3fb",
    "p04r2-frozen-heldout.json": "c32e3f38477e590f8f09006b12db75944263dc7575e46ce0829ddff901891c5e",
    "p04r3-frozen-heldout.json": "92ec0bdf9d5a0650fbc2fa2bcc01c633455ff9aac1c53eece06461882f49b40b",
    "stocks200cost.json": "715214fe8da7098f7b367fa9845f3e2183c78bdae3fc8daa24ea351c76e79714",
    "p06-frozen-qualification.json": "3d1f78d832559ffebf686033381a14d3a916ac016bdf964a87f595ce0f0b819c",
}

EXPECTED_REVISIONS = {
    "B": ("9e94304062efda9cff85574527474c850739ec87", "k-p03-v1"),
    "C": ("fe413c0ac61497f5def431d3690699768c59a81b", "k-p04-v1"),
    "D": ("da93e34e1b28ae56621304bec650eeb3ac4e66e2", "k-p04-r-v1"),
    "E": ("b213915ba0f2a39121b59496e8a845103046396a", "k-p04-r2-v1"),
    "P05": ("9310a650adb3495c52cdf814a2505776009051c6", "k-p04-r2-v1"),
    "G": ("f0bfd2e5f40f4a9377a93c9b2d0003bc649b2fd3", "k-p06-v1"),
}

CRITICAL_PERFORMANCE = (
    ("F12-1", 8, "hub", 0.05),
    ("F12-2", 10, "hub", 0.10),
    ("F12-3", 15, "hub", 0.05),
    ("mill-1800x200k", 30, "execution", 8.0),
    ("scale-2000", 30, "hub", 12.5),
    ("scale-2000", 120, "hub", 15.0),
    ("stocks200cost", 30, "hub", 1.0),
    ("held-cost-1800", 30, "execution", None),
)

QUALITY_TARGETS = (
    ("separated-short", 5, "hub"),
    ("short-multimaterial-lots", 5, "hub"),
    ("trimmed-lot-mix", 5, "hub"),
    ("r3-support-batch", 5, "hub"),
    ("finite-assembly", 5, "hub"),
    ("p06-ho-distinct-patterns-short", 3, "hub"),
)

CRITICAL_CONTRACTS = {
    "F12-1": {"vector": [13889], "levels": 1, "status": "GLOBAL_OPTIMAL"},
    "F12-2": {"vector": [21819], "levels": 1, "status": "GLOBAL_OPTIMAL"},
    "F12-3": {"vector": [17106], "levels": 1, "status": "GLOBAL_OPTIMAL"},
    "mill-1800x200k": {"vector": [832032000, 40908240000, 69336], "levels": 3, "status": "GLOBAL_OPTIMAL"},
    "scale-2000": {"max_vector": [48537], "primary_lower_floor": 47856},
    "stocks200cost": {
        "max_vector": [990736, 7288, 3613630192, 49740092, 1575],
        "min_levels": 3,
        "conditional_scrap_prefix": [990736, 7288, 3613630192],
        "conditional_scrap_floor": 49676000,
    },
    "held-cost-1800": {
        "max_vector": [866617300, 41338900000, 69328],
        "primary_lower_floor": 831939000,
    },
}

QUALITY_CEILINGS = {
    "finite-assembly": {"median_ceiling": [46220400, 4094, 286], "worst_ceiling": [46220400, 4094, 287]},
    "separated-short": {
        "median_ceiling": [85699700, 4361726800, 7498],
        "primary_lower_floor": 84565300,
    },
    "short-multimaterial-lots": {
        "archived_d_median": [60003500, 3436353800, 5600],
        "archived_d_worst": [60003500, 3436353800, 5600],
    },
    "trimmed-lot-mix": {
        "archived_d_median": [40877600, 2242210400, 3740],
        "archived_d_worst": [40884000, 2242883400, 3741],
    },
    "r3-support-batch": {
        "archived_d_median": [72981200, 7004, 274],
        "archived_d_worst": [72981200, 7004, 275],
        "a_cost_ref": 72156200,
    },
    "p06-ho-distinct-patterns-short": {
        "primary_lower_floor": 3973,
        "a_ref_vector": [4079, 73265300, 175],
        "q1_target": [4079, 44201000, 175],
    },
}

# Brand-new synthetic held-out specs (seeds 98003..98073, disjoint from all prior seeds).
# Fields: name, seed, rows, classes, materials, pieces, offers, finite, shape, spread,
#         objectives, budget, rules(k,h,t,rmin), max_pieces_per_pattern, infeas_kind
HELDOUT_P06R_SPECS = (
    ("p06r-ho-cost-short-multimat", 98003, 210, 43, 3, 19200, 9, 6, "mixed", 26,
     ("material_cost", "total_stock_length", "stock_count"), 5, (3.2, 6, 8, 0), None, None),
    ("p06r-ho-cost-trim-lots", 98009, 196, 41, 3, 13400, 9, 6, "mixed", 21,
     ("material_cost", "total_stock_length", "stock_count"), 5, (3.2, 16, 29, 0), None, None),
    ("p06r-ho-stock-scrap-support-3s", 98013, 148, 16, 2, 13100, 4, 2, "mixed", 18,
     ("stock_count", "scrap_length", "distinct_patterns"), 3, (3.0, 5, 7, 0), None, None),
    ("p06r-ho-cost-support-5s", 98019, 250, 19, 2, 20800, 6, 4, "mixed", 16,
     ("material_cost", "stock_count", "distinct_patterns"), 5, (3.6, 12, 18, 0), None, None),
    ("p06r-ho-remnant-max-rmin", 98027, 240, 29, 2, 16800, 4, 2, "mixed", 19,
     ("stock_count", "reusable_remnant", "distinct_patterns"), 10, (3.4, 9, 14, 250), None, None),
    ("p06r-ho-cost-scrap-rmin", 98033, 265, 37, 2, 18200, 6, 3, "mixed", 23,
     ("material_cost", "scrap_length", "reusable_remnant"), 10, (3.2, 7, 11, 200), None, None),
    ("p06r-ho-max-pieces-finite", 98039, 155, 27, 2, 10800, 4, 2, "mixed", 15,
     ("stock_count", "material_cost", "distinct_patterns"), 10, (3.0, 6, 6, 0), 4, None),
    ("p06r-ho-thin-price-spread-5s", 98043, 230, 45, 2, 18900, 6, 4, "mixed", 5,
     ("material_cost", "total_stock_length", "stock_count"), 5, (3.2, 5, 8, 0), None, None),
    ("p06r-ho-code-identity-high-mult", 98051, 360, 14, 2, 29400, 6, 3, "short", 20,
     ("material_cost", "stock_count", "distinct_patterns"), 5, (3.0, 6, 9, 0), None, None),
    ("p06r-ho-wide-scale-1500", 98057, 1500, 23, 2, 172000, 4, 2, "large", 21,
     ("stock_count", "scrap_length"), 30, (3.2, 8, 10, 0), None, None),
    ("p06r-ho-infeasible-quota", 98061, 95, 21, 2, 6800, 4, 4, "mixed", 17,
     ("material_cost", "stock_count"), 5, (3.2, 6, 9, 0), None, "finite_shortage"),
    ("p06r-ho-infeasible-length", 98071, 64, 17, 1, 4400, 2, 0, "mixed", 11,
     ("stock_count",), 5, (3.5, 11, 13, 0), None, "length_overflow"),
)


def _cgroup_snapshot():
    root = Path("/sys/fs/cgroup")
    return {
        name: (root / name).read_text().strip()
        for name in ("cpu.max", "memory.max", "memory.swap.max", "memory.peak", "memory.events")
        if (root / name).is_file()
    }


def _assert_linux_isolation():
    caps = _cgroup_snapshot()
    actual = (caps.get("cpu.max"), caps.get("memory.max"), caps.get("memory.swap.max"))
    expected = ("400000 100000", "9663676416", "0")
    if actual != expected:
        raise RuntimeError(f"Expected isolated Linux 4 vCPU / 9 GiB / 0 swap cgroup v2, got {actual}")
    return caps


def _build_heldout_case(spec):
    (name, seed, rows, classes, materials, pieces, offers, finite, shape, spread,
     goals, budget, rules_tup, maxp, infeas_kind) = spec
    rng = Random(seed)
    grids = {
        "mixed": range(317, 3190, 17),
        "large": range(3041, 4980, 23),
        "short": range(131, 1620, 11),
    }
    lengths = [rng.sample(grids[shape], classes) for _ in range(materials)]
    demand = [pieces // rows + (i < pieces % rows) for i in range(rows)]
    rng.shuffle(demand)
    parts = [
        {
            "code": f"P06R-{i:04}",
            "length_mm": lengths[i % materials][(i // materials) % classes],
            "quantity": qty,
            "material": f"M{i % materials}",
        }
        for i, qty in enumerate(demand)
    ]
    mat_offers = max(1, offers // materials)
    stocks = []
    idx = 0
    for m in range(materials):
        for o in range(mat_offers):
            if idx >= offers:
                break
            is_fin = idx < finite
            qty = None
            if is_fin:
                if infeas_kind == "finite_shortage":
                    qty = max(4, pieces // (materials * 42))
                else:
                    qty = max(14, pieces // (materials * (17 + 4 * o)))
            stocks.append({
                "code": f"S06R-{m:02}-{o:02}",
                "length_mm": 5580 + o * 143 + m * 59,
                "quantity": qty,
                "unit_cost": 101 + ((idx * 19 + m * 13) % spread),
                "material": f"M{m}",
            })
            idx += 1
        if infeas_kind != "finite_shortage" and not any(
            s["material"] == f"M{m}" and s["quantity"] is None for s in stocks
        ):
            stocks.append({
                "code": f"S06R-{m:02}-U",
                "length_mm": 6090 + m * 79,
                "quantity": None,
                "unit_cost": 101 + spread + 9 + m * 5,
                "material": f"M{m}",
            })
    if infeas_kind == "length_overflow":
        parts[0]["length_mm"] = max(s["length_mm"] for s in stocks) - 10
    rules = {
        "kerf_mm": rules_tup[0],
        "head_trim_mm": rules_tup[1],
        "tail_trim_mm": rules_tup[2],
        "min_remnant_mm": rules_tup[3],
    }
    constraints = [{"type": "max_pieces_per_pattern", "value": maxp}] if maxp is not None else []
    return {
        "id": name,
        "group": "p06r-heldout",
        "seed": seed,
        "mode": "exact",
        "expected_feasible": infeas_kind is None,
        "qualified_budgets": [budget],
        "problem": {
            "parts": parts,
            "stocks": stocks,
            "objectives": list(goals),
            "rules": rules,
            "constraints": constraints,
            "currency": "TRY",
        },
    }


def cmd_freeze(args):
    mdir = args.matrices_dir.resolve()
    prior_hashes = {}
    seen_hashes = set()
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from optimization import certification
    from optimization.canonical import ProblemIn, canonicalize

    for name, expected in FROZEN_INPUTS.items():
        raw = (mdir / name).read_bytes()
        actual = sha256(raw).hexdigest()
        if actual != expected:
            raise ValueError(f"Frozen matrix hash mismatch for {name}: {actual} != {expected}")
        prior_hashes[name] = actual
        doc = json.loads(raw)
        if name == "stocks200cost.json":
            cp = canonicalize(ProblemIn.model_validate(doc["raw"]))
            seen_hashes.add(cp["hash"])
        else:
            for c in doc.get("cases", []):
                try:
                    seen_hashes.add(canonicalize(ProblemIn.model_validate(c["problem"]))["hash"])
                except Exception:
                    seen_hashes.add(sha256(json.dumps(c["problem"], sort_keys=True).encode()).hexdigest())

    heldout = []
    for spec in HELDOUT_P06R_SPECS:
        case = _build_heldout_case(spec)
        cp = canonicalize(ProblemIn.model_validate(case["problem"]))
        if cp["hash"] in seen_hashes:
            raise AssertionError(f"Canonical hash collision on held-out case {case['id']}")
        seen_hashes.add(cp["hash"])
        init = certification.initial_proof(cp)
        if case["expected_feasible"]:
            assert init["guarantee"] != "independent_infeasibility", f"Unexpected infeasibility in {case['id']}"
        else:
            assert init["guarantee"] == "independent_infeasibility", f"Expected independent infeasibility in {case['id']}"
        case["canonical_hash"] = cp["hash"]
        case["parts_count"] = len(cp["parts"])
        case["pieces_count"] = sum(p["d"] for p in cp["parts"])
        heldout.append(case)

    payload = {
        "format": "lo-p06r-frozen/1",
        "synthetic": True,
        "previous_matrix_sha256": prior_hashes,
        "cases": heldout,
        "protocol": {
            "resource": {"cpu": 4, "memory_bytes": 9663676416, "swap_bytes": 0, "trials_serial": True},
            "arms": {
                "A": {"label": "Default Exact/Solver Hub (unset research mode)"},
                "B": {"label": "Frozen P03 (9e943040, k-p03-v1)", "sha": EXPECTED_REVISIONS["B"][0]},
                "C": {"label": "Frozen P04 (fe413c0a, k-p04-v1)", "sha": EXPECTED_REVISIONS["C"][0]},
                "D": {"label": "Frozen P04-R (da93e34e, k-p04-r-v1)", "sha": EXPECTED_REVISIONS["D"][0]},
                "E": {"label": "Frozen P04-R2 (b213915b, k-p04-r2-v1)", "sha": EXPECTED_REVISIONS["E"][0]},
                "G": {"label": "Frozen P06-D (f0bfd2e5, k-p06-v1)", "sha": EXPECTED_REVISIONS["G"][0]},
                "H": {"label": "P06-R Candidate (k-p06-r-v1)"},
                "FFD": {"label": "Deterministic First-Fit Decreasing reference"},
                "BFD": {"label": "Deterministic Best-Fit Decreasing reference"},
                "HIGHS": {"label": "Standalone HiGHS pattern MIP adapter"},
                "ORTOOLS": {"label": "Standalone OR-Tools CP-SAT Kantorovich adapter"},
            },
            "quality_targets": QUALITY_TARGETS,
            "critical_performance": CRITICAL_PERFORMANCE,
            "critical_contracts": CRITICAL_CONTRACTS,
            "quality_ceilings": QUALITY_CEILINGS,
            "heldout_cases": [c["id"] for c in heldout],
            "acceptance": {
                "median": "observed upper middle of complete canonical minimization vectors (keys[len(keys)//2])",
                "negative_objective_handling": "reusable_remnant is negated internally in canonical minimization keys",
                "proof": "zero physical/replay errors; zero prefix or certified bound loss on shared valid prefix",
                "deadline": "zero budget_exceeded and raw wall_s <= cap_s on P06-R early proof attempts",
            },
        },
    }
    encoded = (json.dumps(payload, ensure_ascii=True, sort_keys=True, indent=2) + "\n").encode("utf-8")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_bytes(encoded)
    digest = sha256(encoded).hexdigest()
    print(json.dumps({"frozen_output": str(args.output), "sha256": digest, "heldout_cases": len(heldout)}))


def _load_case(matrices_dir, custom_matrix, case_id, source_path):
    if custom_matrix and custom_matrix.is_file():
        for c in json.loads(custom_matrix.read_bytes())["cases"]:
            if c["id"] == case_id:
                return c
    if case_id == "stocks200cost":
        raw = json.loads((matrices_dir / "stocks200cost.json").read_bytes())["raw"]
        return {"id": "stocks200cost", "mode": "portfolio", "qualified_budgets": [30], "problem": raw}
    if case_id in ("mill-1800x200k", "held-cost-1800"):
        sys.path.insert(0, str(source_path / "scripts"))
        from benchmark_p04 import raw_problem
        from profile_certified_gap import fixture_006c
        from optimization.canonical import ProblemIn, canonicalize

        cp = fixture_006c(case_id)
        raw = raw_problem(cp)
        assert canonicalize(ProblemIn.model_validate(raw)) == cp
        return {"id": case_id, "mode": "exact", "qualified_budgets": [30], "problem": raw}
    for fname in (
        "p06-frozen-qualification.json",
        "p04r3-frozen-heldout.json",
        "p04r2-frozen-heldout.json",
        "p04r-frozen-heldout.json",
        "p04-matrix.json",
        "LinearOpt_TASK018_P03_Benchmark_Matrix.json",
        "case-matrix.json",
    ):
        fpath = matrices_dir / fname
        if not fpath.is_file():
            continue
        table = json.loads(fpath.read_bytes())
        for c in table.get("cases", []):
            if c["id"] == case_id:
                if "qualified_budgets" not in c and "time_limit_s" in c:
                    c = {**c, "qualified_budgets": [c["time_limit_s"]]}
                return c
    raise KeyError(f"Unknown qualification case: {case_id}")


def _run_greedy_fit(cp, strategy, budget):
    parts, stocks = cp["parts"], cp["stocks"]
    maxp = cp["constraints"].get("max_pieces_per_pattern", 10**18)
    avail = [s["avail"] for s in stocks]
    first_obj = cp["objectives"][0]
    started = time.monotonic()
    cpu0 = time.process_time()

    def stock_rank(s):
        st = stocks[s]
        if first_obj == "material_cost":
            return (st["cost"], -st["C"], s)
        if first_obj == "total_stock_length":
            return (st["C"], st["cost"], s)
        return (-st["C"], st["cost"], s)

    order = sorted(range(len(parts)), key=lambda i: (-parts[i]["w"], -parts[i]["l"], i))
    active = defaultdict(dict)
    bars = []
    for i in order:
        p = parts[i]
        w, rem_q, mat = p["w"], p["d"], p["material"]
        mat_active = active[mat]
        while rem_q:
            if time.monotonic() - started >= budget:
                return {"status": "NOT_APPLICABLE", "outcome": "not_applicable",
                        "not_applicable_reason": f"{strategy} exceeded time budget ({budget}s)"}
            choices = [(free, slots) for (free, slots), heap in mat_active.items() if free >= w and slots > 0 and heap]
            if choices:
                chosen_key = min(choices, key=(lambda x: mat_active[x][0]) if strategy == "FFD" else (lambda x: (x[0], mat_active[x][0])))
                heap = mat_active[chosen_key]
                j = heapq.heappop(heap)
                if not heap:
                    del mat_active[chosen_key]
                free, slots = chosen_key
                bar = bars[j]
            else:
                possible = [s for s, st in enumerate(stocks)
                            if st["material"] == mat and st["C"] >= w and avail[s] != 0]
                if not possible:
                    return {"status": "NOT_APPLICABLE", "outcome": "not_applicable",
                            "not_applicable_reason": f"{strategy} exhausted compatible stock for part {p['code']}"}
                s = min(possible, key=stock_rank)
                if avail[s] is not None:
                    avail[s] -= 1
                j = len(bars)
                bar = [s, Counter(), stocks[s]["C"], 0]
                bars.append(bar)
                free, slots = stocks[s]["C"], maxp
            take = min(rem_q, free // w, slots)
            bar[1][i] += take
            new_free = free - take * w
            new_slots = slots - take
            bar[2] = new_free
            bar[3] += take
            rem_q -= take
            if new_slots > 0 and new_free > 0:
                heapq.heappush(mat_active.setdefault((new_free, new_slots), []), j)

    from optimization import sparse_plan

    counts_map = Counter((s, tuple(sorted(c.items()))) for s, c, _, _ in bars)
    if len(parts) >= 200 or len(counts_map) > 5000:
        plan = sparse_plan.SparsePlan(len(parts), tuple((s, items, reps) for (s, items), reps in counts_map.items()))
    else:
        n_parts = len(parts)
        plan = []
        for (s, items), reps in counts_map.items():
            vec = [0] * n_parts
            for idx, q in items:
                vec[idx] = q
            plan.append((s, tuple(vec), reps))
    return {"status": "feasible", "plan": plan, "wall_s": time.monotonic() - started, "cpu_s": time.process_time() - cpu0}


def _standalone_worker(key, cp, budget, mailbox_path):
    from optimization.solver_process import MIB
    from optimization import hub
    mem = hub.SOLVER_MEMORY_MB[key] * MIB
    resource.setrlimit(resource.RLIMIT_AS, (mem, mem))
    t0 = time.monotonic()
    cpu0 = time.process_time()
    mod = hub.importlib.import_module(hub.SOLVERS[key]["module"])
    try:
        res = mod.solve(cp, budget, None)
    except MemoryError:
        res = {"status": "resource_limited", "reason": "MemoryError"}
    except Exception as exc:
        res = {"status": "error", "reason": type(exc).__name__}
    wall = time.monotonic() - t0
    cpu = time.process_time() - cpu0
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024
    if res.get("plan") is not None:
        pub, rep, okey = hub._evaluate(cp, res["plan"])
        res["verified_valid"] = okey is not None
        res["objective_values"] = rep["objective_values"] if okey is not None else None
        res["objective_vector"] = list(okey) if okey is not None else None
        res["patterns"] = len(pub["patterns"]) if pub else None
        res.pop("plan", None)
    res.update(wall_s=wall, cpu_s=cpu, rss_bytes=rss, version=mod.version() if hasattr(mod, "version") else key)
    Path(mailbox_path).write_text(json.dumps(res), encoding="utf-8")


def _vector(values):
    if not values:
        return None
    if isinstance(values[0], dict):
        return [-x["value"] if x["key"] == "reusable_remnant" else x["value"] for x in values]
    return list(values)


def _cgroup_cpu_usec():
    p = Path("/sys/fs/cgroup/cpu.stat")
    if not p.is_file():
        return None
    for line in p.read_text().splitlines():
        if line.startswith("usage_usec "):
            return int(line.split()[1])
    return None


def cmd_measure(args):
    caps_before = _assert_linux_isolation()
    src = args.source.resolve()
    sys.path[:0] = [str(src), str(src / "scripts")]

    from optimization import certification, hub, solver_process, verifier
    from optimization.canonical import ProblemIn, canonicalize, objective_key
    import execution_process

    if Path(hub.__file__).resolve().parent.parent != src or Path(execution_process.__file__).resolve().parent != src:
        raise RuntimeError(f"Source isolation mismatch: hub={hub.__file__}, expected root={src}")

    if args.arm in EXPECTED_REVISIONS:
        exp_sha, exp_mode = EXPECTED_REVISIONS[args.arm]
        if args.revision != exp_sha or solver_process.exact_research_mode() != exp_mode:
            raise RuntimeError(f"Arm {args.arm} expected sha={exp_sha}, mode={exp_mode}; got {args.revision}, {solver_process.exact_research_mode()}")
    elif args.arm == "H":
        if solver_process.exact_research_mode() != "k-p06-r-v1":
            raise RuntimeError(f"Arm H requires LINEAROPT_EXACT_RESEARCH_MODE=k-p06-r-v1, got {solver_process.exact_research_mode()}")
    else:
        if solver_process.exact_research_mode() is not None:
            raise RuntimeError(f"Arm {args.arm} must run with unset research mode")

    row = _load_case(args.matrices_dir.resolve(), args.matrix.resolve() if args.matrix else None, args.case, src)
    assert args.budget in row["qualified_budgets"], (args.case, args.budget, row["qualified_budgets"])
    cp = canonicalize(ProblemIn.model_validate(row["problem"]))

    cpu_before = _cgroup_cpu_usec()
    t0 = time.monotonic()

    if args.arm in ("FFD", "BFD"):
        raw = _run_greedy_fit(cp, args.arm, args.budget)
        if raw["status"] == "NOT_APPLICABLE":
            out = {
                "outcome": "not_applicable", "not_applicable_reason": raw["not_applicable_reason"],
                "metrics": {"status": "NOT_APPLICABLE"}, "physical_valid": None, "objective_vector": None,
                "objective_values": None, "patterns": None, "proof": {"levels_proven": 0}, "checks": [],
                "hub_wall_s": round(time.monotonic() - t0, 6),
                "geometry": {"parts": len(cp["parts"]), "physical_pieces": sum(p["d"] for p in cp["parts"]), "objectives": cp["objectives"]},
            }
        else:
            pub, rep, okey = hub._evaluate(cp, raw["plan"])
            if okey is None or not rep["valid"]:
                raise AssertionError(f"{args.arm} produced invalid plan: {rep}")
            out = {
                "outcome": "measured",
                "metrics": {"status": "FEASIBLE_NOT_PROVEN", "timings": {"total_s": round(raw["wall_s"], 6), "first_feasible_s": round(raw["wall_s"], 6)},
                            "kpis": hub._kpis(cp, rep["objective_values"]), "attempts": [], "strategy": {"selected": [args.arm.lower()]}, "best_solver": args.arm.lower()},
                "proof": {"levels_proven": 0, "guarantee": "unproven", "certificates": [], "conditional_bounds": []},
                "checks": [], "physical_valid": True, "objective_values": rep["objective_values"],
                "objective_vector": list(okey), "patterns": len(pub["patterns"]),
                "hub_wall_s": round(raw["wall_s"], 6), "hub_process_cpu_s": round(raw["cpu_s"], 6),
                "reaped_child_cpu_s": 0.0, "hub_process_highwater_rss_bytes": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024,
                "child_process_max_rss_bytes": 0,
                "geometry": {"parts": len(cp["parts"]), "physical_pieces": sum(p["d"] for p in cp["parts"]), "objectives": cp["objectives"]},
            }
    elif args.arm in ("HIGHS", "ORTOOLS"):
        skey = "highs" if args.arm == "HIGHS" else "ortools"
        missing = sorted(hub.unsupported_requirements(cp, skey))
        if missing:
            out = {
                "outcome": "not_applicable", "not_applicable_reason": f"unsupported: {missing}",
                "metrics": {"status": "NOT_APPLICABLE"}, "physical_valid": None, "objective_vector": None,
                "objective_values": None, "patterns": None, "proof": {"levels_proven": 0}, "checks": [],
                "hub_wall_s": round(time.monotonic() - t0, 6),
                "geometry": {"parts": len(cp["parts"]), "physical_pieces": sum(p["d"] for p in cp["parts"]), "objectives": cp["objectives"]},
            }
        else:
            import tempfile
            ctx = mp.get_context("spawn")
            with tempfile.NamedTemporaryFile(suffix=".json", delete=False) as tf:
                mpath = tf.name
            try:
                p = ctx.Process(target=_standalone_worker, args=(skey, cp, args.budget, mpath))
                p.start()
                p.join(timeout=args.budget + 15)
                if p.is_alive():
                    p.terminate(); p.join(2)
                    if p.is_alive(): p.kill()
                    res = {"status": "timeout", "reason": "standalone_timeout"}
                elif p.exitcode != 0 or not Path(mpath).is_file() or Path(mpath).stat().st_size == 0:
                    res = {"status": "crashed" if p.exitcode else "error", "reason": f"exit_code={p.exitcode}"}
                else:
                    res = json.loads(Path(mpath).read_text(encoding="utf-8"))
            finally:
                Path(mpath).unlink(missing_ok=True)
            st = res.get("status")
            if st == "incompatible":
                out = {"outcome": "not_applicable", "not_applicable_reason": res.get("reason", "incompatible"),
                       "metrics": {"status": "NOT_APPLICABLE", "timings": {"total_s": round(res.get("wall_s", 0), 6)}},
                       "physical_valid": None, "objective_vector": None, "objective_values": None, "patterns": None,
                       "proof": {"levels_proven": 0}, "checks": [], "hub_wall_s": round(res.get("wall_s", time.monotonic() - t0), 6),
                       "geometry": {"parts": len(cp["parts"]), "physical_pieces": sum(p["d"] for p in cp["parts"]), "objectives": cp["objectives"]}}
            elif res.get("verified_valid") is True:
                out = {"outcome": "measured",
                       "metrics": {"status": "FEASIBLE_NOT_PROVEN", "timings": {"total_s": round(res["wall_s"], 6), "first_feasible_s": res.get("first_feasible_s")},
                                   "kpis": hub._kpis(cp, res["objective_values"]),
                                   "attempts": [{"solver": skey, "outcome": st, "solver_reported_levels": res.get("levels_proven", 0), "cpu_s": res.get("cpu_s"), "peak_rss_mb": round(res.get("rss_bytes", 0) / 1048576, 1)}],
                                   "strategy": {"selected": [skey], "standalone_no_independent_certificate": True}, "best_solver": skey},
                       "proof": {"levels_proven": 0, "guarantee": "unproven", "certificates": [], "conditional_bounds": []},
                       "checks": [], "physical_valid": True, "objective_values": res["objective_values"], "objective_vector": res["objective_vector"],
                       "patterns": res.get("patterns"), "hub_wall_s": round(res["wall_s"], 6), "hub_process_cpu_s": 0.0,
                       "reaped_child_cpu_s": round(res.get("cpu_s", 0), 6), "hub_process_highwater_rss_bytes": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024,
                       "child_process_max_rss_bytes": res.get("rss_bytes", 0),
                       "geometry": {"parts": len(cp["parts"]), "physical_pieces": sum(p["d"] for p in cp["parts"]), "objectives": cp["objectives"]}}
            else:
                out = {"outcome": "not_applicable" if st == "infeasible" else st,
                       "not_applicable_reason": res.get("basis") or res.get("reason") or f"standalone_{st}",
                       "metrics": {"status": "NOT_APPLICABLE" if st == "infeasible" else "UNKNOWN", "timings": {"total_s": round(res.get("wall_s", time.monotonic() - t0), 6)}},
                       "physical_valid": None, "objective_vector": None, "objective_values": None, "patterns": None,
                       "proof": {"levels_proven": 0}, "checks": [], "hub_wall_s": round(res.get("wall_s", time.monotonic() - t0), 6),
                       "reaped_child_cpu_s": round(res.get("cpu_s", 0), 6), "child_process_max_rss_bytes": res.get("rss_bytes", 0),
                       "geometry": {"parts": len(cp["parts"]), "physical_pieces": sum(p["d"] for p in cp["parts"]), "objectives": cp["objectives"]}}
    elif args.scope == "execution":
        execution_process.arm_subreaper()
        from profile_exact_engine import measure as exec_measure
        raw = exec_measure(args.case, args.budget, args.block, canonical=cp)
        raw["scope"] = "execution"
        raw["outcome"] = "measured"
        out = raw
    else:
        events = []
        started = time.monotonic()
        cpu0 = time.process_time()
        ch0 = resource.getrusage(resource.RUSAGE_CHILDREN)
        solvers = ["exact", "highs"] if args.case == "stocks200cost" else None
        hub_kwargs = {"p06r_features": frozenset(x for x in args.p06r_features.split(",") if x and x != "none")} if getattr(args, "p06r_features", None) else {}
        res = hub.run(cp, mode=row["mode"], requested=solvers, time_limit=args.budget,
                      on_event=lambda e: events.append({**e, "hub_s": round(time.monotonic() - started, 6)}),
                      **hub_kwargs)
        wall = time.monotonic() - started
        own_cpu = time.process_time() - cpu0
        ch1 = resource.getrusage(resource.RUSAGE_CHILDREN)
        rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024
        plan = res.get("plan")
        physical = verifier.verify_plan(cp, plan) if plan is not None else None
        proof = dict(res.get("certification") or {})
        checks = [certification.check_certificate(cp, w) for w in proof.get("certificates", [])]
        if physical is not None and not physical["valid"]:
            raise AssertionError("Hub produced invalid physical plan")
        prefix = proof.get("levels_proven", 0)
        if res["status"] == "GLOBAL_OPTIMAL" and prefix != len(cp["objectives"]):
            raise AssertionError("GLOBAL_OPTIMAL without full independent proof")
        indep_infeas = None
        if res["status"] == "PROVEN_INFEASIBLE":
            assess = certification.evaluate_certificates(cp, proof.get("certificates", []), key=None)
            indep_infeas = (plan is None and proof.get("guarantee") == "independent_infeasibility" and assess["infeasible"] is True)
            if not indep_infeas:
                raise AssertionError("PROVEN_INFEASIBLE without independent replay confirmation")
        values = physical["objective_values"] if physical is not None else None
        keys = ("strategy", "timings", "attempts", "status", "kpis", "bounds", "proof_basis", "best_solver")
        out = {
            "label": args.arm, "id": args.case, "hash": cp["hash"], "outcome": "measured",
            "metrics": {k: res.get(k) for k in keys},
            "plan_hash": sha256(json.dumps(plan, sort_keys=True).encode()).hexdigest() if plan is not None else None,
            "proof": proof, "checks": checks,
            "geometry": {"parts": len(cp["parts"]), "physical_pieces": sum(p["d"] for p in cp["parts"]), "objectives": cp["objectives"]},
            "physical_valid": physical["valid"] if physical is not None else None,
            "independent_infeasibility_replayed": indep_infeas,
            "objective_values": values,
            "objective_vector": list(objective_key(cp["objectives"], values)) if values is not None else None,
            "patterns": len(plan["patterns"]) if plan is not None else None,
            "hub_wall_s": wall, "hub_process_cpu_s": own_cpu,
            "reaped_child_cpu_s": (ch1.ru_utime + ch1.ru_stime) - (ch0.ru_utime + ch0.ru_stime),
            "hub_process_highwater_rss_bytes": rss, "child_process_max_rss_bytes": ch1.ru_maxrss * 1024,
            "events": events, "cgroup_before": caps_before,
        }

    cpu_after = _cgroup_cpu_usec()
    caps_after = _cgroup_snapshot()
    out.update({
        "track": args.track, "case": args.case, "budget_s": args.budget, "scope": args.scope,
        "order": args.block, "arm": args.arm, "source_sha": args.revision,
        "research_mode": solver_process.exact_research_mode(),
        "canonical_hash": cp["hash"], "cgroup_after": caps_after,
        "cgroup_cpu_s": round((cpu_after - cpu_before) / 1e6, 6) if cpu_before is not None and cpu_after is not None else None,
        "kernel": platform.release(), "python": platform.python_version(),
    })
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("xb") as f:
        f.write((json.dumps(out, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
    print(f"{args.track} {args.arm} {args.case} b={args.budget} blk={args.block} {args.scope} -> {out.get('metrics', {}).get('status', out.get('status'))} vec={out.get('objective_vector')} wall={out.get('hub_wall_s', out.get('wall_s'))}", flush=True)


def _normalize_sample(path):
    r = json.loads(path.read_bytes())
    cg = r["cgroup_after"]
    assert (cg.get("cpu.max"), cg.get("memory.max"), cg.get("memory.swap.max")) == ("400000 100000", "9663676416", "0"), path
    oom = any(int(line.split()[1]) for line in cg.get("memory.events", "").splitlines() if line.startswith("oom"))
    if r["scope"] == "execution" and r["arm"] in ("A", "B", "C", "D", "E", "G", "H", "P05"):
        status = r["status"]
        stats = r.get("strategy") or {}
        t = r.get("timings") or {}
        attempts = r.get("attempts") or []
        orphans = (r.get("cleanup") or {}).get("orphans_remaining", 0)
        v = {
            "wall_s": r["wall_s"], "first_s": t.get("first_feasible_s"), "cpu_s": r.get("container_cpu_s"),
            "rss_bytes": (r.get("cleanup") or {}).get("execution_peak_rss_bytes", 0), "valid": r.get("verified"),
            "levels": r.get("proof_levels") or 0, "primary_lower": (r.get("bounds") or {}).get("lower"),
            "bounds": r.get("certified_bounds") or {}, "conditional": r.get("conditional_bounds") or [],
            "objectives": r["objectives"], "vector": _vector(r.get("objective_vector")), "kpis": r.get("kpis"),
            "patterns": len(r.get("plan", {}).get("patterns", [])) if r.get("plan") else (r.get("kpis") or {}).get("distinct_patterns"),
            "proof_telemetry": stats.get("p04r_proof"), "orphans": orphans, "outcome": "measured", "negative_replay": None,
            "best_solver": None,
        }
    else:
        m = r.get("metrics") or {}
        proof = r.get("proof") or {}
        stats = m.get("strategy") or {}
        t = m.get("timings") or {}
        attempts = m.get("attempts") or []
        status = m.get("status")
        certs = proof.get("certificates") or []
        assert len(r.get("checks", [])) == len(certs), path
        orphans = max([0] + [a.get("process_diagnostics", {}).get("process_tree_orphans", 0)
                             for a in attempts if isinstance(a.get("process_diagnostics"), dict)])
        v = {
            "wall_s": r.get("hub_wall_s"), "first_s": t.get("first_feasible_s"),
            "cpu_s": (r.get("hub_process_cpu_s") or 0) + (r.get("reaped_child_cpu_s") or 0),
            "rss_bytes": max(r.get("hub_process_highwater_rss_bytes") or 0, r.get("child_process_max_rss_bytes") or 0),
            "valid": r.get("physical_valid"), "levels": proof.get("levels_proven") or 0,
            "primary_lower": proof.get("primary_lower"), "bounds": proof.get("unconditional_bounds") or {},
            "conditional": proof.get("conditional_bounds") or [],
            "objectives": r.get("geometry", {}).get("objectives") or (m.get("kpis") and list((r.get("metrics", {}).get("kpis") or {}).keys())),
            "vector": _vector(r.get("objective_vector")), "kpis": m.get("kpis"), "patterns": r.get("patterns"),
            "proof_telemetry": stats.get("p04r_proof"), "orphans": orphans, "outcome": r.get("outcome"),
            "not_applicable_reason": r.get("not_applicable_reason"), "negative_replay": r.get("independent_infeasibility_replayed"),
            "best_solver": m.get("best_solver"),
        }
    cgroup_peak = int(cg["memory.peak"]) if "memory.peak" in cg else None
    is_baseline = r["arm"] in ("FFD", "BFD", "HIGHS", "ORTOOLS")
    invalid = bool(
        oom or v["orphans"]
        or (not is_baseline and v["outcome"] != "measured")
        or (v["outcome"] == "measured" and status in ("GLOBAL_OPTIMAL", "FEASIBLE_NOT_PROVEN") and (v["vector"] is None or v["valid"] is not True))
        or (v["outcome"] == "measured" and status == "GLOBAL_OPTIMAL" and v["objectives"] and v["levels"] != len(v["objectives"]))
        or (status == "PROVEN_INFEASIBLE" and (v["vector"] is not None or (r["scope"] == "hub" and v["negative_replay"] is not True)))
    )
    v.update({
        "track": r["track"], "case": r["case"], "budget_s": r["budget_s"], "scope": r["scope"],
        "block": r["order"], "arm": r["arm"], "source_sha": r["source_sha"],
        "hash": r["canonical_hash"], "status": status, "invalid": invalid, "oom": oom,
        "cgroup_peak_bytes": cgroup_peak, "cgroup_cpu_s": r.get("cgroup_cpu_s"),
    })
    return v


def _stats(samples):
    vecs = sorted(tuple(s["vector"]) for s in samples if s["vector"] is not None)
    def num_stats(field):
        xs = sorted(s[field] for s in samples if s[field] is not None)
        if not xs:
            return None
        out = {"n": len(xs), "best": xs[0], "median": median(xs), "worst": xs[-1]}
        if len(xs) >= 10:
            out["p95"] = xs[math.ceil(0.95 * len(xs)) - 1]
        return out
    pairs = list(combinations([s for s in samples if s["vector"] is not None], 2))
    return {
        "n": len(samples), "statuses": dict(Counter(s["status"] for s in samples)),
        "outcomes": dict(Counter(s["outcome"] for s in samples)),
        "upper_median": list(vecs[len(vecs) // 2]) if vecs else None,
        "best_vector": list(vecs[0]) if vecs else None,
        "worst_vector": list(vecs[-1]) if vecs else None,
        "aa_disagreement": sum(a["vector"] != b["vector"] for a, b in pairs) / len(pairs) if pairs else 0.0,
        "invalid_count": sum(s["invalid"] for s in samples), "oom_count": sum(s["oom"] for s in samples),
        "orphan_count": sum(bool(s["orphans"]) for s in samples),
        "wall_s": num_stats("wall_s"), "first_feasible_s": num_stats("first_s"), "cpu_s": num_stats("cpu_s"),
        "cgroup_cpu_s": num_stats("cgroup_cpu_s"), "rss_bytes": num_stats("rss_bytes"),
        "cgroup_peak_bytes": num_stats("cgroup_peak_bytes"), "levels_proven": sorted({s["levels"] for s in samples}),
        "primary_lower": num_stats("primary_lower"),
    }


def _cmp_vec(ref, cand):
    if ref is None:
        return "tied" if cand is None else "improved"
    if cand is None or cand > ref:
        return "regressed"
    return "tied" if cand == ref else "improved"


def _bound_at(s, obj, prefix):
    vals = [b["lower"] for b in (s.get("conditional") or []) if b.get("objective") == obj and list(b.get("prefix") or []) == prefix]
    if obj in (s.get("bounds") or {}):
        vals.append(s["bounds"][obj])
    return max(vals, default=None)


def _proof_losses(before, after):
    losses = []
    if (before["levels"] or 0) > (after["levels"] or 0):
        losses.append("prefix")
    if before["status"] == "PROVEN_INFEASIBLE" and after["status"] != "PROVEN_INFEASIBLE":
        losses.append("infeasibility")
    if before["primary_lower"] is not None and (after["primary_lower"] is None or after["primary_lower"] < before["primary_lower"]):
        losses.append("primary_lower")
    if before["vector"] is not None and after["vector"] is not None and before.get("objectives"):
        for i, obj in enumerate(before["objectives"]):
            if i > (before["levels"] or 0):
                continue
            prefix = before["vector"][:i]
            if after["vector"][:i] != prefix:
                continue
            prev_b = _bound_at(before, obj, prefix)
            new_b = _bound_at(after, obj, prefix)
            if prev_b is not None and (new_b is None or new_b < prev_b):
                losses.append(f"{obj}_bound")
    return sorted(set(losses))


def cmd_audit(args):
    rdir = args.receipts_dir.resolve()
    samples = [_normalize_sample(p) for p in sorted(rdir.rglob("*.json"))]
    by_track = defaultdict(lambda: defaultdict(lambda: defaultdict(dict)))
    for s in samples:
        by_track[s["track"]][(s["case"], s["budget_s"], s["scope"])][s["arm"]][s["block"]] = s

    summary = {}
    for tr in sorted(by_track):
        tr_out = {}
        for (case, budget, scope), arms in sorted(by_track[tr].items()):
            key = f"{case}@{budget}s({scope})"
            arm_stats = {a: _stats(list(blocks.values())) for a, blocks in sorted(arms.items())}
            paired = {}
            for ref in ("A", "B", "C", "D", "E", "G"):
                if ref in arms and "H" in arms:
                    common = sorted(set(arms[ref]) & set(arms["H"]))
                    if common:
                        cmp_counts = Counter(_cmp_vec(arms[ref][b]["vector"], arms["H"][b]["vector"]) for b in common)
                        plosses = [
                            {"block": b, "losses": ls}
                            for b in common if (ls := _proof_losses(arms[ref][b], arms["H"][b]))
                        ]
                        paired[f"H_vs_{ref}"] = {"blocks": len(common), "counts": dict(cmp_counts), "proof_losses": plosses}
            gate = None
            if "H" in arms:
                h_rows = list(arms["H"].values())
                h_st = arm_stats["H"]
                if tr == "track_c" and case in CRITICAL_CONTRACTS:
                    spec = next(x for x in CRITICAL_PERFORMANCE if x[0] == case and x[1] == budget)
                    field = "first_s" if case == "stocks200cost" else "wall_s"
                    obs_med = h_st["first_feasible_s"]["median"] if field == "first_s" else h_st["wall_s"]["median"]
                    ceil = spec[3] if spec[3] is not None else ((arm_stats.get("C") or {}).get("wall_s") or {}).get("worst")
                    cc = CRITICAL_CONTRACTS[case]
                    math_ok = all(not s["invalid"] for s in h_rows)
                    if "vector" in cc:
                        math_ok = math_ok and all(s["vector"] == cc["vector"] and s["levels"] == cc["levels"] and s["status"] == cc["status"] for s in h_rows)
                    else:
                        math_ok = math_ok and all(s["vector"] is not None and s["vector"] <= cc["max_vector"] for s in h_rows)
                        if "primary_lower_floor" in cc:
                            math_ok = math_ok and all((s["primary_lower"] or 0) >= cc["primary_lower_floor"] for s in h_rows)
                        if "min_levels" in cc:
                            math_ok = math_ok and all(s["levels"] >= cc["min_levels"] for s in h_rows)
                        if "conditional_scrap_floor" in cc:
                            math_ok = math_ok and all(
                                any(b["objective"] == "scrap_length" and b["prefix"] == cc["conditional_scrap_prefix"]
                                    and b["lower"] >= cc["conditional_scrap_floor"] for b in (s.get("conditional") or []))
                                for s in h_rows
                            )
                    time_ok = obs_med is not None and ceil is not None and obs_med <= ceil
                    proof_ok = not any(p["proof_losses"] for p in paired.values())
                    gate = {"status": "PASS" if (math_ok and time_ok and proof_ok) else "OPEN",
                            "math_ok": math_ok, "time_ok": time_ok, "proof_ok": proof_ok,
                            "observed_median_s": obs_med, "ceiling_s": ceil}
                elif tr == "track_quality" and case in QUALITY_CEILINGS:
                    qc = QUALITY_CEILINGS[case]
                    reasons = []
                    if h_st["invalid_count"] > 0:
                        reasons.append("invalid_plan")
                    if any(p["proof_losses"] for p in paired.values()):
                        reasons.append("proof_regression")
                    for ref in ("A", "B", "C", "D", "E", "G"):
                        if ref in arm_stats and arm_stats[ref]["upper_median"] is not None:
                            if h_st["upper_median"] is None or h_st["upper_median"] > arm_stats[ref]["upper_median"]:
                                if ref in ("D", "E") or (case == "separated-short" and ref in ("B", "C")) or (case == "finite-assembly" and ref in ("B", "C")):
                                    reasons.append(f"{ref}_median_regression")
                            if case == "p06-ho-distinct-patterns-short" and ref == "A" and (h_st["upper_median"] is None or h_st["upper_median"] > arm_stats["A"]["upper_median"]):
                                reasons.append("A_median_regression")
                            if case == "r3-support-batch" and ref == "A" and (h_st["upper_median"] is None or h_st["upper_median"][0] > arm_stats["A"]["upper_median"][0]):
                                reasons.append("A_primary_cost_regression")
                    if "median_ceiling" in qc and (h_st["upper_median"] is None or h_st["upper_median"] > qc["median_ceiling"]):
                        reasons.append("frozen_median_ceiling")
                    if "worst_ceiling" in qc and (h_st["worst_vector"] is None or h_st["worst_vector"] > qc["worst_ceiling"]):
                        reasons.append("frozen_worst_ceiling")
                    if "primary_lower_floor" in qc and any((s["primary_lower"] or 0) < qc["primary_lower_floor"] for s in h_rows):
                        reasons.append("primary_lower_floor")
                    if "archived_d_median" in qc and (h_st["upper_median"] is None or h_st["upper_median"] > qc["archived_d_median"]):
                        reasons.append("archived_D_median")
                    if "archived_d_worst" in qc and (h_st["worst_vector"] is None or h_st["worst_vector"] > qc["archived_d_worst"]):
                        reasons.append("archived_D_worst")
                    if "a_cost_ref" in qc and (h_st["upper_median"] is None or h_st["upper_median"][0] > qc["a_cost_ref"]):
                        reasons.append("a_primary_cost_ref")
                    if "a_ref_vector" in qc and (h_st["upper_median"] is None or h_st["upper_median"] > qc["a_ref_vector"]):
                        reasons.append("a_ref_vector")
                    gate = {"status": "PASS" if not reasons else "OPEN", "reasons": sorted(set(reasons))}
                elif tr in ("track_heldout_p06r", "track_regression"):
                    reasons = []
                    if h_st["invalid_count"] > 0:
                        reasons.append("invalid_plan")
                    if any(p["proof_losses"] for p in paired.values()):
                        reasons.append("proof_regression")
                    if "infeasible" in case:
                        if not all(s["status"] == "PROVEN_INFEASIBLE" and s["negative_replay"] is True for s in h_rows):
                            reasons.append("infeasibility_not_independently_proven")
                    else:
                        for ref in ("A", "G", "E"):
                            if ref in arm_stats and arm_stats[ref]["upper_median"] is not None:
                                if h_st["upper_median"] is None or h_st["upper_median"] > arm_stats[ref]["upper_median"]:
                                    reasons.append(f"{ref}_median_regression")
                    gate = {"status": "PASS" if not reasons else "OPEN", "reasons": sorted(set(reasons))}
            tr_out[key] = {"arms": arm_stats, "paired": paired, "gate": gate}
        summary[tr] = tr_out

    report = {
        "schema": "lo-p06r-comparative-benchmark/1",
        "total_receipts": len(samples),
        "total_invalid": sum(s["invalid"] for s in samples),
        "total_oom": sum(s["oom"] for s in samples),
        "total_orphans": sum(bool(s["orphans"]) for s in samples),
        "tracks": summary,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "total_receipts": report["total_receipts"],
        "total_invalid": report["total_invalid"],
        "quality": {k: v["gate"] for k, v in summary.get("track_quality", {}).items() if v["gate"]},
        "track_c": {k: v["gate"] for k, v in summary.get("track_c", {}).items() if v["gate"]},
        "heldout_p06r": {k: v["gate"] for k, v in summary.get("track_heldout_p06r", {}).items() if v["gate"]},
    }, ensure_ascii=False))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)

    f = sub.add_parser("freeze")
    f.add_argument("--matrices-dir", type=Path, required=True)
    f.add_argument("--output", type=Path, required=True)

    m = sub.add_parser("measure")
    m.add_argument("--track", required=True)
    m.add_argument("--case", required=True)
    m.add_argument("--budget", type=int, required=True)
    m.add_argument("--scope", choices=("hub", "execution"), default="hub")
    m.add_argument("--block", type=int, required=True)
    m.add_argument("--arm", choices=("A", "B", "C", "D", "E", "P05", "G", "H", "FFD", "BFD", "HIGHS", "ORTOOLS"), required=True)
    m.add_argument("--source", type=Path, required=True)
    m.add_argument("--revision", required=True)
    m.add_argument("--matrices-dir", type=Path, required=True)
    m.add_argument("--matrix", type=Path)
    m.add_argument("--p06r-features")
    m.add_argument("--output", type=Path, required=True)

    a = sub.add_parser("audit")
    a.add_argument("--receipts-dir", type=Path, required=True)
    a.add_argument("--output", type=Path, required=True)

    args = p.parse_args()
    if args.cmd == "freeze":
        cmd_freeze(args)
    elif args.cmd == "measure":
        cmd_measure(args)
    else:
        cmd_audit(args)


if __name__ == "__main__":
    main()
