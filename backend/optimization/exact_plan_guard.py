"""Research boundary: strict compact plan validation, no generator imports.

Checks integer physical counts without expanding repeated bars or segments.
This is NOT the product geometry verifier or an optimality certificate.
"""
from collections import Counter
from dataclasses import dataclass, field
from contextvars import ContextVar
from contextlib import contextmanager
import time

_ZERO = 0  # identity fast path is safe: False and 0.0 are different objects
MAX_ROWS = 20_000
MAX_DENSE_CELLS = 8_000_000
# Conservative publication admission for the research facade only. The
# existing Hub's actual payload/geometry verifier remains authoritative.
MAX_ROW_SEGMENTS = 4096
MAX_SEGMENTS = 200_000


class PlanStop(Exception):
    pass


@dataclass(slots=True)
class CheckedPlan:
    plan: list
    values: dict
    segments: int
    max_row_segments: int
    _receipt: object = field(default=None, repr=False, compare=False)


# Single-call validation receipt. No cross-job cache, no hash-only trust, no
# solver-supplied receipt. Retain only the most recent successful publication
# check, and only immutable normalized rows. Context is reset even on failure.
_receipt = ContextVar('lo_validation_receipt', default=None)

@contextmanager
def capture(cp):
    box = [cp, None, object()]
    token = _receipt.set(box)
    try:
        yield box
    finally:
        _receipt.reset(token)

def record_final(cp, checked):
    box=_receipt.get()
    if box is None or type(checked) is not CheckedPlan or checked._receipt is None or cp!=box[0]:return
    token,rows,values,segments,max_segments=checked._receipt
    if token is not box[2] or checked.values!=values or checked.segments!=segments or checked.max_row_segments!=max_segments:return
    if len(checked.plan)!=len(rows) or not all(a is b for a,b in zip(checked.plan,rows)):return
    box[1]=(rows,values,segments,max_segments)

def receipt_for(box, cp, plan):
    rec = box[1]
    if rec is None or cp != box[0] or type(plan) not in (list,tuple):return None
    rows, values, segments, max_segments = rec
    if len(plan)!=len(rows) or not all(a is b for a,b in zip(plan,rows)):return None
    return CheckedPlan(list(rows),dict(values),segments,max_segments)

def check(cp, plan, deadline, *, publication=False):
    """Return normalized valid plan and independently recomputed objective values.

    No partial plan is returned. Dense-cell limit is admission, not infeasibility.
    Compact validation can handle huge multiplicities without per-piece expansion.
    """
    parts, stocks, rules = cp['parts'], cp['stocks'], cp['rules']
    n = len(parts)
    if type(plan) not in (list, tuple) or len(plan) > MAX_ROWS:
        return None
    if len(plan) * n > MAX_DENSE_CELLS:
        raise PlanStop('dense_cell_limit')
    k,h,t,rmin = (rules[x] for x in ('k','h','t','rmin'))
    maxp = cp['constraints'].get('max_pieces_per_pattern')
    widths = [p['l'] for p in parts]
    demand = [p['d'] for p in parts]
    materials = [p['material'] for p in parts]
    total_demand = sum(demand)
    produced = [0]*n
    used = [0]*len(stocks)
    rows = Counter()
    bars = cost = length = scrap = remnant = segments = max_segments = 0
    for row in plan:
        if time.monotonic() >= deadline:
            raise PlanStop('search_time_limit')
        if type(row) not in (tuple,list) or len(row)!=3:
            return None
        j,a,q = row
        if (type(j) is not int or not 0<=j<len(stocks) or type(q) is not int or q<1
                or type(a) not in (tuple,list) or len(a)!=n):
            return None
        s=stocks[j]; number=load=0
        # A repetition cannot exceed the entire physical demand. Check before
        # any multiplication of untrusted integers.
        if q > total_demand:
            return None
        for i,c in enumerate(a):
            if c is _ZERO:
                continue
            if type(c) is not int or c<0:
                return None
            if not c:
                continue
            if materials[i]!=s['material'] or c > (demand[i]-produced[i])//q:
                return None
            produced[i]+=c*q
            number+=c
            load+=widths[i]*c
        if not number or (maxp is not None and number>maxp):
            return None
        head=h+(k if h else 0);tail=t+(k if t else 0)
        remaining=s['L']-head-tail-load-k*(number-1)
        if remaining<0:return None
        final=min(k,remaining)
        raw=remaining-final
        reusable=raw if rmin and raw>=rmin else 0
        used[j]+=q
        if s['avail'] is not None and used[j]>s['avail']:return None
        sig=(j,tuple(a))
        if sig not in rows:
            count_segments=number+int(bool(k))*(number-1)+int(bool(h))+int(bool(t))+int(bool(h and k))+int(bool(t and k))+int(final>0)+int(raw>0)
            segments+=count_segments
            max_segments=max(max_segments,count_segments)
            if publication and (segments>MAX_SEGMENTS or max_segments>MAX_ROW_SEGMENTS):
                raise PlanStop('publication_geometry_limit')
        rows[sig]+=q
        bars+=q;cost+=s['cost']*q;length+=s['L']*q
        scrap+=(s['L']-load-reusable)*q;remnant+=reusable*q
    if produced!=demand:return None
    if time.monotonic()>=deadline:raise PlanStop('search_time_limit')
    values={'stock_count':bars,'material_cost':cost,'total_stock_length':length,'scrap_length':scrap,
            'reusable_remnant':remnant,'distinct_patterns':len(rows)}
    result=CheckedPlan([(j,a,q) for (j,a),q in sorted(rows.items())],values,segments,max_segments)
    box=_receipt.get()
    if publication and box is not None and len(result.plan)*n>=100_000 and cp==box[0]:
        result._receipt=(box[2],tuple(result.plan),dict(values),segments,max_segments)
    return result


