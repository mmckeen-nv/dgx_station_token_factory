"""Reset 18 native + six Ubuntu + six Windows workload agents, never model servers or desktops."""
import json,time,fcntl,sys,subprocess,sqlite3,urllib.request,importlib.util,shlex,traceback,signal,uuid
from pathlib import Path
from reset_native import ROOT,SERVICE,KEEPER,validate_worker,purge_worker,remove,active_roster
BASE=Path(__file__).resolve().parent
STATE=BASE/'agent-reset-state.json'
WORK=ROOT.parent
VM_UNITS=['hermes-workload.service','hermes-evidence.service','hermes-desktop.service']
GATEWAYS=['vm-workload-model-gateway.service','vm-workload-model-gateway-v2.service','vm-training-inference.service']
PUBLISH=['swarm-vm-artifacts.timer','swarm-vm-artifacts.service','swarm-artifact-catalog.service']
IDS=['01','02','03','04','05','06']
WINDOWS=WORK/'windows-fleet-20261030'
WINDOWS_IDS={f'windows-{i:02d}' for i in range(1,7)}
def atomic(p,v):
 t=p.with_suffix('.tmp');t.write_text(json.dumps(v,indent=2)+'\n');t.replace(p)
def run(args,timeout=150):
 p=subprocess.run(args,capture_output=True,text=True,timeout=timeout)
 if p.returncode:raise RuntimeError('Command failed: '+shlex.join(args[:4])+' (exit '+str(p.returncode)+')')
 return p.stdout
def guest(m,ident,code):
 execute=m.local if int(ident)<=3 else m.peer;r=WORK/'ubuntu-vms-20261028'
 args=['ssh','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','UserKnownHostsFile='+str(r/'known_hosts'),'-o','ConnectTimeout=8','-i',str(r/'vm_ed25519'),'-p',str(10021+int(ident)),'__DGX_GUEST_USER_AT____DGX_LOOPBACK__',shlex.join(['python3','-c',code])]
 return json.loads(execute(args,timeout=150))
def live_status():
 # Same authoritative controller snapshot, without waiting on a busy HTTP handler.
 from datetime import datetime,timezone
 s=json.loads((ROOT/'status.json').read_text())
 age=(datetime.now(timezone.utc)-datetime.fromisoformat(s['updated_at'].replace('Z','+00:00'))).total_seconds()
 if not -5<=age<=60:raise RuntimeError('Controller status is stale; refusing reset')
 return s
def windows_status():
 with urllib.request.urlopen('http://__DGX_CORE_HOST__:41100/api/workers',timeout=10) as h:return json.load(h)['workers']
def windows_ready(rows):
 if len(rows)!=6 or {w['id'] for w in rows}!=WINDOWS_IDS:
  raise RuntimeError('Expected exactly six Windows agents')
 if not all(w.get('fresh') and w.get('reset_protocol')==1 for w in rows):
  raise RuntimeError('Windows reset support or current heartbeat missing; nothing cleared')
def windows_config(**changes):
 p=WINDOWS/'deployment-state.json';d=json.loads(p.read_text());d.update(changes);atomic(p,d)
def await_windows(predicate,message,timeout=180):
 deadline=time.monotonic()+timeout
 while time.monotonic()<deadline:
  if (ROOT/'STOP').exists():raise RuntimeError('Operator STOP appeared during Windows reset')
  rows=windows_status()
  if len(rows)==6 and all(predicate(w) for w in rows):return rows
  time.sleep(2)
 raise RuntimeError(message)
