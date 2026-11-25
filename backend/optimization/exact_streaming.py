"""Opt-in implicit pattern master for low-dimensional multi-stock jobs.
No external optimization libraries. Complete streaming pricing, exact rational
revised simplex, bounded residual integer recovery. The full pattern universe
is never stored. This is a primal research adapter, not a global integer proof.
"""
from collections import Counter
from fractions import Fraction as F
from math import lcm, gcd
import time
from . import exact_multiplicity as mult, exact_plan_guard as guard, physical
from .canonical import objective_key

ENGINE_VERSION='lo-exact-streaming/0.1.0-research'
# Admission bounds the dense BASIS, not the number of patterns or quantities.
MAX_BASIS_ROWS=32

def checkpoint(end):
    if time.monotonic()>=end: raise mult.SearchStop('search_time_limit')

def eligible(cp):
    return (bool(cp['parts']) and len(cp['parts'])+sum(s['avail'] is not None and s['avail']>0 for s in cp['stocks'])<=MAX_BASIS_ROWS
            and 1<len([s for s in cp['stocks'] if s['avail']!=0])
            and len({p['material'] for p in cp['parts']})==1
            and cp['objectives'][0] in ('stock_count','material_cost','total_stock_length'))

def patterns(cp, j, demand, end):
    """Stream all nonempty feasible patterns; no global count ceiling.
    Mutable recursion state O(number of compatible types), no retained leaves.
    Caller is basis-admitted (<=32 parts). Finite inventory handled by caller.
    """
    s=cp['stocks'][j]; p=cp['parts']; n=len(p)
    ids=[i for i in range(n) if demand[i] and p[i]['material']==s['material'] and p[i]['w']<=s['C']]
    a=[0]*n; maxp=cp['constraints'].get('max_pieces_per_pattern',sum(demand)); w=[x['w'] for x in p]
    def visit(k, free, slots, used):
        if k==len(ids):
            checkpoint(end)
            if used:yield tuple(a)
            return
        checkpoint(end)
        i=ids[k]
        for q in range(min(demand[i],free//w[i],slots),-1,-1):
            a[i]=q
            yield from visit(k+1,free-q*w[i],slots-q,used+q)
        a[i]=0
    yield from visit(0,s['C'],maxp,0)

def price(cp,j,demand,profits,end):
    """Exact lexicographic integer knapsack; bounded stack, no pattern cap.
    Componentwise fractional bounded-knapsack upper bounds are conservative
    for lexicographic maximum, including negative dual profits. No incomplete
    pricing result is returned on expiry. Enumerate q lazily, never a list.
    """
    checkpoint(end)
    s=cp['stocks'][j]; parts=cp['parts']; n=len(parts); w=[p['w'] for p in parts]
    ids=[i for i in range(n) if demand[i] and parts[i]['material']==s['material'] and w[i]<=s['C']]
    if not ids:return None,0
    # With all-zero profit, lex-smallest nonempty pattern is a singleton
    # of the last compatible part. No enumeration of tied quantities.
    if all(profits[0][i]==profits[1][i]==0 for i in ids):
        a=[0]*n;a[max(ids)]=1;return tuple(a),1
    if len(ids)==1:
        i=ids[0];hi=min(demand[i],s['C']//w[i],cp['constraints'].get('max_pieces_per_pattern',sum(demand)))
        a=[0]*n;a[i]=hi if (profits[0][i],profits[1][i])>(0,0) else 1
        return tuple(a),1
    ids.sort(key=lambda i:(F(profits[0][i],w[i]),F(profits[1][i],w[i]),-i),reverse=True)
    orders={k:[sorted(ids[t:],key=lambda i:F(profits[k][i],w[i]),reverse=True) for t in range(len(ids)+1)] for k in range(2)}
    a=[0]*n; best=None; value=None; nodes=0
    def ub(k,t,free,slots):
        total=0
        for i in orders[k][t]:
            v=profits[k][i]
            if v<=0 or not free or not slots:break
            q=min(demand[i],slots)
            # Dropping the slot limit after a fractional choice is safe; the
            # fractional relaxation with the capacity limit alone is valid.
            if q*w[i]<=free:
                total+=q*v;free-=q*w[i]
                # Do NOT consume slots here: density order is not generally
                # optimal for simultaneous capacity and cardinality constraints.
            else:
                total+=free*v//w[i];break
        return total
    def visit(t,free,slots,v0,v1,used):
        nonlocal best,value,nodes
        checkpoint(end);nodes+=1
        if value is not None:
            u0=v0+ub(0,t,free,slots)
            if u0<value[0]:return
            if u0==value[0] and v1+ub(1,t,free,slots)<value[1]:return
        if t==len(ids) or not free or not slots:
            if used:
                # all later entries are zero (undo at each recursion exit)
                candidate=tuple(a);v=(v0,v1)
                if value is None or v>value or (v==value and candidate<best):best,value=candidate,v
            return
        i=ids[t]; hi=min(demand[i],free//w[i],slots)
        ps=(profits[0][i],profits[1][i]); qr=range(hi,-1,-1) if ps>=(0,0) else range(hi+1)
        for q in qr:
            a[i]=q;visit(t+1,free-q*w[i],slots-q,v0+q*ps[0],v1+q*ps[1],used+q)
        a[i]=0
    visit(0,s['C'],cp['constraints'].get('max_pieces_per_pattern',sum(demand)),0,0,0)
    return best,nodes


def inverse(A):
    n=len(A); M=[[F(v) for v in row]+[F(i==j) for j in range(n)] for i,row in enumerate(A)]
    for j in range(n):
        i=next(i for i in range(j,n) if M[i][j]); M[i],M[j]=M[j],M[i]; v=M[j][j]; M[j]=[x/v for x in M[j]]
        for i in range(n):
            if i!=j and M[i][j]:
                v=M[i][j]; M[i]=[a-v*b for a,b in zip(M[i],M[j])]
    return [row[n:] for row in M]

def dot(a,b):return sum(x*y for x,y in zip(a,b))

def lp(cp,end,kind, fixed_count=None,*,use_pricing=True):
    """Exact simplex with implicit real columns and explicit artificial/slack.
    Costs are lexicographic (phase I, requested objective). Bland tie order
    on repeated bases; history capped with permanent Bland switch.
    """
    n=len(cp['parts']); d=tuple(p['d'] for p in cp['parts']); active=[j for j,s in enumerate(cp['stocks']) if s['avail']!=0]
    finite=[j for j in active if cp['stocks'][j]['avail'] is not None]; fr={j:n+i for i,j in enumerate(finite)}
    m=n+len(finite)+int(fixed_count is not None)
    if m>MAX_BASIS_ROWS:raise mult.SearchStop('streaming_basis_admission')
    b=tuple(d)+tuple(cp['stocks'][j]['avail'] for j in finite)+(() if fixed_count is None else (fixed_count,))
    def unit(i):return tuple(int(i==j) for j in range(m))
    def col(v):
        if v[0]<0:return unit(v[1])
        j,a=v;return a+tuple(int(j==k) for k in finite)+(() if fixed_count is None else (1,))
    def c(v):
        if v[0]<0:return (int(v[0]==-2),0)
        return (0, 1 if kind=='stock_count' else cp['stocks'][v[0]]['L' if kind=='total_stock_length' else 'cost'])
    initial=[(-1 if n<=i<n+len(finite) else -2,i) for i in range(m)]
    basis=initial.copy(); history=set(); bland=False; it=0; scans=0; pricing_nodes=0
    while True:
        checkpoint(end); it+=1
        B=list(zip(*(col(v) for v in basis))); inv=inverse(B); x=[dot(row,b) for row in inv]
        if any(v<0 for v in x):raise mult.SearchStop('invalid_master_basis')
        cb=[c(v) for v in basis]; ys=[tuple(dot([cc[k] for cc in cb],row) for row in zip(*inv)) for k in range(2)]
        state=tuple(sorted(basis));
        if state in history or len(history)>=256:bland=True;history.clear()
        if not bland:history.add(state)
        scales=[lcm(*(v.denominator for v in y)) for y in ys]
        Y=[tuple(int(v*s) for v in y) for y,s in zip(ys,scales)]
        best=None;best_rc=(0,0)
        # all real columns priced without retaining them; exact integer dual arithmetic
        def offer(v,rc):
            nonlocal best,best_rc
            if rc>=(0,0):return
            if best is None or (v<best if bland else (rc,v)<(best_rc,best)):
                best,best_rc=v,rc
        for v in initial:
            if v not in basis:
                cc=c(v);i=v[1];offer(v,(cc[0]*scales[0]-Y[0][i],cc[1]*scales[1]-Y[1][i]))
        for j in active:
            p0=Y[0][fr[j]] if j in fr else 0;p1=Y[1][fr[j]] if j in fr else 0
            if fixed_count is not None:p0+=Y[0][-1];p1+=Y[1][-1]
            unit_cost=1 if kind=='stock_count' else cp['stocks'][j]['L' if kind=='total_stock_length' else 'cost']
            base=unit_cost*scales[1]-p1
            y0=Y[0][:n];y1=Y[1][:n]
            if use_pricing and not bland:
                a,nodes=price(cp,j,d,(y0,y1),end);pricing_nodes+=nodes
                candidates=() if a is None else (a,)
            else:candidates=patterns(cp,j,d,end)
            for a in candidates:
                scans+=1
                rc0=-p0-dot(y0,a)
                if rc0>0:continue
                rc1=base-dot(y1,a)
                offer((j,a),(rc0,rc1))
        if best is None:
            phase=dot([cc[0] for cc in cb],x)
            return {'basis':basis,'x':x,'phase':phase,'dual':ys[1],'value':dot([cc[1] for cc in cb],x),'iterations':it,'patterns_scanned':scans,'pricing_nodes':pricing_nodes,'kind':kind,'fixed_count':fixed_count}
        u=[dot(row,col(best)) for row in inv]; leaving=[i for i in range(m) if u[i]>0]
        if not leaving:raise mult.SearchStop('unexpected_unbounded_master')
        i=min(leaving,key=lambda i:(x[i]/u[i],basis[i])); basis[i]=best

def _round_rows(cp, sol):
    rows=Counter(); R=[p['d'] for p in cp['parts']]; A=[s['avail'] for s in cp['stocks']]
    for (j,a),x in zip(sol['basis'],sol['x']):
        if j<0:continue
        q=x.numerator//x.denominator
        if not q:continue
        rows[j,a]+=q
        if A[j] is not None:A[j]-=q
        for i,v in enumerate(a):R[i]-=q*v
    return rows,R,A

def _repair(cp,R,A,maxbars,end,*,max_length=None):
    """Bounded residual search, exact demand, finite inventory; no proof claim.
    Explore pivot-containing patterns lazily. Volume bound accounts for supply.
    """
    stocks=cp['stocks']; w=[p['w'] for p in cp['parts']]; n=len(w); seen=set(); path=[]
    # In residual recovery only, retain a small list of candidates for each
    # state if enumeration fits within time. Do not retain global patterns.
    # Limit memo/state to avoid runaway memory; a stop isn't infeasibility.
    def dfs(R,A,k,L):
        checkpoint(end)
        if not any(R):return list(path)
        if k<=0:return None
        remaining=sum(a*b for a,b in zip(R,w)); caps=sorted(((s['C'],k if A[j] is None else min(k,A[j])) for j,s in enumerate(stocks) if A[j]!=0),reverse=True)
        count=cap=0
        for c,q in caps:
            q=min(q,k-count);cap+=c*q;count+=q
            if count==k:break
        if remaining>cap:return None
        state=(tuple(R),tuple(A),k,L)
        if state in seen:return None
        if len(seen)<8192:seen.add(state)
        pivot=next(i for i,v in enumerate(R) if v)
        # Longest feasible stocks first. Consider dense patterns first; full
        # legal enumeration as budget permits, no root-universe limit.
        for j,s in enumerate(stocks):
            if A[j]==0 or (L is not None and s['L']>L):continue
            for a in patterns(cp,j,R,end):
                if not a[pivot]:continue
                # capacity check for child before visiting
                RR=[r-v for r,v in zip(R,a)];AA=list(A)
                if AA[j] is not None:AA[j]-=1
                path.append((j,a,1)); out=dfs(RR,AA,k-1,None if L is None else L-s['L']);path.pop()
                if out is not None:return out
        return None
    # Residual-only recursion bound protects stack; larger cases retain seed.
    if maxbars>32:return None
    return dfs(R,A,maxbars,max_length)

def recover(cp,sol,end,target, length=None):
    rows,R,A=_round_rows(cp,sol); used=sum(rows.values()); left=target-used
    remaining_length=None if length is None else length-sum(cp['stocks'][j]['L']*q for (j,a),q in rows.items())
    out=_repair(cp,R,A,left,end,max_length=remaining_length)
    if out is None:return None
    for j,a,q in out:rows[j,a]+=q
    return [(j,a,q) for (j,a),q in sorted(rows.items()) if q]

def solve(cp,time_limit,incumbent=None):
    """Opt-in bounded implicit-master path, no independent proof authority."""
    start=time.monotonic();end=start+time_limit;best=None;key=None;stats={};reason=None
    if not eligible(cp):return {'status':'incompatible','search_complete':False,'levels_proven':0,'stop_reason':'streaming_basis_domain'}
    def keep(plan):
        nonlocal best,key
        if plan is None:return
        v=guard.check(cp,plan,end,publication=True)
        if v is None:return
        k=objective_key(cp['objectives'],v.values)
        if key is None or k<key:best,key=v.plan,k
    try:
        keep(incumbent)
        sol=lp(cp,start+time_limit*.45,cp['objectives'][0]);stats['master_iterations']=sol['iterations'];stats['patterns_scanned']=sol['patterns_scanned'];stats['pricing_nodes']=sol['pricing_nodes'];stats['lp_value']=str(sol['value']);stats['phase_one']=str(sol['phase'])
        if not sol['phase']:
            if cp['objectives'][0]=='stock_count':
                K=-(-sol['value'].numerator//sol['value'].denominator)
                stats['lp_count_lower']=K
                stats['count_witness']=witness(cp,sol)
                for target in range(K,K+5):
                    try:
                        p=recover(cp,sol,min(end,start+time_limit*.60),target);keep(p)
                    except mult.SearchStop:break
                    if p is not None:break
                if best is not None and key[0]==K and cp['objectives'][1:2]==['total_stock_length'] and time.monotonic()<start+time_limit*.90:
                    conditional=lp(cp,start+time_limit*.85,'total_stock_length',K)
                    if not conditional['phase']:
                        g=gcd(*(s['L'] for s in cp['stocks'] if s['avail']!=0));v=conditional['value'];L=-(-v.numerator//(v.denominator*g))*g
                        stats['lp_conditional_length_lower']=L;stats['conditional_witness']=witness(cp,conditional)
                        stats['conditional_iterations']=conditional['iterations'];stats['conditional_pricing_nodes']=conditional['pricing_nodes']
                        try:
                            keep(recover_fixed(cp,conditional,min(end,start+time_limit*.92),K,L))
                            if 'distinct_patterns' in cp['objectives'] and time.monotonic()<start+time_limit*.94:
                                keep(recover_fixed(cp,conditional,min(end,start+time_limit*.95),K,L,prefer=True))
                        except mult.SearchStop:pass
            else:
                target=sum(-(-x.numerator//x.denominator) for v,x in zip(sol['basis'],sol['x']) if v[0]>=0)
                keep(recover(cp,sol,min(end,start+time_limit*.85),target+4))
    except (mult.SearchStop,guard.PlanStop,MemoryError) as exc:reason=str(exc) or 'search_memory_error'
    return {'engine':ENGINE_VERSION,'status':'feasible' if best is not None else 'unknown','plan':best,'levels_proven':0,'search_complete':False,'stop_reason':reason,'duration_s':time.monotonic()-start,**stats}


def witness(cp,sol):
    # Exact LP dual is a PROPOSAL until independent replay.
    y=sol['dual']; scale=lcm(*(v.denominator for v in y)); nums=[int(v*scale) for v in y]
    finite=[j for j,s in enumerate(cp['stocks']) if s['avail'] not in (None,0)]; n=len(cp['parts']); z=[0]*len(cp['stocks'])
    for j,v in zip(finite,nums[n:n+len(finite)]):z[j]=v
    return {'format':'implicit-master-research/v1','hash':cp['hash'],'kind':sol['kind'],'fixed_count':sol['fixed_count'],'scale':scale,'part_duals':nums[:n],'stock_duals':z,'count_dual':nums[-1] if sol['fixed_count'] is not None else 0}


def _repair_fixed(cp,R,A,k,length,end,preferred=()):
    """Recover exactly k bars of exactly length, with complete lazy residual
    enumeration within the allocated deadline. Only a candidate generator.
    """
    if k<0 or k>32:return None
    stocks=cp['stocks']; n=len(R); w=[p['w'] for p in cp['parts']]; D=dot(w,R)
    avail=[k if a is None else min(k,a) for a in A]
    # For this subproblem all stocks have the same canonical trim policy;
    # capacities differ from lengths by the same constant.
    shift=stocks[0]['L']-stocks[0]['C']; slack=length-k*shift-D
    if slack<0:return None
    counts=[0]*len(stocks)
    def mixes(j,left,L):
        checkpoint(end)
        if j==len(stocks):
            if not left and not L:yield tuple(counts)
            return
        if left<0 or L<0:return
        for q in range(min(left,avail[j],L//stocks[j]['L']),-1,-1):
            counts[j]=q;yield from mixes(j+1,left-q,L-q*stocks[j]['L'])
        counts[j]=0
    def packing(mix):
        memo=set(); path=[]
        def visit(R,mix,slack):
            checkpoint(end)
            if not any(mix):return list(path) if not any(R) else None
            state=(tuple(R),tuple(mix))
            if state in memo:return None
            if len(memo)<8192:memo.add(state)
            j=next(i for i,x in enumerate(mix) if x)
            C=stocks[j]['C']; amin=C-slack
            preferred_here=tuple(a for si,a in preferred if si==j and all(v<=r for v,r in zip(a,R)))
            from itertools import chain
            for a in chain(preferred_here,(a for a in patterns(cp,j,R,end) if a not in preferred_here)):
                load=dot(w,a)
                if load<amin:continue
                rest=[x-y for x,y in zip(R,a)]; m=list(mix);m[j]-=1
                path.append((j,a,1));out=visit(rest,m,slack-(C-load));path.pop()
                if out is not None:return out
            return None
        return visit(R,mix,slack)
    for mix in mixes(0,k,length):
        out=packing(mix)
        if out is not None:return out
    return None


def recover_fixed(cp,sol,end,K,L,*,prefer=False):
    """Bounded retraction of LP floor patterns; no fixed global universe."""
    from itertools import combinations_with_replacement
    rows,R,A=_round_rows(cp,sol); keys=list(rows)
    for extra in range(3):
        for indices in combinations_with_replacement(range(len(keys)),extra):
            checkpoint(end)
            released=Counter(keys[i] for i in indices)
            if any(q>rows[v] for v,q in released.items()):continue
            base=rows.copy(); rr=R.copy();aa=A.copy()
            for (j,a),q in released.items():
                base[j,a]-=q
                if aa[j] is not None:aa[j]+=q
                for i,v in enumerate(a):rr[i]+=q*v
            k=K-sum(base.values());length=L-sum(cp['stocks'][j]['L']*q for (j,a),q in base.items())
            result=_repair_fixed(cp,rr,aa,k,length,end,tuple(v for v,q in base.items() if q) if prefer else ())
            if result is not None:
                for j,a,q in result:base[j,a]+=q
                return [(j,a,q) for (j,a),q in sorted(base.items()) if q]
    return None
