"""Fresh-process benchmark of sparse full-fill inference vs 015B and 015C wide."""
import argparse, json, os, resource, subprocess, sys, time
from pathlib import Path
base=Path(__file__).resolve().parents[1];sys.path[:0]=[str(base),str(base/'tests')]
from test_exact_fill_core import modular_fixture
from optimization import exact_structural,exact_wide,exact_intelligence,exact_wide_evidence,physical,verifier
from optimization.canonical import objective_key


def measure(groups,variant,budget,cpu):
 os.sched_setaffinity(0,{cpu});resource.setrlimit(resource.RLIMIT_AS,(768*1024**2,768*1024**2))
 cp=modular_fixture(groups,seed=39177+groups,kerf=4,head=10,tail=12)
 f={'previous':exact_structural.solve_with_fallback,'wide':exact_wide.solve,'intelligence':exact_intelligence.solve}[variant]
 t=time.monotonic();c=time.process_time();r=f(cp,budget);wall=time.monotonic()-t;cpu_s=time.process_time()-c;rss=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024
 key=valid=proof=None
 if 'plan' in r:
  pub={'units':'0.01mm','patterns':[{'stock':cp['stocks'][j]['code'],'segments':physical.layout(cp,j,a),'repetitions':q} for j,a,q in r['plan']]}
  v=verifier.verify_plan(cp,pub);valid=v['valid'];assert valid,v['errors'];key=objective_key(cp['objectives'],v['objective_values'])
  proof=exact_wide_evidence.check(cp,exact_wide_evidence.propose(cp,time.monotonic()+.25),pub)
 return {'groups':groups,'parts':len(cp['parts']),'pieces':sum(p['d'] for p in cp['parts']),'canonical_hash':cp['hash'],'variant':variant,'budget_s':budget,'key':key,'verified':valid,'proof':proof,'wall_s':wall,'cpu_s':cpu_s,'rss_mib':rss,'python':sys.version.split()[0],'cpu':cpu,'as_limit':768*1024**2,'diagnostics':{k:v for k,v in r.items() if k!='plan'}}


def main():
 p=argparse.ArgumentParser();p.add_argument('--groups',type=int,required=True);p.add_argument('--budget',type=float,default=5);p.add_argument('--repeat',type=int,default=2);p.add_argument('--child',choices=['previous','wide','intelligence']);p.add_argument('--output',type=Path);p.add_argument('--cpu',type=int,default=min(os.sched_getaffinity(0)));a=p.parse_args()
 if a.child:print(json.dumps(measure(a.groups,a.child,a.budget,a.cpu)));return
 with a.output.open('x') as f:
  for rep in range(a.repeat):
   vs=['previous','wide','intelligence']
   for v in vs if rep%2==0 else reversed(vs):
    cmd=[sys.executable,__file__,'--groups',str(a.groups),'--budget',str(a.budget),'--cpu',str(a.cpu),'--child',v]
    try:r=json.loads(subprocess.run(cmd,capture_output=True,text=True,check=True,timeout=a.budget+15).stdout)
    except (subprocess.CalledProcessError,subprocess.TimeoutExpired,ValueError) as ex:r={'groups':a.groups,'variant':v,'error':str(ex),'stderr':getattr(ex,'stderr',None)}
    r['repeat']=rep+1;f.write(json.dumps(r)+'\n');f.flush();print(a.groups,rep+1,v,r.get('key'),r.get('proof'),round(r.get('wall_s',0),4),flush=True)
if __name__=='__main__':main()
