"""Bounded Exact K research refinements; no product proof authority.

The purchase algorithm solves only the fixed-pattern, nested-capacity
assignment face. Sparse rounding proposes a primal, never an LP/IP proof.
Both keep exact stock identities and compressed repetition counts. Callers
must retain their incumbent and independently verify every candidate.
"""
from collections import defaultdict
from fractions import Fraction
from heapq import heappop, heappush
import time

from . import exact_plan_guard as guard
from .exact_k_budget import Stop

MAX_SCAN_CELLS = 2_000_000
MAX_SPARSE_ENTRIES = 1_000_000
MAX_RATIONAL_BITS = 2048
# Same conservative segment estimate as the existing Exact K Hub adapter.
MAX_HUB_SEGMENTS = 100_000


def purchase_fields(cp):
    """Stock-only components of the leading lexicographic face.

    Count is constant for fixed pattern contents. With remnants disabled,
    scrap differs from purchased length by the fixed total part length, and
    reusable remnant is identically zero. Stop at any other objective: its
    value may depend on the pattern/stock pair or on support cardinality.
    """
    fields = []
    for objective in cp['objectives']:
        if objective == 'stock_count':
            continue
        if objective == 'material_cost':
            field = 'cost'
        elif objective == 'total_stock_length':
            field = 'L'
        elif objective == 'scrap_length' and not cp['rules']['rmin']:
            field = 'L'
        elif objective == 'reusable_remnant' and not cp['rules']['rmin']:
            continue
        else:
            break
        if field not in fields:
            fields.append(field)
    return tuple(fields)


def purchase_candidate(cp, checked, deadline):
    """Return a strictly improved fixed-pattern purchase candidate or None.

    Input is a private canonical snapshot and a previously checked plan.
    Sort requirements by decreasing exact fill width. Introduce offers into
    a price heap as their capacity becomes sufficient. Consume the cheapest
    eligible offer in batches, not one bar at a time. An exchange argument
    gives the minimum purchase prefix over these *fixed* contents. This is
    not a lower bound for the original cutting problem.

    The caller's ledger and the product geometry verifier remain mandatory.
    An expired deadline, unsupported prefix or admission limit is abstention.
    """
    if checked is None or time.monotonic() >= deadline:
        return None
    fields = purchase_fields(cp)
    stocks, parts, plan = cp['stocks'], cp['parts'], checked.plan
    n = len(parts)
    if not fields or not plan or len(stocks) < 2 or len(plan)*n > MAX_SCAN_CELLS:
        return None
    ranks = [tuple(s[f] for f in fields) for s in stocks]
    offers = defaultdict(list)
    for j, stock in enumerate(stocks):
        if stock['avail'] != 0:
            offers[stock['material']].append(j)
    minima = {m: min(ranks[j] for j in js) for m, js in offers.items()}
    # Fast rejection: every incumbent bar already attains the (relaxed)
    # material-level minimum. No strict improvement of this prefix exists.
    if all(ranks[j] == minima.get(stocks[j]['material']) for j, _, _ in plan):
        return None
    if time.monotonic() >= deadline:
        return None
    groups = defaultdict(list)
    widths = [p['w'] for p in parts]
    old = [0] * len(fields)
    for j, counts, reps in plan:
        if time.monotonic() >= deadline:
            return None
        load = sum(widths[i]*c for i, c in enumerate(counts) if c)
        groups[stocks[j]['material']].append((load, counts, reps, 2*sum(counts)+6))
        for i, v in enumerate(ranks[j]):
            old[i] += reps*v
    result = []
    segments = 0
    new = [0] * len(fields)
    avail = [s['avail'] for s in stocks]
    for material, rows in groups.items():
        js = sorted(offers.get(material, ()), key=lambda j: (-stocks[j]['C'], j))
        rows.sort(key=lambda row: -row[0])
        heap = []
        pos = 0
        for load, counts, need, row_segments in rows:
            if time.monotonic() >= deadline:
                return None
            while pos < len(js) and stocks[js[pos]]['C'] >= load:
                j = js[pos]
                heappush(heap, (ranks[j], j))
                pos += 1
            while need:
                if not heap or time.monotonic() >= deadline:
                    return None
                rank, j = heap[0]
                q = need if avail[j] is None else min(need, avail[j])
                if q <= 0:
                    return None
                if len(result) >= guard.MAX_ROWS or (len(result)+1)*n > guard.MAX_DENSE_CELLS:
                    return None
                segments += row_segments
                if segments > MAX_HUB_SEGMENTS:
                    return None
                result.append((j, counts, q))
                for i, v in enumerate(rank):
                    new[i] += q*v
                need -= q
                if avail[j] is not None:
                    avail[j] -= q
                    if not avail[j]:
                        heappop(heap)
    if time.monotonic() >= deadline or tuple(new) >= tuple(old):
        return None
    return result


def _dense_row(width, stock, sparse, repetitions, budget):
    budget.tick(width)
    counts = [0] * width
    for index, count in sparse:
        counts[index] = count
    return stock, tuple(counts), repetitions


