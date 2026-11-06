"""Independent plan verifier. Deliberately does NOT import physical.py: it re-derives every rule from the
canonical snapshot and walks the published segment geometry."""
from collections import Counter

VERIFIER_VERSION = "lo-verifier/1.0"


def _check_bar(cp, stock, segs, errors, tag):
    r = cp["rules"]
    k, h, t, rmin = r["k"], r["h"], r["t"], r["rmin"]
    parts = {p["code"]: p for p in cp["parts"]}
    pos = 0
    for sg in segs:
        if sg.get("start") != pos or not isinstance(sg.get("length"), int) or sg["length"] <= 0:
            errors.append(f"{tag}: segment gap/overlap or non-positive length at {pos}")
            return None
        pos += sg["length"]
    if pos != stock["L"]:
        errors.append(f"{tag}: material balance violated ({pos} != {stock['L']})")
        return None
    seq = list(segs)

    def take(kind, length=None):
        if not seq or seq[0]["kind"] != kind or (length is not None and seq[0]["length"] != length):
            return None
        return seq.pop(0)

    def take_last(kind, length):
        if not seq or seq[-1]["kind"] != kind or seq[-1]["length"] != length:
            return None
        return seq.pop()

    if h and (not take("head_trim", h) or (k and not take("kerf", k))):
        errors.append(f"{tag}: head trim / trim cut missing or wrong")
        return None
    if t and (not take_last("tail_trim", t) or (k and not take_last("kerf", k))):
        errors.append(f"{tag}: tail trim / trim cut missing or wrong")
        return None
    got = Counter()
    if not seq or seq[0]["kind"] != "part":
        errors.append(f"{tag}: bar contains no part")
        return None
    while seq and seq[0]["kind"] == "part":
        p = seq.pop(0)
        spec = parts.get(p.get("part"))
        if not spec or spec["l"] != p["length"]:
            errors.append(f"{tag}: unknown part or wrong part length")
            return None
        if spec["material"] != stock["material"]:
            errors.append(f"{tag}: part {spec['code']} not compatible with stock material")
            return None
        got[spec["code"]] += 1
        if seq and seq[0]["kind"] == "kerf" and len(seq) > 1 and seq[1]["kind"] == "part":
            if seq[0]["length"] != k:
                errors.append(f"{tag}: separation kerf != {k}")
                return None
            seq.pop(0)
        elif k == 0 and seq and seq[0]["kind"] == "part":
            continue
        else:
            break
    tail_len = sum(s["length"] for s in seq)
    if tail_len:
        if k:
            if seq[0]["kind"] != "kerf" or seq[0]["length"] != min(k, tail_len):
                errors.append(f"{tag}: final separation cut wrong")
                return None
            seq.pop(0)
        rest = sum(s["length"] for s in seq)
        if rest:
            if len(seq) != 1:
                errors.append(f"{tag}: unexpected trailing segments")
                return None
            expected = "remnant" if (rmin > 0 and rest >= rmin) else "scrap"
            if seq[0]["kind"] != expected:
                errors.append(f"{tag}: leftover misclassified ({seq[0]['kind']} vs {expected})")
                return None
    maxp = cp["constraints"].get("max_pieces_per_pattern")
    if maxp and sum(got.values()) > maxp:
        errors.append(f"{tag}: max_pieces_per_pattern violated")
        return None
    return got


def verify_plan(cp, plan) -> dict:
    errors = []
    stocks = {s["code"]: s for s in cp["stocks"]}
    produced, used = Counter(), Counter()
    vals = {"stock_count": 0, "material_cost": 0, "total_stock_length": 0, "scrap_length": 0,
            "reusable_remnant": 0, "distinct_patterns": 0}
    sigs = set()
    for idx, pat in enumerate(plan.get("patterns", [])):
        tag = f"pattern {idx + 1}"
        reps = pat.get("repetitions")
        st = stocks.get(pat.get("stock"))
        if not isinstance(reps, int) or reps < 1 or st is None:
            errors.append(f"{tag}: invalid stock or repetitions")
            continue
        segs = pat.get("segments", [])
        got = _check_bar(cp, st, segs, errors, tag)
        if got is None:
            continue
        for code, c in got.items():
            produced[code] += c * reps
        used[st["code"]] += reps
        vals["stock_count"] += reps
        vals["material_cost"] += st["cost"] * reps
        vals["total_stock_length"] += st["L"] * reps
        vals["scrap_length"] += sum(s["length"] for s in segs if s["kind"] in ("kerf", "head_trim", "tail_trim", "scrap")) * reps
        vals["reusable_remnant"] += sum(s["length"] for s in segs if s["kind"] == "remnant") * reps
        sigs.add((st["code"], tuple((s["kind"], s["length"], s.get("part")) for s in segs)))
    vals["distinct_patterns"] = len(sigs)
    for p in cp["parts"]:
        if produced[p["code"]] != p["d"]:
            errors.append(f"demand for {p['code']}: produced {produced[p['code']]} != required {p['d']}")
    extra = set(produced) - {p["code"] for p in cp["parts"]}
    if extra:
        errors.append(f"unrequested parts produced: {sorted(extra)}")
    for code, n in used.items():
        av = stocks[code]["avail"]
        if av is not None and n > av:
            errors.append(f"stock {code} over-consumed: {n} > {av}")
    return {"verifier": VERIFIER_VERSION, "valid": not errors, "errors": errors[:50], "objective_values": vals,
            "checks": ["segment contiguity", "material balance", "trim & kerf policy", "part lengths",
                       "material compatibility", "exact demand", "stock availability", "leftover classification",
                       "registered constraints", "objective recomputation"]}
