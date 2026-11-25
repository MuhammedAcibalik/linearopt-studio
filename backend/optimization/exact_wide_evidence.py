"""Research-only independently replayable stock-count lower bounds.

No import of a search engine. Integer coverage, finite supply and a dual-feasible
threshold transformation are recomputed from the canonical snapshot. Not a
registered product certificate format and never grants GLOBAL_OPTIMAL.
"""
from collections import defaultdict
import time
from .canonical import problem_hash
from .verifier import verify_plan

FORMAT='wide-cover-research/v1'


def _ceil(a,b):return (a+b-1)//b


def _groups(cp):
    if cp['hash']!=problem_hash(cp):raise ValueError('hash')
    if cp['objectives'][0:1]!=['stock_count']:raise ValueError('primary objective')
    if set(cp['constraints'])-{'max_pieces_per_pattern'}:raise ValueError('constraint')
    def integer(v,low=0):
        if type(v) is not int or v<low:raise ValueError('integer domain')
        return v
    rules=cp['rules']; k,h,t,rmin=[integer(rules[x]) for x in ('k','h','t','rmin')]
    maxp=integer(cp['constraints'].get('max_pieces_per_pattern',10**30),1)
    pp=defaultdict(list); ss=defaultdict(list); codes=set()
    if len(cp['parts'])>2000 or len(cp['stocks'])>200:raise ValueError('domain')
    for p in cp['parts']:
        if p['code'] in codes or integer(p['w'],1)!=integer(p['l'],1)+k:raise ValueError('part')
        codes.add(p['code']);pp[p['material']].append((p['w'],integer(p['d'],1)))
    codes=set()
    for s in cp['stocks']:
        L=integer(s['L'],1); W=L-(h+k if h else 0)-(t+k if t else 0)
        if s['code'] in codes or W<=0 or integer(s['W'],1)!=W or integer(s['C'],1)!=W+k:raise ValueError('stock')
        codes.add(s['code']);a=s['avail'];integer(s['cost'])
        if a is not None:integer(a)
        if a!=0:ss[s['material']].append((W+k,a))
    if not pp:raise ValueError('empty')
    result={}
    for m,p in pp.items():
        stocks=ss[m];C=max((c for c,_ in stocks),default=0)
        if not C or any(w>C for w,_ in p):raise ValueError('missing usable stock')
        result[m]=(p,stocks,C,maxp)
    return result


def _evaluate(group,kind,threshold):
    p,stocks,C,maxp=group
    if type(threshold) is not int:raise ValueError('threshold')
    if kind=='volume' and threshold==0:
        required=sum(w*q for w,q in p);capacities=stocks
    elif kind=='cardinality' and 1<=threshold<=C:
        required=sum(q for w,q in p if w>=threshold)
        capacities=[(min(maxp,c//threshold),a) for c,a in stocks]
    elif kind=='dual-threshold' and 1<=threshold<=C//2:
        # f_e(w)=0 below e, w on [e,C-e], C above C-e.
        # If one item is in the high class, all others are below e;
        # otherwise the transformed sum is at most the original sum.
        values=[(w,q,0 if w<threshold else C if w>C-threshold else w) for w,q in p]
        required=sum(q*g for w,q,g in values);capacities=[]
        for c,a in stocks:
            compatible=[(w,g) for w,q,g in values if w<=c]
            if not compatible:cap=0
            else:
                num,den=0,1
                if c==C: ceiling=C
                else:
                    for w,g in compatible:
                        if g*den>num*w:num,den=g,w
                    ceiling=c*num//den
                cap=min(C,ceiling,maxp*max(g for w,g in compatible))
            capacities.append((cap,a))
    else:raise ValueError('witness kind')
    # With per-bar coverage ceilings z_s, largest-first is the exact minimum
    # count in the relaxed integer stock-purchase problem. A shortfall is not
    # published as a product infeasibility certificate here.
    remaining=required;bars=0
    for cap,a in sorted(capacities,key=lambda z:-z[0]):
        if remaining<=0:break
        if cap<=0:continue
        take=_ceil(remaining,cap)
        if a is not None:take=min(take,a)
        bars+=take;remaining-=take*cap
    if remaining>0:raise ValueError('coverage shortfall')
    return bars


def propose(cp,deadline=None):
    """Search bounded witness families; checker recomputes the chosen witness."""
    groups=_groups(cp);entries=[]
    for m,(p,s,C,maxp) in sorted(groups.items()):
        group=(p,s,C,maxp); best=('volume',0,_evaluate(group,'volume',0))
        # Exact width thresholds change only at a width. DFF discontinuities
        # occur at w+1 and C-w+1. Use deterministic sampled thresholds if large.
        widths=sorted({w for w,_ in p})
        ts=sorted({1,*[w for w in widths],*[C-w+1 for w in widths if 1<=C-w+1<=C//2],*[w+1 for w in widths if w+1<=C//2]})
        if len(ts)>64:ts=sorted({ts[i*(len(ts)-1)//63] for i in range(64)}|{C//2+1,1})
        for t in ts:
            if deadline is not None and time.monotonic()>=deadline:break
            for kind in ('cardinality','dual-threshold'):
                if kind=='dual-threshold' and not 1<=t<=C//2:continue
                value=_evaluate(group,kind,t)
                if value>best[2]:best=(kind,t,value)
        entries.append({'material':m,'kind':best[0],'threshold':best[1],'value':best[2]})
    return {'format':FORMAT,'canonical_hash':cp['hash'],'objective':'stock_count','witnesses':entries,'value':sum(w['value'] for w in entries)}


def check(cp,certificate,published=None):
    """Independent replay of a single bounded witness per material.

    A verified equality establishes minimum count in this research domain,
    not all later objectives and not product certificate authority.
    """
    try:
        if certificate['format']!=FORMAT or certificate['canonical_hash']!=cp['hash'] or certificate['objective']!='stock_count':raise ValueError('binding')
        groups=_groups(cp); entries=certificate['witnesses']; seen=set();value=0
        if not isinstance(entries,list) or len(entries)!=len(groups):raise ValueError('partition')
        for entry in entries:
            m=entry['material']
            if m in seen or m not in groups:raise ValueError('partition')
            seen.add(m); v=_evaluate(groups[m],entry['kind'],entry['threshold'])
            if type(entry['value']) is not int or entry['value']!=v:raise ValueError('forged material bound')
            value+=v
        if type(certificate['value']) is not int or certificate['value']!=value:raise ValueError('forged bound')
        equal=None
        if published is not None:
            report=verify_plan(cp,published)
            if not report['valid']:raise ValueError('physical verification')
            actual=report['objective_values']['stock_count']
            if actual<value:raise ValueError('contradiction')
            equal=actual==value
        return {'checked':True,'lower_bound':value,'minimum_count_reached':equal,'product_proof_levels':0}
    except (KeyError,TypeError,ValueError,ZeroDivisionError,OverflowError):
        return {'checked':False,'product_proof_levels':0,'reason':'invalid_or_unsupported_witness'}
