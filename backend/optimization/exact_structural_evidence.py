"""Independent research-only lower bound for single-stock threshold pairing.

Does not import the structural solver or its pattern generation, and does not
issue product certificate authority. Input is the independently checked
published physical plan, not the solver's private search state.
"""
from collections import Counter
from .canonical import problem_hash
from .verifier import verify_plan


def check(cp,published):
    """Recompute a componentwise minimum bar count via a Hall-deficit bound.

    A heavy item (> half capacity) requires its own bar. Light items are
    mutually pairable. For any prefix of heavy items ordered by decreasing
    width, at most the compatible light demand can join them. The maximum
    deficit is a lower bound on unmatched heavy items. No reliance on the
    greedy solver or on its claimed objective value.
    """
    fail=lambda why:{'checked':False,'reason':why,'product_proof_levels':0}
    try:
        if cp['hash']!=problem_hash(cp):return fail('canonical_hash')
        obj=cp['objectives']; rules=cp['rules']; k=rules['k'];h=rules['h'];t=rules['t'];rmin=rules['rmin']
        if not obj or len(set(obj))!=len(obj) or not set(obj)<={'stock_count','material_cost','total_stock_length','scrap_length','reusable_remnant'}:
            return fail('unsupported_objectives')
        if set(cp['constraints'])-{'max_pieces_per_pattern'} or rmin and set(obj)&{'scrap_length','reusable_remnant'}:
            return fail('unsupported_rules_or_objectives')
        if any(type(v) is not int or v<0 for v in (k,h,t,rmin)):return fail('invalid_rule')
        m=cp['constraints'].get('max_pieces_per_pattern',10**18)
        if type(m) is not int or m<1:return fail('invalid_constraint')
        materials=sorted({p['material'] for p in cp['parts']}); bounds={};details=[]
        for material in materials:
            pp=[p for p in cp['parts'] if p['material']==material]
            ss=[s for s in cp['stocks'] if s['material']==material and s['avail']!=0]
            if len(ss)!=1:return fail('multiple_active_stocks')
            stock=ss[0]; L=stock['L'];W=L-(h+k if h else 0)-(t+k if t else 0);C=W+k
            if any(type(v) is not int for v in (L,stock['W'],stock['C'],stock['cost'])) or W<=0 or (W,C)!=(stock['W'],stock['C']) or stock['cost']<0:
                return fail('invalid_stock')
            if stock['avail'] is not None and (type(stock['avail']) is not int or stock['avail']<0):return fail('invalid_supply')
            hist=Counter()
            for p in pp:
                if any(type(v) is not int for v in (p['l'],p['w'],p['d'])) or p['d']<1 or p['l']<1 or p['w']!=p['l']+k or p['w']>C:return fail('invalid_part')
                hist[p['w']]+=p['d']
            total=sum(hist.values()); deficit=0
            if m==1 or 2*min(hist)>C:
                b=total;method='singletons'
            elif len(hist)==1:
                w=next(iter(hist));cap=min(m,C//w);b=(total+cap-1)//cap;method='uniform-width'
            elif m<=2 or 3*min(hist)>C:
                heavy={w:q for w,q in hist.items() if 2*w>C};light={w:q for w,q in hist.items() if 2*w<=C}
                H=sum(heavy.values());Q=sum(light.values());prefix=0
                for w in sorted(heavy,reverse=True):
                    prefix+=heavy[w];available=sum(q for v,q in light.items() if v<=C-w)
                    deficit=max(deficit,prefix-available)
                # At most H-deficit light pieces can share heavy bars.
                rest=max(0,Q-H+deficit);b=H+(rest+1)//2;method='hall-deficit'
            else:return fail('not_structural_domain')
            if stock['avail'] is not None and b>stock['avail']:return fail('necessary_stock_shortage')
            bounds[stock['code']]=b;details.append({'material':material,'stock':stock['code'],'minimum_bars':b,'method':method,'heavy_deficit':deficit})
        report=verify_plan(cp,published)
        if not report['valid']:return fail('physical_plan_invalid')
        used=Counter()
        for row in published['patterns']:used[row['stock']]+=row['repetitions']
        if used!=Counter(bounds):return fail('bound_not_reached')
        # Fixed stock per material, count minimum makes each requested
        # supported metric minimal independently (remnant is zero if enabled
        # in this checker). Exact demand length is constant.
        return {'checked':True,'format':'structural-research/v1','canonical_hash':cp['hash'],
                'minimum_bars':sum(bounds.values()),'components':details,
                'objectives_checked':list(obj),'product_proof_levels':0}
    except (KeyError,TypeError,ValueError,ZeroDivisionError):return fail('malformed_input')
