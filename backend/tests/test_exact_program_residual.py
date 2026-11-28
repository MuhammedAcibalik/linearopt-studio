"""Independent exhaustive one-bar and full-plan oracles for 015V/016A."""
from collections import defaultdict
from itertools import product
import hashlib
import json
from math import gcd
from random import Random

import pytest

from optimization import residual_support as rs


def instance(seed):
    rng = Random(seed)
    k, h, t = rng.randrange(3), rng.randrange(2), rng.randrange(2)
    rules = dict(k=k, h=h, t=t, rmin=rng.randrange(6))
    parts = [dict(code=f"P{i}", material="A" if i < 2 else rng.choice(["A", "B"]),
                  l=rng.randint(1, 5), d=rng.randint(1, 3)) for i in range(3)]
    for p in parts:
        p["w"] = p["l"] + k
    stocks = []
    for mat in sorted({p["material"] for p in parts}):
        for i in range(2):
            # Stock 1 always fits the longest code and is unbounded.
            w = rng.randint(max(p["l"] for p in parts if p["material"] == mat), 9)
            stocks.append(dict(code=mat+str(i), material=mat, W=w, C=w+k,
                               L=w+h+t+(k if h else 0)+(k if t else 0),
                               cost=rng.randrange(5), avail=rng.randrange(4) if i == 0 else None))
    cp = dict(schema="lo-canonical/1.0", policy="lo-cut/1.0", scale=100, currency="TRY",
              parts=parts, stocks=stocks, rules=rules, constraints={"max_pieces_per_pattern":rng.randint(1, 4)},
              objectives=["material_cost", "stock_count", "total_stock_length", "scrap_length", "distinct_patterns"])
    cp["hash"] = hashlib.sha256(json.dumps(cp, sort_keys=True).encode()).hexdigest()
    return cp


def exhaustive(cp):
    """Enumerate individual bars, independently derive material and remnant.

    No use of residual_support, physical.py or a solver in this oracle.
    The small integer fixtures make the entire search tractable.
    """
    ps, ss, r = cp["parts"], cp["stocks"], cp["rules"]
    demand = tuple(p["d"] for p in ps)
    choices = []
    for j, s in enumerate(ss):
        if s["avail"] == 0:
            continue
        for a in product(*(range(p["d"]+1) if p["material"] == s["material"] else (0,) for p in ps)):
            n = sum(a)
            if not n or n > cp["constraints"].get("max_pieces_per_pattern", sum(demand)):
                continue
            part_length = sum(p["l"]*v for p, v in zip(ps,a))
            cut = r["k"]*(n-1)+(r["k"] if r["h"] else 0)+(r["k"] if r["t"] else 0)
            free = s["L"] - r["h"] - r["t"] - cut - part_length
            if free < 0:
                continue
            left = max(0, free-r["k"])
            rem = left if r["rmin"] and left >= r["rmin"] else 0
            choices.append((j,a,s["L"]-part_length-rem,rem))
    seen = set()
    values = set()
    initial = tuple(s["avail"] for s in ss)
    def visit(rest, supply, used, bars, length, cost, scrap, rem):
        state = (rest,supply,used,bars,length,cost,scrap,rem)
        if state in seen:
            return
        seen.add(state)
        if not any(rest):
            values.add((cost,bars,length,scrap,rem,len(used)))
            return
        pivot = next(i for i, q in enumerate(rest) if q)
        for j,a,loss,retained in choices:
            if not a[pivot] or supply[j] == 0 or any(v>q for v,q in zip(a,rest)):
                continue
            stock = ss[j]
            updated = list(supply)
            if updated[j] is not None:
                updated[j] -= 1
            visit(tuple(q-v for q,v in zip(rest,a)),tuple(updated),used|{(j,a)},bars+1,
                  length+stock["L"],cost+stock["cost"],scrap+loss,rem+retained)
    visit(demand,initial,frozenset(),0,0,0,0,0)
    return values


@pytest.mark.parametrize("seed", range(400))
def test_bounds_against_every_feasible_face(seed):
    cp = instance(seed)
    vectors = exhaustive(cp)
    assert vectors
    support = rs.support_lower(cp)
    assert support <= min(v[-1] for v in vectors)
    faces = defaultdict(list)
    for v in vectors:
        faces[v[1:3]].append(v)
    for (bars,length), members in faces.items():
        fixed = {"stock_count":bars,"total_stock_length":length}
        scrap = rs.residual_lower(cp,fixed,"scrap_length")
        remnant = rs.residual_lower(cp,fixed,"reusable_remnant")
        assert scrap <= min(v[3] for v in members)
        assert remnant <= -max(v[4] for v in members)
        for v in members:
            assert rs.residual_lower(cp,{**fixed,"scrap_length":v[3]},"reusable_remnant") == -v[4]


