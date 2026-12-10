#!/usr/bin/env python3
"""Fixed-scope suspension; only resume resources recorded by this helper."""
import concurrent.futures,fcntl,json,os,signal,subprocess,sys,time
from pathlib import Path
ROOT=Path.home()/'work/pause-work-20261102'; ROOT.mkdir(mode=0o700,exist_ok=True)
PEER='--peer' in sys.argv
ACTION=os.environ.get('SSH_ORIGINAL_COMMAND') if PEER else sys.argv[-1]
def run(args):
 p=subprocess.run(args,capture_output=True,text=True,timeout=20)
 if p.returncode: raise RuntimeError(p.stderr.strip()[-300:] or str(args))
 return p.stdout.strip()
def save(s):
 p=ROOT/'host-state.tmp';p.write_text(json.dumps(s));p.replace(ROOT/'host-state.json')
def proc(pid):
 return Path('/proc')/str(pid)
def stopped(pid):
 return '\nState:\tT' in (proc(pid)/'status').read_text()
def docker(*args):return run((['sudo','-n'] if PEER else [])+['docker',*args])
def status():
 try:s=json.loads((ROOT/'host-state.json').read_text())
 except FileNotFoundError:s={'phase':'running','resources':[]}
 return s
with (ROOT/'host.lock').open('w') as lock:
 fcntl.flock(lock,fcntl.LOCK_EX)
 s=status();errors=[]
 if ACTION=='pause':
  if s['phase']=='paused':print(json.dumps(s));sys.exit()
  s.update(phase='pausing',updated_at=time.time());save(s)
  names=['beam-nvfp4-tp2-20261027']
  if not PEER:
   names+=['muse-glimmer-nvfp4-tp1-kv40-20261029']
   names+=['swarm-autonomous-'+x+'-20261027' for x in ['hermes-%02d'%i for i in range(7,11)]+['opencode-%02d'%i for i in range(1,8)]+['openclaw-%02d'%i for i in range(1,8)]]
  for name in names:
   try:
    info=json.loads(docker('inspect',name))[0];st=info['State']
    if st['Running'] and not st['Paused']:
     r={'kind':'model' if name in ['beam-nvfp4-tp2-20261027','muse-glimmer-nvfp4-tp1-kv40-20261029'] else 'docker','id':name};
     if r not in s['resources']:s['resources'].append(r);save(s)
     docker('stop','--time','2',name) if r['kind']=='model' else docker('pause',name)
   except Exception as e:errors.append(str(e))
  units=['swarm-ubuntu-vm@%02d.service'%i for i in (range(4,7) if PEER else range(1,4))]
  if PEER:units+=['swarm-windows-arm-%02d.service'%i for i in range(1,7)]
  for unit in units:
   try:
    pid=int(run(['systemctl','show',unit,'--value','-p','MainPID']))
    if pid<=0:raise RuntimeError(unit+' is not running')
    if not stopped(pid):
     r={'kind':'process','id':pid,'unit':unit,'start':(proc(pid)/'stat').read_text().split()[21]}
     if r not in s['resources']:s['resources'].append(r);save(s)
     os.kill(pid,signal.SIGSTOP)
   except Exception as e:errors.append(str(e))
  s.update(phase='partial' if errors else 'paused',errors=errors,updated_at=time.time());save(s)
 elif ACTION in ['resume','resume-models']:
  remaining=[]
  for r in s['resources']:
   if ACTION=='resume-models' and r['kind']!='model':remaining.append(r);continue
   try:
    if r['kind']=='model':
     if not json.loads(docker('inspect',r['id']))[0]['State']['Running']:docker('start',r['id'])
     if ACTION=='resume-models':remaining.append(r)
    elif r['kind']=='docker':
     if json.loads(docker('inspect',r['id']))[0]['State']['Paused']:docker('unpause',r['id'])
    elif proc(r['id']).exists() and (proc(r['id'])/'stat').read_text().split()[21]==r['start']:os.kill(r['id'],signal.SIGCONT)
   except Exception as e:errors.append(str(e));remaining.append(r)
  s.update(resources=remaining,phase='partial' if errors else 'loading' if ACTION=='resume-models' else 'running',errors=errors,updated_at=time.time());save(s)
 elif ACTION=='status' and s['phase']=='paused':
  for r in s['resources']:
   try:
    if r['kind'] in ['docker','model']:
     st=json.loads(docker('inspect',r['id']))[0]['State']
     assert (not st['Running']) if r['kind']=='model' else st['Paused']
    else:assert stopped(r['id']) and (proc(r['id'])/'stat').read_text().split()[21]==r['start']
   except Exception:errors.append('Pause no longer verified: '+str(r.get('unit',r['id'])))
  if errors:s.update(phase='partial',errors=errors);save(s)
 elif ACTION!='status':raise SystemExit('Unsupported action')
 print(json.dumps(s))
