"""Bounded root column generation and restricted integer recovery (research).

Native LP duals are proposal data. Integer pricing is exact for the rounded
profits, not proof that a floating LP is globally optimal. The separate
price-penalty checker can replay a valid unconditional lower bound. This is
NOT full branch-and-price: no branch-specific pricing or tree proof yet.
SciPy is a research-test dependency; this module is not an active Hub route.
"""
from math import isfinite
import time
from . import exact_graph_pricing as pricing, price_penalty_proof as proof

MAX_COLUMNS=256
MAX_ROUNDS=20
SCALE=10**6


def propose_bound(cp, profits, scale, checkpoint=lambda:None):
    objective=cp['objectives'][0]
    if objective not in proof.FIELDS:
        return None
    # Adjust the scale upward as needed to make every unlimited offer valid.
    # Finite offers are priced by the independent penalty checker instead.
    for j,s in enumerate(cp['stocks']):
        checkpoint()
        if s['avail'] is not None:
            continue
        p=pricing.price(cp,j,profits,checkpoint)
        z=max(0,p.value) if p is not None else 0
        c=1 if objective=='stock_count' else s[proof.FIELDS[objective]]
        if not c and z:
            return None
        if c:
            scale=max(scale,-(-z//c))
    if scale>=2**128:
        return None
    cert=dict(format=proof.FORMAT,canonical_hash=cp['hash'],objective=objective,scale=scale,profits=list(profits))
    return cert,proof.check(cp,cert,checkpoint)[objective]


def solve(cp, deadline, *, clock=time.monotonic):
    """Return a checked restricted-pool candidate or abstain, never infeasible.

    Exact verification here covers demand/stock/capacity; normal product
    independent geometry and certification are still mandatory on integration.
    """
    import numpy as np
    from scipy.optimize import Bounds, LinearConstraint, linprog, milp
    from scipy.sparse import coo_matrix, hstack, eye

    n=len(cp['parts']); stocks=cp['stocks']; objective=cp['objectives'][0]
    result={'status':'unknown','plan':None,'levels_proven':0,'search_complete':False,'rounds':0,'columns':0}
    if not 1<=n<=64 or not 1<=len(stocks)<=24 or objective not in proof.FIELDS:
        return result
    pieces=sum(p['d'] for p in cp['parts'])
    if pieces*max([1,*[s['cost'] for s in stocks],*[s['L'] for s in stocks]])>=2**52:
        return result
    finite={j:i for i,j in enumerate(j for j,s in enumerate(stocks) if s['avail'] is not None)}
    demand=np.array([p['d'] for p in cp['parts']],dtype=float)
    quotas=np.array([stocks[j]['avail'] for j in finite],dtype=float)
    cols=[]; seen=set()

    def checkpoint():
        if clock()>=deadline:
            raise pricing.PricingLimit('column_deadline')

    def add(j,sparse):
        key=(j,sparse)
        if key not in seen and len(cols)<MAX_COLUMNS:
            cols.append(key);seen.add(key);return True
        return False

    def cost(j):return 1 if objective=='stock_count' else stocks[j][proof.FIELDS[objective]]

    def matrices():
        r=[];c=[];v=[];rr=[];cc=[]
        for x,(j,a) in enumerate(cols):
            for i,q in a:r.append(i);c.append(x);v.append(q)
            if j in finite:rr.append(finite[j]);cc.append(x)
        A=coo_matrix((v,(r,c)),shape=(n,len(cols))).tocsc()
        B=coo_matrix((np.ones(len(rr)),(rr,cc)),shape=(len(finite),len(cols))).tocsc()
        return A,B

    best_bound=None; certificate=None
    try:
        # Begin with shortage variables. Do not assume singleton demand can
        # be served under finite stock quotas.
        phase=1
        for _ in range(MAX_ROUNDS):
            checkpoint();result['rounds']+=1
            A,B=matrices();m=len(cols)
            if phase==1:
                A=hstack((A,eye(n)),format='csc')
                B=hstack((B,coo_matrix((len(finite),n))),format='csc')
                c=np.array([0]*m+[1]*n,dtype=float)
            else:
                if not m:break
                c=np.array([cost(j) for j,_ in cols],dtype=float)
            lp=linprog(c,A_ub=B if finite else None,b_ub=quotas if finite else None,
                       A_eq=A,b_eq=demand,bounds=(0,None),method='highs',
                       options={'time_limit':max(.001,deadline-clock())})
            if lp.status!=0 or lp.x is None:break
            if phase==1 and max(lp.x[m:],default=0)<=1e-7:
                phase=2;continue
            if any(not isfinite(v) for v in lp.eqlin.marginals) or any(not isfinite(v) for v in lp.ineqlin.marginals):break
            profits=[int(round(v*SCALE)) for v in lp.eqlin.marginals]
            scarcity={j:int(round(lp.ineqlin.marginals[i]*SCALE)) for j,i in finite.items()}
            if phase==2:
                try:
                    bound=propose_bound(cp,profits,SCALE,checkpoint)
                    if bound and (best_bound is None or bound[1]>best_bound):certificate,best_bound=bound
                except (pricing.PricingLimit,proof.ProofLimit,ValueError):pass
            added=False
            for j,s in enumerate(stocks):
                checkpoint()
                p=pricing.price(cp,j,profits,checkpoint)
                if p and p.value+scarcity.get(j,0)>SCALE*(cost(j) if phase==2 else 0):
                    added=add(j,p.pattern) or added
            if not added or len(cols)>=MAX_COLUMNS:break
        result['columns']=len(cols)
        if certificate is not None:result['research_certificate']=certificate;result['research_lower']=best_bound
        if not cols:return result
        checkpoint()
        A,B=matrices()
        constraints=[LinearConstraint(A,demand,demand)]
        if finite:constraints.append(LinearConstraint(B,0,quotas))
        c=np.array([cost(j) for j,_ in cols],dtype=float)
        ip=milp(c,integrality=np.ones(len(cols)),bounds=Bounds(0,pieces),constraints=constraints,
                options={'time_limit':max(.001,deadline-clock()),'mip_rel_gap':0.0})
        if ip.x is None or any(not isfinite(v) or abs(v-round(v))>1e-7 for v in ip.x):return result
        rows=[];got=[0]*n;use=[0]*len(stocks)
        for (j,a),v in zip(cols,ip.x):
            q=int(round(v))
            if q<0 or q>pieces:return result
            if not q:continue
            counts=[0]*n
            for i,k in a:counts[i]=k;got[i]+=k*q
            use[j]+=q;rows.append((j,tuple(counts),q))
        if got!=[p['d'] for p in cp['parts']] or any(s['avail'] is not None and use[j]>s['avail'] for j,s in enumerate(stocks)):return result
        result.update(status='feasible',plan=rows)
    except (pricing.PricingLimit,proof.ProofLimit,MemoryError):
        return result
    return result
