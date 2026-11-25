"""Exact sparse revised master, research only. No dense basis inverse allocation.
Full pricing per stock, not a restricted LP assertion. Budget exhaustion abstains.
The basis begins with unlimited feasible singleton columns where possible.
"""
from fractions import Fraction as F
from math import gcd,lcm
from .exact_k_budget import Stop
from .exact_k_master import MAX_INTEGER_BITS,price as dense_price

# Conservative byte/operation admission, not a limit on problem dimensions.
MAX_STORAGE=24*1024**2

def price(cp,j,profits,budget):
    s=cp['stocks'][j];n=len(cp['parts']);ids=[i for i,p in enumerate(cp['parts']) if p['material']==s['material'] and p['w']<=s['C']]
    if not ids:return None,None
    if cp['constraints'].get('max_pieces_per_pattern')==1 or 2*min(cp['parts'][i]['w'] for i in ids)>s['C'] or max(profits[i] for i in ids)<=(0,0):
        budget.tick(len(ids));i=max(ids,key=lambda i:(profits[i],i));return ((i,1),),profits[i]
    try:
        a,v=dense_price(cp,j,profits,budget)
        return tuple((i,q) for i,q in enumerate(a) if q),v
    except Stop as ex:
        if str(ex)!='pricing_memory_admission':raise
    # Exact sparse 0/1 bundle frontier when dense lattice admission fails.
    # States with same count (when binding) and load dominated by a better
    # smaller load are dispensable for all future bundles.
    ids=[i for i in ids if profits[i]>(0,0)];C=s['C'];slots=cp['constraints'].get('max_pieces_per_pattern',sum(cp['parts'][i]['d'] for i in ids))
    binding=slots<min(C//min(cp['parts'][i]['w'] for i in ids),sum(cp['parts'][i]['d'] for i in ids))
    bundles=[]
    for i in ids:
        p=cp['parts'][i];left=min(p['d'],slots,C//p['w']);q=1
        while left:
            v=min(q,left);bundles.append((i,v,v*p['w'],(v*profits[i][0],v*profits[i][1])));left-=v;q*=2
    state={(0,0):(0,0,0)};entry_bytes=512+(len(bundles)+7)//8
    for idx,(i,q,w,v) in enumerate(bundles):
        budget.tick(2*len(state)+1);next_state=state.copy();bit=1<<idx
        for (k,z),old in state.items():
            if z+w>C or (binding and k+q>slots):continue
            key=(k+q if binding else 0,z+w);val=(old[0]+v[0],old[1]+v[1],old[2]|bit)
            if key not in next_state or val[:2]>next_state[key][:2]:next_state[key]=val
            if (len(state)+len(next_state))*entry_bytes>MAX_STORAGE:raise Stop('sparse_price_storage')
        budget.tick(len(next_state)*max(1,len(next_state).bit_length()));state={};best={}
        for (k,z),val in sorted(next_state.items()):
            if k not in best or val[:2]>best[k]:state[k,z]=val;best[k]=val[:2]
        del next_state
    best=max(state.values(),key=lambda x:x[:2]);a={}
    for idx,(i,q,_,_) in enumerate(bundles):
        if best[2]>>idx&1:a[i]=a.get(i,0)+q
    return tuple(sorted(a.items())),best[:2]

def master(cp,kind,budget,fixed_count=None):
    if kind not in ('stock_count','material_cost','total_stock_length'):raise ValueError('unsupported objective')
    n=len(cp['parts']);active=[j for j,s in enumerate(cp['stocks']) if s['avail']!=0];finite=[j for j in active if cp['stocks'][j]['avail'] is not None];fr={j:n+i for i,j in enumerate(finite)};m=n+len(finite)+int(fixed_count is not None)
    if not n:raise Stop('empty_master')
    zero=F(0);one=F(1);b=[p['d'] for p in cp['parts']]+[cp['stocks'][j]['avail'] for j in finite]+([] if fixed_count is None else [fixed_count]);initial=[(-1 if n<=i<n+len(finite) else -2,i) for i in range(m)];basis=initial.copy();inv=[{i:one} for i in range(m)];x=list(map(F,b));history=set();pivots=0;nnz=m;peak=m;history_column_bytes=0
    def coeff(j):return 1 if kind=='stock_count' else cp['stocks'][j]['L' if kind=='total_stock_length' else 'cost']
    def col(v):
        if v[0]<0:return ((v[1],1),)
        j,a=v;return a+(((fr[j],1),) if j in fr else ())+(((m-1,1),) if fixed_count is not None else ())
    def costs(v):return (int(v[0]==-2),0) if v[0]<0 else (0,coeff(v[0]))
    # Identity basis is unchanged when an unlimited stock singleton replaces
    # the corresponding artificial column. No assumption about LP optimum.
    if fixed_count is None:
        unlimited=[j for j in active if j not in fr]
        for i,p in enumerate(cp['parts']):
            budget.tick(len(unlimited)+1)
            js=[j for j in unlimited if cp['stocks'][j]['material']==p['material'] and p['w']<=cp['stocks'][j]['C']]
            if js:basis[i]=(min(js,key=lambda j:(coeff(j),j)),((i,1),))
    def bits(v):return max(v.numerator.bit_length(),v.denominator.bit_length())
    while True:
        budget.tick(nnz+m);state=tuple(basis)
        # Store full signatures, not hash-only cycle decisions. Bound storage.
        if state in history:raise Stop('basis_cycle')
        if (len(history)+1)*m*16+nnz*768+history_column_bytes>MAX_STORAGE:raise Stop('sparse_basis_storage')
        history.add(state);cb=[costs(v) for v in basis];ys=[[zero]*m for _ in range(2)]
        for i,row in enumerate(inv):
            budget.tick(len(row)+1)
            for k in range(2):
                if cb[i][k]:
                    for r,v in row.items():ys[k][r]+=cb[i][k]*v
        scales=[lcm(*(v.denominator for v in y)) for y in ys]
        if any(s.bit_length()>MAX_INTEGER_BITS for s in scales) or any(bits(v)>MAX_INTEGER_BITS for y in ys for v in y):raise Stop('rational_bit_budget')
        Y=[tuple(int(v*s) for v in y) for y,s in zip(ys,scales)];best=None;best_rc=(0,0);bs=set(basis)
        def offer(v,rc):
            nonlocal best,best_rc
            if rc<best_rc or (rc==best_rc and best is not None and v<best):best,best_rc=v,rc
        for v in initial:
            if v not in bs:
                cc=costs(v);offer(v,tuple(cc[k]*scales[k]-Y[k][v[1]] for k in range(2)))
        profits=list(zip(Y[0][:n],Y[1][:n]))
        for j in active:
            a,profit=price(cp,j,profits,budget)
            if a is None:continue
            z=[(Y[k][fr[j]] if j in fr else 0)+(Y[k][-1] if fixed_count is not None else 0) for k in range(2)]
            offer((j,a),(-z[0]-profit[0],coeff(j)*scales[1]-z[1]-profit[1]))
        if best is None:
            phase=sum(c[0]*v for c,v in zip(cb,x));value=sum(c[1]*v for c,v in zip(cb,x));witness={'format':'k-rational-dual/v1','hash':cp['hash'],'kind':kind,'fixed_count':fixed_count,'scale':scales[1],'part_duals':list(Y[1][:n]),'stock_duals':[Y[1][fr[j]] if j in fr else 0 for j in range(len(cp['stocks']))],'count_dual':Y[1][-1] if fixed_count is not None else 0}
            # Dense compatibility only at the return boundary and only after
            # resource admission; never materialize the pattern universe.
            if n*m*8>MAX_STORAGE:
                return {'phase':phase,'value':value,'basis':None,'basis_sparse':basis,'x':x,'witness':witness if not phase else None,'pivots':pivots,'rows':m,'peak_inverse_nnz':peak}
            dense=[]
            for j,a in basis:
                budget.tick(n+1 if j>=0 else 1)
                if j<0:dense.append((j,a));continue
                row=[0]*n
                for i,c in a:row[i]=c
                dense.append((j,tuple(row)))
            return {'phase':phase,'value':value,'basis':dense,'x':x,'witness':witness if not phase else None,'pivots':pivots,'rows':m,'peak_inverse_nnz':peak}
        c=col(best);budget.tick(m*len(c));u=[sum((row.get(r,zero)*v for r,v in c),zero) for row in inv];leaving=[i for i in range(m) if u[i]>0]
        if not leaving:raise Stop('unexpected_unbounded_master')
        q=min(leaving,key=lambda i:(x[i]/u[i],basis[i]));p=u[q];row={k:v/p for k,v in inv[q].items()};step=x[q]/p
        for i in range(m):
            budget.tick()
            if i==q or not u[i]:continue
            old=inv[i];budget.tick(len(row));nnz-=len(old)
            for k,v in row.items():
                z=old.get(k,zero)-u[i]*v
                if z:
                    if bits(z)>MAX_INTEGER_BITS:raise Stop('rational_bit_budget')
                    old[k]=z
                else:old.pop(k,None)
            nnz+=len(old);x[i]-=u[i]*step
            if nnz*768+(len(history)+1)*m*16+history_column_bytes>MAX_STORAGE:raise Stop('sparse_basis_storage')
        nnz+=len(row)-len(inv[q]);inv[q]=row;x[q]=step;basis[q]=best;pivots+=1;peak=max(peak,nnz)
        if best[0]>=0:history_column_bytes+=256+128*len(best[1])
        if any(bits(v)>MAX_INTEGER_BITS for v in row.values()) or bits(step)>MAX_INTEGER_BITS:raise Stop('rational_bit_budget')
