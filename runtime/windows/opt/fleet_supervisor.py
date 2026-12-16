"""Sole WSL turn owner; original harnesses, isolated workspaces, independent local model queues."""
import fcntl,json,os,signal,subprocess,threading,time,hashlib,shutil,uuid
from pathlib import Path
from workload_cycle import at_boundary, cycle_info, instruction
from persistent_workers import command, close as close_namespace, close_all as close_namespaces
R=Path('__DGX_STATE_ROOT__');W=Path('__DGX_SERVICE_ROOT__');roster=json.loads((R/'roster.json').read_text());states={};guard=threading.Lock();stop=threading.Event()
def atomic(p,data):
 p.parent.mkdir(parents=True,exist_ok=True);tmp=p.with_suffix('.tmp');tmp.write_text(json.dumps(data));os.replace(tmp,p)
def state(w,**fields):
 with guard:states.setdefault(w['id'],{}).update(**fields,heartbeat_at=time.time(),runtime=w['runtime'])
import field_assignment as field
def prompt(w,cycle):
 if w['id'] in field.TITLES:
  w["title"]=field.TITLES[w["id"]]
  return field.brief(w['id'],'job-900001',cycle_info(R/'workers'/w['id'])['id'],'__DGX_OPT_ROOT__/lab-tools/field-labs')
 b=R/'workers'/w['id'];brief=(b/'state/commission.txt').read_text();commission=b/'workspace/COMMISSION.md'
 if not commission.exists() or commission.read_text()!=brief:commission.write_text(brief);os.chown(commission,1000,1000)
 w['title']=json.loads((W/'config/task-names.json').read_text())[w['id']]
 return f'''You are {w['id']}, the {w['title']} worker. You are now running on Windows DGX Station in an isolated Linux workspace. This is native local development, not your old VM. You must do actual engineering work with tools, not just describe it.
Your current assignment is in /workspace/COMMISSION.md. Read it, AUDIT-FEEDBACK.md if present, PLATFORM-TOOLS.md and PRESENTATION-PARITY.md when present, LAST-TURN-RECEIPTS.json and the newest worker-authored HANDOFF.md listed there (the active job handoff may be newer than the workspace handoff). Continue from your actual previous commands and saved files; do not repeat broad discovery each turn. Prior DGX work is /workspace/prior and is historical reference, not evidence of a new run. New outputs belong ONLY in /workspace/deliverables/job-900001. Preserve the existing polished viewer where applicable, but bind it to newly computed results rather than relabeling old work. Read local files before choosing your next bounded experiment. Develop your own substantive change, run it on CPU, check it against a baseline, save raw observations and source with units and limitations. Do not claim scientific validation without evidence. Missing dependencies are a blocker to report honestly; pursue independent useful analysis when possible.
This is a continuous assignment, not a one-shot deliverable. After a verified milestone, choose your own next useful experiment or improvement from its measured result, run it, compare it to the previous baseline, and publish the evidence. For an engineering or research lab, record the hypothesis, baseline, candidate, objective, constraints, executed observations, limitations, and next decision; a new filename or repeated status is not an experiment. For maintenance tasks, repeat meaningful validation and investigate failures. If blocked, report the exact failing tool and evidence and continue independent useful work; do not repeat unchanged failing commands indefinitely. Work in bounded edits instead of regenerating entire large files; preserve partial progress. Keep the latest valid interactive output published while improving it. This is turn {cycle}. Continue the same unresolved milestone across turns. Write /workspace/HANDOFF.md with exact command, result, changed files and next action before ending the turn. Publish an offline interactive HTML entry and artifact-manifest.json with worker='{w['id']}', task='job-900001', title, mission, entrypoint relative to the job folder, only after it reflects saved actual results. You may use installed CPU Python at __DGX_OPT_ROOT__/venv/bin/python, node, OpenSCAD, Gmsh and CalculiX. No direct internet or other workers are accessible. No other agents, services, resets or security changes. The provided bounded numerical solver/forecast subprocesses are permitted; never create another supervisor. Treat prior absolute Linux/Windows paths in the old brief as historical; use /workspace. Do not fabricate unavailable tools or simulation results. Limit CPU parallelism to two threads. Complete the current experiment and publish before starting another. Reserve your final tool calls to save HANDOFF.md and run the publication validator provided in PRESENTATION-PARITY.md. Use available tools now.'''
def continuation_receipts(b):
 from worker_continuation import write
 write(b)
