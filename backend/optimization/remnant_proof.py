"""Check an upper bound on total reusable length under a proved bar count.

Only original widths, integer prices and finite demands enter this replay.
The assertion fails if even the relaxation can exceed the claimed bound.
"""


def excludes_improvement(lots, usable, scale, slack, threshold, bound, tick):
    # Every reusable bar misses at least one unit (checked by the caller).
    # A price-zero item cannot help a bar achieve a larger reusable end.
    units = sorted((u for u in lots if 0 < u < scale), reverse=True)
    costs = {}
    for u in units:
        tick()
        limit = slack * ((scale - 1) // u)
        prefix = [0]
        for width, count in sorted(lots[u]):
            for _ in range(min(count, limit + 1 - len(prefix))):
                prefix.append(prefix[-1] + width)
            if len(prefix) > limit:
                break
        costs[u] = prefix

    # Exact unit totals, with unlimited use of the cheapest width of each
    # class. The suffixes also prune the finite partition search below.
    minimum = [[0] + [usable + 1] * (scale - 1)]
    for u in reversed(units):
        tick()
        row = minimum[-1].copy()
        for t in range(u, scale):
            row[t] = min(row[t], row[t - u] + costs[u][1])
        minimum.append(row)
    minimum.reverse()
    upper = [0]
    for t in range(1, slack + 1):
        tick()
        gains = [upper[-1]]
        for j in range(1, t + 1):
            gain = usable - minimum[0][scale - j]
            if gain >= threshold:
                gains.append(gain + upper[t - j])
        upper.append(max(gains))
    if upper[slack] <= bound:
        return True

    # In any improvement, each bar missing j units must contribute at
    # least bound + 1 - upper[slack-j], as well as meeting the threshold.
    rows = []

    def enumerate_rows(start, need, load, pattern, deficit, limit):
        tick()
        if not need:
            rows.append((deficit, usable - load, pattern))
            return
        for i in range(start, len(units)):
            u = units[i]
            prefix = costs[u]
            for n in range(1, min(need // u + 1, len(prefix))):
                tick()
                left = need - n * u
                weight = load + prefix[n]
                if weight + minimum[i + 1][left] <= limit:
                    enumerate_rows(i + 1, left, weight, pattern + ((u, n),), deficit, limit)

    for j in range(1, slack + 1):
        limit = usable - max(threshold, bound + 1 - upper[slack - j])
        if minimum[0][scale - j] <= limit:
            enumerate_rows(0, scale - j, 0, (), j, limit)
    rows.sort(key=lambda r: (r[0], -r[1]))

    # Unlimited repetitions of each suffix give upper bounds even if two
    # competing patterns would use the very same copy of a short piece.
    tail = [[0] * (slack + 1)]
    for deficit, gain, _ in reversed(rows):
        tick(slack + 1)
        row = tail[-1].copy()
        for t in range(deficit, slack + 1):
            row[t] = max(row[t], gain + row[t - deficit])
        tail.append(row)
    tail.reverse()

    used = [0] * scale

    def visit(start, left, value):
        if value > bound:
            return False
        for i in range(start, len(rows)):
            tick()
            if value + tail[i][left] <= bound:
                break
            deficit, gain, pattern = rows[i]
            if deficit > left:
                break
            more = tail[i][left - deficit]
            if value + gain + more <= bound:
                continue
            # For a multiset of rows only the aggregate withdrawal matters.
            # Charge the next cheapest copies, without imposing an individual
            # remnant threshold on this artificial allocation.
            total = value + usable
            for u, n in pattern:
                k = used[u]
                if k + n >= len(costs[u]):
                    break
                total -= costs[u][k + n] - costs[u][k]
            else:
                if total + more <= bound:
                    continue
                for u, n in pattern:
                    used[u] += n
                if not visit(i, left - deficit, total):
                    return False
                for u, n in pattern:
                    used[u] -= n
        return True

    return visit(0, slack, 0)
