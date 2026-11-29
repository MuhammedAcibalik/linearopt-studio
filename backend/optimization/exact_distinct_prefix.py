"""Research-only exact support minimization on a fixed count/length face.

No native solver, no product proof authority. Complete enumeration of the
root universe (deadline-bounded); positive reduced-cost configurations are
bounded by an independently checked dual. The zero-cost integer system may
have nullity 0 or 1 with integral free direction. Unsupported or expired
research yields no lower bound, never a false optimality claim.
"""
from fractions import Fraction
from math import gcd, lcm
import time
from .exact_runtime import snapshot, AdmissionError


class Unsupported(Exception):
    pass


def _transform(columns, rows):
    # Row operations on [A | I]. In RREF pivot variable = RHS - free column*t.
    n=len(columns)
    mat=[[Fraction(c[i]) for c in columns]+[Fraction(i==j) for j in range(rows)] for i in range(rows)]
    piv=[]
    for j in range(n):
        k=next((i for i in range(len(piv),rows) if mat[i][j]),None)
        if k is None:continue
        i=len(piv);mat[i],mat[k]=mat[k],mat[i];z=mat[i][j];mat[i]=[x/z for x in mat[i]]
        for k in range(rows):
            if k!=i and mat[k][j]:
                z=mat[k][j];mat[k]=[x-z*y for x,y in zip(mat[k],mat[i])]
        piv.append(j)
    free=[j for j in range(n) if j not in piv]
    if len(free)>1:raise Unsupported('zero_cost_nullity')
    direction=[0]*n
    if free:
        direction[free[0]]=1
        for i,j in enumerate(piv):
            z=-mat[i][free[0]]
            if z.denominator!=1:raise Unsupported('nonintegral_null_direction')
            direction[j]=int(z)
    den=[lcm(*(v.denominator for v in row[n:])) for row in mat]
    transform=[[int(v*d) for v in row[n:]] for row,d in zip(mat,den)]
    return piv,free,direction,den,transform


