"""K3: exact integer nullspace support moves on existing pattern columns.
Preserve demand, individual stock use and total reusable remnant, therefore
all five additive KPIs. Not a global support optimality proof."""
from fractions import Fraction as F
from math import lcm,gcd
from collections import defaultdict
from . import exact_plan_guard as guard,physical
from .exact_k_budget import Stop


def reduce(cp,checked,budget):
    rows=list(checked.plan);moves=0;deps=0;n=len(cp['parts']);m=len(cp['stocks']);best=checked
    if len(rows)<2:return best,{'moves':0,'dependencies':0}
    try:
        while True:
            pivots={};changed=False
            # Sparse echelon form with a bounded work counter. Store relation
            # coefficients only for independent columns, not whole matrices.
            for i,(j,a,q) in enumerate(rows):
                budget.tick(n+1);v={k:F(c) for k,c in enumerate(a) if c};v[n+j]=F(1)
                rem=physical.remnant(cp,j,a) if hasattr(physical,'remnant') else None
                # Derive remnant from exact physical formula, no dense layout.
                if rem is None:
                    left=cp['stocks'][j]['C']-sum(p['w']*c for p,c in zip(cp['parts'],a));r=cp['rules']['rmin'];rem=max(0,left-cp['rules']['k']);rem=rem if r and rem>=r else 0
                if rem:v[n+m]=F(rem)
                rel={i:F(1)}
                while v:
                    k=min(v);p=pivots.get(k)
                    if p is None:
                        scale=v[k];v={x:z/scale for x,z in v.items()};rel={x:z/scale for x,z in rel.items()};pivots[k]=(v,rel);break
                    factor=v[k];pv,pr=p;budget.tick(len(pv)+len(pr))
                    for x,z in pv.items():
                        t=v.get(x,0)-factor*z
                        if t:v[x]=t
                        else:v.pop(x,None)
                    for x,z in pr.items():
                        t=rel.get(x,0)-factor*z
                        if t:rel[x]=t
                        else:rel.pop(x,None)
                    if any(z.numerator.bit_length()>1024 or z.denominator.bit_length()>1024 for z in rel.values()):raise Stop('support_rational_budget')
                else:
                    deps+=1;scale=lcm(*(x.denominator for x in rel.values()));d={x:int(z*scale) for x,z in rel.items()};g=gcd(*d.values());d={x:z//g for x,z in d.items()}
                    for sign in (1,-1):
                        neg=[(rows[x][2],-sign*z) for x,z in d.items() if sign*z<0]
                        if not neg:continue
                        step=min(q//z for q,z in neg)
                        if not step or not any(q==step*z for q,z in neg):continue
                        candidate=[(j,a,q+sign*step*d.get(x,0)) for x,(j,a,q) in enumerate(rows) if q+sign*step*d.get(x,0)>0]
                        new=guard.check(cp,candidate,budget.end,publication=True)
                        if new is None or any(new.values[o]!=best.values[o] for o in best.values if o!='distinct_patterns') or new.values['distinct_patterns']>=best.values['distinct_patterns']:continue
                        best=new;rows=list(new.plan);moves+=1;changed=True;break
                    if changed:break
                if sum(len(a)+len(b) for a,b in pivots.values())>50000:raise Stop('support_memory_admission')
            if not changed:break
    except (Stop,guard.PlanStop,MemoryError,ArithmeticError):pass
    return best,{'moves':moves,'dependencies':deps,'work':budget.work}
