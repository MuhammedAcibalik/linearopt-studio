"""Exact arbitrary-precision integer fixed-geometry stock reassignment.

Preserves every pattern's piece counts (shape), material compatibility,
capacity, max_pieces_per_pattern, finite stock quotas and total demand,
minimizing the additive prefix of user objectives prior to distinct_patterns.
Provides no global cutting optimality proof; the Hub independently checks
every returned proposal through the full physical verifier and objective key.
"""
from collections import Counter, defaultdict
import time

from . import exact_plan_guard as guard, physical
from .canonical import objective_key
from .sparse_plan import SparsePlan

MAX_SHAPES = 8_192
MAX_STOCKS_PER_MAT = 128
MAX_CASE_B_CYCLES = 2_048


def _collapse_shapes(cp, plan):
    parts, stocks = cp["parts"], cp["stocks"]
    widths = [p["w"] for p in parts]
    raw_lengths = [p["l"] for p in parts]
    by_mat = defaultdict(lambda: defaultdict(Counter))
    shape_meta = {}
    if isinstance(plan, SparsePlan):
        rows_iter = plan.rows
        is_sparse = True
    else:
        rows_iter = plan
        is_sparse = False
    for row in rows_iter:
        if is_sparse:
            s, shape_pairs, qty = row
        else:
            s, counts, qty = row
            shape_pairs = tuple((i, c) for i, c in enumerate(counts) if c)
        if not qty or not shape_pairs:
            continue
        mat = stocks[s]["material"]
        key = (mat, shape_pairs)
        by_mat[mat][key][s] += qty
        if key not in shape_meta:
            load = sum(widths[i] * c for i, c in shape_pairs)
            parts_len = sum(raw_lengths[i] * c for i, c in shape_pairs)
            pieces = sum(c for _, c in shape_pairs)
            shape_meta[key] = (load, parts_len, pieces)
    return by_mat, shape_meta


def _arc_terms(cp, stocks_idx, meta_tup, prefix_objs):
    stocks = cp["stocks"]
    load, parts_len, pieces = meta_tup
    terms_by_stock = {}
    for s in stocks_idx:
        st = stocks[s]
        if st["avail"] == 0 or st["C"] < load:
            continue
        m = physical._metrics(cp, s, pieces, parts_len)
        vals = []
        for obj in prefix_objs:
            if obj == "stock_count":
                vals.append(1)
            elif obj == "material_cost":
                vals.append(m["cost"])
            elif obj == "total_stock_length":
                vals.append(m["L"])
            elif obj == "scrap_length":
                vals.append(m["scrap"])
            elif obj == "reusable_remnant":
                vals.append(-m["remnant"])
            else:
                return None
        terms_by_stock[s] = tuple(vals)
    return terms_by_stock


def _pack_weights(bars_m, all_terms, n_objs):
    """Scalarize arbitrary-precision lexicographic prefix via exact base packing."""
    if n_objs == 0:
        return {k: 0 for k in all_terms}
    mults = [1] * n_objs
    running = 1
    for col in range(n_objs - 1, -1, -1):
        mults[col] = running
        if col > 0:
            col_vals = [t[col] for t in all_terms.values()]
            span = (max(col_vals) - min(col_vals)) if col_vals else 0
            running *= bars_m * span + 1
    return {k: sum(t[col] * mults[col] for col in range(n_objs)) for k, t in all_terms.items()}


def _solve_stock_only_chain(stocks, mat_stocks, shape_keys, shape_qty, shape_meta, orig_dist, stock_weights, deadline):
    """Exact O(|S|*|P|) greedy assignment when stock eligibility forms a nested chain."""
    bars_m = sum(shape_qty.values())
    rem_avail = {s: (bars_m if stocks[s]["avail"] is None else stocks[s]["avail"]) for s in mat_stocks}
    by_cost = sorted(mat_stocks, key=lambda s: (stock_weights[s], s))
    order = sorted(shape_keys, key=lambda k: (-shape_meta[k][0], k))
    flow = defaultdict(Counter)
    for k in order:
        if time.monotonic() >= deadline:
            return None
        load = shape_meta[k][0]
        need = shape_qty[k]
        orig = orig_dist[k]
        eligible = [s for s in by_cost if stocks[s]["C"] >= load and rem_avail[s] > 0]
        idx = 0
        while need and idx < len(eligible):
            w_tier = stock_weights[eligible[idx]]
            tier_end = idx + 1
            while tier_end < len(eligible) and stock_weights[eligible[tier_end]] == w_tier:
                tier_end += 1
            tier = eligible[idx:tier_end]
            # Preserve existing stock placement within an equal-cost tier to avoid extra patterns.
            if orig:
                tier.sort(key=lambda s: (0 if orig.get(s, 0) else 1, -orig.get(s, 0), s))
            for s in tier:
                if not need:
                    break
                take = min(need, rem_avail[s])
                if take > 0:
                    flow[k][s] += take
                    rem_avail[s] -= take
                    need -= take
            idx = tier_end
        if need:
            return None
    return flow


