"""Independent research-only exclusion checker for fixed count/length support.

Does not import the support optimizer, RREF or its pattern generator. Rebuilds
patterns by Cartesian enumeration, uses Bareiss minors/adjugate and enumerates
supports before repetitions. Returns no claim on unsupported domain or expiry.
"""
from itertools import product, combinations
from math import gcd
import time
from .exact_runtime import snapshot, AdmissionError


class Reject(Exception):pass


def det(matrix):
    a=[list(r) for r in matrix];n=len(a);sign=1;prev=1
    if n==0:return 1
    for i in range(n-1):
        if not a[i][i]:
            k=next((k for k in range(i+1,n) if a[k][i]),None)
            if k is None:return 0
            a[i],a[k]=a[k],a[i];sign=-sign
        p=a[i][i]
        for j in range(i+1,n):
            for k in range(i+1,n):
                num=a[j][k]*p-a[j][i]*a[i][k]
                if num%prev:raise Reject('nonexact_bareiss')
                a[j][k]=num//prev
            a[j][i]=0
        prev=p
    return sign*a[-1][-1]


def minor_system(cols,rows,stop):
    """Choose invertible minor, then verify every omitted column exactly."""
    n=len(cols)
    for rank in (n,n-1):
        if not 1<=rank<=rows:continue
        for js in combinations(range(n),rank):
            for rs in combinations(range(rows),rank):
                stop();B=[[cols[j][i] for j in js] for i in rs];D=det(B)
                if not D:continue
                adj=[[(-1)**(i+j)*det([[B[r][c] for c in range(rank) if c!=i] for r in range(rank) if r!=j]) for j in range(rank)] for i in range(rank)]
                if D<0:D=-D;adj=[[-v for v in row] for row in adj]
                def coordinates(v):return tuple(sum(a*v[i] for a,i in zip(row,rs)) for row in adj)
                free=[j for j in range(n) if j not in js]
                direction=[0]*n
                if free:
                    f=free[0];v=coordinates(cols[f]);direction[f]=1
                    if any(x%D for x in v):raise Reject('nonintegral_free_direction')
                    for j,x in zip(js,v):direction[j]=-x//D
                    if any(sum(cols[j][i]*direction[j] for j in range(n)) for i in range(rows)):raise Reject('rank_not_proven')
                def encode(v):
                    z=coordinates(v)
                    return (*z,*(D*v[i]-sum(cols[j][i]*x for j,x in zip(js,z)) for i in range(rows) if i not in rs))
                def possible(encoded,budget):
                    if budget<0 or any(encoded[rank:]) or any(x%D for x in encoded[:rank]):return False
                    base=[0]*n
                    for j,x in zip(js,encoded):base[j]=x//D
                    if not free:return min(base)>=0 and sum(x>0 for x in base)<=budget
                    low=0;high=None
                    for x,v in zip(base,direction):
                        if v>0:low=max(low,-(x//v))
                        elif v<0:high=x//(-v) if high is None else min(high,x//(-v))
                        elif x<0:return False
                    if high is None:raise Reject('unbounded_direction')
                    return low<=high and any(sum(x+t*v>0 for x,v in zip(base,direction))<=budget for t in (low,high))
                return encode,possible,rank
    raise Reject('rank_domain')


def verify_exclusion(cp,witness,K,L,limit,deadline):
    """True lower bound limit+1 only if every support <=limit is excluded.
    Conditional on the exact count K and total length L (prefix checked elsewhere).
    """
    start=time.monotonic();stats={'patterns_checked':0,'stock_vectors':0,'positive_assignments_checked':0,'supports_checked':0}
    def stop():
        if time.monotonic()>=deadline:raise TimeoutError('proof_deadline')
    try:
        cp=snapshot(cp);stop();n=len(cp['parts']);m=len(cp['stocks']);s=cp['stocks'];d=[p['d'] for p in cp['parts']]
        if not 1<=n<=6 or not 2<=m<=4 or type(limit) is not int or not 1<=limit<=12 or type(K) is not int or type(L) is not int or K<=0 or L<=0:raise Reject('checker_domain')
        if type(witness) is not dict or set(witness)!={'format','hash','kind','fixed_count','scale','part_duals','stock_duals','count_dual'} or witness['format']!='implicit-master-research/v1' or witness['hash']!=cp['hash'] or witness['kind']!='total_stock_length' or type(witness['fixed_count']) is not int or witness['fixed_count']!=K:raise Reject('witness_binding')
        S=witness['scale'];y=witness['part_duals'];z=witness['stock_duals'];eta=witness['count_dual'];U=[v['avail'] for v in s];lens=[v['L'] for v in s]
        if type(S) is not int or not 0<S or S.bit_length()>4096 or type(y) is not list or len(y)!=n or type(z) is not list or len(z)!=m or not all(type(v) is int and v.bit_length()<=4096 for v in [*y,*z,eta]) or any(v is None for v in U) or any(v>0 or (q==0 and v) for v,q in zip(z,U)):raise Reject('arithmetic')
        gap=L*S-sum(a*b for a,b in zip(y,d))-eta*K-sum(a*b for a,b in zip(z,U))
        if gap<0:raise Reject('negative_gap')
        zero=[];pos=[];r=cp['rules'];w=[p['l']+r['k'] for p in cp['parts']];maxp=cp['constraints'].get('max_pieces_per_pattern',sum(d));examined=0
        for j,st in enumerate(s):
            if not U[j]:continue
            C=st['L']-r['h']-r['t']-r['k']*(bool(r['h'])+bool(r['t']))+r['k']
            for a in product(*(range(min(di,C//wi,maxp)+1) if p['material']==st['material'] else range(1) for p,di,wi in zip(cp['parts'],d,w))):
                examined+=1
                if examined%1024==0:stop()
                if not 0<sum(a)<=maxp or sum(b*c for b,c in zip(a,w))>C:continue
                stats['patterns_checked']+=1;cost=st['L']*S-sum(b*c for b,c in zip(a,y))-eta-z[j]
                if cost<0:raise Reject('invalid_dual')
                if cost>gap:continue
                col=(*a,*(int(k==j) for k in range(m)))
                if cost==0:zero.append(col)
                else:pos.append((cost,j,col))
        if not zero or len(zero)>n+m+1:raise Reject('rank_domain')
        stats['allowed_columns']=len(zero)+len(pos);stats['zero_columns']=len(zero)
        div=gcd(gap,*z,*(c for c,j,v in pos)) or 1;gap//=div;z=[v//div for v in z]
        encode,possible,rank=minor_system(zero,n+m,stop);stats['zero_rank']=rank
        pos=sorted((c//div,j,encode(v)) for c,j,v in pos)
        # No repeats can exceed the positive reduced-cost budget. Each
        # heavily used stock identity therefore needs a separate zero column.
        minrc=[min((c for c,j,v in pos if j==i),default=gap+1) for i in range(m)]
        Q=sum(U)-K;W=sum(a*b for a,b in zip(U,lens))-L
        if Q<0 or W<0:raise Reject('prefix')
        for prefix in product(*(range(min(q,Q)+1) for q in U[:-2])):
            stop();q=Q-sum(prefix);l=W-sum(a*b for a,b in zip(prefix,lens));
            if q<0:continue
            if lens[-2]!=lens[-1]:
                numerator=l-lens[-1]*q;delta=lens[-2]-lens[-1];last=(numerator//delta,) if numerator%delta==0 else ()
            else:last=range(q+1) if l==lens[-1]*q else ()
            for a in last:
                b=q-a
                if not 0<=a<=U[-2] or not 0<=b<=U[-1]:continue
                deficits=(*prefix,a,b);used=[v-x for v,x in zip(U,deficits)];remaining=gap+sum(v*x for v,x in zip(z,deficits));stats['stock_vectors']+=1
                if remaining<0:continue
                cap=limit-sum(v>remaining//minrc[j] for j,v in enumerate(used))
                if cap<0:continue
                target=encode([*d,*used]);eligible=[v for v in pos if v[0]<=remaining]
                for count in range(cap+1):
                    for support in combinations(eligible,count):
                        stats['supports_checked']+=1
                        if stats['supports_checked']%512==0:stop()
                        if sum(v[0] for v in support)>remaining:continue
                        def reps(i,left,rhs):
                            if i==len(support):
                                if left:return False
                                stats['positive_assignments_checked']+=1
                                if stats['positive_assignments_checked']%512==0:stop()
                                return possible(rhs,limit-count)
                            c,j,v=support[i];minimum=sum(t[0] for t in support[i+1:]);top=(left-minimum)//c
                            if i==len(support)-1:
                                if left%c:return False
                                choices=(left//c,) if left>=c else ()
                            else:choices=range(1,top+1)
                            return any(reps(i+1,left-k*c,tuple(x-k*y for x,y in zip(rhs,v))) for k in choices)
                        if reps(0,remaining,target):return {'verified':False,'reason':'support_not_excluded','stats':stats,'duration_s':time.monotonic()-start}
        stop();return {'verified':True,'lower_bound':limit+1,'fixed_count':K,'fixed_length':L,'stats':stats,'duration_s':time.monotonic()-start,'product_levels_proven':0}
    except (Reject,AdmissionError,TimeoutError,MemoryError,ArithmeticError,ValueError,TypeError,KeyError,IndexError,RecursionError) as ex:
        return {'verified':False,'reason':str(ex) if isinstance(ex,(Reject,TimeoutError)) else type(ex).__name__,'stats':stats,'duration_s':time.monotonic()-start}