def _worker_run(w):
 b=R/'workers'/w['id'];(b/'workspace/COMMISSION.md').write_text((b/'state/commission.txt').read_text());os.chown(b/'workspace/COMMISSION.md',1000,1000);cycle=max([0]+[int(p.stem.split('-')[-1]) for p in (b/'logs').glob('turn-*.jsonl')])
 while not stop.is_set():
  if (W/'state/PAUSE').exists():close_namespace(w['id']);state(w,status='paused',summary='Paused by operator');stop.wait(2);continue
  cycling = w['id'] != 'ubuntu-06' and not (b/'state/windows-guest-owner').exists()
  if cycling:
   dst=W/'fleet/workers'/w['id']/'workspace/deliverables/job-900001'
   if not at_boundary(b,dst,lambda: stop.is_set() or (W/'state/PAUSE').exists(),lambda **kw:state(w,**kw)):
    stop.wait(2)
    continue
  continuation_receipts(b);cycle+=1;atomic(b/'home/workloads/status.json',{'turn':cycle}) if w['id']=='ubuntu-05' else None;p=prompt(w,cycle)+(instruction(cycle_info(b)) if cycling and w['id'] not in field.TITLES else "");(b/'workspace/TURN.md').write_text(p);os.chown(b/'workspace/TURN.md',1000,1000)
  env=['env','OPENCODE_CONFIG=/home/worker/opencode.json','OPENCODE_DISABLE_PROJECT_CONFIG=1','OPENCLAW_CONFIG_PATH=/home/worker/openclaw.json','OPENCLAW_STATE_DIR=/home/worker/.openclaw']
  if w['runtime']=='hermes':args=['__DGX_OPT_ROOT__/hermes/.venv/bin/hermes','chat','--oneshot','--yolo','-t','terminal,file','--ignore-rules','--provider','custom','--base-url','http://__DGX_LOOPBACK__:18111/v1','--model','glm-5.3-flash-nvfp4','--max-turns','0','--format','stream-json','-q',p]
  elif w['runtime']=='opencode':args=['__DGX_OPT_ROOT__/harnesses/node_modules/.bin/opencode','run','--pure','--format','json','--model','fleet/glm-5.3-flash-nvfp4',p]
  else:args=['__DGX_OPT_ROOT__/harnesses/node_modules/.bin/openclaw','agent','--local','--json','--session-id',str(uuid.uuid4()),'--timeout','3600','--thinking','off','--message',p]
  state(w,status='working',summary='Local '+w['runtime']+' turn '+str(cycle)+' · authoring and checking workload',turn=cycle,started_at=time.time(),task=w['task'])
  try:
   with (b/'logs'/f'turn-{cycle:06d}.jsonl').open('w') as log:
    proc=subprocess.Popen(command(w['id'],env+args),stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
    start=time.monotonic()
    while proc.poll() is None:
     if stop.wait(2) or (W/'state/PAUSE').exists() or (w['runtime']!='hermes' and time.monotonic()-start>3600):
      os.killpg(proc.pid,signal.SIGTERM)
      try:proc.wait(10)
      except subprocess.TimeoutExpired:os.killpg(proc.pid,signal.SIGKILL);proc.wait()
      break
     state(w,status='working')
    code=proc.returncode
    if stop.is_set() or (W/'state/PAUSE').exists():close_namespace(w['id'])
   state(w,status='thinking' if code==0 else 'blocked',summary=('Turn complete; reviewing saved evidence' if code==0 else f'Harness exited {code}; see native turn log'),exit_code=code)
  except Exception as e:state(w,status='blocked',summary=str(e))
  stop.wait(15 if states[w['id']].get('exit_code')==0 else 60)
def worker(w):
 while not stop.is_set():
  try:_worker_run(w)
  except Exception as e:
   state(w,status='blocked',summary='Continuation recovery: '+type(e).__name__+': '+str(e))
   stop.wait(15)
def worker_watchdog():
 import sys
 while not stop.wait(5):
  live=set()
  for frame in sys._current_frames().values():
   while frame:
    if frame.f_code.co_name in ('worker','_worker_run'):
     w=frame.f_locals.get('w')
     if isinstance(w,dict) and 'id' in w:live.add(w['id'])
    frame=frame.f_back
  for ident in list(started):
   if ident not in live:
    started.discard(ident)
    row=next(w for w in roster if w['id']==ident)
    state(row,status='blocked',summary='Worker loop stopped; supervisor recovering')
_publisher_guard=threading.Lock()
def publish_loop():
 from worker_publication import FairPublisher
 publisher=FairPublisher()
 while not stop.wait(3):
  for w in roster:
   try:
    src=R/'workers'/w['id']/'workspace/deliverables/job-900001';dst=W/'fleet/workers'/w['id']/'workspace/deliverables/job-900001'
    state(w,**publisher.poll(src,dst))
   except Exception as e:state(w,publication='retry',publication_error=type(e).__name__+': '+str(e)[:300])
  try:
   with guard:
    atomic(W/'state/workers.json',states)
    atomic(W/'fleet/status.json',{'workers':[{'id':w['id'],'task':w['task'],**states.get(w['id'],{})} for w in roster]})
  except Exception as e:print('Publication status retry: '+type(e).__name__+': '+str(e),flush=True)
def ensure_publisher():
 with _publisher_guard:
  if not any(t.name=='tokenfactory-publisher' and t.is_alive() for t in threading.enumerate()):
   threading.Thread(target=publish_loop,daemon=True,name='tokenfactory-publisher').start()
def publisher_watchdog():
 while not stop.is_set():
  ensure_publisher()
  if stop.wait(5):break
if __name__=='__main__':
 lock=(R/'supervisor.lock').open('w');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
 for signum in (signal.SIGINT,signal.SIGTERM):signal.signal(signum,lambda *_:stop.set())
 threading.Thread(target=publisher_watchdog,daemon=True,name='tokenfactory-publication-watchdog').start()
 started=set()
 threading.Thread(target=worker_watchdog,daemon=True,name="worker-watchdog").start()
 while not stop.wait(1):
  try:selected=set(json.loads((R/'enabled-workers.json').read_text()))
  except (OSError,ValueError):selected=set()
  for w in roster:
   if w['id'] != 'ubuntu-06' and w['id'] in selected and w['id'] not in started:
    threading.Thread(target=worker,args=(w,),daemon=True).start();started.add(w['id'])
 time.sleep(12)
 close_namespaces()