def _solve_general_cycle_cancel(stocks, mat_stocks, shape_keys, orig_dist, edge_weights, deadline):
    """Exact anytime negative-cycle canceling on the condensed (K+1)-vertex stock graph."""
    bars_m = sum(sum(orig_dist[k].values()) for k in shape_keys)
    K = len(mat_stocks)
    if K <= 1 or K > MAX_STOCKS_PER_MAT:
        return None
    s_pos = {s: idx for idx, s in enumerate(mat_stocks)}
    used = [sum(orig_dist[k].get(s, 0) for k in shape_keys) for s in mat_stocks]
    cap_avail = [bars_m if stocks[s]["avail"] is None else stocks[s]["avail"] for s in mat_stocks]
    flow = {k: Counter(orig_dist[k]) for k in shape_keys}
    sink = K
    n_verts = K + 1

    # Maintain shapes per stock for quick best-shift lookup
    on_stock = [set() for _ in range(K)]
    for k in shape_keys:
        for s, q in flow[k].items():
            if q > 0:
                on_stock[s_pos[s]].add(k)

    for _ in range(MAX_CASE_B_CYCLES):
        if time.monotonic() >= deadline:
            break
        # Build condensed graph arcs (u, v, weight, shape_key_or_None)
        best_uv = {}
        edges = []
        for u_idx in range(K):
            if not on_stock[u_idx]:
                continue
            u_s = mat_stocks[u_idx]
            if used[u_idx] > 0:
                edges.append((sink, u_idx, 0))
            if used[u_idx] < cap_avail[u_idx]:
                edges.append((u_idx, sink, 0))
            for v_idx in range(K):
                if u_idx == v_idx:
                    continue
                v_s = mat_stocks[v_idx]
                best_delta = None
                best_shape = None
                for k in on_stock[u_idx]:
                    wv = edge_weights.get((k, v_s))
                    if wv is None:
                        continue
                    delta = wv - edge_weights[(k, u_s)]
                    if best_delta is None or delta < best_delta:
                        best_delta = delta
                        best_shape = k
                if best_shape is not None:
                    best_uv[(u_idx, v_idx)] = best_shape
                    edges.append((u_idx, v_idx, best_delta))
        for u_idx in range(K):
            if used[u_idx] < cap_avail[u_idx] and not on_stock[u_idx]:
                edges.append((u_idx, sink, 0))

        # Bellman-Ford negative cycle detection (start at uniform 0 distance)
        dist = [0] * n_verts
        parent = [-1] * n_verts
        last = -1
        for it in range(n_verts):
            changed = False
            for u, v, w in edges:
                nd = dist[u] + w
                if nd < dist[v]:
                    dist[v] = nd
                    parent[v] = u
                    changed = True
                    if it == n_verts - 1:
                        last = v
            if not changed:
                break
        if last == -1:
            break  # Globally optimal over all fixed-shape integer flows for this material!

        # Trace cycle inside predecessor chain
        cur = last
        for _ in range(n_verts):
            cur = parent[cur]
        cyc = []
        node = cur
        while True:
            prev = parent[node]
            cyc.append((prev, node))
            node = prev
            if node == cur:
                break
        cyc.reverse()
        # Verify strictly negative total cycle weight before augmentation
        cycle_weight = 0
        for u, v in cyc:
            if u != sink and v != sink:
                k = best_uv[(u, v)]
                cycle_weight += edge_weights[(k, mat_stocks[v])] - edge_weights[(k, mat_stocks[u])]
        if cycle_weight >= 0:
            break
        # Determine bottleneck capacity along cycle
        bottleneck = bars_m
        for u, v in cyc:
            if u == sink:
                bottleneck = min(bottleneck, used[v])
            elif v == sink:
                bottleneck = min(bottleneck, cap_avail[u] - used[u])
            else:
                k = best_uv[(u, v)]
                bottleneck = min(bottleneck, flow[k][mat_stocks[u]])
        if bottleneck <= 0:
            break
        # Augment along cycle
        for u, v in cyc:
            if u != sink and v != sink:
                k = best_uv[(u, v)]
                u_s, v_s = mat_stocks[u], mat_stocks[v]
                flow[k][u_s] -= bottleneck
                if flow[k][u_s] <= 0:
                    del flow[k][u_s]
                    on_stock[u].discard(k)
                flow[k][v_s] += bottleneck
                on_stock[v].add(k)
                used[u] -= bottleneck
                used[v] += bottleneck
    return flow


