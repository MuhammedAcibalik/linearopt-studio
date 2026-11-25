"""Offline process harness: separate peak RSS, hard timeout, local fault injection.
Not the production Worker or a security sandbox. Linux only.
"""
import argparse,json,os,resource,signal,subprocess,sys,tempfile,time
from pathlib import Path
from scripts import adversarial_lab as lab

def fixture(name):
 if name.startswith('proportional-'):
  from decimal import Decimal
  from optimization.canonical import canonicalize,ProblemIn
  n=int(name.split('-')[1]);m=1 if n<100 or n>=1000 else 4
  return canonicalize(ProblemIn(stocks=[dict(code=f'{a}-{b}',material=str(a),length_mm=L,quantity=None,unit_cost=c) for a in range(m) for b,L,c in [(0,6100 if n<1000 else 50000,2),(1,5650 if n<1000 else 40000,1)]],parts=[dict(code=f'P{x}',material=str(x%m),length_mm=(100+x if n<100 else Decimal(100+x)/10 if n<1000 else Decimal(x+1)/100),quantity=1000) for x in range(n)],rules={'kerf_mm':4,'head_trim_mm':10,'min_remnant_mm':200},objectives=['distinct_patterns','stock_count','material_cost','total_stock_length','scrap_length','reusable_remnant']))
 sys.path.insert(0,str(Path(__file__).resolve().parent))
 from scripts.profile_exact_resilient import fixture as original
 return original(name)

def worker(a):
 os.sched_setaffinity(0,{min(os.sched_getaffinity(0))});resource.setrlimit(resource.RLIMIT_AS,(768*1024**2,)*2);resource.setrlimit(resource.RLIMIT_FSIZE,(16*1024**2,)*2)
 if a.fault=='crash':os._exit(17)
 if a.fault in ('hang','cancel'):time.sleep(60)
 if a.fault=='memory':
  try:bytearray(900*1024**2)
  except MemoryError:print(json.dumps({'fault':'memory_error'}));return
  raise AssertionError('memory limit failed')
 cp=fixture(a.case);out=lab.evaluate(cp,a.budget,a.engine);out['canonical_hash']=cp['hash'];out['case']=a.case;out['pieces']=sum(p['d'] for p in cp['parts']);out['parts']=len(cp['parts']);out['cpu_affinity']=sorted(os.sched_getaffinity(0));out['limit_bytes']=resource.getrlimit(resource.RLIMIT_AS)[0]
 print(json.dumps(out,separators=(',',':')))

def run(name,engine,budget,fault='none'):
 env={**os.environ,'OPENBLAS_NUM_THREADS':'1','OMP_NUM_THREADS':'1','MKL_NUM_THREADS':'1','PYTHONPATH':str(Path(__file__).resolve().parents[1])};start=time.monotonic();classification='exited'
 with tempfile.TemporaryDirectory(prefix='lo-lab-') as tmp:
  with open(Path(tmp)/'out','w+b') as f,open(Path(tmp)/'err','w+b') as e:
   p=subprocess.Popen([sys.executable,str(Path(__file__).resolve()),'--worker','--case',name,'--engine',engine,'--budget',str(budget),'--fault',fault],stdout=f,stderr=e,env=env,start_new_session=True)
   try:
    if fault=='cancel':time.sleep(.2);classification='cancel_requested';os.killpg(p.pid,signal.SIGTERM);p.wait(timeout=.5)
    else:p.wait(timeout=1 if fault=='hang' else budget+5)
   except subprocess.TimeoutExpired:
    classification='hard_timeout' if fault!='cancel' else 'cancel_kill';os.killpg(p.pid,signal.SIGKILL);p.wait()
   finally:
    if p.poll() is None:os.killpg(p.pid,signal.SIGKILL);p.wait()
   f.seek(0);data=f.read(16*1024**2);e.seek(0);err=e.read(4096).decode(errors='replace')
  try:result=json.loads(data)
  except (ValueError,UnicodeError):result=None
  return dict(case=name,engine=engine,budget=budget,fault=fault,classification=classification,exit_code=p.returncode,process_wall_s=time.monotonic()-start,result=result,stderr=err)

def main():
 p=argparse.ArgumentParser();p.add_argument('--worker',action='store_true');p.add_argument('--case',default='proportional-40');p.add_argument('--engine',choices=('I','J'),default='J');p.add_argument('--budget',type=float,default=.5);p.add_argument('--fault',choices=('none','hang','cancel','crash','memory'),default='none');p.add_argument('--output',type=Path);a=p.parse_args()
 if a.worker:worker(a);return
 row=run(a.case,a.engine,a.budget,a.fault)
 if a.output:
  with a.output.open('x') as f:json.dump(row,f)
 else:print(json.dumps(row))
if __name__=='__main__':main()
