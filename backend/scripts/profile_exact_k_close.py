"""Paired benchmark runner. Frozen J vs candidate K in separate source trees.
Source fingerprints recorded from the tree actually imported, no shared
baseline optimization and no reuse of prior measurement records.
"""
import argparse,concurrent.futures,hashlib,json,os,subprocess,sys
from pathlib import Path

def fingerprint(root):
    return {p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted((root/'optimization').glob('*.py'))}

LANES=[['master-40','master-80','protect-40-short','protect-4-long','proportional-400'],['protect-400-short','protect-huge-short','cost400','cost2000'],['stocks200cost','longtail-400','longtail-1000','shortage']]


def repeats(case, requested):
    return requested or (2 if case in ('cost400','protect-40-short','master-40') else 1)


def expected_pairs(cases=None, repeat=0):
    return {f'{case}_{i}':case for case in (cases or [case for lane in LANES for case in lane])
            for i in range(1,1+repeats(case,repeat))}


def main():
    a=argparse.ArgumentParser();a.add_argument('--frozen',type=Path,required=True);a.add_argument('--candidate',type=Path,required=True);a.add_argument('--output',type=Path,required=True);a.add_argument('--serial',action='store_true');a.add_argument('--case',action='append');a.add_argument('--repeat',type=int,default=0);a.add_argument('--budget',type=float,default=5);a=a.parse_args()
    roots={'J':a.frozen.resolve(),'K':a.candidate.resolve()};out=a.output.resolve();out.mkdir(parents=True);cpus=sorted(os.sched_getaffinity(0));fps={e:fingerprint(r) for e,r in roots.items()};(out/'fingerprints.json').write_text(json.dumps(fps,indent=2))
    lanes=LANES if not a.case else [a.case]
    if a.serial:lanes=[[x for l in lanes for x in l]]
    (out/'expected_pairs.json').write_text(json.dumps(list(expected_pairs(a.case,a.repeat))))
    def lane(i,cases):
        for c in cases:
            for rep in range(1,1+repeats(c,a.repeat)):
                for eng in ('J','K') if rep%2 else ('K','J'):
                    r=roots[eng];env={**os.environ,'PYTHONPATH':str(r)+':'+str(r/'scripts'),'OPENBLAS_NUM_THREADS':'1','OMP_NUM_THREADS':'1','MKL_NUM_THREADS':'1'}
                    f=out/f'{c}_{rep}_{eng}.json'
                    subprocess.run([sys.executable,str(r/'scripts/profile_exact_k_final.py'),'--case',c,'--engine',eng,'--budget',str(a.budget),'--cpu',str(cpus[i]),'--output',str(f)],cwd=r,env=env,check=True)
                    if json.loads(f.read_text())['source_sha256']!=fps[eng]:
                        raise RuntimeError('source changed during run')
    with concurrent.futures.ThreadPoolExecutor(max_workers=len(lanes)) as ex:
        for f in [ex.submit(lane,i+1 if len(cpus)>len(lanes) else i,l) for i,l in enumerate(lanes)]:f.result()
if __name__=='__main__':main()
