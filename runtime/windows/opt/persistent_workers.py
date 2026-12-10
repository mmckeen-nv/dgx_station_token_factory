"""Root-owned persistent sandbox anchors; sole supervisor starts all harness turns.

No worker-readable host command queue and no new mounts/network capabilities.
Pause/stop tears down the namespace, including bounded numerical subprocesses.
"""
import os,subprocess,threading,time
from pathlib import Path
from sandbox import command as sandbox_command
_anchors={};_lock=threading.RLock()
def close(worker):
 with _lock:
  row=_anchors.pop(worker,None)
  if row:
   proc,_,log=row
   if proc.poll() is None:
    proc.terminate()
    try:proc.wait(timeout=5)
    except subprocess.TimeoutExpired:proc.kill();proc.wait(timeout=5)
   log.close()
def close_all():
 for worker in list(_anchors):close(worker)
def command(worker,args):
 with _lock:
  row=_anchors.get(worker)
  if row and (row[0].poll() is not None or not Path('/proc',str(row[1])).exists()):close(worker);row=None
  if row is None:
   log=Path('__DGX_STATE_ROOT__/workers',worker,'logs/namespace.log').open('a')
   proc=subprocess.Popen(sandbox_command(worker,['/usr/bin/sleep','infinity']),stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
   deadline=time.monotonic()+10;target=None
   try:
    while time.monotonic()<deadline:
     if proc.poll() is not None:raise RuntimeError('Worker sandbox anchor failed; inspect namespace.log')
     children=Path(f'/proc/{proc.pid}/task/{proc.pid}/children').read_text().split()
     for child in children:
      try:
       if os.readlink(f'/proc/{child}/ns/mnt')!=os.readlink('/proc/self/ns/mnt') and Path(f'/proc/{child}/root/workspace').stat().st_ino==Path('__DGX_STATE_ROOT__/workers',worker,'workspace').stat().st_ino:target=int(child);break
      except (FileNotFoundError,PermissionError):pass
     if target:break
     time.sleep(.05)
    if not target:raise RuntimeError('Worker sandbox namespace did not become ready')
    row=(proc,target,log);_anchors[worker]=row
   except BaseException:
    proc.terminate();proc.wait(timeout=5);log.close();raise
  return ['nsenter','--target',str(row[1]),'--user','--mount','--uts','--ipc','--net','--pid','--root','--wdns=/workspace','--setuid','1000','--setgid','1000','/usr/bin/env','-i','HOME=/home/worker','LANG=C.UTF-8','TERM=dumb','PATH=/usr/bin:/bin','WORKER_USE_EXISTING_PROXY=1','/bin/bash','__DGX_OPT_ROOT__/worker_entry.sh',*args]