@dataclass(slots=True)
class CheckedSparseMetrics:
    values: dict
    segments: int
    max_row_segments: int


def check_sparse(cp, stock_index, rows, deadline, *, publication=False):
    """Check sparse single-stock candidates before expansion, not proof.

    Existing dense gate remains unchanged and mandatory at runtime boundary.
    No solver claims or generated metrics trusted. Same row/cell/geometry
    admission limits apply even to nonwinning candidates.
    """
    parts, stocks, rules = cp['parts'], cp['stocks'], cp['rules']
    n = len(parts)
    if type(stock_index) is not int or not 0 <= stock_index < len(stocks):return None
    if type(rows) not in (dict, Counter) or len(rows)>MAX_ROWS:return None
    if len(rows)*n>MAX_DENSE_CELLS:raise PlanStop('dense_cell_limit')
    stock=stocks[stock_index]
    k,h,t,rmin=(rules[x] for x in ('k','h','t','rmin'))
    maxp=cp['constraints'].get('max_pieces_per_pattern')
    demand=[p['d'] for p in parts]; total=sum(demand); produced=[0]*n
    head=h+(k if h else 0);tail=t+(k if t else 0)
    bars=scrap=remnant=segments=max_segments=0
    for a,q in rows.items():
        if time.monotonic()>=deadline:raise PlanStop('search_time_limit')
        if type(a) is not tuple or not 1<=len(a)<=n or type(q) is not int or not 1<=q<=total:return None
        number=load=0; previous=-1
        for entry in a:
            if type(entry) is not tuple or len(entry)!=2:return None
            i,c=entry
            if type(i) is not int or not previous<i<n or type(c) is not int or c<=0:return None
            p=parts[i]
            if p['material']!=stock['material'] or c>(demand[i]-produced[i])//q:return None
            previous=i;produced[i]+=c*q;number+=c;load+=p['l']*c
        if maxp is not None and number>maxp:return None
        remaining=stock['L']-head-tail-load-k*(number-1)
        if remaining<0:return None
        final=min(k,remaining);raw=remaining-final
        reusable=raw if rmin and raw>=rmin else 0
        bars+=q
        if stock['avail'] is not None and bars>stock['avail']:return None
        count_segments=number+int(bool(k))*(number-1)+int(bool(h))+int(bool(t))+int(bool(h and k))+int(bool(t and k))+int(final>0)+int(raw>0)
        segments+=count_segments;max_segments=max(max_segments,count_segments)
        if publication and (segments>MAX_SEGMENTS or max_segments>MAX_ROW_SEGMENTS):raise PlanStop('publication_geometry_limit')
        scrap+=(stock['L']-load-reusable)*q;remnant+=reusable*q
    if produced!=demand:return None
    if time.monotonic()>=deadline:raise PlanStop('search_time_limit')
    values={'stock_count':bars,'material_cost':stock['cost']*bars,'total_stock_length':stock['L']*bars,'scrap_length':scrap,
            'reusable_remnant':remnant,'distinct_patterns':len(rows)}
    return CheckedSparseMetrics(values,segments,max_segments)
