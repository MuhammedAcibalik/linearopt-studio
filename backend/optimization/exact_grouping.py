"""Lossless width aggregation for additive objectives; no distinct-pattern claim.

For equal material and exact physical dimensions, every cut slot is fungible
until assigning part codes. Expand quantities in batches, not per physical bar.
"""
from collections import Counter
import time
from . import exact_multiplicity as mult
from .canonical import problem_hash

MAX_OUTPUT_CELLS=4_000_000
MAX_ROWS=20_000


def _check(deadline):
    if time.monotonic()>=deadline:
        raise mult.SearchStop('search_time_limit')


def group(cp, deadline):
    if 'distinct_patterns' in cp['objectives'] or set(cp['constraints'])-{'max_pieces_per_pattern'}:
        return None
    groups={}
    for i,p in enumerate(cp['parts']):
        _check(deadline)
        groups.setdefault((p['material'],p['l'],p['w']),[]).append(i)
    members=tuple(tuple(ids) for ids in groups.values())
    if len(members)==len(cp['parts']) or len(members)>mult.MAX_PARTS:
        return None
    merged=[]
    for ids in members:
        p=cp['parts'][ids[0]]
        merged.append({**p,'d':sum(cp['parts'][i]['d'] for i in ids)})
    sub={**cp,'parts':merged};sub['hash']=problem_hash(sub)
    return sub,members


def collapse(plan,members):
    rows=Counter()
    for j,a,q in plan:
        b=tuple(sum(a[i] for i in ids) for ids in members)
        rows[j,b]+=q
    return [(j,a,q) for (j,a),q in rows.items()]


def expand(cp,members,plan,deadline):
    n=len(cp['parts']); remaining=[p['d'] for p in cp['parts']]; cursor=[0]*len(members); rows=Counter()
    for j,counts,reps in plan:
        while reps:
            _check(deadline)
            sparse=[]; batch=reps
            # Determine next single-bar code assignment in each width class.
            # Each positive entry may be repeated at most remaining//amount.
            # Taking the min across entries/groups preserves all demands.
            for g,a in enumerate(counts):
                if not a:continue
                ids=members[g]; k=cursor[g]; left=a
                while k<len(ids) and not remaining[ids[k]]:k+=1
                cursor[g]=k
                while left:
                    if k>=len(ids):raise mult.SearchStop('aggregation_demand_mismatch')
                    i=ids[k]; used=min(left,remaining[i]);left-=used;k+=1
                    if used:
                        sparse.append((i,used));batch=min(batch,remaining[i]//used)
            if batch<1:raise mult.SearchStop('aggregation_demand_mismatch')
            if (len(rows)+1)*n>MAX_OUTPUT_CELLS or len(rows)>=MAX_ROWS:
                raise mult.SearchStop('aggregation_output_limit')
            a=[0]*n
            for i,q in sparse:a[i]=q;remaining[i]-=q*batch
            rows[j,tuple(a)]+=batch;reps-=batch
    if any(remaining):raise mult.SearchStop('aggregation_demand_mismatch')
    return [(j,a,q) for (j,a),q in rows.items()]
