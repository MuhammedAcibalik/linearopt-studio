"""Integration tests against real canonical, ledger and independent certifier."""
import time
import pytest
from optimization import certification, exact_residual_exchange, exact_plan_guard, hub, price_penalty_proof, sparse_plan
from optimization.canonical import ProblemIn, canonicalize, objective_key
from optimization.exact_k_budget import Budget


def test_price_penalty_reader_and_replayed_primary_bound():
    cp=canonicalize(ProblemIn(stocks=[dict(code='cheap',length_mm=1,unit_cost=1,quantity=1),
                                    dict(code='costly',length_mm=1,unit_cost=5)],
        parts=[dict(code='P',length_mm=1,quantity=3)],rules=dict(kerf_mm=0,head_trim_mm=0,tail_trim_mm=0,min_remnant_mm=0),objectives=['material_cost']))
    c=dict(format=price_penalty_proof.FORMAT,canonical_hash=cp['hash'],objective='material_cost',scale=1,profits=[500])
    assert certification.check_certificate(cp,c)=={'material_cost':1100}
    initial=certification.initial_proof(cp)
    proof=certification.evaluate_certificates(cp,[*initial['certificates'],c],(1100,))
    assert proof['levels_proven']==1 and proof['primary_lower']==1100
    with pytest.raises(certification.Uncertified):
        certification.evaluate_certificates(cp,[*initial['certificates'],c],(1099,))
    with pytest.raises(certification.Uncertified):
        certification.check_certificate(cp,{**c,'profits':[True]})
    with pytest.raises(certification.ValidationInterrupted):
        certification.check_certificate(cp,c,deadline=time.monotonic()-1)


def test_exchange_real_physical_guard_and_objective_key():
    cp=canonicalize(ProblemIn(stocks=[dict(code='S',length_mm=10,unit_cost=2,quantity=200)],
        parts=[dict(code='A',length_mm=2,quantity=300),dict(code='B',length_mm=3,quantity=200)],
        rules=dict(kerf_mm=0,head_trim_mm=0,tail_trim_mm=0,min_remnant_mm=5),objectives=['material_cost','stock_count','total_stock_length','scrap_length','distinct_patterns']))
    n=len(cp['parts']); assert n==2
    i=next(i for i,p in enumerate(cp['parts']) if p['code']=='A')
    a=tuple(3 if j==i else 0 for j in range(n));b=tuple(0 if j==i else 2 for j in range(n))
    deadline=time.monotonic()+3
    base=exact_plan_guard.check(cp,[(0,a,100),(0,b,100)],deadline,publication=True)
    assert base is not None
    candidate=exact_residual_exchange.improve(cp,base,Budget(deadline,100000))
    checked=exact_plan_guard.check(cp,candidate,deadline,publication=True)
    assert checked is not None
    assert objective_key(cp['objectives'],checked.values)<objective_key(cp['objectives'],base.values)
    assert all(checked.values[o]==base.values[o] for o in cp['objectives'][:3])

    # Work exhaustion after evaluating a legal improvement can retain it.
    # The physical/lexicographic checks are still performed by the ledger.
    limited = Budget(deadline, 14)
    partial = exact_residual_exchange.improve(cp, base, limited)
    early = exact_plan_guard.check(cp, partial, deadline, publication=True)
    assert limited.work == limited.limit
    assert early is not None
    assert objective_key(cp["objectives"], early.values) < objective_key(cp["objectives"], base.values)


def test_indexed_remnant_swaps_match_every_width_on_the_same_two_bar_face():
    from random import Random

    indices = exact_residual_exchange._exchange_width_indices
    assert indices((6, 10, 14), 10, 8, 8, 6) == (0, 1, 2)
    rng = Random(17017)
    for _ in range(1000):
        kerf = rng.randrange(4)
        minimum = rng.randrange(1, 13) + kerf
        width, x, y = (rng.randrange(35) for _ in range(3))
        weights = sorted(rng.sample(range(1, 55), rng.randrange(1, 19)))

        def kept(target):
            shift = width - target
            slacks = (x + shift, y - shift)
            return sum(slack - kerf for slack in slacks if slack >= minimum)

        possible = [v for v in weights if width - y <= v <= width + x]
        indexed = [weights[i] for i in indices(weights, width, x, y, minimum)]
        assert all(v in possible for v in indexed)
        assert max(map(kept, indexed), default=0) == max(map(kept, possible), default=0)


