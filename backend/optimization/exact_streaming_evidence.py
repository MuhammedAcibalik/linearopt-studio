"""Independent research-only exact dual replay for implicit-master certificates.
No imports from the generating search. No product certification authority.
"""
from fractions import Fraction
from math import gcd
import time


def replay(cp,witness,deadline):
    """Check every legal root pattern, exact signed dual arithmetic.

    For exact demand A x=d and finite supply Bx<=u, stock multipliers z<=0
    imply y*d+z*u <= c*x when all per-pattern inequalities hold. An optional
    fixed-count equality adds eta*K. Conditional results require a separately
    proven matching prefix. Timeout/invalid witness returns no bound.
    """
    from .exact_runtime import snapshot, AdmissionError
    def stop():
        if time.monotonic()>=deadline:raise TimeoutError
    try:
        cp=snapshot(cp);stop()
        if type(witness) is not dict or set(witness)!={'format','hash','kind','fixed_count','scale','part_duals','stock_duals','count_dual'}:return None
        if witness['format']!='implicit-master-research/v1' or witness['hash']!=cp['hash']:return None
        kind=witness['kind'];fixed=witness['fixed_count'];scale=witness['scale'];y=witness['part_duals'];z=witness['stock_duals'];eta=witness['count_dual']
        n=len(cp['parts']);m=len(cp['stocks']);d=[p['d'] for p in cp['parts']]
        if n>32 or kind not in ('stock_count','total_stock_length','material_cost'):return None
        if type(scale) is not int or not 0<scale or scale.bit_length()>4096:return None
        if type(y) is not list or len(y)!=n or type(z) is not list or len(z)!=m:return None
        if not all(type(v) is int and v.bit_length()<=4096 for v in [*y,*z,eta]):return None
        if fixed is None:
            if eta:return None
        elif type(fixed) is not int or not 0<=fixed<=sum(d) or kind!='total_stock_length' or cp['objectives'][:2]!=['stock_count','total_stock_length']:return None
        if any(v>0 or (s['avail'] in (0,None) and v!=0) for s,v in zip(cp['stocks'],z)):return None
        count=0;units=[];r=cp['rules'];maxp=cp['constraints'].get('max_pieces_per_pattern',sum(d))
        for j,st in enumerate(cp['stocks']):
            stop()
            if st['avail']==0:continue
            # Derive capacity directly from physical rule, not generator fields.
            capacity=st['L']-r['h']-r['t']-r['k']*(bool(r['h'])+bool(r['t']))+r['k']
            rows=[(p['l']+r['k'],p['d'],y[i]) for i,p in enumerate(cp['parts']) if p['material']==st['material'] and p['l']+r['k']<=capacity]
            unit=1 if kind=='stock_count' else st['L'] if kind=='total_stock_length' else st['cost'];units.append(unit)
            limit=unit*scale-z[j]-eta
            def visit(i,load,num,profit):
                nonlocal count
                stop()
                if i==len(rows):
                    if num:
                        count+=1
                        if profit>limit:raise ValueError('invalid_dual')
                    return
                w,q,v=rows[i]
                for a in range(min(q,(capacity-load)//w,maxp-num)+1):
                    visit(i+1,load+a*w,num+a,profit+a*v)
            visit(0,0,0,0)
        numer=sum(a*b for a,b in zip(y,d))+sum(v*s['avail'] for v,s in zip(z,cp['stocks']) if s['avail'] is not None)+(eta*fixed if fixed is not None else 0)
        lattice=gcd(*units) if units else 1;lattice=max(1,lattice)
        bound=-(-numer//(scale*lattice))*lattice
        return {'bound':bound,'rational':str(Fraction(numer,scale)),'patterns_checked':count,'kind':kind,'fixed_count':fixed,'conditional':fixed is not None}
    except (AdmissionError,TimeoutError,ValueError,KeyError,TypeError,IndexError,MemoryError,RecursionError,ArithmeticError):return None
