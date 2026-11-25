"""Independent resource-bounded support proof, general prefix semantics.
No solver imports. Exhaustion is evidence only when complete. No product grant.
Uses exact 0.01 mm physical rules and demand-bounded streamed patterns.
"""
from collections import defaultdict
from math import gcd,isqrt
from .exact_k_budget import Stop
from .exact_runtime import snapshot,AdmissionError
from .verifier import verify_plan

ADD=('stock_count','material_cost','total_stock_length','scrap_length','reusable_remnant')

def _ceil(a,b):return -(-a//b)

def lower(cp,budget):
    """Volume of one of each distinct type + count + incompatible large
    types + necessary one-support divisor feasibility, per material.
    Distinct types use at least one occurrence somewhere, regardless of repeats.
    No suffix objective is imposed. Zero demand material contributes zero."""
    groups=defaultdict(list);offers=defaultdict(list)
    for p in cp['parts']:groups[p['material']].append(p)
    for s in cp['stocks']:
        if s['avail']!=0:offers[s['material']].append(s)
    total=0
    for mat,ps in groups.items():
        budget.tick(len(ps)+len(offers[mat]));ss=offers[mat]
        if not ss:return None
        C=max(s['C'] for s in ss);W=sum(p['w'] for p in ps);N=len(ps);cap=cp['constraints'].get('max_pieces_per_pattern',sum(p['d'] for p in ps))
        if max(p['w'] for p in ps)>C:return None
        floor=max(1,_ceil(W,C),_ceil(N,cap),sum(2*p['w']>C for p in ps))
        if floor==1:
            # For a single pattern, q divides all demands and its largest
            # possible divisor satisfying stock quantity is necessary. If
            # exact divisor work expires, abstain from the stronger bound.
            D=sum(p['d'] for p in ps);V=sum(p['w']*p['d'] for p in ps);g=gcd(*(p['d'] for p in ps));possible=False
            for s in ss:
                lo=max(_ceil(V,s['C']),_ceil(D,cap));hi=min(g,s['avail']) if s['avail'] is not None else g
                if lo>hi:continue
                if lo<=g<=hi:possible=True;break
                for d in range(1,isqrt(g)+1):
                    budget.tick()
                    if g%d==0 and (lo<=d<=hi or lo<=g//d<=hi):possible=True;break
                if possible:break
            if not possible:floor=2
        total+=floor
    return total

def decide(cp,target,prefix,budget):
    """Complete <=target-support feasibility at the supplied additive prefix.
    No fixed universe cap; stream legal patterns in canonical order, repeat
    each signature at most once, memo only fully exhausted states. Result is
    conditional on prefix; never grants proof authority. Work/space/depth
    limits return unknown. Input prefix may be arbitrary for testing, but
    assess() only uses an independently proven consecutive prefix.
    """
    stats={'nodes':0,'patterns':0,'conflicts':0};memo=set();solution=None
    try:
        cp=snapshot(cp);n=len(cp['parts']);m=len(cp['stocks']);budget.tick(n+m+1)
        if type(target) is not int or target<0 or type(prefix) is not dict or any(o not in ADD or type(v) is not int or v<0 for o,v in prefix.items()):return {'status':'invalid','product_proof':False}
        if not n:return {'status':'feasible' if all(v==0 for v in prefix.values()) else 'excluded','plan':[] if all(v==0 for v in prefix.values()) else None,'product_proof':False,**stats}
        # Python recursion is a method resource limit, not an input limit.
        if target>128:return {'status':'unknown','reason':'support_depth_admission','product_proof':False,**stats}
        R=tuple(p['d'] for p in cp['parts']);A=tuple(s['avail'] for s in cp['stocks']);r=cp['rules'];h=r['h']+(r['k'] if r['h'] else 0);t=r['t']+(r['k'] if r['t'] else 0);w=tuple(p['l']+r['k'] for p in cp['parts']);mat=tuple(p['material'] for p in cp['parts']);maxp=cp['constraints'].get('max_pieces_per_pattern',sum(R));objs=tuple(prefix);goal=tuple(prefix.values());stock=cp['stocks'];caps=tuple(s['L']-h-t+r['k'] for s in stock)
        def coeff(j,a):
            num=sum(q for _,q in a);net=sum(cp['parts'][i]['l']*q for i,q in a);left=caps[j]-sum(w[i]*q for i,q in a);raw=max(0,left-r['k']);rem=raw if r['rmin'] and raw>=r['rmin'] else 0
            vals=(1,stock[j]['cost'],stock[j]['L'],stock[j]['L']-net-rem,rem)
            return tuple(vals[ADD.index(o)] for o in objs)
        def patterns(pivot,rr,aa,after):
            # Generate nonzero sparse signature using iterative DFS; no full
            # dense pattern array and no recursion over the part dimensions.
            for j,s in enumerate(stock):
                budget.tick()
                if aa[j]==0 or s['material']!=mat[pivot] or w[pivot]>caps[j] or (after is not None and j<after[0]):continue
                ids=[i for i in range(pivot,n) if rr[i] and mat[i]==s['material'] and w[i]<=caps[j]]
                # A stack of iterator frames, one per used candidate type.
                # Use canonical tuple of positive counts for unique ordering.
                top=min(rr[pivot],maxp,caps[j]//w[pivot]);stack=[]
                for q in range(1,top+1):
                    budget.tick();a=((pivot,q),);stack.append((a,1,caps[j]-q*w[pivot],maxp-q))
                    # Iterate positive extensions; push only one path + lazy
                    # iterator at a time, no quantity-size materialization.
                    while stack:
                        state=stack.pop()
                        if len(state)==1:
                            it=state[0]
                            try:nxt=next(it)
                            except StopIteration:continue
                            stack.append((it,));stack.append(nxt);continue
                        a,pos,free,slots=state;budget.tick()
                        sig=(j,a)
                        if after is None or sig>after:stats['patterns']+=1;yield j,a
                        if free<=0 or slots<=0:continue
                        def children(a,pos,free,slots,ids=ids):
                            for k in range(pos,len(ids)):
                                budget.tick();i=ids[k]
                                for q in range(1,min(rr[i],slots,free//w[i])+1):
                                    budget.tick();yield (a+((i,q),),k+1,free-q*w[i],slots-q)
                        stack.append((children(a,pos,free,slots),))
                        if len(stack)*(n+1)*24>8*1024**2:raise Stop('support_iterator_storage')
        def visit(rr,aa,remain,k,after):
            budget.tick(n+m+1);stats['nodes']+=1
            if not any(rr):return () if not any(remain) else None
            if not k:return None
            pivot=next(i for i,q in enumerate(rr) if q)
            # Once pivot changes, the preceding signature no longer constrains
            # the suffix. Each plan sorted by (first positive type,stock,sparse)
            # has exactly one path, and all selected signatures are unique.
            if after is not None and after[1][0][0]!=pivot:after=None
            state=(rr,aa,remain,k,after)
            if state in memo:stats['conflicts']+=1;return None
            if len({mat[i] for i,q in enumerate(rr) if q})>k:return None
            if k==1:
                ids=[i for i,q in enumerate(rr) if q];g=gcd(*(rr[i] for i in ids));reps=[]
                for d in range(1,isqrt(g)+1):
                    budget.tick()
                    if g%d==0:reps.append(d);reps.extend([g//d] if g//d!=d else [])
                for q in reps:
                    a=tuple((i,rr[i]//q) for i in ids)
                    for j,s in enumerate(stock):
                        budget.tick()
                        if aa[j]==0 or aa[j] is not None and q>aa[j] or any(mat[i]!=s['material'] for i,_ in a) or sum(c for _,c in a)>maxp or sum(w[i]*c for i,c in a)>caps[j] or after is not None and (j,a)<=after:continue
                        if tuple(v*q for v in coeff(j,a))==remain:return ((j,a,q),)
            else:
                for j,a in patterns(pivot,rr,aa,after):
                    v=coeff(j,a);hi=min(rr[i]//c for i,c in a)
                    if aa[j] is not None:hi=min(hi,aa[j])
                    for x,y in zip(remain,v):
                        if y:hi=min(hi,x//y)
                    for q in range(hi,0,-1):
                        budget.tick();next_r=list(rr);next_a=list(aa)
                        for i,c in a:next_r[i]-=c*q
                        if next_a[j] is not None:next_a[j]-=q
                        tail=visit(tuple(next_r),tuple(next_a),tuple(x-y*q for x,y in zip(remain,v)),k-1,(j,a))
                        if tail is not None:return ((j,a,q),)+tail
            if (len(memo)+1)*(n+m+len(objs)+16)*48<4*1024**2:memo.add(state)
            return None
        solution=visit(R,A,goal,target,None)
        if solution is None:return {'status':'excluded','product_proof':False,**stats}
        dense=[]
        for j,a,q in solution:
            row=[0]*n
            for i,c in a:row[i]=c
            dense.append((j,tuple(row),q))
        return {'status':'feasible','plan':dense,'product_proof':False,**stats}
    except (Stop,AdmissionError,MemoryError,RecursionError,ArithmeticError,ValueError,TypeError,IndexError,KeyError) as exc:return {'status':'unknown','reason':type(exc).__name__,'product_proof':False,**stats}

def assess(cp,published,budget):
    """Support-first independent assessment. Later-prefix proofs must come
    from a trusted independent verifier; caller-supplied assertions are NOT
    accepted here. For non-first support, use decide with independently
    established conditional face in an external proof chain."""
    try:
        cp=snapshot(cp);budget.tick();rep=verify_plan(cp,published)
        if not rep['valid'] or cp['objectives'][0]!='distinct_patterns':return None
        v=rep['objective_values'];floor=lower(cp,budget)
        if floor is None:return None
        target=v['distinct_patterns']-1;result={'status':'excluded'} if floor>target else decide(cp,target,{},budget)
        return {'hash':cp['hash'],'lower':max(floor,v['distinct_patterns'] if result['status']=='excluded' else 0),'support_proven':result['status']=='excluded','decision':result,'product_proof':False}
    except (Stop,AdmissionError,MemoryError,ArithmeticError,ValueError,TypeError,KeyError,IndexError):return None


def assess_chain(cp,published,witnesses,budget):
    """Append an independently checked conditional support proof to the K
    additive chain. Never accept an unverified caller-asserted prefix."""
    from . import exact_k_evidence as evidence
    try:
        cp=snapshot(cp);budget.tick();obj=cp['objectives']
        if 'distinct_patterns' not in obj:return None
        report=evidence.assess(cp,published,witnesses,budget)
        if report is None:return None
        before=obj[:obj.index('distinct_patterns')];proven=report['proven_prefix'];v=report['values']
        if proven[:len(before)]!=before:return report
        floor=lower(cp,budget)
        if floor is None:return report
        k=v['distinct_patterns']-1
        result={'status':'excluded'} if floor>k else decide(cp,k,{o:v[o] for o in before},budget)
        report['support_decision']=result;report['support_lower']=max(floor,v['distinct_patterns'] if result['status']=='excluded' else 0)
        if result['status']=='excluded' and len(proven)==len(before):
            report['proven_prefix']=before+['distinct_patterns'];report['research_levels']=len(report['proven_prefix'])
        return report
    except (Stop,AdmissionError,MemoryError,ArithmeticError,ValueError,TypeError,IndexError,KeyError):return None
