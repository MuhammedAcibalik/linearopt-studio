"""K2 research: incremental rational restricted master and implicit exact pricing.
No floating point proof, no full pattern universe. Resource admission is per
method, not infeasibility. Supports purchase objectives and optional fixed count.
"""
from fractions import Fraction as F
from math import gcd,lcm
from .exact_k_budget import Budget,Stop

# Budget estimates deliberately conservative; hard containment belongs to worker.
MAX_BASIS_BYTES=16*1024**2
MAX_PRICE_BYTES=16*1024**2
MAX_INTEGER_BITS=2048


def dual_scale(values, budget):
    """Stop before a product of denominators grows past the rational budget."""
    scale = 1
    for value in values:
        budget.tick()
        if max(value.numerator.bit_length(), value.denominator.bit_length()) > MAX_INTEGER_BITS:
            raise Stop('rational_bit_budget')
        scale = lcm(scale, value.denominator)
        if scale.bit_length() > MAX_INTEGER_BITS:
            raise Stop('rational_bit_budget')
    return scale


def price(cp,j,profits,budget):
    """Bounded binary bundles, 1D/2D DP, exact lexicographic integer profit.
    The empty pattern is permitted as a conservative relaxation for pricing;
    if it wins no nonempty column has positive reduced benefit when threshold
    is nonnegative. Master separately handles negative thresholds with singleton.
    Return best nonempty (including negative profits)."""
    s=cp['stocks'][j]; n=len(cp['parts']);ids=[i for i,p in enumerate(cp['parts']) if p['material']==s['material'] and p['w']<=s['C']]
    if not ids:return None,None
    # Negative-profit items cannot improve a nonempty positive solution. For
    # an all nonpositive lex objective, a best singleton is exact.
    pos=[i for i in ids if profits[i]>(0,0)]
    if not pos:
        i=max(ids,key=lambda i:(profits[i],i));a=[0]*n;a[i]=1;return tuple(a),profits[i]
    ids=pos;g=gcd(*(cp['parts'][i]['w'] for i in ids));C=s['C']//g
    maxp=cp['constraints'].get('max_pieces_per_pattern',sum(cp['parts'][i]['d'] for i in ids))
    slots=min(maxp,C//min(cp['parts'][i]['w']//g for i in ids),sum(cp['parts'][i]['d'] for i in ids))
    binding=slots<C//min(cp['parts'][i]['w']//g for i in ids) and slots<sum(cp['parts'][i]['d'] for i in ids)
    bundles=[]
    for i in ids:
        p=cp['parts'][i];q=min(p['d'],slots,s['C']//p['w']);k=1
        while q:
            take=min(k,q);bundles.append((i,take,take*(p['w']//g),tuple(take*x for x in profits[i])));q-=take;k*=2
    stride=C+1;cells=stride*(slots+1 if binding else 1)
    # Masks encode at most one bit per bundle. Guard before allocating.
    if cells*(192+2*((max(abs(v).bit_length() for i in ids for v in profits[i])+sum(cp['parts'][i]['d'] for i in ids).bit_length()+7)//8)+(len(bundles)+7)//8)>MAX_PRICE_BYTES:raise Stop('pricing_memory_admission')
    # Charge worst-case cells per bundle before any loop, deterministic ceiling.
    budget.tick(cells*len(bundles)+cells)
    dp=[None]*cells;dp[0]=(0,0,0)
    for b,(i,q,w,v) in enumerate(bundles):
        budget.tick();mask=1<<b
        if binding:
            for k in range(slots,q-1,-1):
                budget.tick();base=k*stride;old=(k-q)*stride
                for z in range(C,w-1,-1):
                    if z&1023==0:budget.tick()
                    entry=dp[old+z-w]
                    if entry is None:continue
                    val=(entry[0]+v[0],entry[1]+v[1],entry[2]|mask);at=base+z
                    if dp[at] is None or val[:2]>dp[at][:2]:dp[at]=val
        else:
            for z in range(C,w-1,-1):
                if z&1023==0:budget.tick()
                entry=dp[z-w]
                if entry is None:continue
                val=(entry[0]+v[0],entry[1]+v[1],entry[2]|mask)
                if dp[z] is None or val[:2]>dp[z][:2]:dp[z]=val
    best=max((x for x in dp if x is not None),key=lambda x:x[:2]);a=[0]*n
    for b,(i,q,_,_) in enumerate(bundles):
        if best[2]>>b&1:a[i]+=q
    return tuple(a),best[:2]


def master(cp,kind,budget,fixed_count=None):
    """Exact two-phase revised simplex, incremental basis inverse update.
    Lexicographic artificial/real costs avoid a numeric big-M. Exact global
    pricing at each completed iteration. On degeneracy use Bland pricing only
    for existing artificial/slack columns; repeated basis -> safe abstention.
    Complete result is a fractional lower bound, not integer optimum.
    """
    n=len(cp['parts']);active=[j for j,s in enumerate(cp['stocks']) if s['avail']!=0];finite=[j for j in active if cp['stocks'][j]['avail'] is not None];fr={j:n+i for i,j in enumerate(finite)};m=n+len(finite)+int(fixed_count is not None)
    if not n or m*m*256>MAX_BASIS_BYTES:raise Stop('basis_memory_admission')
    b=[p['d'] for p in cp['parts']]+[cp['stocks'][j]['avail'] for j in finite]+([] if fixed_count is None else [fixed_count]);zero=F(0);one=F(1)
    initial=[(-1 if n<=i<n+len(finite) else -2,i) for i in range(m)];basis=initial.copy();inv=[[one if i==k else zero for k in range(m)] for i in range(m)];x=list(map(F,b));history=set();pivots=0
    def coeff(j):return 1 if kind=='stock_count' else cp['stocks'][j]['L' if kind=='total_stock_length' else 'cost']
    def col(v):
        if v[0]<0:return ((v[1],1),)
        j,a=v;return tuple((i,c) for i,c in enumerate(a) if c)+(((fr[j],1),) if j in fr else ())+(((m-1,1),) if fixed_count is not None else ())
    def costs(v):return (int(v[0]==-2),0) if v[0]<0 else (0,coeff(v[0]))
    while True:
        budget.tick(m*m*3);state=tuple(basis)
        if state in history or len(history)>=512:raise Stop('basis_cycle_or_history_budget')
        history.add(state);cb=[costs(v) for v in basis]
        ys=[tuple(sum((cb[i][k]*inv[i][r] for i in range(m) if cb[i][k]),zero) for r in range(m)) for k in range(2)]
        scales=[dual_scale(y,budget) for y in ys]
        if any(s.bit_length()>MAX_INTEGER_BITS for s in scales) or any(v.numerator.bit_length()>MAX_INTEGER_BITS for y in ys for v in y):raise Stop('rational_bit_budget')
        Y=[tuple(int(v*s) for v in y) for y,s in zip(ys,scales)];best=None;best_rc=(0,0)
        def offer(v,rc):
            nonlocal best,best_rc
            if rc<best_rc or (rc==best_rc and best is not None and v<best):best,best_rc=v,rc
        for v in initial:
            if v not in basis:
                cc=costs(v);offer(v,tuple(cc[k]*scales[k]-Y[k][v[1]] for k in range(2)))
        for j in active:
            a,profit=price(cp,j,list(zip(Y[0][:n],Y[1][:n])),budget)
            if a is None:continue
            z=[(Y[k][fr[j]] if j in fr else 0)+(Y[k][-1] if fixed_count is not None else 0) for k in range(2)]
            offer((j,a),(-z[0]-profit[0],coeff(j)*scales[1]-z[1]-profit[1]))
        if best is None:
            phase=sum(c[0]*v for c,v in zip(cb,x));value=sum(c[1]*v for c,v in zip(cb,x));scale=scales[1]
            witness={'format':'k-rational-dual/v1','hash':cp['hash'],'kind':kind,'fixed_count':fixed_count,'scale':scale,'part_duals':list(Y[1][:n]),'stock_duals':[Y[1][fr[j]] if j in fr else 0 for j in range(len(cp['stocks']))],'count_dual':Y[1][-1] if fixed_count is not None else 0}
            return {'phase':phase,'value':value,'basis':basis,'x':x,'witness':witness if not phase else None,'pivots':pivots,'rows':m}
        c=col(best);u=[sum((row[r]*v for r,v in c),zero) for row in inv];leaving=[i for i in range(m) if u[i]>0]
        if not leaving:raise Stop('unexpected_unbounded_master')
        q=min(leaving,key=lambda i:(x[i]/u[i],basis[i]));p=u[q];row=[v/p for v in inv[q]];step=x[q]/p
        for i in range(m):
            budget.tick()
            if i!=q and u[i]:
                inv[i]=[a-u[i]*v for a,v in zip(inv[i],row)];x[i]-=u[i]*step
                if any(v.numerator.bit_length()>MAX_INTEGER_BITS or v.denominator.bit_length()>MAX_INTEGER_BITS for v in inv[i]):raise Stop('rational_bit_budget')
        inv[q]=row;x[q]=step;basis[q]=best;pivots+=1
        if any(v.numerator.bit_length()>MAX_INTEGER_BITS or v.denominator.bit_length()>MAX_INTEGER_BITS for v in row):raise Stop('rational_bit_budget')
