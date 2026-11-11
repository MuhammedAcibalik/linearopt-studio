"""Independent stdlib-only scheduler witness for synthetic Development tests.

Numeric timings/cgroup counters only. This witness never changes HTTP failures,
deadlines, resource policy or certification. No credentials are inherited.
"""
import argparse
from collections import deque
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time


def cpu_counters():
    root=Path('/sys/fs/cgroup')
    try:
        member=next(x[3:] for x in Path('/proc/self/cgroup').read_text().splitlines() if x.startswith('0::'))
        candidate=root/member.lstrip('/')
        if (candidate/'cpu.stat').exists():root=candidate
        values={k:int(v) for k,v in (line.split() for line in (root/'cpu.stat').read_text().splitlines())}
        return {k:values.get(k) for k in ('usage_usec','nr_throttled','throttled_usec')}
    except (OSError,ValueError,StopIteration):return {}


def write(path,value):
    temporary=path.with_name(path.name+'.next')
    fd=os.open(temporary,os.O_WRONLY|os.O_CREAT|os.O_TRUNC|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'w') as out:json.dump(value,out)
    os.replace(temporary,path)


def witness(path):
    stopped=False
    def stop(*_):
        nonlocal stopped
        stopped=True
    signal.signal(signal.SIGTERM,stop);signal.signal(signal.SIGINT,stop)
    interval=.05;previous=time.monotonic();previous_cpu=cpu_counters()
    samples=0;maximum=0;events=deque(maxlen=64);last_write=0;write_seconds=0
    value={}
    while not stopped:
        expected=previous+interval
        time.sleep(max(0,expected-time.monotonic()))
        now=time.monotonic();current=cpu_counters();delay=max(0,now-expected)
        samples+=1;maximum=max(maximum,delay)
        if delay>.25:
            events.append({'start_monotonic_seconds':round(previous,6),'end_monotonic_seconds':round(now,6),
                'wakeup_delay_seconds':round(delay,6),'previous_write_seconds':round(write_seconds,6),
                'cgroup_delta':{k:current[k]-previous_cpu[k] for k in current
                    if current[k] is not None and previous_cpu.get(k) is not None}})
        previous=now;previous_cpu=current
        value={'samples':samples,'max_wakeup_delay_seconds':round(maximum,6),
               'last_monotonic_seconds':round(now,6),'cgroup':current,'recent_delays':list(events),
               'observation_only':True,'interval_seconds':interval}
        if now-last_write>=1 or stopped:
            tick=time.monotonic();write(path,value);write_seconds=time.monotonic()-tick;last_write=now
    write(path,value)


class SchedulerCanary:
    def __init__(self,path):
        self.path=Path(path);self.last={}
        if not self.path.is_absolute() or Path(__file__).resolve().parent.parent in self.path.resolve().parents:
            raise ValueError('private_external_diagnostic_path_required')
        if self.path.parent.stat().st_uid!=os.geteuid():raise ValueError('diagnostic_directory_not_owned')
        fd=os.open(self.path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600);os.close(fd)
        self.process=subprocess.Popen([sys.executable,str(Path(__file__).resolve()),'--child','--output',str(self.path)],
            env={'PATH':os.environ.get('PATH',''),'PYTHONDONTWRITEBYTECODE':'1'},
            stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        deadline=time.monotonic()+5
        while time.monotonic()<deadline:
            if self.snapshot().get('samples',0)>0:return
            if self.process.poll() is not None:break
            time.sleep(.01)
        self.close();raise RuntimeError('scheduler_witness_not_ready')

    def snapshot(self):
        try:self.last=json.loads(self.path.read_text())
        except (OSError,ValueError):pass
        return self.last or {'unavailable':True}

    def close(self):
        if self.process.poll() is None:self.process.terminate()
        try:self.process.wait(timeout=3)
        except subprocess.TimeoutExpired:self.process.kill();self.process.wait(timeout=3)
        self.snapshot()
        return self.process.returncode


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--child',action='store_true',required=True)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args();witness(args.output)
