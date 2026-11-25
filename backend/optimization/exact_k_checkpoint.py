"""Verified incumbent checkpoint, NOT a resumable simplex/DFS state.
No filesystem or network side effects. Caller owns private atomic storage.
Hash is integrity only; every restored candidate is checked physically again.
"""
import hashlib,json,time
from . import exact_runtime as rt,exact_plan_guard as guard

MAX_BYTES=32*1024**2

def _encode(value):
    out=bytearray()
    for chunk in json.JSONEncoder(separators=(',',':'),ensure_ascii=True,allow_nan=False).iterencode(value):
        if len(out)+len(chunk)>MAX_BYTES:raise ValueError('checkpoint_size_limit')
        out.extend(chunk.encode('ascii'))
    return bytes(out)

def save(cp,plan,deadline):
    local=rt.snapshot(cp);checked=guard.check(local,plan,deadline,publication=True)
    if checked is None:raise ValueError('invalid_checkpoint_plan')
    body={'format':'k-incumbent/v1','hash':local['hash'],'plan':checked.plan}
    encoded=_encode(body);digest=hashlib.sha256(encoded).hexdigest()
    if len(encoded)+65>MAX_BYTES or time.monotonic()>=deadline:raise ValueError('checkpoint_resource_stop')
    return digest.encode('ascii')+b'\n'+encoded

def restore(cp,data,deadline):
    try:
        if type(data) is not bytes or len(data)>MAX_BYTES or len(data)<66 or data[64:65]!=b'\n':return None
        if hashlib.sha256(data[65:]).hexdigest().encode('ascii')!=data[:64]:return None
        local=rt.snapshot(cp)
        obj=json.loads(data[65:]);
        if type(obj) is not dict or set(obj)!={'format','hash','plan'} or obj['format']!='k-incumbent/v1' or obj['hash']!=local['hash']:return None
        return guard.check(local,obj['plan'],deadline,publication=True)
    except (rt.AdmissionError,guard.PlanStop,MemoryError,ValueError,TypeError,KeyError,IndexError,RecursionError,ArithmeticError):return None
