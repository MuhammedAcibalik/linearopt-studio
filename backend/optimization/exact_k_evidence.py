"""Independent K research dual replay; does not import master/pricing code."""
from collections import deque,defaultdict
from bisect import bisect_left
from itertools import accumulate
from fractions import Fraction
from math import gcd
from .exact_runtime import snapshot,AdmissionError
from .exact_k_budget import Budget,Stop
from .verifier import verify_plan
from .exact_adaptive_evidence import bounds as capacity_bounds

KINDS=('stock_count','material_cost','total_stock_length')

def replay(cp,w,budget):
    """Check a signed dual against a superset of legal patterns. An exact
    bounded knapsack via residue monotone queues checks the capacity-only
    relaxation. A fractional upper bound may avoid DP. Cardinality-relaxed
    replay can abstain on a valid cardinality-sensitive witness, never accept
    an invalid one. Fixed-count witnesses are conditional only."""
    try:
        cp=snapshot(cp);budget.tick();n=len(cp['parts']);m=len(cp['stocks'])
        if type(w) is not dict or w.keys()!={'format','hash','kind','fixed_count','scale','part_duals','stock_duals','count_dual'} or w['format']!='k-rational-dual/v1' or w['hash']!=cp['hash'] or w['kind'] not in KINDS:return None
        s=w['scale'];y=w['part_duals'];z=w['stock_duals'];eta=w['count_dual'];K=w['fixed_count']
        if type(y) is not list or len(y)!=n or type(z) is not list or len(z)!=m:return None
        if any(type(v) is not int or v.bit_length()>2048 for v in [s,*y,*z,eta]) or s<=0:return None
        if K is None:
            if eta:return None
        elif type(K) is not int or not 0<=K<=sum(p['d'] for p in cp['parts']) or w['kind'] not in ('material_cost','total_stock_length') or cp['objectives'][:2]!=['stock_count',w['kind']]:return None
        if any(v>0 or (st['avail'] in (None,0) and v) for v,st in zip(z,cp['stocks'])):return None
        units=[]
        for j,st in enumerate(cp['stocks']):
            budget.tick()
            if st['avail']==0:continue
            c=1 if w['kind']=='stock_count' else st['cost' if w['kind']=='material_cost' else 'L'];units.append(c)
            limit=c*s-z[j]-eta;r=cp['rules'];C=st['L']-r['h']-r['t']-r['k']*(bool(r['h'])+bool(r['t']))+r['k']
            rows=[(p['l']+r['k'],p['d'],v) for p,v in zip(cp['parts'],y) if p['material']==st['material'] and p['l']+r['k']<=C]
            if not rows:continue
            positive=[(a,d,v) for a,d,v in rows if v>0]
            if not positive:
                if max(v for _,_,v in rows)>limit:return None
                continue
            if limit<0:return None
            # Independent cardinality relaxation: every pattern has at most
            # min(maxp, capacity/min_width) positive items. Exact greedy top
            # profits under that count is a safe upper bound, even for signed
            # duals. This avoids expensive capacity DP for singleton faces.
            slots=min(cp['constraints'].get('max_pieces_per_pattern',sum(d for _,d,_ in positive)),C//min(a for a,_,_ in positive))
            room=slots;card_upper=0
            for a,d,v in sorted(positive,key=lambda t:t[2],reverse=True):
                q=min(d,room);card_upper+=q*v;room-=q
                if not room:break
            if card_upper<=limit:continue
            free=C;upper=Fraction(0)
            for a,d,v in sorted(positive,key=lambda t:Fraction(t[2],t[0]),reverse=True):
                q=min(d,Fraction(free,a));upper+=q*v;free-=q*a
                if free<=0:break
            if upper<=limit:continue
            # Independent O(types*capacity) bounded-knapsack monotone queues.
            g=gcd(*(a for a,_,_ in positive));C//=g
            # Two DP rows and a monotone queue can coexist. Bound the integer
            # payload by the sum of demand times profit, plus signed work terms.
            bits=max(d.bit_length()+v.bit_length() for _,d,v in positive)+len(positive).bit_length()+C.bit_length()+1
            int_bytes=32+8*((bits+29)//30)
            if (C+1)*(3*int_bytes+144)>16*1024**2:return None
            budget.tick((C+1)*len(positive));dp=[0]*(C+1)
            for a,d,v in positive:
                a//=g;new=[0]*(C+1)
                for residue in range(min(a,C+1)):
                    budget.tick();q=deque()
                    for k,x in enumerate(range(residue,C+1,a)):
                        if k&1023==0:budget.tick()
                        val=dp[x]-k*v
                        while q and q[-1][1]<=val:q.pop()
                        q.append((k,val))
                        while q[0][0]<k-d:q.popleft()
                        new[x]=q[0][1]+k*v
                dp=new
            if dp[C]>limit:return None
        numer=sum(v*p['d'] for v,p in zip(y,cp['parts']))+sum(v*st['avail'] for v,st in zip(z,cp['stocks']) if st['avail'] is not None)+(eta*K if K is not None else 0)
        lattice=max(1,gcd(*units));return {'bound':-(-numer//(s*lattice))*lattice,'kind':w['kind'],'fixed_count':K,'conditional':K is not None,'rational':str(Fraction(numer,s)),'product_proof':False}
    except (Stop,AdmissionError,MemoryError,ArithmeticError,TypeError,ValueError,KeyError,IndexError):return None


def support_floor(cp):
    """Every distinct type must occur in at least one pattern. For every
    suffix of types sorted by width, even the longest available stock cannot
    cover more distinct types than the sum of its shortest suffix widths.
    Sum independent material lower bounds. Demand magnitudes are not needed."""
    groups=defaultdict(list);C=defaultdict(int)
    for p in cp['parts']:groups[p['material']].append(p['w'])
    for s in cp['stocks']:
        if s['avail']!=0:C[s['material']]=max(C[s['material']],s['C'])
    total=0
    for mat,ws in groups.items():
        ws.sort(reverse=True);cap=C[mat];floor=1;prefix=[0,*accumulate(ws)]
        for n in range(1,len(ws)+1):
            # prefix[n]-prefix[k] <= cap, k minimal. Widths are positive.
            k=bisect_left(prefix,prefix[n]-cap,0,n+1)
            count=min(n-k,cp['constraints'].get('max_pieces_per_pattern',n))
            if not count:return None
            floor=max(floor,(n+count-1)//count)
        total+=floor
    return total


def assess(cp,published,witnesses,budget):
    """Independent geometry then consecutive prefix only. No product grant.
    Stock/length lattice bound, optional exact duals, conditional scrap/remnant
    when length and count fixed and slack cannot be reusable, support floor."""
    try:
        if type(witnesses) not in (tuple,list) or len(witnesses)>16:return None
        cp=snapshot(cp);budget.tick();report=verify_plan(cp,published)
        if not report['valid']:return None
        v=report['objective_values'];b=capacity_bounds(cp) if cp['parts'] else None;floor={};conditional={};checked=[]
        if b:floor['stock_count']=b['count_lower']
        for w in witnesses:
            r=replay(cp,w,budget)
            if r is None:continue
            checked.append(r);d=floor if not r['conditional'] else conditional;k=r['kind'] if not r['conditional'] else (r['kind'],r['fixed_count']);d[k]=max(d.get(k,0),r['bound'])
        budget.tick();sf=support_floor(cp)
        if sf is not None:floor['distinct_patterns']=sf
        if not cp['parts']:floor={k:0 for k in v}
        proven=[]
        for o in cp['objectives']:
            bound=floor.get(o)
            if 'stock_count' in proven:
                if o=='total_stock_length' and b and v['stock_count']==b['count_lower']:bound=max(bound or 0,b['conditional_length_lower'])
                if (o,v['stock_count']) in conditional:bound=max(bound or 0,conditional[o,v['stock_count']])
            if o in ('scrap_length','reusable_remnant') and {'stock_count','total_stock_length'}<=set(proven) and b:
                slack=v['total_stock_length']-b['shift']*v['stock_count']-b['padded_demand'];r=cp['rules']['rmin']
                if not r or slack<r:bound=0 if o=='reusable_remnant' else v['total_stock_length']-sum(p['l']*p['d'] for p in cp['parts'])
            if bound is None or bound!=v[o]:break
            proven.append(o)
        return {'hash':cp['hash'],'proven_prefix':proven,'research_levels':len(proven),'product_proof':False,'values':v,'independent_bounds':floor,'replayed_duals':checked}
    except (Stop,AdmissionError,MemoryError,ArithmeticError,TypeError,ValueError,KeyError,IndexError):return None