def recover_sparse_fractional(cp, sol, budget, repair, *, defer_dense=False):
    """Round a sparse rational basis down, repair residual, check full plan.

    `repair` is the existing deadline-aware constructive solver (or an
    independent repair algorithm in tests). The repaired subproblem keeps
    exact part/stock identities and hard rules; its old hash is intentionally
    not forwarded. No partial plan or infeasibility claim is returned.
    The caller still compares the original full lexicographic key.
    """
    def fail(reason):
        return None, {'status': reason}

    try:
        budget.tick()
        phase = sol.get('phase')
        if type(phase) not in (int, Fraction) or phase != 0 or sol.get('basis') is not None:
            return fail('sparse_recovery_not_admitted')
        basis, values = sol['basis_sparse'], sol['x']
        n, m = len(cp['parts']), len(cp['stocks'])
        if len(basis) != len(values) or len(basis) > n+m+1:
            return fail('invalid_sparse_basis')
        parts, stocks = cp['parts'], cp['stocks']
        remaining = [p['d'] for p in parts]
        avail = [s['avail'] for s in stocks]
        rows = []
        maxp = cp['constraints'].get('max_pieces_per_pattern')
        entries = 0
        for (j, sparse), x in zip(basis, values):
            budget.tick()
            if type(j) is not int or type(x) not in (int, Fraction) or x < 0:
                return fail('invalid_sparse_basis')
            if max(x.numerator.bit_length(), x.denominator.bit_length()) > MAX_RATIONAL_BITS:
                return fail('sparse_recovery_rational_limit')
            if j < 0:
                if j not in (-1, -2) or (j == -2 and x):
                    return fail('invalid_sparse_basis')
                continue
            if j >= m or type(sparse) not in (tuple, list) or not 0 < len(sparse) <= n:
                return fail('invalid_sparse_basis')
            entries += len(sparse)
            if entries > MAX_SPARSE_ENTRIES:
                return fail('sparse_recovery_entry_limit')
            budget.tick(len(sparse))
            q = x.numerator // x.denominator
            stock = stocks[j]
            if avail[j] is not None and q > avail[j]:
                return fail('invalid_sparse_basis')
            previous = -1
            load = number = 0
            for i, count in sparse:
                if (type(i) is not int or type(count) is not int or not previous < i < n
                        or not 0 < count <= parts[i]['d'] or parts[i]['material'] != stock['material']):
                    return fail('invalid_sparse_basis')
                previous = i
                load += parts[i]['w']*count
                number += count
                if q*count > remaining[i]:
                    return fail('invalid_sparse_basis')
            if load > stock['C'] or (maxp is not None and number > maxp):
                return fail('invalid_sparse_basis')
            if not q:
                continue
            if len(rows) >= guard.MAX_ROWS or (len(rows)+1)*n > guard.MAX_DENSE_CELLS:
                return fail('publication_admission')
            budget.tick(len(sparse) + (0 if defer_dense else n))
            dense = None if defer_dense else [0]*n
            for i, count in sparse:
                if dense is not None:
                    dense[i] = count
                remaining[i] -= q*count
            if avail[j] is not None:
                avail[j] -= q
            rows.append((j, sparse if dense is None else tuple(dense), q))
        residual_pieces = sum(remaining)
        tail = ()
        if residual_pieces:
            budget.tick(n+m)
            sub = {**cp, 'parts': [dict(p, d=r) for p, r in zip(parts, remaining)],
                   'stocks': [dict(s, avail=a) for s, a in zip(stocks, avail)],
                   'rules': dict(cp['rules']), 'constraints': dict(cp['constraints']),
                   'objectives': list(cp['objectives'])}
            # The subproblem is private residual input, not a canonical proof
            # snapshot. No caller-supplied hash may authorize its validation.
            sub.pop('hash', None)
            now = time.monotonic()
            reserve = min(.05, max(0., budget.end-now)*.10)
            tail = repair(sub, budget.end-reserve)
            if not tail or type(tail) not in (list, tuple):
                return fail('sparse_residual_unrepaired')
            if len(rows)+len(tail) > guard.MAX_ROWS or (len(rows)+len(tail))*n > guard.MAX_DENSE_CELLS:
                return fail('publication_admission')
        if defer_dense:
            rows = [_dense_row(n, j, sparse, q, budget) for j, sparse, q in rows]
        rows.extend(tail)
        budget.tick(len(rows)*n+1)
        checked = guard.check(cp, rows, budget.end, publication=True)
        if checked is None:
            return fail('sparse_recovery_invalid_candidate')
        if sum(2*sum(a)+6 for _, a, _ in checked.plan) > MAX_HUB_SEGMENTS:
            return fail('publication_admission')
        budget.tick()
        return checked.plan, {'status': 'sparse_fractional_recovered', 'residual_pieces': residual_pieces}
    except (Stop, guard.PlanStop, MemoryError):
        return fail('sparse_recovery_resource_stop')
    except (ArithmeticError, TypeError, ValueError, KeyError, IndexError):
        return fail('invalid_sparse_basis')