def test_indexed_exchange_matches_exhaustive_physical_moves(monkeypatch):
    from collections import Counter
    from random import Random

    monkeypatch.setattr(exact_residual_exchange, "MAX_MOVES", 1)
    rng = Random(17025)
    for _ in range(64):
        xs = [rng.randint(1, 8) for _ in range(5)]
        split, kerf, head, tail = 2, rng.randrange(4), rng.randrange(3), rng.randrange(3)
        cap = rng.randint(3, 5)
        lengths = [sum(bar) + (len(bar) - 1 + bool(head) + bool(tail)) * kerf + head + tail + rng.randrange(18)
                   for bar in (xs[:split], xs[split:])]
        cp = canonicalize(ProblemIn(
            stocks=[dict(code=code, length_mm=length, unit_cost=cost, quantity=2)
                    for code, length, cost in zip("ST", lengths, (2, 3), strict=True)],
            parts=[dict(code=str(i), length_mm=w, quantity=2) for i, w in enumerate(xs)],
            rules=dict(kerf_mm=kerf, head_trim_mm=head, tail_trim_mm=tail, min_remnant_mm=rng.randint(1, 14)),
            constraints=[dict(type="max_pieces_per_pattern", value=cap)],
            objectives=["material_cost", "stock_count", "total_stock_length", "scrap_length"],
        ))
        left = {i for i, part in enumerate(cp["parts"]) if int(part["code"]) < split}
        right = set(range(len(xs))) - left
        stock = {entry["code"]: i for i, entry in enumerate(cp["stocks"])}

        def plan(a, b):
            return [(stock[code], tuple(int(i in group) for i in range(len(xs))), 2)
                    for code, group in (("S", a), ("T", b))]

        original = plan(left, right)
        initial = hub._evaluate(cp, original)[2]
        expected = initial
        for a in (None, *left):
            for b in (None, *right):
                candidate = plan((left - {a}) | ({b} if b is not None else set()),
                                 (right - {b}) | ({a} if a is not None else set()))
                key = hub._evaluate(cp, candidate)[2]
                if key is not None:
                    expected = min(expected, key)
        result = exact_residual_exchange.refine_large(
            cp, original, "scrap_length", Budget(time.monotonic() + 2, 100_000), lambda: False)
        if result is None:
            assert initial == expected
        else:
            assert Counter({j: q for j, _, q in result.rows}) == Counter({stock["S"]: 2, stock["T"]: 2})
            assert hub._evaluate(cp, result)[2] == expected


@pytest.mark.parametrize("sparse", [False, True])
def test_industrial_exchange_conserves_purchase_codes_and_replays_prefix(sparse, monkeypatch):
    from collections import Counter
    from itertools import product

    cp = canonicalize(ProblemIn(
        stocks=[dict(code="S", length_mm=10, quantity=4, unit_cost=2)],
        parts=[dict(code=code, length_mm=length, quantity=2)
               for code, length in zip("ABCD", (1, 3, 2, 2), strict=True)],
        rules=dict(kerf_mm=1, head_trim_mm=0, tail_trim_mm=0, min_remnant_mm=5),
        constraints=[dict(type="max_pieces_per_pattern", value=2)],
        objectives=["stock_count", "scrap_length", "distinct_patterns"],
    ))
    first = tuple(int(part["code"] in "AB") for part in cp["parts"])
    second = tuple(1 - count for count in first)
    original = [(0, first, 2), (0, second, 2)]
    if sparse:
        records = [(stock, tuple((i, count) for i, count in enumerate(counts) if count), qty)
                   for stock, counts, qty in original]
        original = sparse_plan.decode(cp, sparse_plan.payload(cp, records))
    pub, report, key = hub._evaluate(cp, original)
    assert report["valid"]
    proof = certification.certify(cp, key, enumerate_small=False)
    assert proof["levels_proven"] == 1
    entry = dict(solver="constructive", plan=original, published=pub, report=report, key=key)
    improved, replay = hub._refine_residual(cp, entry, proof, time.monotonic() + 2, lambda: False)
    assert improved is not entry
    assert improved["report"]["valid"] and replay["levels_proven"] >= 1
    assert certification.evaluate_certificates(cp, replay["certificates"], improved["key"])["levels_proven"] >= 1
    assert sum(row["repetitions"] for row in improved["published"]["patterns"] if row["stock"] == "S") == 4

    # Independent exhaustive two-bar face, including substitution between
    # the two equally long but differently identified codes.
    demand = Counter(code for code in "ABCD" for _ in range(2))
    actual = Counter()
    for row in improved["published"]["patterns"]:
        actual.update({code: row["repetitions"] * count for code, count in row["counts"].items()})
    assert actual == demand
    lengths = {p["code"]: p["l"] for p in cp["parts"]}
    expected = []
    for pair in product("ABCD", repeat=2):
        if pair[0] == pair[1]:
            continue
        other = sorted(set("ABCD") - set(pair))
        remaining = [1000 - 2 * 100 - sum(lengths[code] for code in bar) for bar in (pair, other)]
        expected.append(2 * (2000 - sum(lengths.values()) - sum(r for r in remaining if r >= 500)))
    assert improved["key"][:2] == (4, min(expected))

    def fail_replay(*args):
        raise certification.Uncertified("simulated_replay_stop")

    monkeypatch.setattr(certification, "replay_on_primal", fail_replay)
    assert hub._refine_residual(cp, entry, proof, time.monotonic() + 2, lambda: False) == (entry, proof)
    assert hub._refine_residual(cp, entry, proof, time.monotonic() + 2, lambda: True) == (entry, proof)


