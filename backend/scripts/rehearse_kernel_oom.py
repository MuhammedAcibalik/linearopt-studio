"""Credential-free kernel primitive rehearsal, not app cgroup-delegation proof.

Normal unprivileged Docker containers, independent 128-MiB memory boundaries,
no network, no capabilities, no writable host cgroups and no security bypass.
"""
import argparse
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time
from uuid import uuid4

IMAGE = "python@sha256:18d373e126e39c29c6d38e71e2f19ca66636568318fc95c7849c462b7f9d3d64"


def inside():
    group=Path('/sys/fs/cgroup')
    membership=Path('/proc/self/cgroup').read_text().splitlines()
    leaf=next((s[3:] for s in membership if s.startswith('0::')),None)
    if leaf and (group/leaf.lstrip('/')/'memory.max').is_file():
        group=group/leaf.lstrip('/')
    actual=int((group/'memory.max').read_text())
    if actual!=128*1024**2:
        print(json.dumps({'status':'UNVERIFIED','code':'requested_kernel_boundary_not_visible',
            'observed_limit_bytes':actual,'expected_limit_bytes':128*1024**2,
            'allocation_started':False,'kernel':os.uname().release}))
        raise SystemExit(2)
    def events():return {k:int(v) for k,v in (s.split() for s in (group/'memory.events').read_text().splitlines())}
    before=events()
    baseline=set((group/'cgroup.procs').read_text().split())
    child=subprocess.Popen([sys.executable,'-c',
        'import os,time; os.fork(); blocks=[]\nwhile True:\n blocks.append(bytearray(8*1024*1024));time.sleep(.02)'],
        start_new_session=True,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    deadline=time.monotonic()+15
    try:
        while time.monotonic()<deadline and events().get('oom_kill',0)<=before.get('oom_kill',0):time.sleep(.02)
        after=events()
    finally:
        try:os.killpg(child.pid,signal.SIGKILL)
        except ProcessLookupError:pass
        child.wait(timeout=5)
    deadline=time.monotonic()+3
    while time.monotonic()<deadline:
        live=set((group/'cgroup.procs').read_text().split())-baseline
        if not live:break
        time.sleep(.02)
    result={'kernel_oom_kills':after.get('oom_kill',0)-before.get('oom_kill',0),
        'hard_limit_bytes':int((group/'memory.max').read_text()),'peak_bytes':int((group/'memory.peak').read_text()),
        'remaining_descendants':len(live),'kernel':os.uname().release,
        'boundary':'Docker cgroup v2; app delegation remains separately unverified'}
    print(json.dumps(result,sort_keys=True),file=sys.stderr)
    assert result['kernel_oom_kills']>=1 and result['remaining_descendants']==0
    assert result['hard_limit_bytes']==128*1024**2
    print(json.dumps(result,sort_keys=True))


def host(output):
    env={k:v for k,v in os.environ.items() if k not in {'DOCKER_HOST','DOCKER_CONTEXT','DOCKER_TLS','DOCKER_TLS_VERIFY','DOCKER_CERT_PATH'}}
    docker=['docker','--host=unix:///var/run/docker.sock']
    def run(args,**kwargs):
        result=subprocess.run(docker+args,env=env,capture_output=True,text=True,**kwargs)
        if result.returncode:
            # This executable has no secrets, network or customer inputs.
            print(result.stderr[-3000:],file=sys.stderr)
            try:output.write_text(json.dumps(json.loads(result.stdout),indent=2)+'\n')
            except (ValueError,OSError):pass
            raise RuntimeError('synthetic_kernel_probe_failed')
        return result
    prefix='linearopt-oom-'+uuid4().hex
    common=['--init','--read-only','--cap-drop=ALL','--security-opt=no-new-privileges',
        '--user=1000:1000','--memory=128m','--memory-swap=128m','--cpus=1','--pids-limit=32','--network=none']
    try:
        run(['run','--detach','--name',prefix+'-control',*common,IMAGE,'python','-c','import time;time.sleep(60)'],timeout=30)
        script=str(Path(__file__).resolve())
        result=run(['run','--name',prefix+'-probe',*common,'--mount','type=bind,src='+script+',dst=/probe.py,readonly',
            IMAGE,'python','/probe.py','--inside'],timeout=35)
        evidence=json.loads(result.stdout)
        control=json.loads(run(['inspect','--format','{{json .State}}',prefix+'-control']).stdout)
        assert control['Running'] and not control['OOMKilled']
        evidence.update(status='PASS',unrelated_container_healthy=True,privileged=False,capabilities='none')
        output.write_text(json.dumps(evidence,indent=2)+'\n')
        print(json.dumps(evidence,sort_keys=True))
    finally:
        for name in (prefix+'-probe',prefix+'-control'):
            subprocess.run(docker+['rm','--force',name],env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--inside',action='store_true')
    p.add_argument('--output',type=Path)
    args=p.parse_args()
    if args.inside:inside()
    elif args.output:host(args.output)
    else:p.error('--output is required on the host')
