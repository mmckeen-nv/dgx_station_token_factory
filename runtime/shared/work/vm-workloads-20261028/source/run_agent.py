from pathlib import Path
import os,json,subprocess,time,random,fcntl,sqlite3,re,urllib.request
HOME=Path.home();ROOT=HOME/'workloads';STATE=HOME/'.hermes-vm';STATE.mkdir(mode=0o700,exist_ok=True);ROOT.mkdir(exist_ok=True)
lock=(STATE/'agent.lock').open('w');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
role=json.loads((ROOT/'role.json').read_text());env=dict(os.environ,HERMES_HOME=str(STATE),DISPLAY=':1',XAUTHORITY=str(HOME/'.Xauthority'),PYTHONUNBUFFERED='1',PATH=str(HOME/'workload-env/bin')+':'+str(HOME/'.local/bin')+':'+os.environ['PATH'],HTTP_PROXY='http://__DGX_LOOPBACK__:19080',HTTPS_PROXY='http://__DGX_LOOPBACK__:19080',NO_PROXY='localhost,__DGX_LOOPBACK__')
def publish(status):
 try:
  config=json.loads((STATE/'config.yaml').read_text());files=[f for f in (ROOT/'evidence').rglob('*') if f.is_file()];status.update(evidence_files=len(files),last_artifact_at=max((f.stat().st_mtime for f in files),default=None))
  data={k:status.get(k) for k in ('name','running','turn','pid','evidence_files','last_artifact_at')}
  req=urllib.request.Request('http://__DGX_LOOPBACK__:19001/api/status',data=json.dumps(data).encode(),headers={'Content-Type':'application/json','Authorization':'Bearer '+config['model']['api_key']})
  with urllib.request.urlopen(req,timeout=5):pass
 except Exception:pass
sequence=0
if (ROOT/'status.json').exists():sequence=json.loads((ROOT/'status.json').read_text()).get('turn',0)
while True:
 if (ROOT/'STOP').exists():time.sleep(5);continue
 sequence+=1;begin=time.time();out=ROOT/'turns';out.mkdir(exist_ok=True);log=out/f'turn-{sequence:06d}.log'
 prompt=f'''EXECUTE WORK ORDER {sequence} NOW. You must use the real terminal/file tools in this turn, not reply that you are ready or waiting for another continuation. Read the actual current STATUS.md. Continue its next unfinished step; if it is complete, immediately run a NEW numbered experiment and save new evidence. You are the autonomous Hermes operator for {role['name']}. Continue your existing work independently. Read TASK.md and STATUS.md, inspect files and previous outputs, then execute real tools and advance the project. {role['task']}
Use ~/workloads/evidence/cycle-NNNNNN for immutable experiment outputs; work-in-progress can remain in ~/workloads/src. Create/update STATUS.md with exact achieved work, failures, next actions and latest evidence paths, and write a machine-readable evidence manifest. Do not manufacture results. Keep the GUI open on DISPLAY=:1 showing current real outputs and your ongoing work. You have 24 model/tool turns now; checkpoint safely before exhausting them. Another continuation will arrive automatically. Do not spawn supervisors, duplicate Hermes processes or unbounded jobs; do not alter VM/model services, routes, tokens or system settings outside this workload. Respect STOP in ~/workloads. You may install task-specific packages using the preconfigured loopback package proxy. Maximum four CPU threads; keep child processes bounded and preserve prior work. Current continuation {sequence}.'''
 if role['name'].startswith('Robotics') and sequence>1:
  prompt=f'ROBOTICS ACTION DUE NOW: inspect src/experiment.py and its CLI; execute a fresh MuJoCo PID comparison with Kp={8+sequence%9}, Ki=0.5, Kd={1.0+(sequence%5)*0.25}, compare the stored baseline and save to a new evidence cycle directory. Run actual simulation and tests before replying. If the CLI differs, inspect and adapt it. Do not repeat the previous completion summary.\n'+prompt
 args=[str(HOME/'workload-env/bin/hermes'),'chat','--provider','custom','--model','reflection/Beam-1.0-501B-A23B-NVFP4','--ignore-rules','--yolo','--toolsets','terminal,file','--max-turns','24','--source','tool','-Q']
 session=None
 previous=sorted(out.glob('turn-*.log'))
 if previous:
  ids=re.findall(r'session_id:\s*(\S+)',previous[-1].read_text(errors='replace')[-1000000:])
  if ids:session=ids[-1]
 try:
  database=STATE/'state.db'
  if database.exists() and not session:
   with sqlite3.connect(database) as c:
    row=c.execute('select id from sessions order by started_at desc limit 1').fetchone();session=row[0] if row else None
 except sqlite3.Error:pass
 if (STATE/'fresh-project-continuations').exists():session=None
 if session:args+=['--resume',session,'--no-restore-cwd']
 args+=['-q',prompt]
 status={'name':role['name'],'running':True,'turn':sequence,'started_at':begin,'session':session,'log':str(log)};(ROOT/'status.json').write_text(json.dumps(status,indent=2))
 with log.open('a') as f:
  p=subprocess.Popen(args,cwd=ROOT,env=env,stdout=f,stderr=subprocess.STDOUT);status['pid']=p.pid;(ROOT/'status.json').write_text(json.dumps(status,indent=2))
  while p.poll() is None:
   publish(status);time.sleep(15)
  code=p.returncode
 status.update(running=False,returncode=code,finished_at=time.time());publish(status);(ROOT/'status.json').write_text(json.dumps(status,indent=2))
 time.sleep(random.uniform(15,40) if code==0 else random.uniform(45,80))
