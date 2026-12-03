"""Independent small-plan enumeration, no solver or generator dependencies."""
import random
from itertools import product
from collections import defaultdict
from optimization.residual_support import support_lower, support_count_lower, residual_lower


def test_independent_fixed_face_bounds():
    rng = random.Random(1703)
    checks = defaultdict(int)
    for case in range(360):
        n = rng.randint(1, 4)
        k,h,t = rng.randint(0,2), rng.randint(0,2), rng.randint(0,2)
        rmin = rng.randint(0,5)
        parts = [{"material":rng.choice("AB"),"l":rng.randint(1,6),"d":rng.randint(1,3)} for _ in range(n)]
        for p in parts:p["w"]=p["l"]+k
        stocks=[]
        for m in sorted({p['material'] for p in parts}):
            for _ in range(rng.randint(1,2)):
                C = rng.randint(max(p['w'] for p in parts if p['material']==m), 12)
                delta = h+t+k*(int(h>0)+int(t>0)-1)
                if C+delta<=0: C=1-delta
                stocks.append({'material':m,'C':C,'L':C+delta,'avail':rng.choice([None,0,1,2,4,6])})
        maxp=rng.randint(1,5)
        cp={'parts':parts,'stocks':stocks,'constraints':{'max_pieces_per_pattern':maxp},'rules':{'k':k,'h':h,'t':t,'rmin':rmin}}
        pats=[]
        for j,s in enumerate(stocks):
            if s['avail']==0:continue
            for a in product(*(range(p['d']+1) if p['material']==s['material'] else range(1) for p in parts)):
                if not 0<sum(a)<=maxp:continue
                slack=s['C']-sum(q*p['w'] for q,p in zip(a,parts))
                if slack<0:continue
                leftover=max(0,slack-k)
                reuse=leftover if rmin and leftover>=rmin else 0
                scrap=s['L']-sum(q*p['l'] for q,p in zip(a,parts))-reuse
                pats.append((j,a,s['L'],scrap,reuse))
        d=tuple(p['d'] for p in parts); quota=tuple(s['avail'] if s['avail'] is not None else sum(d) for s in stocks)
        faces={}; supports={}
        def visit(offset,rem,avail,bars,length,scrap,reuse,distinct):
            if not any(rem):
                checks['feasible_plans']+=1
                key=(bars,length)
                if key not in faces:faces[key]=(scrap,reuse)
                else:faces[key]=(min(faces[key][0],scrap),max(faces[key][1],reuse))
                supports[bars]=min(supports.get(bars,distinct),distinct)
                return
            for idx in range(offset,len(pats)):
                j,a,L,w,r=pats[idx]
                limit=min([avail[j]]+[rem[i]//q for i,q in enumerate(a) if q])
                for rep in range(1,limit+1):
                    caps=list(avail); caps[j]-=rep
                    visit(idx+1,tuple(x-rep*q for x,q in zip(rem,a)),tuple(caps),bars+rep,length+rep*L,scrap+rep*w,reuse+rep*r,distinct+1)
        visit(0,d,quota,0,0,0,0,0)
        if not supports:continue
        checks['feasible_instances']+=1
        assert support_lower(cp)<=min(supports.values()), (case,cp,supports)
        for b,m in supports.items():
            bound=support_count_lower(cp,b)
            assert bound<=m,(case,cp,b,bound,m)
            checks['support_faces']+=1
        for (b,L),(scrap,reuse) in faces.items():
            fixed={'stock_count':b,'total_stock_length':L}
            bound=residual_lower(cp,fixed,'scrap_length')
            assert bound<=scrap,(case,cp,fixed,bound,scrap)
            bound=residual_lower(cp,fixed,'reusable_remnant')
            assert bound<=-reuse,(case,cp,fixed,bound,reuse)
            checks['residual_bounds']+=2
    assert dict(checks) == {'feasible_plans': 8653, 'feasible_instances': 229, 'support_faces': 464, 'residual_bounds': 2102}
