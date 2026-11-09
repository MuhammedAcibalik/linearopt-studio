"""Actual Worker with observational hooks and explicit isolated fault children."""
import asyncio
from functools import partial
import os
from pathlib import Path
import signal
import sys

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import containment
from execution_process import Execution
from worker import Worker
from worker_resources import marked_processes
from pymongo import MongoClient

attached=set()
original_attach=containment.Domain.attach


def observe_attach(domain,pid):
    original_attach(domain,pid)
    # This hook returns before Execution writes G to the bootstrap pipe.
    maps=Path(f'/proc/{pid}/maps').read_text()
    assert 'highspy' not in maps and '/ortools/' not in maps
    attached.add(domain.name)


class ObservedExecution(Execution):
    def __init__(self,claim,**kwargs):
        action=claim.get('inject_failures',{}).get('staging_action')
        if action:kwargs['child_module']='scripts.staging_fault_child'
        super().__init__(claim,**kwargs)
        self.descendants_verified=0

    def sample(self):
        rss=super().sample()
        expected='0::/'+str(self.domain.path.relative_to(Path('/sys/fs/cgroup').resolve()))
        for process in marked_processes(self.execution_id):
            try:membership=Path(f"/proc/{process['pid']}/cgroup").read_text().strip()
            except FileNotFoundError:continue
            assert membership==expected
            if process['pid']!=self.process.pid:self.descendants_verified+=1
        return rss

    def stop(self):
        result=super().stop()
        result.update(gate_attachment_verified=self.domain.name in attached,
                      descendant_membership_samples=self.descendants_verified)
        return result


async def main():
    uri,name=sys.argv[1:]
    assert uri=='mongodb://127.0.0.1:27018' and name.startswith('linearopt_authz_test_staging_')
    assert containment.required() and os.geteuid()!=0
    containment.Domain.attach=observe_attach
    client=MongoClient(uri,serverSelectionTimeoutMS=3000)
    worker=Worker(client[name],lease_ms=3000,execution_factory=ObservedExecution)
    assert worker.isolation_verified
    task=asyncio.current_task();loop=asyncio.get_running_loop()
    for sig in (signal.SIGTERM,signal.SIGINT):loop.add_signal_handler(sig,task.cancel)
    print('READY',flush=True)
    try:await worker.run()
    finally:client.close()


if __name__=='__main__':
    try:asyncio.run(main())
    except asyncio.CancelledError:pass