def test_industrial_consolidation_preserves_load_and_proves_the_same_purchase():
    cp = canonicalize(ProblemIn(
        stocks=[dict(code="S", length_mm=3, quantity=4), dict(code="OTHER", length_mm=3, quantity=0)],
        parts=[dict(code=code, length_mm=1, quantity=4) for code in ("A", "B")],
        rules=dict(kerf_mm=1, head_trim_mm=0, tail_trim_mm=0, min_remnant_mm=5),
        constraints=[dict(type="max_pieces_per_pattern", value=2)],
        objectives=["stock_count", "distinct_patterns", "scrap_length"],
    ))
    stock = next(i for i, row in enumerate(cp["stocks"]) if row["code"] == "S")
    original = [(stock, (2, 0), 2), (stock, (0, 2), 2)]
    pub, report, key = hub._evaluate(cp, original)
    assert report["valid"] and key[:2] == (4, 2)
    proof = certification.certify(cp, key, enumerate_small=False, unified=True)
    assert proof["levels_proven"] == 1
    best, replay = hub._refine_residual(
        cp, dict(solver="constructive", plan=original, published=pub, report=report, key=key),
        proof, time.monotonic() + 2, lambda: False,
    )
    assert best["key"] == (4, 1, key[2])
    assert best["report"]["valid"] and replay["levels_proven"] >= 2
    assert best["plan"].dense() == [(stock, (1, 1), 4)]
    assert replay["certificates"] == proof["certificates"]


def test_independent_branch_tree_replays_and_rejects_incomplete_or_forged_faces():
    from copy import deepcopy
    from optimization import exact_branch_price

    cp = canonicalize(ProblemIn(
        stocks=[dict(code="S", length_mm=10, quantity=2)],
        parts=[dict(code=code, length_mm=5, quantity=1) for code in ("A", "B", "C")],
        rules=dict(kerf_mm=0, head_trim_mm=0, tail_trim_mm=0, min_remnant_mm=0),
        objectives=["stock_count"],
    ))
    solved = exact_branch_price.solve(cp, time.monotonic()+3)
    witness = solved["research_certificate"]
    assert solved["branches"] and solved["frontier"] == 0 and solved["levels_proven"] == 0
    assert certification.check_certificate(cp, witness) == {"stock_count": 2}
    assert certification.evaluate_certificates(cp, [witness], (2,))["levels_proven"] == 1
    with pytest.raises(certification.Uncertified):
        certification.evaluate_certificates(cp, [witness], (1,))
    with pytest.raises(certification.ValidationInterrupted):
        certification.check_certificate(cp, witness, deadline=time.monotonic()-1)
    with pytest.raises(certification.ValidationInterrupted):
        certification.check_certificate(cp, witness, is_cancelled=lambda: True)

    corruptions = [{"canonical_hash": "wrong"}, {"tree": witness["tree"][:-1]},
                   {"tree": witness["tree"]+[witness["tree"][-1]]}]
    for changed in corruptions:
        with pytest.raises(certification.Uncertified):
            certification.check_certificate(cp, {**witness, **changed})
    for changed in (
        {"right": witness["tree"][0]["left"]}, {"left": 0},
        {"split": [0, [[0, 999]], 0]}, {"split": [0, [[0, 1]], True]},
    ):
        bad = deepcopy(witness)
        bad["tree"][0].update(changed)
        with pytest.raises(certification.Uncertified):
            certification.check_certificate(cp, bad)
    false_contradiction = deepcopy(witness)
    leaf = next(i for i, node in enumerate(false_contradiction["tree"]) if "profits" in node)
    false_contradiction["tree"][leaf] = {"structural": True}
    with pytest.raises(certification.Uncertified):
        certification.check_certificate(cp, false_contradiction)

    incomplete = exact_branch_price.solve(cp, time.monotonic()+3, node_limit=1)
    assert incomplete["frontier"] == 2 and "research_certificate" not in incomplete
    root_bound = incomplete["research_root_certificate"]
    assert len(root_bound["tree"]) == 1
    assert certification.check_certificate(cp, root_bound) == {"stock_count": 2}

