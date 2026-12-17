"""Private bounded pricing for quota masters. No certification authority."""
from functools import cmp_to_key
from math import floor, gcd

from .bounds import DP_WORK, DUAL_SCALE


def density_orders(cp, dual):
    """Reuse the exact stable density order across stock offers of one material."""
    groups = {}
    for i, part in enumerate(cp["parts"]):
        profit = floor(max(0., dual[i]) * DUAL_SCALE)
        if profit:
            groups.setdefault(part["material"], []).append((profit, part["w"], i, part["d"]))

    def compare(a, b):
        delta = b[0] * a[1] - a[0] * b[1]
        return (delta > 0) - (delta < 0)

    for group in groups.values():
        group.sort(key=cmp_to_key(compare))
    return groups


def price(order, capacity, width, limit, checkpoint):
    """Same lazy integer DFS as knapsack_upper for nonbinding demand limits.

    Even at the root, no item can be exhausted while another copy fits.
    Thus each fractional suffix bound uses only its first density. Once a
    sibling quantity is fixed, the next density bounds the residual. Return
    None for the general bounded or dynamic solver. Preserve node order and
    equality pruning because both affect the column at a finite work limit.
    """
    checkpoint()
    items = [(p, w, i) for p, w, i, d in order if w <= capacity]
    # Integer coverage alone is insufficient. If demand equals floor(C/w)
    # with leftover space, the general fractional bound can use the next
    # density for that space. Preserve its pruning and finite-node ties.
    if not items or any(w <= capacity and d * w < capacity for _, w, _, d in order):
        return None
    n = len(items)
    if limit >= 4096:
        # The general pricer can switch to exact lattice DP or its
        # equal-density shortcut. Do not change either path or its ties.
        if capacity // gcd(*(w for _, w, _ in items)) <= min(20000, DP_WORK // n):
            return None
        p0, w0, _ = items[0]
        if all(p * w0 == p0 * w for p, w, _ in items):
            return None
    # The final sibling has an empty suffix with zero value.
    items.append((0, 1, -1))
    best, choice = 0, ()
    stack = [(0, capacity, 0, (), None)]
    nodes = 0
    while stack:
        if nodes % 8 == 0:
            checkpoint()
        nodes += 1
        if nodes > limit:
            break
        k, left, value, path, q = stack.pop()
        if value > best:
            best, choice = value, path
        if k == n:
            continue
        profit, weight, index = items[k]
        if q is None:
            if left * profit <= (best - value) * weight:
                continue
            q = left // weight
        else:
            p, w, _ = items[k + 1]
            if (left - q * weight) * p <= (best - value - q * profit) * w:
                continue
        if q:
            stack.append((k, left, value, path, q - 1))
            # A zero quantity has no physical occurrence. Avoid copying
            # every preceding zero when traversing a wide density order.
            path = path + ((index, q),)
        stack.append((k + 1, left - q * weight, value + q * profit, path, None))
    checkpoint()
    column = [0] * width
    for i, q in choice:
        column[i] = q
    exact = nodes <= limit
    upper = best if exact else max(best, capacity * items[0][0] // items[0][1])
    return upper / DUAL_SCALE, exact, tuple(column)
