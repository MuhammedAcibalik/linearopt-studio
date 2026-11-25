"""TASK 015 independent individual-piece oracle and multiplicity regressions.

The oracle never calls the candidate pattern generator or branch logic. It
places individual physical pieces on bars using the raw cutting contract and
then compares all pattern multisets. The repository verifier checks geometry
and independently recomputes objectives for both paths.
"""
from collections import Counter
from itertools import permutations, product
from random import Random
import time

import pytest

from optimization import exact_engine, exact_multiplicity as candidate, physical, verifier
from optimization.canonical import ProblemIn, canonicalize, objective_key, problem_hash


OBJECTIVES = ("stock_count", "material_cost", "total_stock_length", "scrap_length", "distinct_patterns")


def make_problem(lengths, quantities, stocks=((10, None, 1),), *, objectives=OBJECTIVES,
                 rules=None, maxp=None, materials=None, stock_materials=None):
    return canonicalize(ProblemIn(
        stocks=[dict(code=f"S{i}", length_mm=l, quantity=q, unit_cost=c,
                     material=stock_materials[i] if stock_materials else "DEFAULT")
                for i, (l, q, c) in enumerate(stocks)],
        parts=[dict(code=f"P{i}", length_mm=l, quantity=q,
                    material=materials[i] if materials else "DEFAULT")
               for i, (l, q) in enumerate(zip(lengths, quantities))],
        objectives=list(objectives), rules=rules or {},
        constraints=[] if maxp is None else [dict(type="max_pieces_per_pattern", value=maxp)]))


def signature(plan):
    counts = Counter()
    for si, a, q in plan:
        counts[si, tuple(a)] += q
    return tuple(sorted((si, a, q) for (si, a), q in counts.items()))


def verify(cp, plan):
    published = {"units": "0.01mm", "patterns": [
        {"stock": cp["stocks"][si]["code"], "repetitions": q,
         "segments": physical.layout(cp, si, a),
         "counts": {p["code"]: n for p, n in zip(cp["parts"], a) if n}}
        for si, a, q in plan]}
    report = verifier.verify_plan(cp, published)
    assert report["valid"], report["errors"]
    return report["objective_values"]


def independent_plans(cp):
    """Enumerate physical assignments of individual pieces, not patterns/repeats.

    Canonicalized bar multisets deduplicate permutations of identical bars.
    The raw trim/kerf equation is evaluated without physical.fits or C/w.
    Intended only for <= 8 physical pieces.
    """
    parts, stocks, rules = cp["parts"], cp["stocks"], cp["rules"]
    n = len(parts)
    pieces = [i for i, p in enumerate(parts) for _ in range(p["d"])]
    assert len(pieces) <= 8
    maxp = cp["constraints"].get("max_pieces_per_pattern", len(pieces))

    def feasible(si, a):
        stock = stocks[si]
        number = sum(a)
        if not 1 <= number <= maxp:
            return False
        if any(v and parts[i]["material"] != stock["material"] for i, v in enumerate(a)):
            return False
        consumed = (rules["h"] + (rules["k"] if rules["h"] else 0)
                    + rules["t"] + (rules["k"] if rules["t"] else 0)
                    + sum(parts[i]["l"] * v for i, v in enumerate(a))
                    + rules["k"] * (number - 1))
        return consumed <= stock["L"]

    states = {()}
    for i in pieces:
        following = set()
        for bars in states:
            for j, (si, counts) in enumerate(bars):
                a = list(counts)
                a[i] += 1
                a = tuple(a)
                if feasible(si, a):
                    following.add(tuple(sorted((*bars[:j], *bars[j+1:], (si, a)))))
            used = Counter(s for s, _ in bars)
            for si, s in enumerate(stocks):
                if s["avail"] is not None and used[si] >= s["avail"]:
                    continue
                a = tuple(int(j == i) for j in range(n))
                if feasible(si, a):
                    following.add(tuple(sorted((*bars, (si, a)))))
        states = following
    return {signature((si, a, 1) for si, a in bars) for bars in states}


