"""HiGHS column-generation adapter (Gilmoreâ€“Gomory). Produces LP duals (certified exactly by bounds.py in the Hub)
and an LP-rounding incumbent. It never claims optimality itself; proof comes from certified-bound equality."""
import hashlib
from collections import Counter, deque
from contextlib import nullcontext
import time
from math import floor, fsum, gcd

from . import exact_engine, exact_plan_guard, sparse_plan
from .bounds import DP_WORK, DUAL_SCALE, bar_costs, knapsack_upper
from .exact_k_budget import Stop

SUPPORTED_OBJECTIVES = {"stock_count", "material_cost", "total_stock_length", "scrap_length"}
SUPPORTED_CONSTRAINTS = set()
MAX_ITER = 400


def version():
    import highspy
    h = highspy.Highs()
    return f"highs-cg/{h.versionMajor()}.{h.versionMinor()}.{h.versionPatch()}"


def _closure():
    from .solver_process import CLOSURE_MODE, exact_research_mode
    return exact_research_mode() == CLOSURE_MODE


def _native_limit(model, remaining, cumulative):
    # HiGHS measures time_limit against the lifetime run clock of this
    # instance. Setup and all prior calls already consumed external time.
    elapsed = model.getRunTime() if cumulative else 0.
    model.setOptionValue("time_limit", float(elapsed + remaining))
    return elapsed


def _kinds(cp):
    kinds = []
    for o in cp["objectives"]:
        k = "total_stock_length" if o == "scrap_length" and cp["rules"]["rmin"] == 0 else o
        if k in ("stock_count", "material_cost", "total_stock_length") and k not in kinds:
            kinds.append(k)
    return kinds


def short_purchase(cp, requested):
    """One requested-time policy shared by launch and recovery in T."""
    kinds = _kinds(cp)
    return (requested <= 10 and cp["objectives"][0] == "material_cost" and len(kinds) > 1
            and len({p["material"] for p in cp["parts"]}) > 1
            and any(s["avail"] not in (None, 0) for s in cp["stocks"]))


def _price(cp, y, s_idx, fast_search, checkpoint=None, node_limit=20000):
    """Return the quantized search upper envelope, exactness and a pattern."""
    parts, s = cp["parts"], cp["stocks"][s_idx]
    prof = [floor(max(0.0, y[i]) * DUAL_SCALE) if parts[i]["material"] == s["material"] else 0 for i in range(len(parts))]
    items = [i for i in range(len(parts)) if prof[i] > 0 and parts[i]["w"] <= s["C"]]
    if not items:
        return 0, True, None
    z, exact, a = knapsack_upper(prof, [p["w"] for p in parts], [p["d"] for p in parts], s["C"],
                             node_limit=node_limit, fast_dp=True, fast_search=fast_search, checkpoint=checkpoint)
    return z / DUAL_SCALE, exact, a


