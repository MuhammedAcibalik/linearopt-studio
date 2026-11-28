"""Independent exact bounded-price penalty certificate reader.

For every legal nonempty bar j, sum_i y_i a_i <= q*c_j + z_j,
where z_j=max(0, max_pattern_price-q*c_j). Unlimited offers require z_j=0.
Summing bars and using finite inventory gives q*objective >=
sum_i d_i*y_i - sum_j avail_j*z_j. No native or pricing-generator imports.
"""
from math import gcd

FORMAT = 'price-penalty/v1'
FIELDS = {'stock_count': None, 'material_cost': 'cost', 'total_stock_length': 'L'}
MAX_STATES = 30_000
MAX_WORK = 400_000


class ProofLimit(ValueError):
    pass


def check(cp, certificate, checkpoint=lambda: None):
    if (set(certificate) != {'format','canonical_hash','objective','scale','profits'}
            or certificate['format'] != FORMAT or certificate['canonical_hash'] != cp['hash']):
        raise ValueError('invalid_price_penalty_certificate')
    objective, scale, profits = certificate['objective'], certificate['scale'], certificate['profits']
    if (objective not in FIELDS or objective not in cp['objectives'] or type(scale) is not int
            or not 0 < scale < 2**128 or type(profits) is not list or len(profits)!=len(cp['parts'])
            or any(type(y) is not int or y.bit_length()>128 for y in profits)):
        raise ValueError('invalid_price_penalty_fields')
    work = 0
    total = sum(p['d']*y for p,y in zip(cp['parts'],profits))
    for s in cp['stocks']:
        checkpoint()
        if s['avail']==0:
            continue
        # Negative/zero profits cannot increase the maximum when the empty
        # choice is included. Removing them relaxes nonempty pricing safely.
        ps = [(p['w'],p['d'],y) for p,y in zip(cp['parts'],profits)
              if p['material']==s['material'] and p['w']<=s['C'] and y>0]
        upper = 0
        if ps:
            g = gcd(*(w for w,_,_ in ps))
            cap=s['C']//g
            maxp=cp['constraints'].get('max_pieces_per_pattern',cap)
            counted=maxp<cap//min(w//g for w,_,_ in ps)
            dp={(0,0):0}
            # Separate per-type recurrence, not binary bundle generator.
            for w,d,y in ps:
                w//=g
                nxt={}
                for (load,count),v in dp.items():
                    lim=min(d,(cap-load)//w,maxp-count if counted else d)
                    work+=lim+1
                    if work>MAX_WORK:
                        raise ProofLimit('price_penalty_work_limit')
                    for a in range(lim+1):
                        if a%256==0:
                            checkpoint()
                        state=(load+a*w,count+a if counted else 0)
                        val=v+a*y
                        if state not in nxt or val>nxt[state]:
                            nxt[state]=val
                        if len(nxt)>MAX_STATES:
                            raise ProofLimit('price_penalty_state_limit')
                dp=nxt
            upper=max(dp.values())
        c=1 if objective=='stock_count' else s[FIELDS[objective]]
        penalty=max(0,upper-scale*c)
        if s['avail'] is None:
            if penalty:
                raise ValueError('unbounded_offer_price_violation')
        else:
            total-=s['avail']*penalty
    checkpoint()
    return {objective:max(0,-(-total//scale))}
