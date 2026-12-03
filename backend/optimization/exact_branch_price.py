"""Bounded branch-and-price for the primary purchase objective.

The tree is an offline research candidate generator. Recomputed node bounds
may prune the search, but no tree or native status grants product authority.
"""
from collections import defaultdict
from fractions import Fraction
from math import ceil, floor, isfinite
from time import monotonic

from . import exact_graph_pricing as pricing, exact_plan_guard as guard
from .canonical import objective_key
from .branch_price_proof import COMPRESSED_FORMAT, integer_purchase_lower
from .exact_column_pool import MAX_COLUMNS, MAX_ROUNDS, SCALE, propose_bound
from .price_penalty_proof import FIELDS, ProofLimit

MAX_NODES = 32


def solve(cp, deadline, *, node_limit=MAX_NODES, clock=monotonic, incumbent=None, node_order="breadth"):
    """Split fractional pattern multiplicities, repricing every child face."""
    import highspy
    import numpy as np

    started = clock()
    if node_order not in ("breadth", "depth", "best_bound"):
        raise ValueError("invalid_branch_node_order")
    if type(node_limit) is not int or not 1 <= node_limit <= MAX_NODES:
        raise ValueError("invalid_branch_node_limit")
    parts, stocks = cp["parts"], cp["stocks"]
    objective = cp["objectives"][0]
    result = {"status": "unknown", "plan": None, "levels_proven": 0, "search_complete": False,
              "nodes": 0, "branches": 0, "priced_children": 0, "frontier": None, "columns": 0,
              "bound_prunes": 0, "structural_prunes": 0, "master_builds": 0, "master_solves": 0,
              "simplex_iterations": 0, "pricing_work": 0, "pricing_peak_states": 0,
              "pricing_calls": 0, "basis_transfers": 0, "native_s": 0.0}
    if not 1 <= len(parts) <= 24 or not 1 <= len(stocks) <= 12 or objective not in FIELDS:
        return result
    if sum(p["d"] for p in parts)*max(1, *(s["L"] for s in stocks), *(s["cost"] for s in stocks)) >= 2**52:
        return result

    demands = [p["d"] for p in parts]
    finite = {j: i for i, j in enumerate(j for j, stock in enumerate(stocks) if stock["avail"] is not None)}
    quotas = [stocks[j]["avail"] for j in finite]
    costs = [1 if objective == "stock_count" else s[FIELDS[objective]] for s in stocks]
    eligible_costs = [costs[j] for j, stock in enumerate(stocks) if stock["avail"] != 0]
    active = []
    max_use, offsets = {}, {}
    by_stock = defaultdict(list)
    best = None
    tree = [None]
    pending = [(0, {}, 0, 0)]
    unresolved = 0
    seeded = False
    root_profits = root_leaf = None

    def checkpoint():
        if clock() >= deadline:
            raise pricing.PricingLimit("branch_deadline")

    def add(signature):
        if signature in max_use:
            return False
        if len(active) >= MAX_COLUMNS:
            raise pricing.PricingLimit("branch_column_limit")
        stock, pattern = signature
        limit = min(demands[i] // q for i, q in pattern)
        if stock in finite:
            limit = min(limit, stocks[stock]["avail"])
        offsets[signature] = len(active)
        active.append(signature)
        max_use[signature] = limit
        by_stock[stock].append(pattern)
        return True

    def retain(plan):
        nonlocal best
        checked = guard.check(cp, plan, deadline, publication=True)
        if checked is not None:
            key = objective_key(cp["objectives"], checked.values)
            if best is None:
                result["first_verified_s"] = clock() - started
            if best is None or key < best:
                best = key
                result.update(status="feasible", plan=checked.plan)
        return checked

    if incumbent is not None:
        try:
            checked = retain(incumbent)
            if checked is not None and len(checked.plan) <= MAX_COLUMNS:
                for stock, dense, _ in checked.plan:
                    add((stock, tuple((i, count) for i, count in enumerate(dense) if count)))
                result["seeded_columns"] = len(active)
                seeded = True
        except (guard.PlanStop, pricing.PricingLimit, ValueError, TypeError, MemoryError):
            pass

    if not active and len(parts) >= MAX_ROUNDS // 2:
        # Single-type columns give phase I a way to cover every demand row
        # when the number of rows is large relative to its round budget.
        # Allocate finite offers while building the seed, then check the whole
        # candidate independently before dropping artificial shortage.
        from .exact_s_primal import construct

        try:
            seed = construct(cp, min(deadline, clock() + .04), work_limit=160_000)
            if seed is not None:
                checked = retain(seed)
                if checked is not None and len(checked.plan) <= MAX_COLUMNS // 2:
                    for stock, dense, _ in checked.plan:
                        add((stock, tuple((i, q) for i, q in enumerate(dense) if q)))
                    seeded = True
        except (guard.PlanStop, pricing.PricingLimit, MemoryError):
            pass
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
            checked = retain(proposal)
            seeded |= checked is not None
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

    n = len(parts)
    ok = highspy.HighsStatus.kOk
    ints = lambda values: np.asarray(values, dtype=np.int32)
    floats = lambda values: np.asarray(values, dtype=np.float64)
    positions = ints(range(n))
    zeros = floats([0] * n)
    model, loaded, shortage, live_limits = None, 0, False, {}

    def native(status):
        if status != ok:
            raise pricing.PricingLimit("branch_native_status")

    def master():
        nonlocal model, loaded, shortage, live_limits
        model = highspy.Highs()
        loaded, shortage, live_limits = 0, False, {}
        for name, value in (("output_flag", False), ("threads", 1), ("random_seed", 0), ("solver", "simplex")):
            native(model.setOptionValue(name, value))
        native(model.addRows(n + len(finite), floats(demands + [-highspy.kHighsInf] * len(finite)),
                             floats(demands + quotas), 0, ints([]), ints([]), floats([])))
        native(model.addCols(n, zeros, zeros, zeros, n, positions, positions, floats([1] * n)))
        result["master_builds"] += 1

    def set_shortage(enabled):
        nonlocal shortage
        if enabled == shortage:
            return
        if enabled:
            native(model.changeColsBounds(n, positions, zeros, floats(demands)))
            native(model.changeColsCost(n, positions, floats([1] * n)))
        else:
            native(model.changeColsBounds(n, positions, zeros, zeros))
            native(model.changeColsCost(n, positions, zeros))
        if loaded:
            native(model.changeColsCost(loaded, ints(range(n, n + loaded)),
                                        floats([0 if enabled else costs[j] for j, _ in active[:loaded]])))
        shortage = enabled

    def recover_integer(end):
        """One bounded root MIP, using an isolated snapshot of the priced pool."""
        if not loaded or shortage or end - clock() <= .005:
            return
        restricted = highspy.Highs()
        native(restricted.setOptionValue("output_flag", False))
        native(restricted.setOptionValue("threads", 1))
        native(restricted.setOptionValue("random_seed", 0))
        native(restricted.setOptionValue("mip_max_nodes", 64))
        native(restricted.passModel(model.getLp()))
        native(restricted.changeColsIntegrality(
            loaded, ints(range(n, n + loaded)), np.full(loaded, highspy.HighsVarType.kInteger, dtype=np.uint8)))
        hint = []
        for j, counts, repeats in result["plan"] or ():
            signature = j, tuple((i, q) for i, q in enumerate(counts) if q)
            column = offsets.get(signature, loaded)
            if column >= loaded:
                hint = []
                break
            hint.append((n + column, repeats))
        if hint:
            indices, values = zip(*hint, strict=True)
            result["integer_seeded"] = restricted.setSolution(len(hint), ints(indices), floats(values)) == ok
        remaining = end - clock()
        if remaining <= .001:
            return
        native(restricted.setOptionValue("time_limit", remaining))
        begin = clock()
        restricted.run()
        result["integer_s"] = clock() - begin
        sol = restricted.getSolution()
        if sol.value_valid and all(isfinite(v) and abs(v - round(v)) <= 1e-7 for v in sol.col_value):
            retain(dense_plan(sol.col_value[n:], active[:loaded]))

    def dense_plan(values, signatures):
        plan = []
        for (j, pattern), value in zip(signatures, values, strict=True):
            repeats = round(value)
            if repeats > 0:
                dense = [0] * n
                for i, count in pattern:
                    dense[i] = count
                plan.append((j, tuple(dense), repeats))
        return plan

    def node(restrictions):
        nonlocal loaded, live_limits, root_profits
        if model is None:
            master()
        elif model.getBasis().valid:
            result["basis_transfers"] += 1
        # Restore every touched column before applying the next face. Columns
        # learned on another face are legal here with their ordinary bounds.
        changed = sorted(set(live_limits) | set(restrictions))
        for signature in changed:
            old = live_limits.get(signature, (0, max_use[signature]))
            bounds = restrictions.get(signature, (0, max_use[signature]))
            column = offsets[signature]
            if column < loaded and bounds != old:
                native(model.changeColBounds(n + column, *bounds))
        live_limits = restrictions
        set_shortage(not restrictions and not seeded)
        priced_child = False
        for _ in range(MAX_ROUNDS):
            checkpoint()
            if loaded < len(active):
                starts, rows, coeffs = [], [], []
                upcoming = active[loaded:]
                for j, pattern in upcoming:
                    starts.append(len(rows))
                    for i, quantity in pattern:
                        rows.append(i)
                        coeffs.append(quantity)
                    if j in finite:
                        rows.append(n + finite[j])
                        coeffs.append(1)
                bounds = [restrictions.get(sig, (0, max_use[sig])) for sig in upcoming]
                native(model.addCols(len(upcoming), floats([0 if shortage else costs[j] for j, _ in upcoming]),
                                     floats([lo for lo, _ in bounds]), floats([hi for _, hi in bounds]),
                                     len(rows), ints(starts), ints(rows), floats(coeffs)))
                loaded = len(active)
            checkpoint()
            native(model.setOptionValue("time_limit", max(.001, deadline - clock())))
            result["master_solves"] += 1
            begin = clock()
            status = model.run()
            result["native_s"] += clock() - begin
            result["simplex_iterations"] += max(0, model.getInfo().simplex_iteration_count)
            model_status = model.getModelStatus()
            if model_status == highspy.HighsModelStatus.kInfeasible and not shortage:
                set_shortage(True)
                continue
            if status != ok or model_status != highspy.HighsModelStatus.kOptimal:
                return None
            solution = model.getSolution()
            if not solution.value_valid or not solution.dual_valid or not all(isfinite(v) for v in solution.col_value):
                return None
            if shortage and max(solution.col_value[:n], default=0.) <= 1e-7:
                set_shortage(False)
                continue
            y, z = solution.row_dual[:n], solution.row_dual[n:]
            if not all(isfinite(v) for v in (*y, *z)):
                return None
            profits = [floor(Fraction(str(v)) * SCALE) for v in y]
            rarity = {j: max(0, ceil(-Fraction(str(z[i])) * SCALE)) for j, i in finite.items()}
            if not restrictions and not shortage:
                root_profits = profits
            if restrictions and not priced_child:
                result["priced_children"] += 1
                priced_child = True
            added = False
            for j in range(len(stocks)):
                threshold = SCALE * (0 if shortage else costs[j]) + rarity.get(j, 0)
                room = MAX_COLUMNS - len(active)
                priced = pricing.price_missing(cp, j, profits, by_stock[j], checkpoint, threshold=threshold,
                                               batch_size=min(6 if n >= 16 else 4 if n >= 8 else 1, max(1, room // len(stocks))))
                result["pricing_calls"] += 1
                result["pricing_work"] += priced.work
                result["pricing_peak_states"] = max(result["pricing_peak_states"], priced.peak_states)
                for _, pattern in priced.columns:
                    if len(active) == MAX_COLUMNS:
                        raise pricing.PricingLimit("branch_column_limit")
                    added |= add((j, pattern))
            if added:
                continue
            if shortage:
                return None  # Native shortage is never proof.
            lower = sum(v * y for v, y in zip(demands, profits, strict=True))
            lower -= sum(stocks[j]["avail"] * z for j, z in rarity.items())
            exceptions = []
            for sig in active:
                j, pattern = sig
                lo, hi = restrictions.get(sig, (0, max_use[sig]))
                reduced = SCALE * costs[j] + rarity.get(j, 0) - sum(profits[i] * q for i, q in pattern)
                lower += reduced * (lo if reduced >= 0 else hi)
                if reduced < 0 and sig not in restrictions:
                    exceptions.append([j, [list(pair) for pair in pattern]])
            leaf = {"scale": SCALE, "profits": profits,
                    "penalties": [rarity.get(j, 0) for j in range(len(stocks))], "exceptions": exceptions}
            return solution.col_value[n:], integer_purchase_lower(lower, SCALE, eligible_costs), leaf
        result["stop_reason"] = "branch_round_limit"
        return None

    while pending and result["nodes"] < node_limit and clock() < deadline:
        if node_order == "best_bound":
            where = min(range(len(pending)), key=lambda i: (pending[i][2], -pending[i][3], pending[i][0]))
        else:
            where = -1 if node_order == "depth" else 0
        index, restrictions, _, depth = pending.pop(where)
        result["nodes"] += 1
        if impossible_minimum(restrictions):
            tree[index] = {"structural": True}
            result["structural_prunes"] += 1
            continue
        try:
            try:
                response = node(restrictions)
            except pricing.PricingLimit as exc:
                if index != 0 or model is None or str(exc) not in (
                        "branch_column_limit", "branch_pricing_work_limit", "branch_pricing_state_or_work_limit"):
                    raise
                response = None
                result["stop_reason"] = str(exc)
            if index == 0 and n >= 8:
                now = clock()
                # Large multiplicities benefit from a bounded native
                # recovery slice. This leaves the outer deadline and node cap intact.
                cap = .65 if sum(demands) >= 50_000 else .20
                recover_integer(min(deadline, now + min(cap, (deadline - now) * .25)))
            if response is None:
                unresolved += 1
                continue
            values, lower, leaf = response
            if index == 0:
                root_leaf = leaf
                result["research_root_lower"] = lower
            if best is not None and (lower > best[0] or n >= 8 and lower == best[0]):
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
                plan = dense_plan(rounded, active)
                checked = guard.check(cp, plan, deadline, publication=True)
                if checked is None:
                    unresolved += 1
                    continue
                key = objective_key(cp["objectives"], checked.values)
                if lower > key[0]:
                    unresolved += 1
                    continue
                if best is None:
                    result["first_verified_s"] = clock() - started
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
            pending.append((left, {**restrictions, sig: (lo, split)}, lower, depth + 1))
            pending.append((right, {**restrictions, sig: (split+1, hi)}, lower, depth + 1))
            result["branches"] += 1
        except MemoryError:
            unresolved += 1
            result["stop_reason"] = "branch_memory"
            break
        except (pricing.PricingLimit, guard.PlanStop, ValueError, ArithmeticError) as exc:
            unresolved += 1
            result["stop_reason"] = str(exc)
            model = None
    result.update(frontier=len(pending) + unresolved, columns=len(active))
    if pending and "stop_reason" not in result:
        result["stop_reason"] = "branch_node_limit" if result["nodes"] == node_limit else "branch_deadline"
    if result["frontier"] and root_leaf is not None and "hash" in cp:
        # A fully priced root is a complete one-leaf lower-bound witness.
        # It does not assert that any of the subsequently opened nodes closed.
        result["research_root_certificate"] = {
            "format": COMPRESSED_FORMAT, "canonical_hash": cp["hash"],
            "objective": objective, "tree": [root_leaf],
        }
    elif result["frontier"] and root_profits is not None and "hash" in cp:
        bound_end = min(deadline, clock() + .06)

        def proof_checkpoint():
            if clock() >= bound_end:
                raise ProofLimit("branch_root_bound_deadline")

        try:
            witness = propose_bound(cp, root_profits, SCALE, proof_checkpoint)
            if witness is not None:
                result["research_root_certificate"], result["independent_root_lower"] = witness
        except (pricing.PricingLimit, ProofLimit, MemoryError, ValueError):
            pass
    if best is not None and "hash" in cp and not result["frontier"]:
        result["research_certificate"] = {"format": COMPRESSED_FORMAT, "canonical_hash": cp["hash"],
                                          "objective": objective, "tree": tree}
    return result