@pytest.mark.parametrize("seed",range(100))
def test_arc_reachability_against_direct_multiplicity_enumeration(seed):
    cp=instance(seed)
    parts=cp["parts"]
    lattice=gcd(*(p["w"] for p in parts))
    capacity=31
    bits=rs._loads(parts,capacity,lattice,[0],lambda:None)
    expected={sum(p["w"]*a for p,a in zip(parts,take))//lattice
              for take in product(*(range(p["d"]+1) for p in parts))
              if sum(p["w"]*a for p,a in zip(parts,take))<=capacity}
    assert bits is not None
    assert {i for i in range(capacity//lattice+1) if bits>>i&1}==expected


def single_fixture():
    return dict(hash="a"*64, parts=[dict(code="P",material="A",l=3,w=4,d=3)],
                stocks=[dict(code="S",material="A",L=10,W=10,C=11,avail=None,cost=5)],
                rules=dict(k=1,h=0,t=0,rmin=2),constraints={"max_pieces_per_pattern":1},
                objectives=["material_cost","stock_count","total_stock_length","scrap_length","distinct_patterns"])


def test_residual_improves_single_final_kerf_bound():
    cp=single_fixture()
    fixed={"stock_count":3,"total_stock_length":30}
    assert rs.residual_lower(cp,fixed,"scrap_length")==3
    assert rs.residual_lower(cp,fixed,"reusable_remnant")==-18
    assert rs.support_lower(cp)==1
    assert exhaustive(cp)=={(15,3,30,3,18,1)}


def test_same_physical_width_does_not_merge_original_codes():
    cp=single_fixture()
    cp["parts"]=[{**cp["parts"][0],"code":str(i),"d":1} for i in range(3)]
    assert rs.support_lower(cp)==3


def test_zero_price_stock_and_finite_quota_divisor():
    cp=single_fixture()
    cp["stocks"]=[{**cp["stocks"][0],"code":"S0","cost":0,"avail":2},
                  {**cp["stocks"][0],"code":"S1","avail":2}]
    assert rs.support_lower(cp)==2
    assert rs.residual_lower(cp,{"stock_count":3,"total_stock_length":30},"scrap_length")==3


def test_reachability_abstention_is_safe(monkeypatch):
    cp=instance(29)
    monkeypatch.setattr(rs,"MAX_CELLS",0)
    for v in exhaustive(cp):
        assert rs.residual_lower(cp,{"stock_count":v[1],"total_stock_length":v[2]},"scrap_length")<=v[3]


@pytest.mark.parametrize("change", ["hash","objective","shape","prefix_bool","prefix_negative","prefix_missing","claim"])
def test_reject_bad_residual_witness(change):
    cp=single_fixture()
    witness=dict(format=rs.RESIDUAL_FORMAT,canonical_hash=cp["hash"],prefix=[15,3,30],objective="scrap_length")
    assert rs.check(cp,witness,lambda:None)==3
    if change=="hash": witness["canonical_hash"]="b"*64
    if change=="objective": witness["objective"]="distinct_patterns"
    if change=="shape": witness["prefix"]="15,3,30"
    if change=="prefix_bool": witness["prefix"]=[15,True,30]
    if change=="prefix_negative": witness["prefix"]=[15,3,-30]
    if change=="prefix_missing": witness["prefix"]=[15,3]
    if change=="claim": witness["value"]=3
    with pytest.raises(ValueError): rs.check(cp,witness,lambda:None)


def test_checkpoint_is_not_swallowed():
    class Stop(Exception): pass
    def stop(): raise Stop
    cp=single_fixture()
    with pytest.raises(Stop): rs.residual_lower(cp,{"stock_count":3,"total_stock_length":30},"scrap_length",stop)
    with pytest.raises(Stop): rs.support_lower(cp,stop)


def test_huge_multiplicity_is_not_expanded():
    cp=single_fixture()
    count=10**12
    cp["parts"][0]["d"]=count
    assert rs.residual_lower(cp,{"stock_count":count,"total_stock_length":10*count},"scrap_length")==count
    assert rs.support_lower(cp)==1
