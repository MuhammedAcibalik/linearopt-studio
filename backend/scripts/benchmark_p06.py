"""P06 comparative benchmark, frozen qualification matrix, isolated trial runner, and programmatic auditor."""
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
}

EXPECTED_REVISIONS = {
    "P05": ("9310a650adb3495c52cdf814a2505776009051c6", "k-p04-r2-v1"),
    "C": ("fe413c0ac61497f5def431d3690699768c59a81b", "k-p04-v1"),
    "E": ("b213915ba0f2a39121b59496e8a845103046396a", "k-p04-r2-v1"),
}

# Pre-specified tracks
TRACK_A_DEADLINE_CASES = (
    ("r3-thin-price-spread", 5, "hub", 5),
    ("scale-2000", 30, "hub", 3),
    ("mill-1800x200k", 30, "hub", 3),
    ("single-grouped-kerf", 5, "hub", 3),
    ("wide-stock-lattice", 30, "hub", 3),
    ("F12-1", 8, "hub", 3),
    ("stocks200cost", 30, "hub", 3),
    ("held-cost-1800", 30, "hub", 3),
    ("separated-short", 5, "hub", 3),
    ("short-multimaterial-lots", 5, "hub", 3),
    ("short-near-price", 5, "hub", 3),
)

TRACK_C_PERFORMANCE = (
    ("F12-1", 8, "hub", 0.05),
    ("F12-2", 10, "hub", 0.10),
    ("F12-3", 15, "hub", 0.05),
    ("mill-1800x200k", 30, "execution", 8.0),
    ("scale-2000", 30, "hub", 12.5),
    ("scale-2000", 120, "hub", 15.0),
    ("stocks200cost", 30, "hub", 1.0),
    ("held-cost-1800", 30, "execution", None),
)

TRACK_D_OPEN_QUALITY = (
    ("finite-assembly", 5, "hub"),
    ("separated-short", 5, "hub"),
    ("short-multimaterial-lots", 5, "hub"),
    ("trimmed-lot-mix", 5, "hub"),
    ("r3-support-batch", 5, "hub"),
)

# Balanced Latin / pre-ordered schedules
ORDERS_2 = ("AG", "GA")
ORDERS_3 = ("AEG", "EGA", "GAE", "EAG", "AGE", "GEA")
ORDERS_4 = ("ACEG", "CEGA", "EGAC", "GACE", "CGEA")

# Frozen mathematical thresholds preserved identically from P03/P04/R2/R3/P05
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
        "d_cost_goal": 85618800,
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
    },
}