def _batch_columns(widths, capacity, dual, seen, deadline):
    """Price several dense prefixes with an optimal two-item completion.

    Only used when no single bar can exceed an individual part demand.
    Positive reduced gains are suggestions for the LP, never a bound.
    """
    from bisect import bisect_right

    order = sorted(range(len(widths)), key=widths.__getitem__)
    sizes, best = [], []
    for i in order:
        sizes.append(widths[i])
        best.append(i if not best or dual[i] > dual[best[-1]] else best[-1])
    for i in sorted(order, key=lambda i: -dual[i] / widths[i])[:24]:
        if time.monotonic() >= deadline:
            return
        gain, choice = 1.000000001, None
        for count in range(1, min(9, (capacity - 2 * sizes[0]) // widths[i]) + 1):
            left = capacity - count * widths[i]
            for j in order:
                if 2 * widths[j] > left:
                    break
                k = best[bisect_right(sizes, left - widths[j]) - 1]
                value = count * dual[i] + dual[j] + dual[k]
                if value > gain:
                    gain, choice = value, (count, j, k)
        if choice:
            count, j, k = choice
            entries = Counter({i: count})
            entries.update((j, k))
            column = (0, tuple(entries.get(idx, 0) for idx in range(len(widths))))
            if column not in seen:
                yield column, list(entries.items())


def _recover_pricing(cp, dual, seen, deadline):
    """One bounded diversification pass after an inconclusive knapsack.

    Reduced gains can add columns to this restricted master only. They
    cannot certify the dual or replace the independent pricing bound.
    """
    from . import exact_balanced_fill

    parts, stock = cp["parts"], cp["stocks"][0]
    width = len(parts)
    remaining = min(1024, 1_250_000 // width)
    added = set()
    plan = exact_balanced_fill.complementary(cp, deadline, lambda: False, {})
    if plan:
        for j, pairs, _ in plan.rows:
            if time.monotonic() >= deadline or not remaining:
                return
            if fsum(dual[i] * n for i, n in pairs) <= 1.000000001:
                continue
            row = [0] * width
            for i, n in pairs:
                row[i] = n
            col = (j, tuple(row))
            if col not in seen and col not in added:
                added.add(col)
                yield col, pairs
                remaining -= 1
    # Also price repeated prefixes with a two-item completion. The fast
    # prefix lookup assumes that no individual demand binds on one bar.
    if (remaining and time.monotonic() < deadline
            and all(p["d"] >= stock["C"] // p["w"] for p in parts)):
        for col, entries in _batch_columns([p["w"] for p in parts], stock["C"], dual, seen, deadline):
            if col not in added:
                added.add(col)
                yield col, entries
                remaining -= 1
                if not remaining:
                    return


def _cg(cp, kind, deadline, stats, seed_columns=(), *, work_rounds=None, snapshots=None, quotas=False, fast_pool=False, staged=False):
    """Incremental restricted LP: append columns and retain the simplex basis.

    The ordinary LP relaxes availability. Short purchase searches may keep
    quota rows when a covering seed exists. Both duals are only proposals.
    LP convergence is never an integer proof, including on a timeout.
    """
    import highspy
    import numpy as np
    started = time.monotonic()
    parts, stocks = cp["parts"], cp["stocks"]
    costs = bar_costs(cp, kind)
    if work_rounds is not None and time.monotonic() >= deadline:
        return None, None, None, []
    coordinates = {column: [(i, c) for i, c in enumerate(column[1]) if c] for column in seed_columns}
    covered = {i for entries in coordinates.values() for i, _ in entries}
    stock_types = Counter(s["material"] for s in stocks if s["avail"] != 0)
    # With count before cost, the master prices all bars equally even when
    # the finite inventory has heterogeneous costs. Keep the proven search
    # and the existing basis ties for these materials.
    protected = ({s["material"] for s in stocks if s["avail"] not in (None, 0)}
                 if cp["objectives"][0] == "stock_count" and "material_cost" in cp["objectives"] else set())
    for s_idx, stock in enumerate(stocks):
        if work_rounds is not None and time.monotonic() >= deadline:
            return None, None, None, []
        if stock["avail"] == 0:
            continue
        for i, part in enumerate(parts):
            if part["material"] == stock["material"] and part["w"] <= stock["C"]:
                maximum = min(part["d"], stock["C"] // part["w"])
                # In the covering LP, a maximal singleton dominates the
                # one-piece column of the same stock at identical cost.
                # Retain the established single-stock basis and its ties.
                compact = stock_types[stock["material"]] > 1 and stock["material"] not in protected
                amounts = (maximum,) if compact else {1, maximum}
                for amount in amounts:
                    counts = [0] * len(parts)
                    counts[i] = amount
                    coordinates[(s_idx, tuple(counts))] = [(i, amount)]
                covered.add(i)
    cols = sorted(coordinates)
    if not cols or len(covered) != len(parts):
        return None, None, None, cols
    h = highspy.Highs()
    h.setOptionValue("output_flag", False)
    h.setOptionValue("threads", 1)
    if work_rounds is not None:
        h.setOptionValue("simplex_iteration_limit", max(4000, 3 * len(parts)))
    empty_i, empty_v = np.array([], dtype=np.int32), np.array([], dtype=np.float64)
    for p in parts:
        h.addRow(p["d"], highspy.kHighsInf, 0, empty_i, empty_v)
    quota_rows = {}
    if quotas:
        for j, stock in enumerate(stocks):
            if stock["avail"] not in (None, 0):
                quota_rows[j] = len(parts) + len(quota_rows)
                h.addRow(0, stock["avail"], 0, empty_i, empty_v)
        stats["quota_rows"] = len(quota_rows)

    if staged:
        model = hashlib.sha256(repr((kind, costs, cp["parts"], cp["stocks"], quota_rows)).encode())
        stats["price_trace"] = []
        # A short B&B cap below 4096 disables the existing exact DP.
        # Preserve that path on small gcd lattices, using the same DP gates.
        widths_by_material = {}
        for part in parts:
            widths_by_material.setdefault(part["material"], []).append(part["w"])
        nodes = []
        for stock in stocks:
            sizes = widths_by_material.get(stock["material"], ())
            compact = sizes and stock["C"] // gcd(*sizes) <= min(20000, DP_WORK // len(sizes))
            nodes.append(20000 if compact else 1536)
        stats["pricing_nodes_per_stock"] = nodes

    def append(stock, entries):
        if staged:
            model.update(repr((stock, entries)).encode())
        if stock in quota_rows:
            entries = [*entries, (quota_rows[stock], 1)]
        indices, values = zip(*entries) if entries else ((), ())
        h.addCol(costs[stock], 0, highspy.kHighsInf, len(indices),
                 np.array(indices, dtype=np.int32), np.array(values, dtype=np.float64))
    for col in cols:
        if work_rounds is not None and time.monotonic() >= deadline:
            return None, None, None, []
        append(col[0], coordinates[col])
    seen = set(cols)
    del coordinates
    y, x, obj = None, None, None
    def checkpoint():
        if time.monotonic() >= deadline:
            raise Stop("pricing_deadline")

    options = {"checkpoint": checkpoint} if work_rounds is not None else {}
    if fast_pool:
        widths = [p["w"] for p in parts]
        fast_pool = (kind == "stock_count" and len(stocks) == 1 and stocks[0]["avail"] is None
                     and not cp["constraints"] and 64 <= len(parts) <= 512 and all(p["material"] == stocks[0]["material"]
                     and p["d"] >= stocks[0]["C"] // p["w"] for p in parts))
    committed = None
    closure = _closure()
    use_orders = closure and (staged or work_rounds is not None)
    if use_orders:
        from .purchase_pricing import density_orders, price

    if closure and staged:
        stats["seed_digest"] = hashlib.sha256(repr(seed_columns).encode()).hexdigest()
        stats["pricing_exit"] = "round_limit"
        stats["native_lp"] = []
    recovered = False
    for _ in range(work_rounds or MAX_ITER):
        remaining = deadline - time.monotonic()
        if remaining <= 0.001:
            if closure and staged:
                stats["pricing_exit"] = "outer_deadline"
            break
        if "first_lp_ready_s" not in stats:
            stats["first_lp_ready_s"] = round(time.monotonic() - started, 4)
        spent = _native_limit(h, remaining, closure)
        h.run()
        if closure and staged:
            stats["native_lp"].append((len(cols), spent, remaining, h.getRunTime(),
                                       h.modelStatusToString(h.getModelStatus()), h.getInfo().simplex_iteration_count))
        if work_rounds is not None:
            stats["simplex_iterations"] = stats.get("simplex_iterations", 0) + h.getInfo().simplex_iteration_count
        sol = h.getSolution()
        if h.getModelStatus() != highspy.HighsModelStatus.kOptimal or not sol.value_valid or not sol.dual_valid:
            if closure and staged:
                stats["pricing_exit"] = "no_optimal_lp"
            break
        dual = list(sol.row_dual)
        y, x, obj = dual[:len(parts)], list(sol.col_value), h.getInfo().objective_function_value
        stats["lp_solves"] += 1
        if snapshots is not None and not (closure and staged):
            snapshots.append((len(cols), x))
        if fast_pool:
            added = 0
            for col, entries in _batch_columns(widths, stocks[0]["C"], y, seen, deadline):
                append(0, entries)
                seen.add(col)
                cols.append(col)
                added += 1
            if added:
                stats["batch_columns"] = stats.get("batch_columns", 0) + added
                continue
        pending = []
        orders = density_orders(cp, y) if use_orders else None
        inexact_before = stats.get("inexact_prices", 0)
        complete = True
        for s_idx, stock in enumerate(stocks):
            if stock["avail"] == 0:
                continue
            if time.monotonic() >= deadline:
                complete = False
                break
            if staged:
                options["node_limit"] = nodes[s_idx]
            try:
                offer = None
                if orders is not None and stock["material"] not in protected:
                    offer = price(orders.get(stock["material"], ()), stock["C"], len(parts),
                                  options.get("node_limit", 20000), checkpoint)
                if offer is None:
                    offer = _price(cp, y, s_idx, stock["material"] not in protected, **options)
                upper, exact, col = offer
            except Stop:
                complete = False
                break
            stats["pricing_calls"] = stats.get("pricing_calls", 0) + 1
            if not exact:
                stats["inexact_prices"] = stats.get("inexact_prices", 0) + 1
            if col is None:
                continue
            entries = [(i, c) for i, c in enumerate(col) if c]
            margin = max(1, costs[s_idx]) * 1e-9
            penalty = -dual[quota_rows[s_idx]] if s_idx in quota_rows else 0
            gain = fsum(y[i] * c for i, c in entries) - costs[s_idx] - penalty
            if gain <= margin:
                if upper - costs[s_idx] - penalty > margin:
                    stats["envelope_only"] = stats.get("envelope_only", 0) + 1
                continue
            column = (s_idx, col)
            if column not in seen:
                pending.append((column, entries))
        if work_rounds is not None:
            name = "pricing_rounds" if complete else "interrupted_pricing_rounds"
            stats[name] = stats.get(name, 0) + 1
            if staged:
                profits = [floor(max(0.0, v) * DUAL_SCALE) for v in y]
                stats["price_trace"].append((len(cols), model.hexdigest(), hashlib.sha256(repr(dual).encode()).hexdigest(),
                                             hashlib.sha256(repr(profits).encode()).hexdigest(), complete,
                                             stats.get("inexact_prices", 0) - inexact_before))
                if complete:
                    committed = y, x, obj
                    if closure:
                        stats["priced_columns"] = len(cols)
                        if snapshots is not None:
                            snapshots.append((len(cols), x))
            if not complete:
                if closure and staged:
                    stats["pricing_exit"] = "partial_scan"
                break
        if (not pending and complete and not recovered and not work_rounds and not staged
                and stats.get("inexact_prices", 0) > inexact_before and kind == "stock_count"
                and cp["objectives"][0] == kind and len(stocks) == 1 and stocks[0]["avail"] is None
                and not cp["constraints"] and all(p["material"] == stocks[0]["material"] for p in parts)):
            from .primal import needs_sparse

            slots = stocks[0]["C"] // min(p["w"] for p in parts)
            if needs_sparse(cp) and slots and obj > sum(p["d"] for p in parts) / slots + 1e-8:
                recovered = True
                end = min(deadline, time.monotonic() + .5)
                pending.extend(_recover_pricing(cp, y, seen, end))
                stats["recovery_columns"] = len(pending)
        if not pending:
            if closure and staged:
                stats["pricing_exit"] = "no_new_column"
            break
        for column, entries in pending:
            seen.add(column)
            cols.append(column)
            append(column[0], entries)
    if staged:
        stats["complete_price_solves"] = stats.get("pricing_rounds", 0)
        if committed:
            y, x, obj = committed
        else:
            # A partial price scan cannot supply a committed dual.
            y = None
            if closure:
                x = obj = None
    stats["columns"] = len(cols)
    # A deadline may occur after adding columns but before another LP solve.
    # Zero-padding is a feasible old restricted-master primal, not a new optimum.
    if x is not None:
        x = x + [0.0] * (len(cols) - len(x))
        stats["lp_active_columns"] = sum(value > 1e-8 for value in x)
    return y, x, obj, cols


def _round(cp, cols, x, deadline=None):
    parts, stocks = cp["parts"], cp["stocks"]
    R = [p["d"] for p in parts]
    avail = [s["avail"] for s in stocks]
    plan = {}
    for j in sorted(range(len(cols)), key=lambda j: -x[j]):
        s_idx, a = cols[j]
        r = floor(x[j] + 1e-9)
        if r <= 0:
            break  # Columns are visited in descending LP value.
        if deadline is not None and time.monotonic() >= deadline:
            return None
        entries = [(i, count) for i, count in enumerate(a) if count]
        r = min([r] + [R[i] // count for i, count in entries])
        if avail[s_idx] is not None:
            r = min(r, avail[s_idx])
        if r <= 0:
            continue
        for i, count in entries:
            R[i] -= count * r
        if avail[s_idx] is not None:
            avail[s_idx] -= r
        plan[(s_idx, a)] = plan.get((s_idx, a), 0) + r
    if any(R):
        sub = {**cp, "parts": [{**p, "d": R[i]} for i, p in enumerate(parts)],
               "stocks": [{**s, "avail": avail[k]} for k, s in enumerate(stocks)]}
        if deadline is None:
            rest = exact_engine.construct(sub)
        else:
            from .exact_s_primal import construct

            rest = construct(sub, deadline=deadline)
        if rest is None:
            return None
        for s_idx, a, r in rest:
            plan[(s_idx, a)] = plan.get((s_idx, a), 0) + r
    return [(s, a, r) for (s, a), r in plan.items()]


def _trim(cp, plan, deadline=None):
    """Remove over-produced pieces (removing a piece from a feasible bar keeps it feasible)."""
    parts = cp["parts"]
    plan = {(s, a): r for s, a, r in plan}
    for i, p in enumerate(parts):
        if deadline is not None and time.monotonic() >= deadline:
            return None
        excess = sum(a[i] * r for (s, a), r in plan.items()) - p["d"]
        while excess > 0:
            if deadline is not None and time.monotonic() >= deadline:
                return None
            (s, a), r = max(((k, v) for k, v in plan.items() if k[1][i]), key=lambda kv: kv[0][1][i])
            k = min(r, excess)
            na = list(a)
            na[i] -= 1
            plan[(s, a)] -= k
            if not plan[(s, a)]:
                del plan[(s, a)]
            if sum(na):
                plan[(s, tuple(na))] = plan.get((s, tuple(na)), 0) + k
            excess -= k
    return [(s, a, r) for (s, a), r in plan.items()]


def _master_start(cp, cols, plan, deadline):
    if not plan:
        return None
    try:
        checked = exact_plan_guard.check(cp, plan, deadline)
    except exact_plan_guard.PlanStop:
        return None
    if checked is None:
        return None
    counts = {(stock, pattern): n for stock, pattern, n in checked.plan}
    values = [counts.pop(col, 0) for col in cols]
    if counts or time.monotonic() >= deadline or any(v > 2**53 for v in values):
        return None
    return values


def _restricted_ip(cp, kind, cols, time_limit, stats=None, *, recovery_end=None, warm_start=None, transition=None,
                   node_limit=128):
    """Price-and-branch: integer master over generated columns (heuristic incumbent, no proof claimed)."""
    import highspy
    import numpy as np

    started = time.monotonic()
    deadline = started + time_limit
    if transition is not None and recovery_end is not None:
        deadline = min(deadline, recovery_end)
    if time_limit <= 0.01 or not cols:
        return None
    parts, stocks = cp["parts"], cp["stocks"]
    costs = bar_costs(cp, kind)
    finite_stocks = [i for i, stock in enumerate(stocks) if stock["avail"] is not None]
    finite = {stock: len(parts) + row for row, stock in enumerate(finite_stocks)}
    offset = 0
    h = None
    if transition is not None and transition.reusable is not None:
        saved = transition.reusable
        size = len(saved.columns)
        if (saved.problem is cp and saved.objective == kind and tuple(cols[:size]) == saved.columns
                and saved.solver.getNumCol() == size and saved.solver.getNumRow() == len(parts) + len(finite)):
            h, offset = saved.solver, size
        transition.reusable = None
    if h is None:
        h = highspy.Highs()
        h.setOptionValue("output_flag", False)
        h.setOptionValue("threads", 1)
        if recovery_end is not None:
            h.setOptionValue("mip_max_nodes", node_limit)
        row_lower = np.array([p["d"] for p in parts] + [0] * len(finite), dtype=np.float64)
        row_upper = np.array([highspy.kHighsInf] * len(parts) + [stocks[i]["avail"] for i in finite_stocks], dtype=np.float64)
        if h.addRows(len(row_lower), row_lower, row_upper, 0, np.empty(0, dtype=np.int32),
                     np.empty(0, dtype=np.int32), np.empty(0, dtype=np.float64)) != highspy.HighsStatus.kOk:
            return None
    starts, indices, values = [], [], []
    for stock, counts in cols[offset:]:
        if time.monotonic() >= deadline:
            return None
        starts.append(len(indices))
        for i, count in enumerate(counts):
            if count:
                indices.append(i)
                values.append(count)
        if stock in finite:
            indices.append(finite[stock])
            values.append(1)
    num_cols = len(cols)
    new_cols = num_cols - offset
    if new_cols:
        if h.addCols(new_cols, np.array([costs[s] for s, _ in cols[offset:]], dtype=np.float64),
                     np.zeros(new_cols), np.full(new_cols, highspy.kHighsInf), len(indices),
                     np.array(starts, dtype=np.int32), np.array(indices, dtype=np.int32),
                     np.array(values, dtype=np.float64)) != highspy.HighsStatus.kOk:
            return None
        if h.changeColsIntegrality(new_cols, np.arange(offset, num_cols, dtype=np.int32),
                                   np.full(new_cols, highspy.HighsVarType.kInteger, dtype=np.uint8)) != highspy.HighsStatus.kOk:
            return None
    if transition is not None:
        if transition.keep_model:
            from .exact_master_r3 import BuiltMaster

            transition.reusable = BuiltMaster(cp, kind, tuple(cols), h)
        if stats is not None:
            stats.update(integer_reused_columns=offset, integer_appended_columns=new_cols)
    observer = None
    if transition is not None:
        from .exact_master_r3 import NativeStartObservation, prepare_start

        hint_started = time.monotonic()
        if transition.warm:
            hint, reason, source = prepare_start(cp, kind, cols, transition.previous, warm_start, deadline)
            accepted = hint is not None and h.setSolution(num_cols, np.arange(num_cols, dtype=np.int32),
                                                          np.array(hint, dtype=np.float64)) == highspy.HighsStatus.kOk
            if accepted:
                observer = NativeStartObservation(h)
            if stats is not None:
                stats.update(purchase_master_warm_start=accepted, warm_start_source=source,
                             warm_start_outcome="accepted_api" if accepted else "native_rejected" if hint is not None else reason,
                             warm_start_prepare_s=round(time.monotonic() - hint_started, 6))
    elif warm_start is not None:
        values = _master_start(cp, cols, warm_start, deadline)
        accepted = (values is not None and h.setSolution(num_cols, np.arange(num_cols, dtype=np.int32),
                                                         np.array(values, dtype=np.float64)) == highspy.HighsStatus.kOk)
        if accepted and _closure():
            from .exact_master_r3 import NativeStartObservation
            observer = NativeStartObservation(h)
        if stats is not None:
            stats["purchase_master_warm_start"] = accepted
    if stats is not None and "component" in stats and _closure():
        digest = hashlib.sha256()
        for col in cols:
            if time.monotonic() >= deadline:
                return None
            digest.update(repr(col).encode())
        stats["master_digest"] = digest.hexdigest()
    remaining = deadline - time.monotonic()
    if transition is not None:
        remaining -= min(.035, max(0., remaining) * .12)
    if stats is not None:
        stats["integer_master_setup_s"] = round(time.monotonic() - started, 4)
        stats["integer_master_columns"] = num_cols
    if remaining <= 0.001:
        return None
    spent = _native_limit(h, remaining, _closure() and bool(offset))
    if stats is not None and _closure():
        stats.update(master_clock_before=spent, master_remaining=remaining)
    solving = time.monotonic()
    with observer if observer is not None else nullcontext():
        h.run()
    sol = h.getSolution()
    if stats is not None:
        if observer is not None:
            stats["warm_start_native_confirmed"] = observer.confirmed
        if "primary_pool" in stats or "component" in stats:
            stats["master_stop"] = h.modelStatusToString(h.getModelStatus())
            stats.update(solve_start=solving, solve_end=time.monotonic(), cutoff=deadline)
        stats["integer_solve_s"] = round(time.monotonic() - solving, 4)
        if recovery_end is not None:
            stats["integer_nodes"] = int(h.getInfo().mip_node_count)
    if not sol.value_valid:
        return None
    if transition is None:
        values = (int(round(x)) for x in sol.col_value)
        plan = [(s, counts, repeats) for (s, counts), repeats in zip(cols, values, strict=True) if repeats > 0]
    else:
        from .exact_master_r3 import read_native

        transition.output = read_native(cp, kind, cols, sol.col_value)
        if transition.output is None:
            return None
        plan = transition.output.rows
    trimming = time.monotonic()
    result = _trim(cp, plan, recovery_end)
    if stats is not None:
        stats["integer_columns_used"] = len(plan)
        stats["integer_trim_s"] = round(time.monotonic() - trimming, 4)
        diversified = stats.get("primal_diversification_columns", 0)
        if diversified:
            stats["diversified_columns_used"] = sum(round(value) > 0 for value in sol.col_value[-diversified:])
    return result


def _exact_fill_columns(cp, deadline):
    """Add sparse, exact-complement patterns to the integer pool."""
    parts, stocks = cp["parts"], cp["stocks"]
    if len(stocks) != 1:
        return []
    capacity = stocks[0]["C"]
    eligible = [i for i, p in enumerate(parts) if p["material"] == stocks[0]["material"] and p["d"] > 0]
    widths = {parts[i]["w"]: i for i in eligible}
    output = set()
    for i in eligible:
        if time.monotonic() >= deadline:
            break
        rem = capacity - parts[i]["w"]
        for j in eligible:
            k = widths.get(rem - parts[j]["w"])
            if k is None:
                continue
            hits = Counter((i, j, k))
            if any(q > parts[idx]["d"] for idx, q in hits.items()):
                continue
            pattern = [0] * len(parts)
            for idx, qty in hits.items():
                pattern[idx] = qty
            column = (0, tuple(pattern))
            if column not in output:
                output.add(column)
                break
    return sorted(output)


def _short_purchase_master(cp, kind, cols, snapshots, master_budget, incumbent, stats):
    end = time.monotonic() + master_budget
    prefixes = [size for size, _ in snapshots if size < len(cols)]
    earlier = None
    if prefixes and master_budget >= .30:
        size = prefixes[-1]
        prefix_stats = {}
        earlier = _restricted_ip(cp, kind, cols[:size], master_budget * .65, prefix_stats,
                                 recovery_end=end, warm_start=incumbent)
        stats.update(purchase_prefix_columns=size, purchase_prefix_master_s=prefix_stats.get("integer_solve_s", 0),
                     purchase_prefix_master_completed=earlier is not None)
    current = _restricted_ip(cp, kind, cols, end - time.monotonic(), stats, recovery_end=end,
                             warm_start=earlier if earlier is not None else incumbent)
    return earlier, current


def _allocated_purchase_master(cp, kind, cols, snapshots, x, seconds, incumbent, stats, features):
    """Select a single master or carry the prefix result within one deadline, keeping warm columns."""
    from .exact_master_r3 import MasterTransition, missing_warm_columns

    deadline = time.monotonic() + seconds
    prefixes = [(size, values) for size, values in snapshots if size < len(cols)]
    prefix_size, prefix_values = prefixes[-1] if prefixes else (0, ())
    cells = len(cp["parts"]) * len(cols)
    setup_allowance = max(.005, min(.045, cells / 25_000_000))
    finishing = max(.065, setup_allowance + .045)
    share = .65
    policy = "two_stage"
    if not prefixes or seconds < .30:
        policy = "single_no_prefix"
    elif "allocate" in features:
        cost = bar_costs(cp, kind)
        prefix_lp = fsum(q * cost[s] for (s, _), q in zip(cols[:prefix_size], prefix_values, strict=True))
        final_lp = fsum(q * cost[s] for (s, _), q in zip(cols, x, strict=True))
        tail = len(cols) - prefix_size
        gain = max(0., (prefix_lp - final_lp) / max(1., abs(prefix_lp)))
        if cells <= 360_000 and tail <= max(12, len(cols) // 60) and gain <= .002:
            policy = "single_small_stable_pool"
        elif tail > len(cols) // 25:
            share = .55
        stats["master_lp_change_ppm"] = round(gain * 1_000_000)

    if "warm_cols" in features and incumbent:
        added_total = 0
        if policy == "two_stage":
            prefix_cols = cols[:prefix_size]
            add_pre = missing_warm_columns(cp, prefix_cols, incumbent, deadline)
            if add_pre:
                prefix_set = set(prefix_cols) | set(add_pre)
                cols = [*prefix_cols, *add_pre, *(c for c in cols[prefix_size:] if c not in prefix_set)]
                prefix_size += len(add_pre)
                added_total += len(add_pre)
        add_full = missing_warm_columns(cp, cols, incumbent, deadline)
        if add_full:
            cols = [*cols, *add_full]
            added_total += len(add_full)
        if added_total:
            stats["warm_start_added_columns"] = added_total

    stats.update(master_allocation=policy, master_cells=cells, master_budget_s=round(seconds, 6),
                 master_setup_allowance_s=round(setup_allowance, 6))
    transfer = MasterTransition(warm="warm" in features)
    if policy != "two_stage":
        return None, _restricted_ip(cp, kind, cols, deadline - time.monotonic(), stats,
                                    recovery_end=deadline, warm_start=incumbent, transition=transfer)

    prefix_stats = {}
    early_budget = min(seconds * share, seconds - finishing)
    first = MasterTransition(warm=transfer.warm, keep_model="reuse" in features)
    earlier = _restricted_ip(cp, kind, cols[:prefix_size], early_budget, prefix_stats,
                             recovery_end=deadline, warm_start=incumbent, transition=first)
    stats.update(purchase_prefix_columns=prefix_size, purchase_prefix_master_completed=earlier is not None,
                 purchase_prefix_master_s=prefix_stats.get("integer_solve_s", 0.),
                 purchase_prefix_setup_s=prefix_stats.get("integer_master_setup_s", 0.),
                 master_prefix_budget_s=round(early_budget, 6))
    remaining = deadline - time.monotonic()
    if remaining < finishing and earlier is not None:
        stats["master_allocation"] = "prefix_only_deadline"
        return earlier, None
    transfer.previous, transfer.reusable = first.output, first.reusable
    current = _restricted_ip(cp, kind, cols, remaining, stats, recovery_end=deadline,
                             warm_start=earlier if earlier is not None else incumbent, transition=transfer)
    return earlier, current


def _purchase_repair(cp, plan, deadline, stats, features, near_floor, work_limit=250_000):
    from .exact_purchase_r2 import repair
    from .primal import _cheaper_stock

    if near_floor:
        plan = _cheaper_stock(cp, plan, deadline)
    result, work = repair(cp, plan, deadline, near_floor=near_floor or "index" not in features,
                          indexed="index" in features, work_limit=work_limit)
    stats.setdefault("purchase_recovery", []).append(work)
    return result


def _recover(cp, kind, cols, snapshots, ledger, deadline, time_limit, stats, *, purchase_features=()):
    """Rank complete, checked recoveries from a bounded sequence of LP bases."""
    from .primal import _cheaper_stock, near_floor_cost_recovery

    def offer(plan, source):
        try:
            state, checked = ledger.offer(plan, source, deadline)
        except (exact_plan_guard.PlanStop, MemoryError):
            return None
        if state == "retained":
            stats["retained_recoveries"] = stats.get("retained_recoveries", 0) + 1
        return checked

    started = time.monotonic()
    for size, values in reversed(snapshots):
        try:
            plan = _round(cp, cols[:size], values, deadline)
        except MemoryError:
            break
        if plan is None:
            continue
        checked = offer(plan, "rounding")
        repair_end = min(deadline, time.monotonic() + .2)
        try:
            if "index" in purchase_features or "recovery" in purchase_features:
                if checked is None:
                    continue
                repaired = _purchase_repair(cp, plan, repair_end, stats, purchase_features, near_floor=True)
            else:
                repriced = _cheaper_stock(cp, plan, repair_end)
                repaired = near_floor_cost_recovery(cp, repriced, repair_end, work_limit=250_000, stats=stats)
        except MemoryError:
            break
        if repaired != plan:
            offer(repaired, "cost_recovery")
    stats["rounding_recovery_s"] = round(time.monotonic() - started, 4)
    mip_time = min(deadline - time.monotonic(), time_limit * .075, 1.0)
    try:
        integer = _restricted_ip(cp, kind, cols, mip_time, stats, recovery_end=deadline)
    except MemoryError:
        integer = None
    offer(integer, "integer_master")
    stats.update(candidates_checked=ledger.checks, candidate_check_s=round(ledger.check_s, 6),
                 retained_recovery=ledger.source)


def _staged_master(cp, cols, snapshots, ledger, rounded, end, stats, features, persist=None):
    """Retain each complete recovery before entering the next native call."""
    from .exact_stock_allocation import reallocate

    from .canonical import objective_key

    trail = stats["integer_trace"] = []

    def checkpoint(rows, stage):
        state, checked = ledger.offer(rows, stage)
        if state == "retained" and persist:
            try:
                persist(checked.plan)
            except (OSError, MemoryError, ValueError, exact_plan_guard.PlanStop):
                stats["checkpoint_write_failed"] = True
        trail.append((stage, state, ledger.key, time.monotonic(),
                      objective_key(cp["objectives"], checked.values) if checked else None))
        return checked

    try:
        seed = ledger.best.plan if ledger.best else None
        checkpoint(rounded, "rounding")
        if len(snapshots) > 1:
            size, values = snapshots[-2]
            checkpoint(_round(cp, cols[:size], values, min(end, time.monotonic() + .04)), "prefix")
        # Never perturb the established terminal master seed with
        # speculative older roundings once its scan has closed the pool.
        if _closure() and stats.get("priced_columns", len(cols)) < len(cols) and len(snapshots) > 2:
            # An improved fractional master can have a worse integer rounding.
            # Keep a bounded suffix of complete prices under the same deadline.
            cutoff = min(end, time.monotonic() + .09)
            for size, values in list(snapshots)[:-2][::-2]:
                if time.monotonic() >= cutoff:
                    break
                checkpoint(_round(cp, cols[:size], values, cutoff), "priced_prefix")
        if ledger.best:
            checkpoint(reallocate(cp, ledger.best.plan, min(end, time.monotonic() + .04)), "rounding_alloc")
        if len({p["material"] for p in cp["parts"]}) <= 8:
            # Keep allocation improvements in the ledger. Feeding a new
            # allocation back into a compact exact price basis changes IP ties.
            compact = all(n >= 4096 for n in stats.get("pricing_nodes_per_stock", ()))
            extra = ledger.best.plan if not compact and ledger.best else None
            integer = _material_master(cp, cols, (seed, rounded, extra), end - .05, stats)
        else:
            integer = _restricted_ip(cp, "material_cost", cols, end - time.monotonic() - .05, stats,
                                     recovery_end=end, warm_start=ledger.best.plan if ledger.best else None)
        candidate = checkpoint(integer, "integer_master")
        if candidate and "p06r_alloc" in features:
            checkpoint(reallocate(cp, candidate.plan, end), "integer_master_alloc")
    except (exact_plan_guard.PlanStop, MemoryError):
        stats["component_interrupted"] = True


def _material_master(cp, cols, seeds, end, stats):
    """Independent material components have disjoint demands and stock quotas.

    Use only complete, checked components, keeping the best full objective
    key within each. The assembled plan still goes through the usual ledger.
    """
    from .canonical import objective_key
    from .exact_master_r3 import missing_warm_columns

    materials = sorted({p["material"] for p in cp["parts"]})
    output, logs = [], []
    if "price_trace" in stats:
        stats["components"] = logs
    for pos, material in enumerate(materials):
        now = time.monotonic()
        if now >= end:
            return None
        cutoff = now + (end - now) / (len(materials) - pos)
        ids = {i for i, s in enumerate(cp["stocks"]) if s["material"] == material}
        sub = {**cp, "parts": [p if p["material"] == material else {**p, "d": 0} for p in cp["parts"]]}
        sub.pop("hash", None)
        pool = [c for c in cols if c[0] in ids]
        incumbent = key = None

        def offer(rows):
            nonlocal incumbent, key
            if rows:
                checked = exact_plan_guard.check(sub, rows, end)
                if checked:
                    cost = objective_key(cp["objectives"], checked.values)
                    if key is None or cost < key:
                        incumbent, key = checked.plan, cost

        for plan in seeds:
            if plan:
                offer([row for row in plan if row[0] in ids])
        if incumbent:
            pool.extend(missing_warm_columns(sub, pool, incumbent, cutoff))
        detail = {"component": pos, "columns": len(pool), "node_limit": 128 // len(materials)}
        local = _restricted_ip(sub, "material_cost", pool, cutoff - time.monotonic() - .01, detail,
                               recovery_end=cutoff, warm_start=incumbent, node_limit=128 // len(materials))
        logs.append(detail)
        offer(local)
        if "price_trace" in stats:
            detail["retained_key"] = key
        if incumbent is None:
            return None
        output.extend(incumbent)
    stats.update(components=logs, master_allocation="disjoint_materials",
                 integer_nodes=sum(m.get("integer_nodes", 0) for m in logs))
    return output


def _solve(cp, time_limit, incumbent, *, work_rounds=None, quality_primal=False, purchase_features=(), policy=None, persist=None):
    from .canonical import objective_key
    from .physical import objective_values
    from .primal import _cheaper_stock, near_floor_cost_recovery

    t0 = time.monotonic()
    kinds = _kinds(cp)
    if not kinds:
        return {"status": "incompatible", "reason": "no objective with a column-generation bound"}
    stats = {"lp_solves": 0}
    duals, lp, plan = {}, {}, incumbent
    ledger = snapshots = None
    deterministic = work_rounds is not None
    from .solver_process import EXACT_021R2_RESEARCH_MODE, exact_research_mode

    integrated = exact_research_mode() == EXACT_021R2_RESEARCH_MODE
    short_purchase = (quality_primal and time_limit <= (10 if integrated else 8) and kinds[0] == "material_cost" and len(kinds) > 1
                      and len({p["material"] for p in cp["parts"]}) > 1
                      and any(s["avail"] not in (None, 0) for s in cp["stocks"]))
    if policy is not None:
        short_purchase = quality_primal and policy
        integrated = True
        stats.update(short_purchase=short_purchase, effective_s=time_limit)
    finish = t0 + time_limit * .98
    if not deterministic and not short_purchase:
        # Preserve the established recovery and proof-first route for compact,
        # longer solves. R2 acts on bounded wide recovery or short purchase.
        purchase_features = ()
    purchase_master = "master" in purchase_features and short_purchase
    stable = purchase_master and "stable_purchase" in purchase_features and not deterministic
    staged = stable and policy is not None and "ledger" in purchase_features
    quotas = stable and incumbent is not None and any(
        s["avail"] not in (None, 0) and s["material"] == u["material"]
        and u["avail"] is None and s["cost"] * u["C"] < u["cost"] * s["C"]
        for s in cp["stocks"] for u in cp["stocks"])
    if deterministic or purchase_master:
        snapshots = deque(maxlen=16 if staged and _closure() else 3)
    if deterministic or "ledger" in purchase_features:
        from .exact_portfolio import Ledger

        ledger = Ledger(cp, finish)
        if deterministic:
            stats["work_round_limit"] = work_rounds
        try:
            ledger.retain(incumbent, "input")
        except (exact_plan_guard.PlanStop, MemoryError):
            pass
    pool = [(s, a) for s, a, _ in (incumbent or [])]
    lengths = {s["L"] for s in cp["stocks"] if s["avail"] != 0}
    equivalent_length = len(lengths) == 1 and kinds == ["stock_count", "total_stock_length"]
    if equivalent_length:
        stats["equivalent_length_pass_skipped"] = True
    for n, kind in enumerate(kinds[:1] if equivalent_length else kinds):
        deadline = t0 + time_limit * .95 * (n + .65) / (1 if equivalent_length else len(kinds))
        if deterministic:
            # Protect recovery before spending the remaining budget on secondary duals.
            deadline = min(finish, t0 + time_limit * (.40 if n == 0 else .69 + .42 * n / len(kinds)))
        rounds = work_rounds
        if stable:
            # Protect the primary dual and integer recovery before secondary
            # pricing. Do not commit a partially priced round to the pool.
            if n == 0:
                deadline = t0 + (.48 if integrated and not quotas else .42) * time_limit
                rounds = min(MAX_ITER, 2 * len(cp["parts"]))
                if staged:
                    rounds = min(128, rounds)
                    deadline = t0 + .42 * time_limit
            elif time.monotonic() + .02 >= deadline:
                continue
        try:
            y, x, obj, cols = _cg(cp, kind, deadline, stats, pool, work_rounds=rounds,
                                  **({"staged": True} if staged and n == 0 else {}),
                                  snapshots=snapshots if n == 0 else None, quotas=quotas and n == 0,
                                  fast_pool=integrated and equivalent_length and time_limit <= 5
                                  and len(cp["stocks"]) == 1 and cp["stocks"][0]["avail"] is None)
        except MemoryError:
            if ledger is None:
                raise
            break
        if y is None:
            break
        if stable and n == 0:
            stats["primary_pool"] = {
                "start": t0, "end": time.monotonic(), "deadline": deadline,
                "round_limit": rounds, "solves": stats["lp_solves"], "columns": len(cols),
                "order_sha256": hashlib.sha256(repr(cols).encode()).hexdigest(),
                "dual_sha256": hashlib.sha256(repr(y).encode()).hexdigest(),
            }
        duals[kind], lp[kind] = y, obj
        pool = cols
        if n == 0 and deterministic:
            recovery_end = min(finish, t0 + time_limit * (.70 if len(kinds) > 1 else .97))
            recovery_options = {"purchase_features": purchase_features} if purchase_features else {}
            _recover(cp, kind, cols, snapshots, ledger, recovery_end, time_limit, stats, **recovery_options)
            if ledger.best is not None and ledger.source != "input":
                plan = ledger.best.plan
        elif n == 0:
            # Full canonical lexicographic comparison, including lower levels.
            rounding = time.monotonic()
            if staged:
                try:
                    rounded = _round(cp, cols, x, finish)
                except (exact_plan_guard.PlanStop, MemoryError):
                    rounded = None
            else:
                rounded = _round(cp, cols, x)
            now = time.monotonic()
            stats["rounding_s"] = round(now - rounding, 4)
            master_budget = t0 + time_limit * .95 / len(kinds) - now
            if stable:
                master_budget = t0 + .80 * time_limit - now
            elif short_purchase:
                # Use part of the next pricing slot to stabilize the short
                # cost-first master so root/early nodes finish within budget.
                extra_frac = .55 if "p06r_alloc" in purchase_features else .30
                extra = time_limit * .95 * extra_frac / len(kinds)
                master_budget += extra
                stats["primary_master_extra_s"] = round(extra, 4)
            if equivalent_length:
                # Spend the redundant pricing slot on the primary pool. Keep
                # the original minimum master share and the same outer budget.
                master_budget = min(t0 + time_limit * .95 - now,
                                    max(master_budget, time_limit * .95 * .35 / len(kinds)))
                length = next(iter(lengths))
                duals["total_stock_length"] = [v * length for v in y]
                lp["total_stock_length"] = obj * length
            # Larger search windows grew a substantially larger MIP tree in
            # the exact-fill pool. Keep the established pool for long runs.
            if (.01 < master_budget and time_limit <= 30 and equivalent_length
                    and len(cp["stocks"]) == 1 and cp["stocks"][0]["avail"] is None):
                extra = _exact_fill_columns(cp, now + min(.10, max(0, master_budget) * .1))
                if extra:
                    present = set(cols)
                    additions = [col for col in extra if col not in present]
                    stats["primal_diversification_columns"] = len(additions)
                    cols = [*cols, *additions]
                master_budget -= time.monotonic() - now
            if staged:
                _staged_master(cp, cols, snapshots, ledger, rounded, t0 + .89 * time_limit, stats, purchase_features, persist)
                plan = ledger.best.plan if ledger.best else plan
                continue
            if purchase_master:
                master_features = purchase_features & {"warm", "allocate", "reuse", "warm_cols"}
                if "warm_cols" in purchase_features:
                    seeds = [c for c in (plan, rounded) if c]
                    warm_seed = (min(seeds, key=lambda c: objective_key(cp["objectives"], objective_values(cp, c)))
                                 if len(seeds) > 1 else (seeds[0] if seeds else None))
                else:
                    warm_seed = rounded or plan
                if stable and len({p["material"] for p in cp["parts"]}) <= 8:
                    earlier = integer = None
                    try:
                        integer = _material_master(cp, cols, (plan, rounded), t0 + .80 * time_limit, stats)
                    except (exact_plan_guard.PlanStop, MemoryError):
                        stats["component_interrupted"] = True
                elif master_features:
                    earlier, integer = _allocated_purchase_master(cp, kind, cols, snapshots, x, master_budget,
                                                                  warm_seed, stats, master_features)
                else:
                    earlier, integer = _short_purchase_master(cp, kind, cols, snapshots, master_budget, warm_seed, stats)
            else:
                earlier = None
                integer = _restricted_ip(cp, kind, cols, master_budget, stats)
            master_alloc = None
            if "p06r_alloc" in purchase_features and (integer or earlier):
                from .exact_stock_allocation import reallocate

                alloc_stats = {}
                target = integer if integer else earlier
                master_alloc = reallocate(cp, target, min(time.monotonic() + .06, finish), stats=alloc_stats)
                if alloc_stats:
                    stats["integer_master_alloc"] = alloc_stats
            if ledger is not None:
                for source, candidate in (("rounding", rounded), ("integer_master_prefix", earlier),
                                          ("integer_master", integer), ("integer_master_alloc", master_alloc)):
                    try:
                        ledger.offer(candidate, source)
                    except (exact_plan_guard.PlanStop, MemoryError):
                        break
                if ledger.best is not None:
                    plan = ledger.best.plan
            else:
                cands = [c for c in (plan, rounded, earlier, integer, master_alloc) if c]
                if cands:
                    plan = min(cands, key=lambda c: objective_key(cp["objectives"], objective_values(cp, c)))
    if not deterministic and plan and cp["objectives"][0] == "material_cost":
        started = time.monotonic()
        deadline = min(started + .10, t0 + time_limit * .98)
        if "index" in purchase_features or "recovery" in purchase_features:
            repaired = plan
            try:
                if ledger is not None or exact_plan_guard.check(cp, plan, deadline) is not None:
                    proposal = _purchase_repair(cp, plan, deadline, stats, purchase_features, near_floor=False)
                    if "p06r_alloc" in purchase_features and proposal:
                        from .exact_stock_allocation import reallocate

                        proposal = reallocate(cp, proposal, min(deadline + .04, finish))
                    if ledger is not None or exact_plan_guard.check(cp, proposal, finish) is not None:
                        repaired = proposal
            except (exact_plan_guard.PlanStop, MemoryError):
                pass
        else:
            repriced = _cheaper_stock(cp, plan, deadline)
            repaired = near_floor_cost_recovery(cp, repriced, deadline)
        if ledger is not None:
            try:
                applied = ledger.retain(repaired, "cost_recovery") == "retained"
            except (exact_plan_guard.PlanStop, MemoryError):
                applied = False
        else:
            costs = bar_costs(cp, "material_cost")
            # A strictly better primary cost preserves the lexicographic key.
            applied = sum(costs[s] * n for s, _, n in repaired) < sum(costs[s] * n for s, _, n in plan)
        if applied:
            plan = ledger.best.plan if ledger is not None else repaired
            if staged and "index" in purchase_features:
                # Newly formed patterns can supply new partners. Share the
                # original exchange work and wall limits, retaining strict wins.
                left = 250_000 - stats["purchase_recovery"][-1].get("work", 250_000)
                for _ in range(2):
                    if left <= 0 or time.monotonic() >= deadline:
                        break
                    try:
                        next_plan = _purchase_repair(cp, plan, deadline, stats, purchase_features, False, left)
                        left -= stats["purchase_recovery"][-1].get("work", 250_000)
                        if ledger.retain(next_plan, "exchange") != "retained":
                            break
                        plan = ledger.best.plan
                    except (exact_plan_guard.PlanStop, MemoryError):
                        break
        stats["cost_recovery_s"] = round(time.monotonic() - started, 4)
        stats["cost_recovery_applied"] = applied
        if staged and applied and persist and _closure():
            try:
                persist(ledger.best.plan)
            except (OSError, MemoryError, ValueError, exact_plan_guard.PlanStop):
                stats["checkpoint_write_failed"] = True
    if ledger is not None and "ledger" in purchase_features:
        stats.update(purchase_candidate_checks=ledger.checks, purchase_retained_stage=ledger.source)
    return {"status": "feasible" if plan else "unknown", "plan": plan, "levels_proven": 0, "duals": duals,
            "lp_bound": lp, "first_feasible_s": time.monotonic() - t0 if plan else None,
            "duration_s": round(time.monotonic() - t0, 4), "model": {"rows": len(cp["parts"]), **stats}}

def _equivalent_parts(cp, incumbent):
    """Collapse physically exchangeable codes for the additive CG subproblem."""
    parts = cp["parts"]
    classes = {}
    for i, part in enumerate(parts):
        classes.setdefault((part["material"], part["w"]), []).append(i)
    if len(classes) * 3 > len(parts) * 2:
        seed = incumbent.dense() if isinstance(incumbent, sparse_plan.SparsePlan) else incumbent
        return cp, seed, None
    groups = list(classes.values())
    reduced = {**cp, "parts": [
        {**parts[group[0]], "d": sum(parts[i]["d"] for i in group)} for group in groups
    ]}
    # This is a private subproblem, not a canonical snapshot for certification.
    reduced.pop("hash")
    seeds = Counter()
    if isinstance(incumbent, sparse_plan.SparsePlan):
        mapping = {i: g for g, group in enumerate(groups) for i in group}
        for stock, pairs, repeat in incumbent.rows:
            counts = [0] * len(groups)
            for i, count in pairs:
                counts[mapping[i]] += count
            seeds[stock, tuple(counts)] += repeat
    else:
        for stock, counts, repeat in incumbent or ():
            seeds[stock, tuple(sum(counts[i] for i in group) for group in groups)] += repeat
    return reduced, [(s, counts, repeat) for (s, counts), repeat in seeds.items()] or None, groups


def _restore_part_codes(cp, plan, groups, deadline):
    """Split grouped repetitions into exact original demand, with bounded work."""
    remaining = [p["d"] for p in cp["parts"]]
    next_member = [0] * len(groups)
    output = Counter()
    for stock, counts, repeats in plan:
        active = [(j, count) for j, count in enumerate(counts) if count]
        while repeats:
            if time.monotonic() >= deadline:
                return None
            assigned = []
            take_repeats = repeats
            for j, count in active:
                group = groups[j]
                cursor = next_member[j]
                while cursor < len(group) and remaining[group[cursor]] == 0:
                    cursor += 1
                next_member[j] = cursor
                for i in range(cursor, len(group)):
                    idx = group[i]
                    take = min(count, remaining[idx])
                    if take:
                        assigned.append((idx, take))
                        take_repeats = min(take_repeats, remaining[idx] // take)
                        count -= take
                    if not count:
                        break
                if count:
                    return None
            dense = [0] * len(remaining)
            for i, count in assigned:
                dense[i] = count
                remaining[i] -= count * take_repeats
            output[stock, tuple(dense)] += take_repeats
            repeats -= take_repeats
    if any(remaining):
        return None
    return [(s, counts, repeat) for (s, counts), repeat in output.items()]


def deterministic_search(cp):
    from .exact_t_sparse import MIN_PART_TYPES
    from .solver_process import UNIFIED_RESEARCH_MODES, exact_research_mode

    parts = cp["parts"]
    if (len(parts) < MIN_PART_TYPES or cp["objectives"][0] != "material_cost"
            or exact_research_mode() not in UNIFIED_RESEARCH_MODES
            or not any(stock["avail"] not in (None, 0) for stock in cp["stocks"])):
        return False
    # Compact masters already have room for the existing restricted MIP and
    # exact code lift. Apply the bounded recovery only to genuinely wide ones.
    classes = {(part["material"], part["w"]) for part in parts}
    return len(classes) * 3 > len(parts) * 2


def solve(cp, time_limit, incumbent=None, *, requested_time_limit=None, quality_primal=False, purchase_features=(), checkpoint=None):
    started = time.monotonic()
    if set(cp["objectives"]) - SUPPORTED_OBJECTIVES or set(cp["constraints"]) - SUPPORTED_CONSTRAINTS:
        return {"status": "incompatible", "reason": "column generation does not model this objective/constraint contract"}
    work_rounds = None
    if deterministic_search(cp):
        # Solver launch and import time may reduce the wall budget. The work
        # limit is chosen from the original request, before those deductions.
        requested = time_limit if requested_time_limit is None else requested_time_limit
        work_rounds = min(MAX_ITER, max(3, int(.8 * requested)))
    options = {"work_rounds": work_rounds}
    from .solver_process import RETENTION_RESEARCH_MODES, exact_research_mode
    if exact_research_mode() in RETENTION_RESEARCH_MODES:
        options["policy"] = short_purchase(cp, time_limit if requested_time_limit is None else requested_time_limit)
    groups = None
    if checkpoint and options.get("policy"):
        def persist(rows):
            # Recover original identities before committing any component mix.
            if groups:
                rows = _restore_part_codes(cp, rows, groups, started + time_limit)
            if rows and exact_plan_guard.check(cp, rows, started + time_limit, publication=True):
                checkpoint(rows)
        options["persist"] = persist
    if quality_primal:
        options["quality_primal"] = True
    if purchase_features:
        from .solver_process import (EXACT_P04R2_RESEARCH_MODE, EXACT_P06_RESEARCH_MODE, EXACT_P06R_RESEARCH_MODE,
                                     EXACT_021_RESEARCH_MODE, TIMED_RESEARCH_MODES, exact_research_mode)

        if exact_research_mode() in (EXACT_P04R2_RESEARCH_MODE, EXACT_P06_RESEARCH_MODE,
                                      EXACT_P06R_RESEARCH_MODE, EXACT_021_RESEARCH_MODE, *TIMED_RESEARCH_MODES):
            options["purchase_features"] = purchase_features
    # Retained remnants make scrap pattern-dependent. The restricted master
    # prices only additive bar costs, so keep the original columns in this case.
    if cp["rules"]["rmin"] and "scrap_length" in cp["objectives"]:
        seed = incumbent.dense() if isinstance(incumbent, sparse_plan.SparsePlan) else incumbent
        return _solve(cp, time_limit, seed, **options)
    reduced, seed, groups = _equivalent_parts(cp, incumbent)
    if groups is None:
        return _solve(cp, time_limit, seed, **options)
    elapsed = time.monotonic() - started
    # Reserve a small portion of the existing budget for exact code recovery.
    recovery_budget = min(.25, max(.02, time_limit * .05))
    result = _solve(reduced, max(0, time_limit - elapsed - recovery_budget), seed, **options)
    if result.get("plan") is not None:
        from .solver_process import INDUSTRIAL_RESEARCH_MODES, exact_research_mode

        if exact_research_mode() in INDUSTRIAL_RESEARCH_MODES and isinstance(incumbent, sparse_plan.SparsePlan):
            from . import exact_t_sparse
            from .exact_k_budget import Budget, Stop

            try:
                restored = exact_t_sparse.lift(cp, result["plan"], groups,
                                               Budget(started + time_limit, exact_t_sparse.MAX_WORK))
            except (Stop, MemoryError, ValueError):
                restored = None
        else:
            try:
                restored = _restore_part_codes(cp, result["plan"], groups, started + time_limit)
            except MemoryError:
                restored = None
        if restored is None:
            if "persist" in options:
                result["restore_interrupted"] = True
            result.update(plan=incumbent, status="feasible" if incumbent else "unknown",
                          first_feasible_s=0.0 if incumbent else None)
        else:
            result["plan"] = restored
    for objective, vector in result.get("duals", {}).items():
        expanded = [0] * len(cp["parts"])
        for value, group in zip(vector, groups, strict=True):
            for i in group:
                expanded[i] = value
        result["duals"][objective] = expanded
    if "model" in result:
        result["model"].update(effective_rows=len(groups), rows=len(cp["parts"]))
    result["duration_s"] = round(time.monotonic() - started, 4)
    return result