def reallocate(cp, plan, deadline, *, stats=None):
    """Return a strictly lexicographically improved verified plan by stock reassignment, else input."""
    if not plan:
        return plan
    t0 = time.monotonic()
    if t0 >= deadline:
        return plan
    objs = cp["objectives"]
    cut = objs.index("distinct_patterns") if "distinct_patterns" in objs else len(objs)
    prefix_objs = [o for o in objs[:cut] if o != "stock_count"]
    if not prefix_objs:
        return plan

    dense_in = plan.dense() if isinstance(plan, SparsePlan) else plan
    try:
        before_checked = guard.check(cp, dense_in, deadline, publication=True)
    except (guard.PlanStop, MemoryError):
        return plan
    if before_checked is None:
        return plan
    before_key = objective_key(objs, before_checked.values)

    by_mat, shape_meta = _collapse_shapes(cp, before_checked.plan)
    if sum(len(v) for v in by_mat.values()) > MAX_SHAPES:
        return plan

    rmin = cp["rules"]["rmin"]
    shape_dep = "reusable_remnant" in prefix_objs or (rmin > 0 and "scrap_length" in prefix_objs)

    stocks = cp["stocks"]
    stocks_by_mat = defaultdict(list)
    for s_idx, st in enumerate(stocks):
        if st["avail"] != 0:
            stocks_by_mat[st["material"]].append(s_idx)

    n_parts = len(cp["parts"])
    new_rows_dense = []
    any_changed = False
    for mat, mat_shapes in by_mat.items():
        if time.monotonic() >= deadline:
            return plan
        mat_stocks = stocks_by_mat[mat]
        shape_keys = list(mat_shapes.keys())
        shape_qty = {k: sum(mat_shapes[k].values()) for k in shape_keys}
        bars_m = sum(shape_qty.values())
        if len(mat_stocks) <= 1:
            for k, orig in mat_shapes.items():
                vec = [0] * n_parts
                for idx, c in k[1]:
                    vec[idx] = c
                tvec = tuple(vec)
                for s, q in orig.items():
                    if q > 0:
                        new_rows_dense.append((s, tvec, q))
            continue

        new_flow = None
        if not shape_dep:
            # Purely stock-only terms
            stock_terms = {}
            for s in mat_stocks:
                st = stocks[s]
                vals = []
                for obj in prefix_objs:
                    if obj == "material_cost":
                        vals.append(st["cost"])
                    elif obj in ("total_stock_length", "scrap_length"):
                        vals.append(st["L"])
                stock_terms[s] = tuple(vals)
            stock_weights = _pack_weights(bars_m, stock_terms, len(prefix_objs))
            new_flow = _solve_stock_only_chain(
                stocks, mat_stocks, shape_keys, shape_qty, shape_meta, mat_shapes, stock_weights, deadline
            )
        else:
            if len(shape_keys) * len(mat_stocks) <= 20_000 and len(mat_stocks) <= MAX_STOCKS_PER_MAT:
                all_terms = {}
                for k in shape_keys:
                    tmap = _arc_terms(cp, mat_stocks, shape_meta[k], prefix_objs)
                    if tmap:
                        for s, tup in tmap.items():
                            all_terms[(k, s)] = tup
                if all_terms:
                    edge_weights = _pack_weights(bars_m, all_terms, len(prefix_objs))
                    new_flow = _solve_general_cycle_cancel(
                        stocks, mat_stocks, shape_keys, mat_shapes, edge_weights, deadline
                    )

        chosen = new_flow if new_flow is not None else mat_shapes
        if chosen != mat_shapes:
            any_changed = True
        for k, s_map in chosen.items():
            vec = [0] * n_parts
            for idx, c in k[1]:
                vec[idx] = c
            tvec = tuple(vec)
            for s, q in s_map.items():
                if q > 0:
                    new_rows_dense.append((s, tvec, q))

    if not any_changed:
        return plan
    try:
        after_checked = guard.check(cp, new_rows_dense, deadline, publication=True)
    except (guard.PlanStop, MemoryError):
        return plan
    if after_checked is None:
        return plan
    after_key = objective_key(objs, after_checked.values)
    if after_key < before_key:
        if stats is not None:
            stats["improved"] = True
            stats["before_key"] = list(before_key)
            stats["after_key"] = list(after_key)
            stats["duration_s"] = round(time.monotonic() - t0, 6)
        return after_checked.plan
    return plan
