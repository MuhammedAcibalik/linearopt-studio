"""Exact feasible-pattern enumeration (all count vectors bounded by demand)."""
import sys
import time


class PatternLimit(Exception):
    pass


def compatible_parts(cp, s_idx):
    s = cp["stocks"][s_idx]
    return [i for i, p in enumerate(cp["parts"]) if p["material"] == s["material"] and p["w"] <= s["C"]]


def enumerate_patterns(cp, limit=20000, deadline=None):
    sys.setrecursionlimit(max(10000, len(cp["parts"]) * 4))
    parts = cp["parts"]
    maxp = cp["constraints"].get("max_pieces_per_pattern") or 10**18
    out = []
    visited = 0
    for s_idx, s in enumerate(cp["stocks"]):
        if s["avail"] == 0:
            continue
        comp = compatible_parts(cp, s_idx)
        counts = [0] * len(parts)

        def rec(j, cap, n):
            nonlocal visited
            visited += 1
            if deadline is not None and visited % 256 == 0 and time.monotonic() >= deadline:
                raise PatternLimit("pattern enumeration deadline; incomplete set")
            if j == len(comp):
                if n > 0:
                    out.append((s_idx, tuple(counts)))
                    if len(out) > limit:
                        raise PatternLimit()
                return
            i = comp[j]
            w = parts[i]["w"]
            mx = min(parts[i]["d"], cap // w, maxp - n)
            for c in range(mx, -1, -1):
                counts[i] = c
                rec(j + 1, cap - c * w, n + c)
            counts[i] = 0

        rec(0, s["C"], 0)
    return out
