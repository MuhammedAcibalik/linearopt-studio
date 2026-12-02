"""Bounded compressed layered arc-flow formulation and exact flow replay.

Each source-to-sink path is one nonempty legal pattern. Original part and
stock identities are preserved. State merging is exact for additive KPIs;
minimizing distinct path signatures is deliberately NOT an arc objective.
"""
from collections import Counter, defaultdict
from dataclasses import dataclass
from math import gcd

MAX_NODES = 20_000
MAX_ARCS = 100_000
MAX_WORK = 300_000
MAX_ROWS = 20_000
MAX_CELLS = 8_000_000
MAX_SEGMENTS = 100_000


class GraphLimit(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class Graph:
    # Each arc: tail, head, part index (-1 for no piece), quantity,
    # stock index, terminal reusable remnant (0 for internal arcs).
    arcs: tuple
    nodes: int
    endpoints: tuple
    work: int


def build(cp, checkpoint=lambda: None, *, node_limit=MAX_NODES, arc_limit=MAX_ARCS, work_limit=MAX_WORK):
    if (type(node_limit) is not int or not 2 <= node_limit <= MAX_NODES
            or type(arc_limit) is not int or not 1 <= arc_limit <= MAX_ARCS
            or type(work_limit) is not int or not 1 <= work_limit <= MAX_WORK):
        raise ValueError('invalid_graph_budget')
    arcs, endpoints = [], []
    nodes = work = 0
    ps = cp['parts']
    k, rmin = cp['rules']['k'], cp['rules']['rmin']

    def node():
        nonlocal nodes
        if nodes >= node_limit:
            raise GraphLimit('arc_flow_node_limit')
        out = nodes
        nodes += 1
        return out

    def arc(tail, head, part, q, stock, rem=0):
        nonlocal work
        work += 1
        if len(arcs) >= arc_limit or work > work_limit:
            raise GraphLimit('arc_flow_arc_limit')
        if work % 64 == 0:
            checkpoint()
        arcs.append((tail, head, part, q, stock, rem))

    for j, s in enumerate(cp['stocks']):
        checkpoint()
        if s['avail'] == 0:
            continue
        items = [(i, p['w'], p['d']) for i, p in enumerate(ps)
                 if p['material'] == s['material'] and p['w'] <= s['C']]
        if not items:
            continue
        g = gcd(*(w for _, w, _ in items))
        cap = s['C'] // g
        maxp = cp['constraints'].get('max_pieces_per_pattern', cap)
        # Count can be omitted if it cannot bind. All remaining terminal
        # metrics depend on physical load alone.
        counted = maxp < cap // min(w // g for _, w, _ in items)
        suffix_min = [cap + 1] * (len(items) + 1)
        for i in range(len(items) - 1, -1, -1):
            suffix_min[i] = min(items[i][1] // g, suffix_min[i + 1])
        source = node()
        layer = {(0, 0): source}
        finished = []
        for position, (i, w, d) in enumerate(items):
            checkpoint()
            new = {}
            w //= g
            for (load, count), tail in layer.items():
                # Only zero decisions remain on this path. The physical
                # terminal remnant depends on load, not skipped layers.
                if load and (cap - load < suffix_min[position] or (counted and count == maxp)):
                    finished.append((load, tail))
                    continue
                limit = min(d, (cap-load)//w, maxp-count if counted else d)
                for q in range(limit + 1):
                    state = (load+q*w, count+q if counted else 0)
                    if state not in new:
                        new[state] = node()
                    arc(tail, new[state], i, q, j)
            layer = new
        sink = node()
        finished.extend((load, tail) for (load, _), tail in layer.items() if load)
        for load, tail in finished:
            rem = max(0, s['C'] - load*g - k)
            arc(tail, sink, -1, 0, j, rem if rmin and rem >= rmin else 0)
        endpoints.append((j, source, sink))
    checkpoint()
    return Graph(tuple(arcs), nodes, tuple(endpoints), work)


def decompose(cp, graph, flow, checkpoint=lambda: None):
    """Exact integer replay of a proposed flow, then multiplicity decomposition.

    The graph must have been built locally from this canonical snapshot. No
    foreign graph or float flow is a certificate. Independent plan verifier
    still checks the returned plan before publication.
    """
    if len(flow) != len(graph.arcs) or any(type(q) is not int or q < 0 for q in flow):
        raise ValueError('invalid_integer_flow')
    pieces = sum(p['d'] for p in cp['parts'])
    if any(q > pieces for q in flow):
        raise ValueError('oversized_flow')
    # If every path carries exactly one physical piece, part-edge flow gives
    # the pattern multiplicities. There is no need to retrace shared zero arcs.
    widths = {}
    for part in cp['parts']:
        key, width = part['material'], part['w']
        widths[key] = min(widths.get(key, width), width)
    single_piece = cp['constraints'].get('max_pieces_per_pattern') == 1 or all(
        cp['stocks'][j]['C'] < 2 * widths[cp['stocks'][j]['material']] for j, _, _ in graph.endpoints
    )
    remaining = list(flow)
    balances = [0] * graph.nodes
    demand = [0] * len(cp['parts'])
    outgoing = defaultdict(list)
    individual = Counter()
    for e, (tail, head, i, q, stock, _) in enumerate(graph.arcs):
        if e % 64 == 0:
            checkpoint()
        amount = remaining[e]
        if amount:
            balances[tail] -= amount
            balances[head] += amount
            if i >= 0:
                demand[i] += q*amount
            if single_piece:
                if q:
                    if q != 1 or i < 0:
                        raise ValueError('invalid_single_piece_flow')
                    individual[stock, i] += amount
            else:
                outgoing[tail].append(e)
    if demand != [p['d'] for p in cp['parts']]:
        raise ValueError('flow_demand')
    terminals = set()
    bars = 0
    for j, source, sink in graph.endpoints:
        terminals.update((source,sink))
        q = -balances[source]
        available = cp['stocks'][j]['avail']
        if q < 0 or q != balances[sink] or (available is not None and q > available):
            raise ValueError('flow_stock_balance')
        bars += q
    if any(v for i,v in enumerate(balances) if i not in terminals):
        raise ValueError('flow_conservation')
    if single_piece:
        if individual.total() != bars:
            raise ValueError('flow_stock_balance')
        n = len(demand)
        if len(individual) > MAX_ROWS or n * len(individual) > MAX_CELLS or 8 * len(individual) > MAX_SEGMENTS:
            raise GraphLimit('flow_publication_limit')
        if len(graph.arcs) + (n + 3) * len(individual) > MAX_WORK:
            raise GraphLimit('flow_decomposition_work')
        plan = []
        for (stock, part), quantity in sorted(individual.items(), key=lambda item: (item[0][0], -item[0][1])):
            checkpoint()
            counts = [0] * n
            counts[part] = 1
            plan.append((stock, tuple(counts), quantity))
        return plan
    rows = Counter()
    segments = work = 0
    cursor = [0] * graph.nodes

    def next_live(node):
        nonlocal work
        edges = outgoing[node]
        offset = cursor[node]
        while offset < len(edges) and not remaining[edges[offset]]:
            offset += 1
            work += 1
            if work > MAX_WORK:
                raise GraphLimit('flow_decomposition_work')
            if work % 64 == 0:
                checkpoint()
        cursor[node] = offset
        return edges[offset] if offset < len(edges) else None

    for j, source, sink in graph.endpoints:
        while next_live(source) is not None:
            checkpoint()
            work += len(demand) + 1
            if work > MAX_WORK:
                raise GraphLimit('flow_decomposition_work')
            current, path, counts = source, [], [0] * len(demand)
            while current != sink:
                work += 1
                if work > MAX_WORK:
                    raise GraphLimit('flow_decomposition_work')
                edge = next_live(current)
                if edge is None:
                    raise ValueError('flow_path')
                _, current, i, q, _, _ = graph.arcs[edge]
                if i >= 0:
                    counts[i] += q
                path.append(edge)
                checkpoint()
            count = min(remaining[e] for e in path)
            for e in path:
                remaining[e] -= count
            key = (j,tuple(counts))
            if key not in rows:
                segments += 2*sum(counts)+6
                if len(rows) >= MAX_ROWS or (len(rows)+1)*len(demand)>MAX_CELLS or segments>MAX_SEGMENTS:
                    raise GraphLimit('flow_publication_limit')
            rows[key] += count
    if any(remaining):
        raise ValueError('unused_flow')
    return [(j, a, q) for (j, a), q in sorted(rows.items())]