def _min_zero(rhs,piv,free,direction,den):
    rank=len(piv)
    if any(rhs[rank:]):return None
    base=[0]*len(direction)
    for i,j in enumerate(piv):
        value,remainder=divmod(rhs[i],den[i])
        if remainder:return None
        base[j]=value
    if not free:return base if min(base,default=0)>=0 else None
    lo=0;hi=None
    for a,b in zip(base,direction):
        if b>0:lo=max(lo,-(a//b))
        elif b<0:
            v=a//(-b);hi=v if hi is None else min(hi,v)
        elif a<0:return None
    if hi is None:raise Unsupported('unbounded_zero_direction')
    if lo>hi:return None
    lower=[a+b*lo for a,b in zip(base,direction)]
    if lo==hi:return lower
    upper=[a+b*hi for a,b in zip(base,direction)]
    return upper if upper.count(0)>lower.count(0) else lower


def analyze(cp,witness,fixed_count,fixed_length,limit,deadline):
    """Prove lower bound on support for *every* plan at fixed K,L, or return
    no proof. Also produce best feasible candidate from the explored domain.
    For a target limit, only positive supports <= limit - mandatory zero
    supports need exploration; the best candidate may have support > limit.
    If it does, the complete search proves support >= limit+1. If it does
    not, it proves the minimum found, since all plans with <= limit are covered.
    """
    start=time.monotonic();stats={'patterns_checked':0,'stock_vectors':0,'eligible_stock_vectors':0,'positive_assignments_checked':0,'branch_nodes':0}
    def stop():
        if time.monotonic()>=deadline:raise TimeoutError('support_deadline')
    try:
        cp=snapshot(cp);stop();n=len(cp['parts']);m=len(cp['stocks']);d=[p['d'] for p in cp['parts']]
        if not 0<n<=12 or not 0<m<=12 or type(limit) is not int or not 1<=limit<=64:raise Unsupported('support_domain')
        if type(fixed_count) is not int or type(fixed_length) is not int or fixed_count<=0 or fixed_length<=0:raise Unsupported('fixed_prefix')
        if type(witness) is not dict or set(witness)!={'format','hash','kind','fixed_count','scale','part_duals','stock_duals','count_dual'}:raise Unsupported('witness_schema')
        if witness['format']!='implicit-master-research/v1' or witness['hash']!=cp['hash'] or witness['kind']!='total_stock_length' or type(witness['fixed_count']) is not int or witness['fixed_count']!=fixed_count:raise Unsupported('witness_binding')
        scale=witness['scale'];y=witness['part_duals'];z=witness['stock_duals'];eta=witness['count_dual']
        if type(scale) is not int or scale<=0 or scale.bit_length()>4096 or type(y) is not list or len(y)!=n or type(z) is not list or len(z)!=m or any(type(v) is not int or v.bit_length()>4096 for v in [*y,*z,eta]):raise Unsupported('witness_arithmetic')
        stocks=cp['stocks'];u=[s['avail'] for s in stocks];lengths=[s['L'] for s in stocks]
        if any(v is None for v in u) or any(v>0 or (a==0 and v!=0) for v,a in zip(z,u)):raise Unsupported('finite_stock_domain')
        gap=fixed_length*scale-sum(a*b for a,b in zip(y,d))-eta*fixed_count-sum(a*b for a,b in zip(z,u))
        if gap<0:raise Unsupported('negative_gap')
        cheap=[];expensive=[];r=cp['rules'];maxp=cp['constraints'].get('max_pieces_per_pattern',sum(d));w=[p['l']+r['k'] for p in cp['parts']]
        # Exact independent enumeration of all patterns, including nonmaximal.
        for j,s in enumerate(stocks):
            if not u[j]:continue
            C=s['L']-r['h']-r['t']-r['k']*(bool(r['h'])+bool(r['t']))+r['k'];a=[0]*n
            def visit(i,cap,slots,profit,num):
                stop()
                if i==n:
                    if num:
                        stats['patterns_checked']+=1;rc=s['L']*scale-profit-eta-z[j]
                        if rc<0:raise Unsupported('invalid_dual_inequality')
                        if rc<=gap:
                            item=(j,tuple(a),rc)
                            (cheap if rc==0 else expensive).append(item)
                    return
                top=min(d[i],cap//w[i],slots) if cp['parts'][i]['material']==s['material'] else 0
                for q in range(top+1):
                    a[i]=q;visit(i+1,cap-q*w[i],slots-q,profit+q*y[i],num+q)
            visit(0,C,maxp,0,0)
        stats['zero_columns']=len(cheap);stats['positive_columns']=len(expensive);stats['allowed_columns']=len(cheap)+len(expensive)
        if not cheap or len(cheap)>n+m+1:raise Unsupported('zero_cost_rank_domain')
        divisor=gcd(gap,*z,*(p[2] for p in expensive)) or 1
        gap//=divisor;z=[v//divisor for v in z];expensive=[(j,a,rc//divisor) for j,a,rc in expensive]
        stats['reduced_cost_budget']=gap
        def column(j,a):return [*a,*[int(k==j) for k in range(m)]]
        piv,free,direction,den,T=_transform([column(j,a) for j,a,_ in cheap],n+m)
        stats['zero_rank']=len(piv);stats['zero_nullity']=len(free)
        def trans(v):return tuple(sum(a*b for a,b in zip(row,v)) for row in T)
        exp=sorted((rc,j,a,trans(column(j,a))) for j,a,rc in expensive)
        max_use=[min(di//ai for di,ai in zip(d,a) if ai) for _,_,a,_ in exp]
        minrc=[min((rc for rc,j,a,t in exp if j==k),default=gap+1) for k in range(m)]
        # Enumerate all unused-stock vectors with sum U-K and weighted length
        # U*L-L*. Last two variables are solved exactly when lengths differ.
        unused=sum(u)-fixed_count;missing=sum(a*b for a,b in zip(u,lengths))-fixed_length
        if unused<0 or missing<0:raise Unsupported('invalid_stock_prefix')
        def stock_vectors(i,q,l,prefix):
            stop()
            if i==m:
                if q==l==0:yield tuple(prefix)
                return
            if q<0 or l<0 or q>sum(u[i:]):return
            if i==m-1:
                if q<=u[i] and q*lengths[i]==l:yield tuple([*prefix,q])
                return
            if i==m-2 and lengths[i]!=lengths[i+1]:
                num=l-q*lengths[i+1];div=lengths[i]-lengths[i+1]
                if num%div==0:
                    a=num//div;b=q-a
                    if 0<=a<=u[i] and 0<=b<=u[i+1]:yield tuple([*prefix,a,b])
                return
            for a in range(max(0,q-sum(u[i+1:])),min(q,u[i])+1):yield from stock_vectors(i+1,q-a,l-a*lengths[i],[*prefix,a])
        best=None;best_support=None;selected=[]
        for deficits in stock_vectors(0,unused,missing,[]):
            stats['stock_vectors']+=1;budget=gap+sum(a*b for a,b in zip(z,deficits));used=[a-b for a,b in zip(u,deficits)]
            if budget<0:continue
            # Every group using more bars than the positive-cost budget can
            # buy must have a zero-cost pattern. Distinct stock identities
            # imply these mandatory patterns cannot be shared across groups.
            mandatory=sum(q>budget//minrc[j] for j,q in enumerate(used))
            cap=limit-mandatory
            if cap<0:continue
            stats['eligible_stock_vectors']+=1
            if budget and (not exp or budget%gcd(*(v[0] for v in exp))):continue
            def search(start_index,left,slots,rhs):
                nonlocal best,best_support
                stats['branch_nodes']+=1
                if stats['branch_nodes']%128==0:stop()
                if left==0:
                    stats['positive_assignments_checked']+=1
                    zero=_min_zero(rhs,piv,free,direction,den)
                    if zero is not None:
                        support=len(selected)+sum(q>0 for q in zero)
                        if best_support is None or support<best_support:
                            best_support=support;best=[(exp[i][1],exp[i][2],q) for i,q in selected]+[(j,a,q) for (j,a,_),q in zip(cheap,zero) if q]
                    return
                if not slots:return
                for i in range(start_index,len(exp)):
                    rc,j,a,v=exp[i]
                    if rc>left:break
                    for q in range(1,min(used[j],left//rc,max_use[i])+1):
                        rest=left-rc*q
                        if rest and (slots==1 or i+1==len(exp) or rest<exp[i+1][0]):continue
                        selected.append((i,q));search(i+1,rest,slots-1,tuple(x-q*t for x,t in zip(rhs,v)));selected.pop()
            search(0,budget,cap,trans([*d,*used]))
        stop();lower=min(limit+1,best_support) if best_support is not None else limit+1
        return {'complete':True,'lower_bound':lower,'fixed_count':fixed_count,'fixed_length':fixed_length,'limit':limit,'plan':best,'best_support':best_support,'stats':stats,'duration_s':time.monotonic()-start,'product_levels_proven':0}
    except (Unsupported,AdmissionError,TimeoutError,MemoryError,ArithmeticError,RecursionError,TypeError,ValueError,KeyError,IndexError) as exc:
        return {'complete':False,'lower_bound':None,'reason':str(exc) if isinstance(exc,(Unsupported,TimeoutError)) else type(exc).__name__,'stats':stats,'duration_s':time.monotonic()-start,'product_levels_proven':0}
