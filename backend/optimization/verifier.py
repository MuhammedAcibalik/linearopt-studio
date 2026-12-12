"""Independent plan verifier. Deliberately does NOT import physical.py: it re-derives every rule from the
canonical snapshot and walks the published segment geometry."""
from collections import Counter, deque

VERIFIER_VERSION = "lo-verifier/1.1"


def _check_bar(cp, stock, segs, errors, tag, parts):
    r = cp["rules"]
    k, h, t, rmin = r["k"], r["h"], r["t"], r["rmin"]
    pos = 0
    for sg in segs:
        if not isinstance(sg, dict) or type(sg.get("start")) is not int or sg.get("start") != pos or type(sg.get("length")) is not int or sg["length"] <= 0:
            errors.append(f"{tag}: segment gap/overlap or non-positive length at {pos}")
            return None
        pos += sg["length"]
    if pos != stock["L"]:
        errors.append(f"{tag}: material balance violated ({pos} != {stock['L']})")
        return None
    seq = deque(segs)

    def take(kind, length=None):
        if not seq or seq[0]["kind"] != kind or (length is not None and seq[0]["length"] != length):
            return None
        return seq.popleft()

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
        p = seq.popleft()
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
            seq.popleft()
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
            seq.popleft()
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


def _verify_plan(cp, plan) -> dict:
    errors = []
    stocks = {s["code"]: s for s in cp["stocks"]}
    parts = {p["code"]: p for p in cp["parts"]}
    produced, used = Counter(), Counter()
    vals = {"stock_count": 0, "material_cost": 0, "total_stock_length": 0, "scrap_length": 0,
            "reusable_remnant": 0, "distinct_patterns": 0}
    sigs = set()
    for idx, pat in enumerate(plan.get("patterns", [])):
        tag = f"pattern {idx + 1}"
        reps = pat.get("repetitions")
        st = stocks.get(pat.get("stock"))
        if type(reps) is not int or reps < 1 or st is None:
            errors.append(f"{tag}: invalid stock or repetitions")
            continue
        segs = pat.get("segments", [])
        got = _check_bar(cp, st, segs, errors, tag, parts)
        if got is None:
            continue
        if "counts" in pat and (not isinstance(pat["counts"], dict) or any(type(v) is not int or v <= 0 for v in pat["counts"].values()) or pat["counts"] != dict(got)):
            errors.append(f"{tag}: declared counts do not match geometry")
        if "stock_length" in pat and (type(pat["stock_length"]) is not int or pat["stock_length"] != st["L"]):
            errors.append(f"{tag}: declared stock length mismatch")
        if "material" in pat and pat["material"] != st["material"]:
            errors.append(f"{tag}: declared material mismatch")
        lengths = Counter()
        for segment in segs:
            lengths[segment["kind"]] += segment["length"]
        expected_metrics = {"n": sum(got.values()), "parts_len": lengths["part"], "L": st["L"], "cost": st["cost"],
            "kerf": lengths["kerf"], "trim": lengths["head_trim"] + lengths["tail_trim"],
            "remnant": lengths["remnant"], "leftover_scrap": lengths["scrap"],
            "scrap": lengths["kerf"] + lengths["head_trim"] + lengths["tail_trim"] + lengths["scrap"]}
        r = cp["rules"]
        expected_metrics["leftover"] = st["L"] - (r["h"] + r["k"] if r["h"] else 0) - (r["t"] + r["k"] if r["t"] else 0) - lengths["part"] - r["k"] * (sum(got.values()) - 1)
        if "metrics" in pat and (not isinstance(pat["metrics"], dict) or any(
                type(v) is not int or v != expected_metrics.get(k) for k, v in pat["metrics"].items())):
            errors.append(f"{tag}: declared metrics do not match exact geometry")
        for code, c in got.items():
            produced[code] += c * reps
        used[st["code"]] += reps
        vals["stock_count"] += reps
        vals["material_cost"] += st["cost"] * reps
        vals["total_stock_length"] += st["L"] * reps
        vals["scrap_length"] += sum(s["length"] for s in segs if s["kind"] in ("kerf", "head_trim", "tail_trim", "scrap")) * reps
        vals["reusable_remnant"] += sum(s["length"] for s in segs if s["kind"] == "remnant") * reps
        # Model patterns are stock identity + counts. Geometric part order and
        # splitting the same pattern into multiple rows do not create new types.
        sigs.add((st["code"], tuple(sorted(got.items()))))
    vals["distinct_patterns"] = len(sigs)
    for p in cp["parts"]:
        if produced[p["code"]] != p["d"]:
            errors.append(f"demand for {p['code']}: produced {produced[p['code']]} != required {p['d']}")
    extra = set(produced) - parts.keys()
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


def verify_plan(cp, plan) -> dict:
    """Malformed, floating-point and boolean geometry fails closed, without exceptions."""
    invalid = {"verifier": VERIFIER_VERSION, "valid": False, "errors": ["invalid published plan structure or units"],
               "objective_values": {}, "checks": []}
    if not isinstance(plan, dict) or plan.get("units") != "0.01mm" or not isinstance(plan.get("patterns"), list) or len(plan["patterns"]) > 20000:
        return invalid
    try:
        return _verify_plan(cp, plan)
    except (KeyError, TypeError, ValueError, AttributeError, IndexError):
        return invalid
