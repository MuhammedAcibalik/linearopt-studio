"""Bounded branch-and-price for the primary purchase objective.

The tree is an offline research candidate generator. Recomputed node bounds
may prune the search, but no tree or native status grants product authority.
"""
from collections import defaultdict, deque
from fractions import Fraction
from math import ceil, floor, isfinite
from time import monotonic

from . import exact_graph_pricing as pricing, exact_plan_guard as guard
from .canonical import objective_key
from .branch_price_proof import FORMAT
from .exact_column_pool import MAX_COLUMNS, MAX_ROUNDS, SCALE
from .price_penalty_proof import FIELDS

MAX_NODES = 32


def solve(cp, deadline, *, node_limit=MAX_NODES, clock=monotonic, incumbent=None):
    """Split fractional pattern multiplicities, repricing every child face."""
    import highspy
    import numpy as np

    if type(node_limit) is not int or not 1 <= node_limit <= MAX_NODES:
        raise ValueError("invalid_branch_node_limit")
    parts, stocks = cp["parts"], cp["stocks"]
    objective = cp["objectives"][0]
    result = {"status": "unknown", "plan": None, "levels_proven": 0, "search_complete": False,
              "nodes": 0, "branches": 0, "priced_children": 0, "frontier": None, "columns": 0,
              "bound_prunes": 0, "structural_prunes": 0, "master_builds": 0, "master_solves": 0,
              "simplex_iterations": 0, "pricing_work": 0, "pricing_peak_states": 0}
    if not 1 <= len(parts) <= 24 or not 1 <= len(stocks) <= 12 or objective not in FIELDS:
        return result
    if sum(p["d"] for p in parts)*max(1, *(s["L"] for s in stocks), *(s["cost"] for s in stocks)) >= 2**52:
        return result

    demands = [p["d"] for p in parts]
    finite = {j: i for i, j in enumerate(j for j, stock in enumerate(stocks) if stock["avail"] is not None)}
    quotas = [stocks[j]["avail"] for j in finite]
    costs = [1 if objective == "stock_count" else s[FIELDS[objective]] for s in stocks]
    active = []
    max_use = {}
    by_stock = defaultdict(list)
    best = None
    tree = [None]
    pending = deque([(0, {})])
    unresolved = 0
    seeded = False

    def checkpoint():
        if clock() >= deadline:
            raise pricing.PricingLimit("branch_deadline")

    def add(signature):
        if len(active) >= MAX_COLUMNS:
            raise pricing.PricingLimit("branch_column_limit")
        stock, pattern = signature
        limit = min(demands[i] // q for i, q in pattern)
        if stock in finite:
            limit = min(limit, stocks[stock]["avail"])
        active.append(signature)
        max_use[signature] = limit
        by_stock[stock].append(pattern)

    if incumbent is not None:
        try:
            checked = guard.check(cp, incumbent, min(deadline, monotonic() + .08), publication=True)
            if checked is not None and len(checked.plan) <= MAX_COLUMNS:
                for stock, dense, _ in checked.plan:
                    add((stock, tuple((i, count) for i, count in enumerate(dense) if count)))
                best = objective_key(cp["objectives"], checked.values)
                result.update(status="feasible", plan=checked.plan, seeded_columns=len(active))
                seeded = True
        except (guard.PlanStop, pricing.PricingLimit, ValueError, TypeError, MemoryError):
            # Seed admission supplies neither a lower bound nor a completed search.
            pass

    if not active and len(parts) >= MAX_ROUNDS // 2:
        # Single-type columns give phase I a way to cover every demand row
        # when the number of rows is large relative to its round budget.
        # Allocate finite offers while building the seed, then check the whole
        # candidate independently before dropping artificial shortage.
        cardinality = cp["constraints"].get("max_pieces_per_pattern")
        remaining = {j: stocks[j]["avail"] for j in finite}
        proposal = []
        for i, part in enumerate(parts):
            if clock() >= deadline:
                break
            options = []
            for j, stock in enumerate(stocks):
                if stock["material"] != part["material"] or stock["avail"] == 0:
                    continue
                batch = min(demands[i], stock["C"] // part["w"], cardinality or demands[i])
                if batch:
                    coverage = demands[i] if j not in remaining else min(demands[i], batch * remaining[j])
                    options.append((-coverage, Fraction(costs[j], batch), j, batch))
            if options:
                _, _, j, batch = min(options)
                full, tail = divmod(demands[i], batch)
                for amount, repeats in ((batch, full), (tail, 1)):
                    if amount:
                        add((j, ((i, amount),)))
                        dense = tuple(amount if index == i else 0 for index in range(len(parts)))
                        proposal.append((j, dense, repeats))
                if j in remaining:
                    remaining[j] = max(0, remaining[j] - full - bool(tail))
        result["phase_one_seed_columns"] = len(active)
        try:
            checked = guard.check(cp, proposal, min(deadline, monotonic() + .08), publication=True)
            if checked is not None:
                best = objective_key(cp["objectives"], checked.values)
                result.update(status="feasible", plan=checked.plan)
                seeded = True
        except guard.PlanStop:
            pass

    def impossible_minimum(restrictions):
        remaining = demands.copy()
        used = defaultdict(int)
        for (j, pattern), (lower, upper) in restrictions.items():
            if not 0 <= lower <= upper <= max_use[j, pattern]:
                return True
            used[j] += lower
            if j in finite and used[j] > stocks[j]["avail"]:
                return True
            for i, count in pattern:
                remaining[i] -= lower*count
                if remaining[i] < 0:
                    return True
        return False

    def node(restrictions):
        # One restricted master per branch face. Native simplex keeps its
        # basis as we price and append columns. New faces inherit signatures,
        # but rebuild bounds so sibling restrictions never leak.
        n = len(demands)
        model = highspy.Highs()
        ok = highspy.HighsStatus.kOk
        ints = lambda values: np.asarray(values, dtype=np.int32)
        floats = lambda values: np.asarray(values, dtype=np.float64)
        for name, value in (("output_flag", False), ("threads", 1), ("random_seed", 0), ("solver", "simplex")):
            if model.setOptionValue(name, value) != ok:
                return None
        if model.addRows(n + len(finite), floats(demands + [-highspy.kHighsInf] * len(finite)),
                         floats(demands + quotas), 0, ints([]), ints([]), floats([])) != ok:
            return None
        positions = ints(range(n))
        zeros = floats([0] * n)
        ones = floats([1] * n)
        shortage = not (seeded and not restrictions)
        if model.addCols(n, ones if shortage else zeros, zeros, floats(demands) if shortage else zeros,
                         n, positions, positions, ones) != ok:
            return None
        result["master_builds"] += 1
        loaded = 0
        priced_child = False
        for _ in range(MAX_ROUNDS):
            checkpoint()
            if loaded < len(active):
                starts, rows, coeffs = [], [], []
                for j, pattern in active[loaded:]:
                    checkpoint()
                    starts.append(len(rows))
                    for i, quantity in pattern:
                        rows.append(i)
                        coeffs.append(quantity)
                    if j in finite:
                        rows.append(n + finite[j])
                        coeffs.append(1)
                bounds = [restrictions.get(sig, (0, max_use[sig])) for sig in active[loaded:]]
                costs_added = [0 if shortage else costs[j] for j, _ in active[loaded:]]
                if model.addCols(len(bounds), floats(costs_added), floats([lo for lo, _ in bounds]),
                                 floats([hi for _, hi in bounds]), len(rows), ints(starts),
                                 ints(rows), floats(coeffs)) != ok:
                    return None
                loaded = len(active)
            checkpoint()
            if model.setOptionValue("time_limit", max(.001, deadline-clock())) != ok:
                return None
            result["master_solves"] += 1
            status = model.run()
            result["simplex_iterations"] += max(0, model.getInfo().simplex_iteration_count)
            if status != ok or model.getModelStatus() != highspy.HighsModelStatus.kOptimal:
                return None
            solution = model.getSolution()
            if (not solution.value_valid or not solution.dual_valid
                    or not all(isfinite(v) for v in solution.col_value)):
                return None
            if shortage and max(solution.col_value[:n], default=0.) <= 1e-7:
                shortage = False
                if (model.changeColsBounds(n, positions, zeros, zeros) != ok
                        or model.changeColsCost(n, positions, zeros) != ok
                        or model.changeColsCost(loaded, ints(range(n, n + loaded)),
                                               floats([costs[j] for j, _ in active])) != ok):
                    return None
                continue
            y, z = solution.row_dual[:n], solution.row_dual[n:]
            if not all(isfinite(v) for v in (*y, *z)):
                return None
            profits = [floor(Fraction(str(v))*SCALE) for v in y]
            rarity = {j: max(0, ceil(-Fraction(str(z[i]))*SCALE)) for j, i in finite.items()}
            if restrictions and not priced_child:
                result["priced_children"] += 1
                priced_child = True
            added = False
            for j in range(len(stocks)):
                miss = pricing.price_excluding(cp, j, profits, by_stock[j], checkpoint)
                cost = 0 if shortage else costs[j]
                if miss is not None:
                    result["pricing_work"] += miss.work
                    result["pricing_peak_states"] = max(result["pricing_peak_states"], miss.peak_states)
                    if miss.value > SCALE*cost+rarity.get(j, 0):
                        add((j, miss.pattern))
                        added = True
            if added:
                continue
            if shortage:
                # A native shortage result alone cannot close a branch.
                return None
            # For existing columns bound their exact reduced costs over this
            # node's intervals. Every omitted column has nonnegative exact
            # reduced cost by complete exclusion pricing.
            lower = sum(v*y for v, y in zip(demands, profits, strict=True))
            lower -= sum(stocks[j]["avail"]*z for j, z in rarity.items())
            for j, pattern in active:
                lo, hi = restrictions.get((j, pattern), (0, max_use[j, pattern]))
                reduced = SCALE*costs[j]+rarity.get(j, 0)-sum(profits[i]*q for i, q in pattern)
                lower += reduced*(lo if reduced >= 0 else hi)
            leaf = {"scale": SCALE, "profits": profits,
                    "penalties": [rarity.get(j, 0) for j in range(len(stocks))]}
            return solution.col_value[n:], -(-lower//SCALE), leaf
        return None

    while pending and result["nodes"] < node_limit and clock() < deadline:
        index, restrictions = pending.popleft()
        result["nodes"] += 1
        if impossible_minimum(restrictions):
            tree[index] = {"structural": True}
            result["structural_prunes"] += 1
            continue
        try:
            response = node(restrictions)
            if response is None:
                unresolved += 1
                continue
            values, lower, leaf = response
            if not restrictions:
                result["research_root_lower"] = lower
            if best is not None and lower > best[0]:
                tree[index] = leaf
                result["bound_prunes"] += 1
                continue
            fractional = [i for i, v in enumerate(values) if abs(v-round(v)) > 1e-7]
            if not fractional:
                rounded = [int(round(v)) for v in values]
                if any(not lo <= q <= hi for sig, q in zip(active, rounded, strict=True)
                       for lo, hi in [restrictions.get(sig, (0, max_use[sig]))]):
                    unresolved += 1
                    continue
                plan = []
                for (j, pattern), repeats in zip(active, rounded, strict=True):
                    if repeats > 0:
                        dense = [0]*len(parts)
                        for i, count in pattern:
                            dense[i] = count
                        plan.append((j, tuple(dense), repeats))
                checked = guard.check(cp, plan, deadline, publication=True)
                if checked is None:
                    unresolved += 1
                    continue
                key = objective_key(cp["objectives"], checked.values)
                if lower > key[0]:
                    unresolved += 1
                    continue
                if best is None or key < best:
                    best = key
                    result.update(status="feasible", plan=checked.plan)
                if lower != key[0]:
                    unresolved += 1
                else:
                    tree[index] = leaf
                continue
            column = max(fractional, key=lambda i: (min(values[i]%1, 1-values[i]%1), -i))
            sig = active[column]
            lo, hi = restrictions.get(sig, (0, max_use[sig]))
            split = floor(values[column])
            if split < lo or split >= hi:
                unresolved += 1
                continue
            left, right = len(tree), len(tree)+1
            tree[index] = {"split": [sig[0], [list(pair) for pair in sig[1]], split],
                           "left": left, "right": right}
            tree.extend([None, None])
            pending.append((left, {**restrictions, sig: (lo, split)}))
            pending.append((right, {**restrictions, sig: (split+1, hi)}))
            result["branches"] += 1
        except (pricing.PricingLimit, guard.PlanStop, MemoryError, ValueError, ArithmeticError):
            unresolved += 1
    result.update(frontier=len(pending)+unresolved, columns=len(active))
    if best is not None and "hash" in cp and not result["frontier"]:
        result["research_certificate"] = {"format": FORMAT, "canonical_hash": cp["hash"],
                                          "objective": objective, "tree": tree}
    return result