def multiplicity_plans(cp, *, tighten=True, max_only=False):
    """Unpruned search using actual candidate transitions; no incumbent/bounds.

    This is deliberately not the oracle. Compare complete plan sets to it.
    """
    deadline = time.monotonic() + 10
    universe = candidate._build_universe(cp, deadline)
    initial = tuple(p["d"] for p in cp["parts"])
    av = tuple(s["avail"] for s in cp["stocks"])
    result = []

    def visit(remaining, avail, cursor, plan):
        if not any(remaining):
            result.append(signature(plan))
            return
        visited = set()
        for j, q in candidate._branches(universe, remaining, avail, cursor, deadline, tighten=tighten):
            if max_only and j in visited:
                continue
            visited.add(j)
            p = universe.patterns[j]
            r, a = candidate._step(universe, remaining, avail, j, q)
            visit(r, a, j+1, (*plan, (p.stock, p.counts, q)))

    visit(initial, av, 0, ())
    assert len(result) == len(set(result)), "permutation duplication"
    return set(result)


def random_case(seed):
    rng = Random(seed)
    n = rng.randint(1, 4)
    lengths = [str(rng.randint(1, 7)) for _ in range(n)]
    qs = [1] * n
    for _ in range(rng.randrange(0, 9-n)):
        qs[rng.randrange(n)] += 1
    stock_count = rng.randint(1, 3)
    stocks = [(str(rng.randint(3, 11)), rng.choice([None, 0, 1, 2, 3, 5]), rng.randint(0, 6))
              for _ in range(stock_count)]
    mats = [rng.choice(["A", "B"]) for _ in range(n)] if seed % 4 == 0 else None
    smats = [rng.choice(["A", "B"]) for _ in stocks] if mats else None
    rules = {"kerf_mm": rng.choice(["0", "0.01", "0.25"]), "head_trim_mm": rng.choice(["0", "0.1"]),
             "tail_trim_mm": rng.choice(["0", "0.2"]), "min_remnant_mm": rng.choice(["0", "0.1", "2"])}
    return make_problem(lengths, qs, stocks, rules=rules, maxp=rng.choice([None, 1, 2, 3, 4]),
                        materials=mats, stock_materials=smats)


def expected(cp, plan_values):
    return min((objective_key(cp["objectives"], v) for v in plan_values), default=None)


@pytest.mark.parametrize("seed", range(160))
def test_complete_plan_sets(seed):
    cp = random_case(seed)
    oracle = independent_plans(cp)
    assert multiplicity_plans(cp, tighten=False) == oracle
    assert multiplicity_plans(cp, tighten=True) == oracle
    for plan in oracle:
        verify(cp, plan)


@pytest.mark.parametrize("seed", range(160, 400))
def test_random_objective_oracle(seed, monkeypatch):
    # Exercise interval pruning even on small exhaustive instances.
    monkeypatch.setattr(candidate, "INTERVAL_MIN_Q", 1)
    cp = random_case(seed)
    plans = independent_plans(cp)
    vals = [verify(cp, plan) for plan in plans]
    rng = Random(seed)
    for _ in range(3):
        order = list(OBJECTIVES)
        rng.shuffle(order)
        cp2 = {**cp, "objectives": order[:rng.randint(1, 5)]}
        cp2["hash"] = problem_hash(cp2)
        want = expected(cp2, vals)
        for strong, memo, tight in [(True, True, True), (False, True, False), (True, False, True)]:
            r = candidate.solve(cp2, 3, strong_bounds=strong, memo=memo, tighten=tight)
            assert r["search_complete"], (seed, r)
            assert r["levels_proven"] == 0
            if want is None:
                assert r["status"] == "infeasible", (seed, r)
            else:
                assert r["status"] == "optimal", (seed, r)
                assert objective_key(cp2["objectives"], verify(cp2, r["plan"])) == want