def main():
 resume='--resume' in sys.argv
 previous=json.loads(STATE.read_text()) if resume else {}
 if resume and not ('--execute' in sys.argv and previous.get('status')=='failed' and previous.get('workClearingStarted') and len(previous.get('runId',''))==32):raise RuntimeError('No owned interrupted purge to resume')
 execute='--execute' in sys.argv;windows_held=False;windows_were_enabled=False;locks=[];held=[];mutated=False;purging=False;keeper=[];owns_state=False;run_id=uuid.uuid4().hex;started=time.time();mark=json.dumps({'owner':'reset-all','id':run_id})
 if resume:
  run_id=previous['runId'];mark=json.dumps({'owner':'reset-all','id':run_id});purging=True
  if not (ROOT/'DRAIN').exists() or (ROOT/'DRAIN').read_text()!=mark:raise RuntimeError('Interrupted reset no longer owns its maintenance hold; operator inspection required')
 def progress(phase,message,**kw):
  if execute:atomic(STATE,{'status':'restarting','phase':phase,'message':message,'startedAt':time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime(started)),'runId':run_id,'updatedAt':time.time(),'workClearingStarted':purging,**kw})
 spec=importlib.util.spec_from_file_location('transport',str(WORK/'beam-cache14-20261029/change.py'));m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
 try:
  for p in [ROOT/'fresh-start.lock',WORK/'fleet-continuation-20261027/deploy.lock',WORK/'vm-workloads-20261028/supervisor-update.lock',WINDOWS/'provision.lock',WINDOWS/'reboot-fleet.lock']:
   f=p.open('a+');fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB);locks.append(f)
  owns_state=True
  progress('preflight','Checking all 30 workers and reset permissions')
  if (ROOT/'STOP').exists() or ((ROOT/'DRAIN').exists() and not (resume and (ROOT/'DRAIN').read_text()==mark)):raise RuntimeError('An operator STOP or maintenance DRAIN is active; reset was not started')
  roster=active_roster(ROOT)
  for w in roster:
   validate_worker(ROOT,w);assert w['runtime']==w['id'].rsplit('-',1)[0]
   info=json.loads(run(['docker','inspect',w['container']]))[0];assert info['Config']['Labels'].get('swarm.autonomous.owner')==ROOT.name
  if not resume:assert live_status().get('drain_supported'),'Controller does not support drain'
  keeper=[KEEPER] if run(['systemctl','--user','show',KEEPER,'--property=LoadState','--value']).strip()=='loaded' else []
  m.connect()
  windows_ready(windows_status())
  for ident in WINDOWS_IDS:
   p=WINDOWS/'control'/(ident+'.json')
   if p.exists() and float(json.loads(p.read_text()).get('until',0))>time.time():raise RuntimeError('A Windows desktop has human control; nothing cleared')
  if (WINDOWS/'STOP').exists():raise RuntimeError('Windows operator STOP is active')
  windows_were_enabled=json.loads((WINDOWS/'deployment-state.json').read_text()).get('start_workers',False)
  for ident in IDS:
   guest(m,ident,"from pathlib import Path;import subprocess,json;r=Path.home()/'workloads';s=Path.home()/'.hermes-vm';assert r.is_dir() and not r.is_symlink() and s.is_dir() and not s.is_symlink();assert not (r/'STOP').exists() or (r/'STOP').read_text()=="+repr(mark if resume else None)+",'VM has an operator STOP';subprocess.run(['sudo','-n','true'],check=True);print(json.dumps({'ready':True}))")
  if not execute:print(json.dumps({'native':18,'ubuntu':6,'windows':6,'total':30,'mode':'validation-only'}));return
  if not resume:(ROOT/'DRAIN').write_text(mark)
  mutated=True
  windows_config(start_workers=False);windows_held=True
  progress('stopping','Stopping VM agent turns; allowing native requests 30 seconds to settle')
  for ident in IDS:
   guest(m,ident,"from pathlib import Path;import json,subprocess;r=Path.home()/'workloads';p=r/'STOP';p.open('x').write("+repr(mark)+") if not p.exists() else None;subprocess.run(['sudo','-n','systemctl','stop',*"+repr(VM_UNITS)+"],check=True,timeout=120);print(json.dumps({'stopped':True}))");held.append(ident)
  deadline=time.monotonic()+30
  while not resume and time.monotonic()<deadline:
   if (ROOT/'STOP').exists():raise RuntimeError('Operator STOP appeared during reset')
   s=live_status()
   if not s['active_model_requests'] and not any(w.get('requests',0) for w in s['workers']):break
   time.sleep(2)
  await_windows(lambda w:w.get('fresh') and not w.get('running') and not w.get('active_requests') and not w.get('queued_requests'),'Windows turns did not settle; nothing cleared',timeout=180)
  # Reset intentionally cancels remaining old turns; do not wait for long generations.
  progress('fencing','Stopping old agent processes and their inference connections')
  run(['systemctl','--user','stop',*keeper,SERVICE,*GATEWAYS,*PUBLISH])
  for w in roster:
   info=json.loads(run(['docker','inspect',w['container']]))[0];assert not info['State']['Running'],'Worker still running; refusing purge'
  for ident in IDS:
   guest(m,ident,"import subprocess,json;assert all(subprocess.run(['systemctl','is-active','--quiet',u]).returncode!=0 for u in "+repr(VM_UNITS)+");print(json.dumps({'stopped':True}))")
  if (ROOT/'STOP').exists():raise RuntimeError('Operator STOP appeared; nothing purged')
  progress('purging','Clearing outputs, session histories and checkpoints for all 30 agents');purging=True
  run(['systemctl','--user','stop','swarm-sphere-dashboard.service'])
  # Stop its in-memory factory engine before clearing generated simulation data.
  factory=WORK/'automotive-factory'
  for name in ['live-state.json','latest-view.json','factory-vision-result.json','commissioned-campus.json','improvement-loop-state.json','improvement-loop-receipt.json','playback-control.json','comparisons','reset-request.json']:
   remove(factory/name)
  # Reset demo processes only. VM power, desktop login and model servers stay up.
  missions=WINDOWS/'reset-missions.json'
  if missions.exists():
   feedback=json.loads((WINDOWS/'operator-feedback.json').read_text())
   feedback.update(json.loads(missions.read_text()))
   feedback['windows-01']=(WORK/'automotive-factory/worker-commission.txt').read_text()
   atomic(WINDOWS/'operator-feedback.json',feedback)
  windows_config(reset_generation=run_id)
  receipts=await_windows(lambda w:w.get('fresh') and w.get('reset_generation')==run_id and not w.get('running') and not w.get('reset_error'),'Windows reset receipts incomplete; workers remain held',timeout=240)
  for w in roster:purge_worker(ROOT,w)
  for name in ['checkpoint-state','beam-validation-state']:remove(ROOT/name)
  with sqlite3.connect(ROOT/'state.sqlite') as db:db.execute('delete from workers')
  script=(BASE/'reset-guest.py').read_text()
  for ident in IDS:guest(m,ident,script)
  # Publication services are stopped; their entire store is generated output.
  store=WORK/'fleet-project-work-20261027/published';assert store.is_dir() and not store.is_symlink()
  for p in store.iterdir():remove(p)
  for ident in WINDOWS_IDS:
   folder=WINDOWS/'workers'/ident/'workspace'/'deliverables'
   if folder.exists():
    assert folder.is_dir() and not folder.is_symlink()
    for p in folder.iterdir():remove(p)
  remove(WORK/'gallery-refine-20261028/vm-publication-state.json')
  for name in ['vm-status-v2']:
   folder=WORK/'vm-workloads-20261028'/name
   if folder.exists():
    for ident in IDS:remove(folder/(ident+'.json'))
  progress('starting','Launching fresh native and VM agent sessions')
  run(['systemctl','--user','start',*GATEWAYS,'swarm-artifact-catalog.service'])
  if (ROOT/'STOP').exists():raise RuntimeError('Operator STOP appeared; fresh workers left paused')
  assert (ROOT/'DRAIN').read_text()==mark;(ROOT/'DRAIN').unlink()
  run(['systemctl','--user','start',SERVICE,*keeper])
  for ident in IDS:
   guest(m,ident,"from pathlib import Path;import json,subprocess;p=Path.home()/'workloads/STOP';assert p.read_text()=="+repr(mark)+";p.unlink();subprocess.run(['sudo','-n','systemctl','start',*"+repr(VM_UNITS)+"],check=True);assert all(subprocess.run(['systemctl','is-active','--quiet',u]).returncode==0 for u in "+repr(VM_UNITS)+");print(json.dumps({'started':True}))")
  windows_config(start_workers=True)
  run(['systemctl','--user','start','swarm-sphere-dashboard.service'])
  run(['systemctl','--user','start','swarm-vm-artifacts.timer'])
  run(['systemctl','--user','is-active','--quiet',SERVICE,*GATEWAYS])
  atomic(STATE,{'status':'started','phase':'complete','message':'All 30 agents reset: old outputs and sessions cleared. Fresh work is launching; OpenClaw allows 95 seconds for its session handoff.','runId':run_id,'startedAt':time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime(started)),'finishedAt':time.time(),'native':18,'vms':12,'ubuntu':6,'windows':6,'windowsResetReceipts':[{'id':w['id'],'generation':w['reset_generation'],'at':w['reset_at']} for w in receipts]})
 except Exception as e:
  if execute and owns_state:
   old=json.loads(STATE.read_text()) if STATE.exists() else {};old.update(status='failed',error=type(e).__name__,message=str(e) or type(e).__name__,failedAt=time.time(),workClearingStarted=purging);atomic(STATE,old)
   # Before clearing work, recover services and only our own holds. After a
   # partial purge, stay visibly paused for repair rather than claim success.
   if mutated and not purging and not (ROOT/'STOP').exists():
    if windows_held:windows_config(start_workers=windows_were_enabled)
    for ident in IDS:
     try:guest(m,ident,"from pathlib import Path;import json,subprocess;p=Path.home()/'workloads/STOP';owned=p.exists() and p.read_text()=="+repr(mark)+";p.unlink() if owned else None;subprocess.run(['sudo','-n','systemctl','start',*"+repr(VM_UNITS)+"],check=True) if owned else None;print(json.dumps({'recovered':owned}))")
     except Exception:pass
    p=ROOT/'DRAIN'
    if p.exists() and p.read_text()==mark:p.unlink()
    run(['systemctl','--user','start',SERVICE,*keeper,*GATEWAYS,'swarm-artifact-catalog.service','swarm-vm-artifacts.timer'])
  raise
if __name__=='__main__':
 signal.signal(signal.SIGTERM,lambda *_:(_ for _ in ()).throw(RuntimeError('Reset interrupted by service shutdown')))
 main()
