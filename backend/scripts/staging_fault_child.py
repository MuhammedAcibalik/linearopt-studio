"""Controlled real processes selected ONLY by the isolated staging executable.
No application route or production configuration selects this module.
"""
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from execution_child import bootstrap


def main():
    incoming,outgoing=map(Path,sys.argv[1:])
    payload=json.loads(incoming.read_text());emit=bootstrap(payload)
    action=payload['inject_failures']['staging_action']
    # Both generations inherit the real kernel domain and the execution marker.
    subprocess.Popen([sys.executable,'-c',
        'import subprocess,sys,time;subprocess.Popen([sys.executable,"-c","import time;time.sleep(90)"]);time.sleep(90)'],
        stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    emit({'stage':'RUNNING','message':'Synthetic containment fault'})
    if action=='crash':time.sleep(.2);os._exit(19)
    if action=='oom':
        blocks=[]
        while True:blocks.append(bytearray(8*1024**2));time.sleep(.02)
    time.sleep(90)
    outgoing.write_text(json.dumps({'result':{'status':'UNKNOWN'}}))


if __name__=='__main__':main()