def test_compressed_branch_replay_above_legacy_pattern_limit(monkeypatch):
    from optimization import branch_price_proof as replay

    cp = canonicalize(ProblemIn(
        stocks=[dict(code="S", length_mm=100, quantity=80, unit_cost=3)],
        parts=[dict(code=f"P{i}", length_mm=25, quantity=8) for i in range(20)],
        rules=dict(kerf_mm=0, head_trim_mm=0, tail_trim_mm=0, min_remnant_mm=0),
        constraints=[dict(type="max_pieces_per_pattern", value=4)], objectives=["stock_count"],
    ))
    leaf = dict(scale=4, profits=[1] * 20, penalties=[0])
    v1 = dict(format=replay.FORMAT, canonical_hash=cp["hash"], objective="stock_count", tree=[leaf])
    v2 = {**v1, "format": replay.COMPRESSED_FORMAT, "tree": [{**leaf, "exceptions": []}]}
    with pytest.raises(price_penalty_proof.ProofLimit):
        replay.check(cp, v1)
    stats = {}
    assert replay.check(cp, v2, stats=stats) == {"stock_count": 40}
    assert stats["work"] < 1500 and stats["suffix_states"] > 0
    assert certification.evaluate_certificates(cp, [v2], (40,))["levels_proven"] == 1
    monkeypatch.setattr(replay, "MAX_WORK", 4)
    with pytest.raises(certification.ValidationInterrupted):
        certification.check_certificate(cp, v2)


def test_compressed_branch_replay_requires_all_signed_code_exceptions():
    from copy import deepcopy
    from optimization import branch_price_proof as replay

    cp = canonicalize(ProblemIn(
        stocks=[dict(code="S", length_mm=10, quantity=2)],
        parts=[dict(code=code, length_mm=5, quantity=1) for code in "ABCD"],
        rules=dict(kerf_mm=0, head_trim_mm=0, tail_trim_mm=0, min_remnant_mm=0), objectives=["stock_count"],
    ))
    index = {p["code"]: i for i, p in enumerate(cp["parts"])}
    profits = [dict(A=11, B=-1, C=0, D=0)[p["code"]] for p in cp["parts"]]
    exceptions = [[0, [[i, 1] for i in sorted(index[x] for x in codes)]] for codes in ("A", "AC", "AD")]
    leaf = dict(scale=10, profits=profits, penalties=[0])
    legacy = dict(format=replay.FORMAT, canonical_hash=cp["hash"], objective="stock_count", tree=[leaf])
    compressed = {**legacy, "format": replay.COMPRESSED_FORMAT, "tree": [{**leaf, "exceptions": exceptions}]}
    assert replay.check(cp, legacy) == replay.check(cp, compressed) == {"stock_count": 1}
    for wrong in (exceptions[1:], exceptions + [exceptions[0]], [[0, [[index["A"], 2]]]]):
        bad = deepcopy(compressed)
        bad["tree"][0]["exceptions"] = wrong
        with pytest.raises(certification.Uncertified):
            certification.check_certificate(cp, bad)

def test_fixed_purchase_support_bound_requires_an_independent_prefix():
    from optimization.residual_support import SUPPORT_COUNT_FORMAT, support_lower

    cp = canonicalize(ProblemIn(
        stocks=[dict(code=code, length_mm=10, quantity=3) for code in "STU"],
        parts=[dict(code="P", length_mm=10, quantity=8)],
        rules=dict(kerf_mm=0, head_trim_mm=0, tail_trim_mm=0, min_remnant_mm=0),
        objectives=["stock_count", "distinct_patterns"],
    ))
    certificate = dict(format=SUPPORT_COUNT_FORMAT, canonical_hash=cp["hash"], prefix=[8], objective="distinct_patterns")
    assert support_lower(cp) == 2
    assert certification.check_certificate(cp, certificate) == 3
    with pytest.raises(certification.Uncertified):
        certification.evaluate_certificates(cp, [certificate], (8, 3))
    independent = certification.initial_proof(cp)
    proof = certification.evaluate_certificates(cp, [*independent["certificates"], certificate], (8, 3))
    assert proof["levels_proven"] == 2 and proof["conditional_bounds"][0]["lower"] == 3
