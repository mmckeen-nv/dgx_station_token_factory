#!/usr/bin/env python3
import concurrent.futures,fcntl,json,subprocess,sys,time,urllib.request
from pathlib import Path
R=Path.home()/'work/pause-work-20261102';R.mkdir(mode=0o700,exist_ok=True)
D=Path.home()/'work/autonomous-fleet-20261027/DRAIN';MARK='Dashboard Pause Work hold\n'
def call(peer,action):
 cmd=['ssh','-oBatchMode=yes','-oConnectTimeout=4','-oStrictHostKeyChecking=yes','-oUserKnownHostsFile='+str(R/'known_hosts'),'-i',str(R/'peer_ed25519'),'__DGX_CORE_USER_AT____DGX_PEER_FABRIC_HOST__',action] if peer else ['python3',str(R/'work-host.py'),action]
 p=subprocess.run(cmd,capture_output=True,text=True,timeout=85)
 if p.returncode:raise RuntimeError(('Station 2: ' if peer else 'Station 1: ')+p.stderr[-250:])
 return json.loads(p.stdout)
a=sys.argv[-1]
with (R/'control.lock').open('w') as lock:
 fcntl.flock(lock,fcntl.LOCK_EX)
 if a!='status':(R/'status.json').write_text(json.dumps({'phase':'pausing' if a=='pause' else 'resuming','updated_at':time.time()}))
 if a=='pause':
  try:
   with D.open('x') as f:f.write(MARK)
  except FileExistsError:pass
 results=[];errors=[]
 with concurrent.futures.ThreadPoolExecutor(2) as pool:
  for f in [pool.submit(call,p,'resume-models' if a=='resume' else a) for p in [False,True]]:
   try:results.append(f.result())
   except Exception as e:errors.append(str(e))
 target='paused' if a=='pause' else 'running'
 if a=='status':target='paused' if results and all(s['phase']=='paused' for s in results) else 'running'
 ok=len(results)==2 and not errors and all(s['phase']==('loading' if a=='resume' else target) for s in results)
 if a=='resume' and ok:
  deadline=time.monotonic()+240
  while time.monotonic()<deadline:
   try:
    for port in [8007,8005]:
     with urllib.request.urlopen('http://__DGX_LOOPBACK__:%s/health'%port,timeout=2) as response:assert response.status==200
    break
   except Exception:time.sleep(3)
  else:errors.append('Models are still loading; keep workers held and retry Resume Work.');ok=False
  if ok:
   results=[call(p,'resume') for p in [False,True]]
   ok=all(s['phase']=='running' for s in results)
   if ok and D.exists() and D.read_text()==MARK:D.unlink()
 s={'phase':target if ok else 'partial','hosts':results,'errors':errors,'updated_at':time.time(),'note':'Worker sessions are preserved; Resume reloads the models. Pause is not an operating-system shutdown.'}
 (R/'status.json').write_text(json.dumps(s));print(json.dumps(s))
