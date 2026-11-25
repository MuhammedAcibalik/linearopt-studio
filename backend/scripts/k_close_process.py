"""Local child/IPC contract rehearsal; NOT the production Hub or Worker.
Linux process-group kill and resource limits; exact product geometry verifier
is run by the parent after reading a bounded result file.
"""
import argparse,json,os,resource,signal,subprocess,sys,tempfile,time
from pathlib import Path
from scripts.profile_exact_k_final import fixture
from scripts.adversarial_lab import check_plan
from optimization import exact_k_hub_adapter as adapter

LIMIT=96*1024**2

def child(a):
    os.sched_setaffinity(0,{min(os.sched_getaffinity(0))});resource.setrlimit(resource.RLIMIT_AS,(768*1024**2,)*2);resource.setrlimit(resource.RLIMIT_FSIZE,(LIMIT,)*2)
    if a.fault=='crash':os._exit(17)
    if a.fault in ('timeout','cancel'):time.sleep(60)
    if a.fault=='memory':
        try:bytearray(900*1024**2)
        except MemoryError:print(json.dumps({'fault':'memory_error'}));return
        raise RuntimeError('unexpected memory allocation')
    cp=fixture(a.case);out=adapter.solve(cp,a.budget);out['canonical_hash']=cp['hash'];out['rlimit_as']=resource.getrlimit(resource.RLIMIT_AS)[0]
    if a.fault=='invalid' and out.get('plan'):
        j,c,q=out['plan'][0];out['plan'][0]=(j,c,q+1)
    print(json.dumps(out,separators=(',',':'),allow_nan=False))

def run(name,budget,fault):
    cp=fixture(name);env={**os.environ,'OPENBLAS_NUM_THREADS':'1','OMP_NUM_THREADS':'1','MKL_NUM_THREADS':'1','PYTHONPATH':str(Path(__file__).resolve().parents[1])};started=time.monotonic();classification='exit'
    with tempfile.TemporaryDirectory(prefix='lo-k-close-') as tmp:
        with (Path(tmp)/'out').open('w+b') as f,(Path(tmp)/'err').open('w+b') as err:
            p=subprocess.Popen([sys.executable,str(Path(__file__).resolve()),'--child','--case',name,'--budget',str(budget),'--fault',fault],stdout=f,stderr=err,env=env,start_new_session=True)
            try:
                if fault=='cancel':time.sleep(.1);classification='cancelled';os.killpg(p.pid,signal.SIGTERM);p.wait(timeout=.5)
                else:p.wait(timeout=.5 if fault=='timeout' else budget+3)
            except subprocess.TimeoutExpired:
                classification='hard_timeout' if fault!='cancel' else 'cancel_kill';os.killpg(p.pid,signal.SIGKILL);p.wait()
            finally:
                if p.poll() is None:os.killpg(p.pid,signal.SIGKILL);p.wait()
            f.seek(0);data=f.read(LIMIT+1);err.seek(0);stderr=err.read(4096).decode(errors='replace')
        obj=None;key=None
        if len(data)<=LIMIT:
            try:obj=json.loads(data)
            except (ValueError,UnicodeError):pass
        if type(obj) is dict and obj.get('plan') is not None:
            try:
                levels=obj.get('levels_proven')
                if obj.get('canonical_hash')!=cp['hash'] or type(levels) is not int or levels!=0 or not adapter.hub_admitted(cp,obj['plan']):
                    raise ValueError('invalid_child_envelope')
                key,_=check_plan(cp,obj['plan']);classification='verified_plan'
            except (AssertionError,ValueError,TypeError,KeyError,IndexError,ArithmeticError,MemoryError):classification='rejected_plan'
        elif type(obj) is dict and obj.get('fault')=='memory_error':classification='memory_error'
        return {'case':name,'budget':budget,'fault':fault,'classification':classification,'exit_code':p.returncode,'wall_s':time.monotonic()-started,'key':key,'stderr':stderr,'reply_bytes':len(data)}
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--child',action='store_true');p.add_argument('--case',default='master-40');p.add_argument('--budget',type=float,default=2);p.add_argument('--fault',choices=['none','crash','timeout','cancel','memory','invalid'],default='none');p.add_argument('--output',type=Path);a=p.parse_args()
    if a.child:child(a)
    else:
        r=run(a.case,a.budget,a.fault);s=json.dumps(r);print(s)
        if a.output:a.output.write_text(s)