@pytest.mark.parametrize("ls,qs,stock", [
    ((2, 3), (2, 2), ((5, 2, 3), (6, None, 4))),
    ((3, 4, 2), (1, 2, 2), ((7, None, 0), (8, 2, 2))),
    ((2, 2, 3), (2, 1, 2), ((5, 1, 1), (5, None, 2))),
    ((4, 5), (2, 2), ((10, 1, 5), (7, None, 1))),
])
def test_all_supported_objective_sequences(ls, qs, stock):
    cp = make_problem(ls, qs, stock, rules={"min_remnant_mm": "1"})
    vals = [verify(cp, p) for p in independent_plans(cp)]
    for k in range(1, len(OBJECTIVES)+1):
        for order in permutations(OBJECTIVES, k):
            cp2 = {**cp, "objectives": list(order)}
            cp2["hash"] = problem_hash(cp2)
            r = candidate.solve(cp2, 2)
            assert r["status"] == "optimal", r
            assert objective_key(order, verify(cp2, r["plan"])) == expected(cp2, vals)


def test_large_integer_and_multiplicity():
    cp = make_problem([6, 4], [10**12, 10**12], objectives=["stock_count", "material_cost", "distinct_patterns"])
    r = candidate.solve(cp, 1)
    assert r["status"] == "optimal"
    assert verify(cp, r["plan"])["stock_count"] == 10**12
    assert r["max_search_depth"] <= 2
    assert r["levels_proven"] == 0


def test_unknown_when_pattern_universe_exhausts(monkeypatch):
    cp = make_problem([1, 2], [100, 100], objectives=["stock_count", "distinct_patterns"])
    monkeypatch.setattr(candidate, "MAX_PATTERNS", 2)
    r = candidate.solve(cp, 1)
    assert r["status"] == "feasible"
    assert r["stop_reason"] == "pattern_universe_limit"
    assert not r["search_complete"]
    verify(cp, r["plan"])
    monkeypatch.setattr(exact_engine, "construct", lambda *a, **kw: None)
    r = candidate.solve(cp, 1)
    assert r["status"] == "unknown" and not r["search_complete"]


def test_zero_time_and_state_stop(monkeypatch):
    cp = make_problem([4, 3], [3, 3], ((10, None, 1),), objectives=["distinct_patterns", "stock_count"])
    r = candidate.solve(cp, 0)
    assert r["status"] == "unknown" and not r["search_complete"]
    monkeypatch.setattr(candidate, "MAX_DEPTH", 0)
    # Distinct first: construct uses two patterns; root lower bound is one.
    r = candidate.solve(cp, 1)
    assert r["status"] == "feasible" and r["stop_reason"] == "search_state_budget"
    verify(cp, r["plan"])


def test_invalid_incumbent_never_prunes():
    cp = make_problem([4, 3], [3, 3], objectives=["stock_count", "distinct_patterns"])
    r = candidate.solve(cp, 1, incumbent=[(0, (1, 1), 1)])
    assert r["status"] == "optimal"
    assert objective_key(cp["objectives"], verify(cp, r["plan"])) == expected(cp, [verify(cp, x) for x in independent_plans(cp)])


def test_incompatible_not_infeasible():
    cp = make_problem([4], [3], objectives=["reusable_remnant"])
    r = candidate.solve(cp, 1)
    assert r["status"] == "optimal"
    assert objective_key(cp["objectives"], verify(cp, r["plan"])) == (0,)
    cp = make_problem([1]*13, [1]*13, objectives=["stock_count"])
    assert candidate.solve(cp, 1)["status"] == "incompatible"


def test_material_zero_stock_and_same_dimensions_distinct_codes():
    cp = make_problem([2, 2, 3], [2, 2, 1], ((5, 0, 0), (5, 2, 2), (5, None, 2)),
                      objectives=["distinct_patterns", "stock_count"],
                      materials=["A", "A", "B"], stock_materials=["A", "A", "B"])
    assert multiplicity_plans(cp) == independent_plans(cp)
    r = candidate.solve(cp, 1)
    assert r["status"] == "optimal"
    verify(cp, r["plan"])