# Brand-new synthetic held-out specs (never overlapping P02/P03/P04/R2/R3 seeds 31801..93643).
# Fields: name, seed, rows, classes, materials, pieces, offers, finite, shape, price_spread,
#         objectives, budget, rules(k,h,t,rmin), max_pieces_per_pattern, infeas_kind
HELDOUT_SPECS = (
    ("p06-ho-cost-finite-short", 96001, 220, 41, 2, 18400, 6, 4, "mixed", 29,
     ("material_cost", "total_stock_length", "stock_count"), 5, (3.2, 6, 9, 0), None, None),
    ("p06-ho-cost-near-price", 96007, 240, 47, 2, 19900, 6, 4, "mixed", 7,
     ("material_cost", "total_stock_length", "stock_count"), 5, (3.0, 5, 8, 0), None, None),
    ("p06-ho-multimat-finite", 96011, 310, 37, 3, 21600, 9, 6, "mixed", 24,
     ("material_cost", "stock_count", "scrap_length"), 10, (3.4, 8, 12, 0), None, None),
    ("p06-ho-distinct-patterns-short", 96017, 140, 14, 2, 12800, 4, 2, "mixed", 19,
     ("stock_count", "scrap_length", "distinct_patterns"), 3, (3.0, 4, 6, 0), None, None),
    ("p06-ho-reusable-remnant-max", 96023, 260, 33, 2, 17500, 4, 2, "mixed", 17,
     ("stock_count", "reusable_remnant", "distinct_patterns"), 10, (3.4, 10, 15, 280), None, None),
    ("p06-ho-scrap-cost-mix", 96029, 280, 39, 2, 18900, 5, 3, "mixed", 22,
     ("material_cost", "scrap_length", "reusable_remnant"), 15, (3.2, 7, 11, 240), None, None),
    ("p06-ho-max-pieces-cap", 96031, 160, 29, 2, 10400, 4, 2, "mixed", 15,
     ("stock_count", "material_cost", "distinct_patterns"), 10, (3.0, 6, 6, 0), 5, None),
    ("p06-ho-wide-scale-1400", 96037, 1400, 24, 2, 165000, 4, 2, "large", 21,
     ("stock_count", "scrap_length"), 30, (3.2, 8, 10, 0), None, None),
    ("p06-ho-short-3s-heterogeneous", 96041, 120, 31, 1, 9200, 5, 3, "short", 23,
     ("material_cost", "total_stock_length", "distinct_patterns"), 3, (2.8, 5, 7, 0), None, None),
    ("p06-ho-exact-infeasible-finite", 96047, 90, 23, 2, 6400, 4, 4, "mixed", 18,
     ("material_cost", "stock_count"), 10, (3.2, 6, 9, 0), None, "finite_shortage"),
    ("p06-ho-exact-infeasible-length", 96053, 60, 19, 1, 4200, 2, 0, "mixed", 11,
     ("stock_count",), 5, (3.5, 12, 14, 0), None, "length_overflow"),
    ("p06-ho-sparse-cost-500", 96059, 500, 16, 2, 42000, 4, 2, "mixed", 31,
     ("material_cost", "total_stock_length", "stock_count"), 15, (3.2, 5, 9, 0), None, None),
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
        "mixed": range(310, 3180, 19),
        "large": range(3070, 4990, 29),
        "short": range(125, 1660, 13),
    }
    lengths = [rng.sample(grids[shape], classes) for _ in range(materials)]
    demand = [pieces // rows + (i < pieces % rows) for i in range(rows)]
    rng.shuffle(demand)
    parts = [
        {
            "code": f"P06-{i:04}",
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
                    qty = max(4, pieces // (materials * 40))
                else:
                    qty = max(12, pieces // (materials * (18 + 4 * o)))
            stocks.append({
                "code": f"S06-{m:02}-{o:02}",
                "length_mm": 5620 + o * 147 + m * 61,
                "quantity": qty,
                "unit_cost": 103 + ((idx * 17 + m * 11) % spread),
                "material": f"M{m}",
            })
            idx += 1
        # Guarantee at least one unlimited compatible stock for every feasible material.
        if infeas_kind != "finite_shortage" and not any(
            s["material"] == f"M{m}" and s["quantity"] is None for s in stocks
        ):
            stocks.append({
                "code": f"S06-{m:02}-U",
                "length_mm": 6120 + m * 83,
                "quantity": None,
                "unit_cost": 103 + spread + 11 + m * 5,
                "material": f"M{m}",
            })
    if infeas_kind == "length_overflow":
        # Exceed usable stock capacity (head + tail trims + 2*kerf + part > length_mm).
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
        "group": "p06-heldout",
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
    for spec in HELDOUT_SPECS:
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
        "format": "lo-p06-frozen/1",
        "synthetic": True,
        "previous_matrix_sha256": prior_hashes,
        "cases": heldout,
        "protocol": {
            "resource": {"cpu": 4, "memory_bytes": 9663676416, "swap_bytes": 0, "trials_serial": True},
            "arms": {
                "A": {"label": "Default Exact/Solver Hub (unset research mode)"},
                "P05": {"label": "Frozen P05 (9310a650, k-p04-r2-v1)", "sha": EXPECTED_REVISIONS["P05"][0]},
                "C": {"label": "Frozen P04 (fe413c0a, k-p04-v1)", "sha": EXPECTED_REVISIONS["C"][0]},
                "E": {"label": "Frozen P04-R2 (b213915b, k-p04-r2-v1)", "sha": EXPECTED_REVISIONS["E"][0]},
                "G": {"label": "P06 Candidate (k-p06-v1)"},
                "FFD": {"label": "Deterministic First-Fit Decreasing reference"},
                "BFD": {"label": "Deterministic Best-Fit Decreasing reference"},
                "HIGHS": {"label": "Standalone HiGHS pattern MIP adapter"},
                "ORTOOLS": {"label": "Standalone OR-Tools CP-SAT Kantorovich adapter"},
            },
            "tracks": {
                "track_a_deadline": TRACK_A_DEADLINE_CASES,
                "track_b_historical": "all 36 cases from case-matrix.json",
                "track_c_performance": TRACK_C_PERFORMANCE,
                "track_d_open_quality": TRACK_D_OPEN_QUALITY,
                "track_e_heldout": [c["id"] for c in heldout],
            },
            "orders": {
                "track_a": list(ORDERS_2),
                "track_c": ["AEG", "EGA", "GAE", "EAG", "AGE"],
                "track_c_held": list(ORDERS_4),
                "track_d": list((ORDERS_3 * 2)[:10]),
                "track_e": ["AEG", "EGA", "GAE"],
            },
            "critical_contracts": CRITICAL_CONTRACTS,
            "quality_ceilings": QUALITY_CEILINGS,
            "acceptance": {
                "median": "observed upper middle of complete canonical minimization vectors",
                "negative_objective_handling": "reusable_remnant is negated internally in canonical minimization keys",
                "proof": "zero physical/replay errors; no prefix or certified bound loss on shared valid prefix",
                "deadline": "zero budget_exceeded and raw wall_s <= cap_s on P06 early proof attempts; attempt vs non_attempt_events reported separately",
            },
        },
    }
    encoded = (json.dumps(payload, ensure_ascii=True, sort_keys=True, indent=2) + "\n").encode("utf-8")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_bytes(encoded)
    digest = sha256(encoded).hexdigest()
    print(json.dumps({"frozen_output": str(args.output), "sha256": digest, "heldout_cases": len(heldout)}))


def _load_case(matrices_dir, p06_matrix, case_id, source_path):
    if p06_matrix and p06_matrix.is_file():
        for c in json.loads(p06_matrix.read_bytes())["cases"]:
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
        "p04r3-frozen-heldout.json",
        "p04r2-frozen-heldout.json",
        "p04r-frozen-heldout.json",
        "p04-matrix.json",
        "LinearOpt_TASK018_P03_Benchmark_Matrix.json",
        "case-matrix.json",
    ):
        table = json.loads((matrices_dir / fname).read_bytes())
        for c in table.get("cases", []):
            if c["id"] == case_id:
                if "qualified_budgets" not in c and "time_limit_s" in c:
                    c = {**c, "qualified_budgets": [c["time_limit_s"]]}
                return c
    raise KeyError(f"Unknown qualification case: {case_id}")


def _run_greedy_fit(cp, strategy, budget):
    """Exact integer First-Fit Decreasing (FFD) or Best-Fit Decreasing (BFD) reference."""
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
    active = defaultdict(dict)  # material -> {(free, slots): min-heap of bar indices}
    bars = []  # [s, Counter(part->count), free, pieces]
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
                if strategy == "FFD":
                    chosen_key = min(choices, key=lambda x: mat_active[x][0])
                else:
                    chosen_key = min(choices, key=lambda x: (x[0], mat_active[x][0]))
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
    wall = time.monotonic() - started
    cpu = time.process_time() - cpu0
    return {"status": "feasible", "plan": plan, "wall_s": wall, "cpu_s": cpu}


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
    elif args.arm == "G":
        if solver_process.exact_research_mode() != "k-p06-v1":
            raise RuntimeError(f"Arm G requires LINEAROPT_EXACT_RESEARCH_MODE=k-p06-v1, got {solver_process.exact_research_mode()}")
    else:
        if solver_process.exact_research_mode() is not None:
            raise RuntimeError(f"Arm {args.arm} must run with unset research mode")

    row = _load_case(args.matrices_dir.resolve(), args.p06_matrix.resolve() if args.p06_matrix else None, args.case, src)
    assert args.budget in row["qualified_budgets"], (args.case, args.budget, row["qualified_budgets"])
    cp = canonicalize(ProblemIn.model_validate(row["problem"]))

    cpu_before = _cgroup_cpu_usec()
    t0 = time.monotonic()

    if args.arm in ("FFD", "BFD"):
        raw = _run_greedy_fit(cp, args.arm, args.budget)
        if raw["status"] == "NOT_APPLICABLE":
            out = {
                "outcome": "not_applicable",
                "not_applicable_reason": raw["not_applicable_reason"],
                "metrics": {"status": "NOT_APPLICABLE"},
                "physical_valid": None,
                "objective_vector": None,
                "objective_values": None,
                "patterns": None,
                "proof": {"levels_proven": 0},
                "checks": [],
                "hub_wall_s": round(time.monotonic() - t0, 6),
                "geometry": {"parts": len(cp["parts"]), "physical_pieces": sum(p["d"] for p in cp["parts"]), "objectives": cp["objectives"]},
            }
        else:
            pub, rep, okey = hub._evaluate(cp, raw["plan"])
            if okey is None or not rep["valid"]:
                raise AssertionError(f"{args.arm} produced invalid plan: {rep}")
            out = {
                "outcome": "measured",
                "metrics": {
                    "status": "FEASIBLE_NOT_PROVEN",
                    "timings": {"total_s": round(raw["wall_s"], 6), "first_feasible_s": round(raw["wall_s"], 6)},
                    "kpis": hub._kpis(cp, rep["objective_values"]),
                    "attempts": [],
                    "strategy": {"selected": [args.arm.lower()]},
                    "best_solver": args.arm.lower(),
                },
                "proof": {"levels_proven": 0, "guarantee": "unproven", "certificates": [], "conditional_bounds": []},
                "checks": [],
                "physical_valid": True,
                "objective_values": rep["objective_values"],
                "objective_vector": list(okey),
                "patterns": len(pub["patterns"]),
                "hub_wall_s": round(raw["wall_s"], 6),
                "hub_process_cpu_s": round(raw["cpu_s"], 6),
                "reaped_child_cpu_s": 0.0,
                "hub_process_highwater_rss_bytes": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024,
                "child_process_max_rss_bytes": 0,
                "geometry": {"parts": len(cp["parts"]), "physical_pieces": sum(p["d"] for p in cp["parts"]), "objectives": cp["objectives"]},
            }
    elif args.arm in ("HIGHS", "ORTOOLS"):
        skey = "highs" if args.arm == "HIGHS" else "ortools"
        missing = sorted(hub.unsupported_requirements(cp, skey))
        if missing:
            out = {
                "outcome": "not_applicable",
                "not_applicable_reason": f"unsupported requirements for standalone {skey}: {missing}",
                "metrics": {"status": "NOT_APPLICABLE"},
                "physical_valid": None,
                "objective_vector": None,
                "objective_values": None,
                "patterns": None,
                "proof": {"levels_proven": 0},
                "checks": [],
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
                    p.terminate()
                    p.join(2)
                    if p.is_alive():
                        p.kill()
                    res = {"status": "timeout", "reason": "standalone_timeout"}
                elif p.exitcode != 0 or not Path(mpath).is_file() or Path(mpath).stat().st_size == 0:
                    res = {"status": "crashed" if p.exitcode else "error", "reason": f"exit_code={p.exitcode}"}
                else:
                    res = json.loads(Path(mpath).read_text(encoding="utf-8"))
            finally:
                Path(mpath).unlink(missing_ok=True)
            st = res.get("status")
            if st == "incompatible":
                out = {
                    "outcome": "not_applicable",
                    "not_applicable_reason": res.get("reason", "incompatible"),
                    "metrics": {"status": "NOT_APPLICABLE", "timings": {"total_s": round(res.get("wall_s", 0), 6)}},
                    "physical_valid": None,
                    "objective_vector": None,
                    "objective_values": None,
                    "patterns": None,
                    "proof": {"levels_proven": 0},
                    "checks": [],
                    "hub_wall_s": round(res.get("wall_s", time.monotonic() - t0), 6),
                    "geometry": {"parts": len(cp["parts"]), "physical_pieces": sum(p["d"] for p in cp["parts"]), "objectives": cp["objectives"]},
                }
            elif res.get("verified_valid") is True:
                out = {
                    "outcome": "measured",
                    "metrics": {
                        "status": "FEASIBLE_NOT_PROVEN",
                        "timings": {"total_s": round(res["wall_s"], 6), "first_feasible_s": res.get("first_feasible_s")},
                        "kpis": hub._kpis(cp, res["objective_values"]),
                        "attempts": [{"solver": skey, "outcome": st, "solver_reported_levels": res.get("levels_proven", 0),
                                      "cpu_s": res.get("cpu_s"), "peak_rss_mb": round(res.get("rss_bytes", 0) / 1048576, 1)}],
                        "strategy": {"selected": [skey], "standalone_no_independent_certificate": True},
                        "best_solver": skey,
                    },
                    "proof": {"levels_proven": 0, "guarantee": "unproven", "certificates": [], "conditional_bounds": []},
                    "checks": [],
                    "physical_valid": True,
                    "objective_values": res["objective_values"],
                    "objective_vector": res["objective_vector"],
                    "patterns": res.get("patterns"),
                    "hub_wall_s": round(res["wall_s"], 6),
                    "hub_process_cpu_s": 0.0,
                    "reaped_child_cpu_s": round(res.get("cpu_s", 0), 6),
                    "hub_process_highwater_rss_bytes": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024,
                    "child_process_max_rss_bytes": res.get("rss_bytes", 0),
                    "geometry": {"parts": len(cp["parts"]), "physical_pieces": sum(p["d"] for p in cp["parts"]), "objectives": cp["objectives"]},
                }
            else:
                out = {
                    "outcome": "not_applicable" if st == "infeasible" else st,
                    "not_applicable_reason": res.get("basis") or res.get("reason") or f"standalone_{st}",
                    "metrics": {"status": "NOT_APPLICABLE" if st == "infeasible" else "UNKNOWN",
                                "timings": {"total_s": round(res.get("wall_s", time.monotonic() - t0), 6)}},
                    "physical_valid": None,
                    "objective_vector": None,
                    "objective_values": None,
                    "patterns": None,
                    "proof": {"levels_proven": 0},
                    "checks": [],
                    "hub_wall_s": round(res.get("wall_s", time.monotonic() - t0), 6),
                    "reaped_child_cpu_s": round(res.get("cpu_s", 0), 6),
                    "child_process_max_rss_bytes": res.get("rss_bytes", 0),
                    "geometry": {"parts": len(cp["parts"]), "physical_pieces": sum(p["d"] for p in cp["parts"]), "objectives": cp["objectives"]},
                }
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
        res = hub.run(cp, mode=row["mode"], requested=solvers, time_limit=args.budget,
                      on_event=lambda e: events.append({**e, "hub_s": round(time.monotonic() - started, 6)}))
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
            "label": args.arm,
            "id": args.case,
            "hash": cp["hash"],
            "outcome": "measured",
            "metrics": {k: res.get(k) for k in keys},
            "proof": proof,
            "checks": checks,
            "geometry": {
                "parts": len(cp["parts"]),
                "physical_pieces": sum(p["d"] for p in cp["parts"]),
                "objectives": cp["objectives"],
            },
            "physical_valid": physical["valid"] if physical is not None else None,
            "independent_infeasibility_replayed": indep_infeas,
            "objective_values": values,
            "objective_vector": list(objective_key(cp["objectives"], values)) if values is not None else None,
            "patterns": len(plan["patterns"]) if plan is not None else None,
            "hub_wall_s": wall,
            "hub_process_cpu_s": own_cpu,
            "reaped_child_cpu_s": (ch1.ru_utime + ch1.ru_stime) - (ch0.ru_utime + ch0.ru_stime),
            "hub_process_highwater_rss_bytes": rss,
            "child_process_max_rss_bytes": ch1.ru_maxrss * 1024,
            "events": events,
            "cgroup_before": caps_before,
        }

    cpu_after = _cgroup_cpu_usec()
    caps_after = _cgroup_snapshot()
    out.update({
        "track": args.track,
        "case": args.case,
        "budget_s": args.budget,
        "scope": args.scope,
        "order": args.block,
        "arm": args.arm,
        "source_sha": args.revision,
        "research_mode": solver_process.exact_research_mode(),
        "canonical_hash": cp["hash"],
        "cgroup_after": caps_after,
        "cgroup_cpu_s": round((cpu_after - cpu_before) / 1e6, 6) if cpu_before is not None and cpu_after is not None else None,
        "kernel": platform.release(),
        "python": platform.python_version(),
    })
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("xb") as f:
        f.write((json.dumps(out, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
    print(f"{args.track} {args.arm} {args.case} b={args.budget} blk={args.block} {args.scope} -> {out.get('metrics', {}).get('status', out.get('status'))} wall={out.get('hub_wall_s', out.get('wall_s'))}", flush=True)


def _normalize_sample(path):
    r = json.loads(path.read_bytes())
    cg = r["cgroup_after"]
    assert (cg.get("cpu.max"), cg.get("memory.max"), cg.get("memory.swap.max")) == ("400000 100000", "9663676416", "0"), path
    oom = any(int(line.split()[1]) for line in cg.get("memory.events", "").splitlines() if line.startswith("oom"))
    if r["scope"] == "execution" and r["arm"] in ("A", "P05", "C", "E", "G"):
        status = r["status"]
        stats = r.get("strategy") or {}
        t = r.get("timings") or {}
        attempts = r.get("attempts") or []
        orphans = (r.get("cleanup") or {}).get("orphans_remaining", 0)
        v = {
            "wall_s": r["wall_s"],
            "first_s": t.get("first_feasible_s"),
            "cpu_s": r.get("container_cpu_s"),
            "rss_bytes": (r.get("cleanup") or {}).get("execution_peak_rss_bytes", 0),
            "valid": r.get("verified"),
            "levels": r.get("proof_levels") or 0,
            "primary_lower": (r.get("bounds") or {}).get("lower"),
            "bounds": r.get("certified_bounds") or {},
            "conditional": r.get("conditional_bounds") or [],
            "objectives": r["objectives"],
            "vector": _vector(r.get("objective_vector")),
            "kpis": r.get("kpis"),
            "patterns": len(r.get("plan", {}).get("patterns", [])) if r.get("plan") else (r.get("kpis") or {}).get("distinct_patterns"),
            "proof_telemetry": stats.get("p04r_proof"),
            "orphans": orphans,
            "outcome": "measured",
            "negative_replay": None,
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
            "wall_s": r.get("hub_wall_s"),
            "first_s": t.get("first_feasible_s"),
            "cpu_s": (r.get("hub_process_cpu_s") or 0) + (r.get("reaped_child_cpu_s") or 0),
            "rss_bytes": max(r.get("hub_process_highwater_rss_bytes") or 0, r.get("child_process_max_rss_bytes") or 0),
            "valid": r.get("physical_valid"),
            "levels": proof.get("levels_proven") or 0,
            "primary_lower": proof.get("primary_lower"),
            "bounds": proof.get("unconditional_bounds") or {},
            "conditional": proof.get("conditional_bounds") or [],
            "objectives": r.get("geometry", {}).get("objectives") or (m.get("kpis") and list((r.get("metrics", {}).get("kpis") or {}).keys())),
            "vector": _vector(r.get("objective_vector")),
            "kpis": m.get("kpis"),
            "patterns": r.get("patterns"),
            "proof_telemetry": stats.get("p04r_proof"),
            "orphans": orphans,
            "outcome": r.get("outcome"),
            "not_applicable_reason": r.get("not_applicable_reason"),
            "negative_replay": r.get("independent_infeasibility_replayed"),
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
        "n": len(samples),
        "statuses": dict(Counter(s["status"] for s in samples)),
        "outcomes": dict(Counter(s["outcome"] for s in samples)),
        "not_applicable_reasons": sorted({s.get("not_applicable_reason") for s in samples if s.get("not_applicable_reason")}),
        "upper_median": list(vecs[len(vecs) // 2]) if vecs else None,
        "best_vector": list(vecs[0]) if vecs else None,
        "worst_vector": list(vecs[-1]) if vecs else None,
        "aa_disagreement": sum(a["vector"] != b["vector"] for a, b in pairs) / len(pairs) if pairs else 0.0,
        "invalid_count": sum(s["invalid"] for s in samples),
        "oom_count": sum(s["oom"] for s in samples),
        "orphan_count": sum(bool(s["orphans"]) for s in samples),
        "wall_s": num_stats("wall_s"),
        "first_feasible_s": num_stats("first_s"),
        "cpu_s": num_stats("cpu_s"),
        "cgroup_cpu_s": num_stats("cgroup_cpu_s"),
        "rss_bytes": num_stats("rss_bytes"),
        "cgroup_peak_bytes": num_stats("cgroup_peak_bytes"),
        "levels_proven": sorted({s["levels"] for s in samples}),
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

    # Track A deadline & proof telemetry audit
    track_a = {"arms": defaultdict(lambda: {"trials": 0, "attempts": 0, "non_attempt_events": 0,
                                            "non_attempt_reasons": Counter(), "deadline_violations": [],
                                            "proof_losses": [], "invalid": 0, "cases": {}})}
    for (case, budget, scope), arms in sorted(by_track.get("track_a", {}).items()):
        for arm, blocks in arms.items():
            rec = track_a["arms"][arm]
            crec = rec["cases"].setdefault(case, {"trials": 0, "attempts": 0, "non_attempt_events": 0,
                                                  "max_wall_s": 0.0, "max_cpu_s": 0.0, "violations": 0,
                                                  "primary_lowers": []})
            for blk, s in sorted(blocks.items()):
                rec["trials"] += 1
                crec["trials"] += 1
                if s["invalid"]:
                    rec["invalid"] += 1
                if s["primary_lower"] is not None:
                    crec["primary_lowers"].append(s["primary_lower"])
                pt = s.get("proof_telemetry") or {}
                cap = pt.get("budget_cap_s", min(1.6, budget * 0.06))
                att = pt.get("attempts")
                evts = pt.get("events") or []
                if att is None:
                    # Legacy P05 proof_work counts nonzero wall calls as attempts and zero-wall/deferred as non-attempts
                    att_events = [e for e in evts if (e.get("wall_s") or 0) > 0 or e.get("action") in ("high_utility", "meets_prefix")]
                    non_events = [e for e in evts if e not in att_events]
                    att_cnt = len(att_events)
                    non_cnt = len(non_events)
                else:
                    att_cnt = att
                    non_cnt = pt.get("non_attempt_events", 0)
                    non_events = [e for e in evts if not e.get("attempted")]
                rec["attempts"] += att_cnt
                rec["non_attempt_events"] += non_cnt
                crec["attempts"] += att_cnt
                crec["non_attempt_events"] += non_cnt
                for ne in non_events:
                    rec["non_attempt_reasons"][ne.get("action", "unknown")] += 1
                wall = pt.get("wall_s", 0.0)
                cpu = pt.get("cpu_s", 0.0)
                crec["max_wall_s"] = max(crec["max_wall_s"], wall)
                crec["max_cpu_s"] = max(crec["max_cpu_s"], cpu)
                if pt.get("budget_exceeded") or wall > cap:
                    crec["violations"] += 1
                    rec["deadline_violations"].append({
                        "case": case, "block": blk, "wall_s": wall, "cpu_s": cpu, "cap_s": cap,
                    })
        if "P05" in arms and "G" in arms:
            for blk in sorted(set(arms["P05"]) & set(arms["G"])):
                losses = _proof_losses(arms["P05"][blk], arms["G"][blk])
                if losses:
                    track_a["arms"]["G"]["proof_losses"].append({"case": case, "block": blk, "losses": losses})
    track_a["arms"] = {k: {**v, "non_attempt_reasons": dict(v["non_attempt_reasons"])} for k, v in track_a["arms"].items()}
    if "r3-thin-price-spread" in track_a["arms"].get("G", {}).get("cases", {}):
        lowers = track_a["arms"]["G"]["cases"]["r3-thin-price-spread"]["primary_lowers"]
        track_a["r3_thin_price_spread_lb_ok"] = bool(lowers) and all(lb >= 53556554 for lb in lowers)

    # Summarize all tracks (B, C, D, E) + critical contracts & quality checks
    summary = {}
    for tr in ("track_b", "track_c", "track_d", "track_e"):
        tr_out = {}
        for (case, budget, scope), arms in sorted(by_track.get(tr, {}).items()):
            key = f"{case}@{budget}s({scope})"
            arm_stats = {a: _stats(list(blocks.values())) for a, blocks in sorted(arms.items())}
            paired = {}
            for ref in ("A", "E", "C"):
                if ref in arms and "G" in arms:
                    common = sorted(set(arms[ref]) & set(arms["G"]))
                    cmp_counts = Counter(_cmp_vec(arms[ref][b]["vector"], arms["G"][b]["vector"]) for b in common)
                    plosses = [
                        {"block": b, "losses": ls}
                        for b in common if (ls := _proof_losses(arms[ref][b], arms["G"][b]))
                    ]
                    paired[f"G_vs_{ref}"] = {"blocks": len(common), "counts": dict(cmp_counts), "proof_losses": plosses}
            gate = None
            if tr == "track_c" and "G" in arms:
                g_rows = list(arms["G"].values())
                g_st = arm_stats["G"]
                spec = next(x for x in TRACK_C_PERFORMANCE if x[0] == case and x[1] == budget)
                field = "first_s" if case == "stocks200cost" else "wall_s"
                obs_med = g_st["first_feasible_s"]["median"] if field == "first_s" else g_st["wall_s"]["median"]
                ceil = spec[3] if spec[3] is not None else ((arm_stats.get("C") or {}).get("wall_s") or {}).get("worst")
                cc = CRITICAL_CONTRACTS[case]
                math_ok = all(not s["invalid"] for s in g_rows)
                if "vector" in cc:
                    math_ok = math_ok and all(s["vector"] == cc["vector"] and s["levels"] == cc["levels"] and s["status"] == cc["status"] for s in g_rows)
                else:
                    math_ok = math_ok and all(s["vector"] is not None and s["vector"] <= cc["max_vector"] for s in g_rows)
                    if "primary_lower_floor" in cc:
                        math_ok = math_ok and all((s["primary_lower"] or 0) >= cc["primary_lower_floor"] for s in g_rows)
                    if "min_levels" in cc:
                        math_ok = math_ok and all(s["levels"] >= cc["min_levels"] for s in g_rows)
                    if "conditional_scrap_floor" in cc:
                        math_ok = math_ok and all(
                            any(b["objective"] == "scrap_length" and b["prefix"] == cc["conditional_scrap_prefix"]
                                and b["lower"] >= cc["conditional_scrap_floor"] for b in (s.get("conditional") or []))
                            for s in g_rows
                        )
                time_ok = obs_med is not None and ceil is not None and obs_med <= ceil
                proof_ok = not any(p["proof_losses"] for p in paired.values())
                gate = {"status": "PASS" if (math_ok and time_ok and proof_ok) else "OPEN",
                        "math_ok": math_ok, "time_ok": time_ok, "proof_ok": proof_ok,
                        "observed_median_s": obs_med, "ceiling_s": ceil}
            elif tr == "track_d" and "G" in arms:
                qc = QUALITY_CEILINGS[case]
                g_st = arm_stats["G"]
                reasons = []
                if g_st["invalid_count"] > 0:
                    reasons.append("invalid_plan")
                if any(p["proof_losses"] for p in paired.values()):
                    reasons.append("proof_regression")
                if "median_ceiling" in qc and (g_st["upper_median"] is None or g_st["upper_median"] > qc["median_ceiling"]):
                    reasons.append("frozen_median_ceiling")
                if "worst_ceiling" in qc and (g_st["worst_vector"] is None or g_st["worst_vector"] > qc["worst_ceiling"]):
                    reasons.append("frozen_worst_ceiling")
                if "primary_lower_floor" in qc and any((s["primary_lower"] or 0) < qc["primary_lower_floor"] for s in arms["G"].values()):
                    reasons.append("primary_lower_floor")
                if "archived_d_median" in qc and (g_st["upper_median"] is None or g_st["upper_median"] > qc["archived_d_median"]):
                    reasons.append("archived_D_median")
                if "archived_d_worst" in qc and (g_st["worst_vector"] is None or g_st["worst_vector"] > qc["archived_d_worst"]):
                    reasons.append("archived_D_worst")
                if "E" in arm_stats and arm_stats["E"]["upper_median"] is not None:
                    if g_st["upper_median"] is None or g_st["upper_median"] > arm_stats["E"]["upper_median"]:
                        reasons.append("E_median_regression")
                gate = {"status": "PASS" if not reasons else "OPEN", "reasons": reasons}
            elif tr == "track_e" and "G" in arms:
                g_st = arm_stats["G"]
                reasons = []
                if g_st["invalid_count"] > 0:
                    reasons.append("invalid_plan")
                if any(p["proof_losses"] for p in paired.values()):
                    reasons.append("proof_regression")
                if case in ("p06-ho-exact-infeasible-finite", "p06-ho-exact-infeasible-length"):
                    if not all(s["status"] == "PROVEN_INFEASIBLE" and s["negative_replay"] is True for s in arms["G"].values()):
                        reasons.append("infeasibility_not_independently_proven")
                else:
                    if "E" in arm_stats and arm_stats["E"]["upper_median"] is not None:
                        if g_st["upper_median"] is None or g_st["upper_median"] > arm_stats["E"]["upper_median"]:
                            reasons.append("E_median_regression")
                        if g_st["worst_vector"] is None or (arm_stats["E"]["worst_vector"] is not None and g_st["worst_vector"] > arm_stats["E"]["worst_vector"]):
                            reasons.append("E_worst_regression")
                    if "A" in arm_stats and arm_stats["A"]["upper_median"] is not None:
                        if g_st["upper_median"] is None or g_st["upper_median"] > arm_stats["A"]["upper_median"]:
                            reasons.append("A_median_regression")
                gate = {"status": "PASS" if not reasons else "OPEN", "reasons": reasons}
            tr_out[key] = {"arms": arm_stats, "paired": paired, "gate": gate}
        summary[tr] = tr_out

    report = {
        "schema": "lo-p06-comparative-benchmark/1",
        "total_receipts": len(samples),
        "total_invalid": sum(s["invalid"] for s in samples),
        "total_oom": sum(s["oom"] for s in samples),
        "total_orphans": sum(bool(s["orphans"]) for s in samples),
        "track_a_deadline": track_a,
        "tracks": summary,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "total_receipts": report["total_receipts"],
        "total_invalid": report["total_invalid"],
        "track_a_G_attempts": track_a["arms"].get("G", {}).get("attempts"),
        "track_a_G_violations": len(track_a["arms"].get("G", {}).get("deadline_violations", [])),
        "track_c": {k: v["gate"]["status"] for k, v in summary.get("track_c", {}).items() if v["gate"]},
        "track_d": {k: v["gate"]["status"] for k, v in summary.get("track_d", {}).items() if v["gate"]},
        "track_e": {k: v["gate"]["status"] for k, v in summary.get("track_e", {}).items() if v["gate"]},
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
    m.add_argument("--arm", choices=("A", "P05", "C", "E", "G", "FFD", "BFD", "HIGHS", "ORTOOLS"), required=True)
    m.add_argument("--source", type=Path, required=True)
    m.add_argument("--revision", required=True)
    m.add_argument("--matrices-dir", type=Path, required=True)
    m.add_argument("--p06-matrix", type=Path)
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
