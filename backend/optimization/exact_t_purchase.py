"""Generate affine price/capacity witnesses. Replay lives in the certifier."""
from math import gcd

AFFINE_FORMAT = "affine-purchase/v1"


def witness(cp):
    if cp["objectives"][0] != "material_cost":
        return None
    offers = {p["material"]: [] for p in cp["parts"]}
    for stock in cp["stocks"]:
        if stock["material"] in offers and stock["avail"] != 0:
            offers[stock["material"]].append((stock["cost"], stock["C"]))
    relations = []
    for material, pairs in sorted(offers.items()):
        if not pairs:
            return None
        lo, hi = min(pairs), max(pairs)
        dp, dc = hi[0] - lo[0], hi[1] - lo[1]
        if dp <= 0 or dc <= 0:
            return None
        divisor = gcd(dp, dc)
        q, b = dp // divisor, dc // divisor
        a = q * lo[1] - b * lo[0]
        if a <= 0 or max(a, b, q).bit_length() > 64 or any(q * c != a + b * p for p, c in pairs):
            return None
        relations.append([material, q, a, b])
    if relations:
        return {"format": AFFINE_FORMAT, "canonical_hash": cp["hash"], "relations": relations}
    return None
