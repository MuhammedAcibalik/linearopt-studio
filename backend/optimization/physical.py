"""Authoritative physical cutting semantics (lo-cut/1.0) used by generators. The verifier re-implements checks independently.

Layout of one bar (integer units):
[head_trim h][kerf k] part (kerf part)* [final kerf min(k, leftover)][leftover] [kerf k][tail_trim t]
Head/tail groups exist only when h>0 / t>0. Pattern feasible iff sum(l_i + k) <= W + k.
"""


def metrics(cp, s_idx, counts):
    parts = cp["parts"]
    return _metrics(cp, s_idx, sum(counts), sum(parts[i]["l"] * c for i, c in enumerate(counts) if c))


def sparse_metrics(cp, s_idx, pairs):
    return _metrics(cp, s_idx, sum(c for _, c in pairs), sum(cp["parts"][i]["l"] * c for i, c in pairs))


def _metrics(cp, s_idx, n, parts_len):
    s = cp["stocks"][s_idx]
    r = cp["rules"]
    k, h, t, rmin = r["k"], r["h"], r["t"], r["rmin"]
    load = parts_len + k * (n - 1)
    leftover = s["W"] - load
    final_kerf = min(k, leftover) if leftover > 0 else 0
    rem = leftover - final_kerf
    reusable = rmin > 0 and rem >= rmin
    trim = h + t
    kerf_total = k * (n - 1) + final_kerf + (k if h else 0) + (k if t else 0)
    scrap = trim + kerf_total + (0 if reusable else rem)
    return {"n": n, "parts_len": parts_len, "leftover": leftover, "remnant": rem if reusable else 0,
            "leftover_scrap": 0 if reusable else rem, "kerf": kerf_total, "trim": trim, "scrap": scrap,
            "L": s["L"], "cost": s["cost"]}


def fits(cp, s_idx, counts) -> bool:
    s = cp["stocks"][s_idx]
    parts = cp["parts"]
    if len(counts) != len(parts) or any(type(c) is not int or c < 0 for c in counts):
        return False
    n = sum(counts)
    if n < 1:
        return False
    maxp = cp["constraints"].get("max_pieces_per_pattern")
    if maxp and n > maxp:
        return False
    for i, c in enumerate(counts):
        if c and parts[i]["material"] != s["material"]:
            return False
    return sum(parts[i]["w"] * c for i, c in enumerate(counts)) <= s["C"]


def additive_coeffs(cp, s_idx, counts):
    """Per-bar contribution for each additive objective."""
    m = metrics(cp, s_idx, counts)
    return {"stock_count": 1, "material_cost": m["cost"], "total_stock_length": m["L"],
            "scrap_length": m["scrap"], "reusable_remnant": m["remnant"]}


def objective_values(cp, patterns):
    """patterns: list of (s_idx, counts tuple, reps)."""
    vals = {"stock_count": 0, "material_cost": 0, "total_stock_length": 0, "scrap_length": 0,
            "reusable_remnant": 0, "distinct_patterns": 0}
    signatures = set()
    for s_idx, counts, reps in patterns:
        if reps <= 0:
            continue
        c = additive_coeffs(cp, s_idx, counts)
        for key, v in c.items():
            vals[key] += v * reps
        signatures.add((s_idx, tuple(counts)))
    vals["distinct_patterns"] = len(signatures)
    return vals


def layout(cp, s_idx, counts):
    return sparse_layout(cp, s_idx, ((i, c) for i, c in enumerate(counts) if c))


def sparse_layout(cp, s_idx, pairs):
    s = cp["stocks"][s_idx]
    r = cp["rules"]
    k, h, t, rmin = r["k"], r["h"], r["t"], r["rmin"]
    parts = cp["parts"]
    segs, pos = [], 0

    def add(kind, length, part=None):
        nonlocal pos
        if length > 0:
            seg = {"kind": kind, "start": pos, "length": length}
            if part:
                seg["part"] = part
            segs.append(seg)
            pos += length

    if h:
        add("head_trim", h)
        add("kerf", k)
    order = sorted(pairs, key=lambda pair: -parts[pair[0]]["l"])
    first = True
    for i, count in order:
        for _ in range(count):
            if not first:
                add("kerf", k)
            add("part", parts[i]["l"], parts[i]["code"])
            first = False
    end_usable = s["L"] - ((t + k) if t else 0)
    leftover = end_usable - pos
    if leftover > 0:
        fk = min(k, leftover)
        add("kerf", fk)
        rem = leftover - fk
        add("remnant" if (rmin > 0 and rem >= rmin) else "scrap", rem)
    if t:
        add("kerf", k)
        add("tail_trim", t)
    return segs