def test_maximum_repetition_is_not_complete():
    # Finite cheaper stock must be allocated to the later pivot as well. The
    # first-ranked expensive singleton has maximum five, but some optimal
    # completions require a smaller multiplicity. This is a concrete witness
    # against the tempting "always repeat maximally" shortcut.
    cp = make_problem([5, 7], [3, 5], ((9, 0, 0), (10, None, 6), (9, 2, 4)),
                      rules={"head_trim_mm": "0.1", "tail_trim_mm": "0.2", "min_remnant_mm": "2"}, maxp=1)
    oracle = independent_plans(cp)
    complete = expected(cp, [verify(cp, x) for x in oracle])
    greedy_max = expected(cp, [verify(cp, x) for x in multiplicity_plans(cp, tighten=False, max_only=True)])
    assert complete == (8, 4400, 7800, 240, 3)
    assert greedy_max == (8, 4800, 8000, 240, 2)
    assert greedy_max > complete
    r = candidate.solve(cp, 1)
    assert r["status"] == "optimal"
    assert objective_key(cp["objectives"], verify(cp, r["plan"])) == complete


def test_high_multiplicity_interval_bound():
    cp = make_problem([7, 4], [1000, 1200], ((12, None, 1),),
                      objectives=["stock_count", "distinct_patterns"])
    a = candidate.solve(cp, 3)
    b = candidate.solve(cp, 3, interval_bounds=False)
    assert a["status"] == b["status"] == "optimal"
    assert objective_key(cp["objectives"], verify(cp, a["plan"])) == (1067, 3)
    assert objective_key(cp["objectives"], verify(cp, b["plan"])) == (1067, 3)
    assert a["interval_pruned_values"] > 0
    assert a["max_search_depth"] <= 4


def test_memory_stop_retains_verified_incumbent(monkeypatch):
    cp = make_problem([7, 4], [5, 6], ((12, None, 1),), objectives=["stock_count", "distinct_patterns"])
    def fail(*args, **kwargs):
        raise MemoryError()
    monkeypatch.setattr(candidate, "_build_universe", fail)
    r = candidate.solve(cp, 1)
    assert r["status"] == "feasible" and not r["search_complete"]
    assert r["stop_reason"] == "search_memory_error"
    verify(cp, r["plan"])


def test_incomplete_search_cannot_report_optimal(monkeypatch):
    cp = make_problem([7, 4], [5, 6], ((12, None, 1),), objectives=["stock_count", "distinct_patterns"])
    def stop(*args, **kwargs):
        raise candidate.SearchStop("search_time_limit")
    monkeypatch.setattr(candidate, "_build_universe", stop)
    r = candidate.solve(cp, 1)
    assert r["status"] == "feasible" and not r["search_complete"] and r["levels_proven"] == 0
    verify(cp, r["plan"])


def test_explicit_fallback_uses_remaining_budget(monkeypatch):
    cp = make_problem([1]*13, [1]*13, objectives=["stock_count"])
    called = []
    legacy = exact_engine.solve
    def track(c, budget, incumbent=None):
        called.append(budget)
        return legacy(c, budget, incumbent)
    monkeypatch.setattr(exact_engine, "solve", track)
    r = candidate.solve_with_fallback(cp, 1)
    assert r["research_fallback"] and 0 < called[0] <= 1
    assert r["status"] in ("optimal", "feasible")
    verify(cp, r["plan"])


def test_truncated_universe_fallback_retains_incumbent(monkeypatch):
    cp = make_problem([7, 4], [5, 6], ((12, None, 1),), objectives=["stock_count", "distinct_patterns"])
    monkeypatch.setattr(candidate, "MAX_PATTERNS", 1)
    r = candidate.solve_with_fallback(cp, 1)
    assert r["research_fallback"] and r["research_attempt"]["reason"] == "pattern_universe_limit"
    verify(cp, r["plan"])


def test_fallback_does_not_forward_invalid_caller_incumbent(monkeypatch):
    cp = make_problem([1]*13, [1]*13, objectives=["stock_count"])
    called = []
    legacy = exact_engine.solve
    def track(c, budget, incumbent=None):
        called.append(incumbent)
        return legacy(c, budget, incumbent)
    monkeypatch.setattr(exact_engine, "solve", track)
    r = candidate.solve_with_fallback(cp, 1, incumbent=[(0, (1,)*13, 1)])
    # The supplied vector would overfill a 10 mm bar.
    assert called == [None]
    verify(cp, r["plan"])
