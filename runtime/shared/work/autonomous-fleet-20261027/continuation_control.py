"""Worker-local checkpoints; native cancellation before resuming a saved task."""
import base64,hashlib,json,os,re,signal,subprocess,time,urllib.parse,urllib.request
from pathlib import Path
OWNER='autonomous-fleet-20261027'
def capture_session(w,text):
 if w['runtime']=='hermes':
  ids=re.findall(r'session_id:\s*(\S+)',text)
  if ids:w['session']=ids[-1]
 elif w['runtime']=='opencode':
  if re.search(r'(?im)^\s*(?:Error:\s*)?Session not found\s*$',text):
   w['session']=None
   return None
  for line in text.splitlines():
   try:d=json.loads(line)
   except ValueError:continue
   if d.get('sessionID'):w['session']=d['sessionID']
 return w.get('session')
def fingerprint(workspace,task):
 workspace=Path(workspace);h=hashlib.sha256();files=[]
 for folder,dirs,names in os.walk(workspace):
  rel=Path(folder).relative_to(workspace)
  dirs[:]=sorted(d for d in dirs if d not in ['inputs','reference','node_modules','.git','__pycache__','.cache','.pytest_cache'] and (rel!=Path('deliverables') or d==task))
  for name in sorted(names):
   p=Path(folder)/name
   if name in ['progress.json'] or p.is_symlink():continue
   try:
    size=p.stat().st_size
    with p.open('rb') as f:
     data=f.read(262144)
     if size>262144:f.seek(max(0,size-262144));data+=f.read(262144)
    key=str(p.relative_to(workspace));files.append(key);h.update(key.encode());h.update(str(size).encode());h.update(hashlib.sha256(data).digest())
   except (FileNotFoundError,PermissionError):continue
 return {'hash':h.hexdigest(),'files':sorted(files)}
def incomplete(error):
 return isinstance(error,(FileNotFoundError,json.JSONDecodeError)) or str(error).startswith(('Missing structured result','Missing substantive analyst','Missing workflow'))
def checkpoint_feedback(task,error,stagnant,files):
 text=f'BUDGET CONTINUATION for {task}: your previous bounded turn ended; this new turn has a fresh model/tool-call budget. Continue the SAME task from saved artifacts. Do not restart the project or repeat directory scans. Read /workspace/deliverables/{task}/progress.json if present, then make the next concrete change and rerun the outstanding checks. Remaining check: {type(error).__name__}: {str(error)[:2200]}. Current artifact files: '+', '.join(files[-20:])
 if stagnant>=2:text+=' Two consecutive checkpoints made no detectable source/artifact changes. Stop repeating the same approach. Diagnose ONE concrete blocker, use a different method, and save a testable result. The capable model may assist this diagnosis.'
 return text
def _http(w,path,data=None):
 headers={'Authorization':'Basic '+base64.b64encode(('opencode:'+w['key']).encode()).decode(),'Content-Type':'application/json'}
 with urllib.request.urlopen(urllib.request.Request(f'http://__DGX_LOOPBACK__:{w["port"]}'+path,None if data is None else json.dumps(data).encode(),headers=headers),timeout=15) as h:return json.load(h)
def _claw(w,method,params,env_args,claw):
 args=['docker','exec',w['container'],'env',*env_args,'OPENCLAW_STATE_DIR=/state/claw','OPENCLAW_CONFIG_PATH=/state/openclaw.json',claw,'gateway','call',method,'--params',json.dumps(params),'--timeout','20000','--json']
 p=subprocess.run(args,capture_output=True,text=True,timeout=30)
 if p.returncode:raise RuntimeError('Native gateway checkpoint RPC failed: '+method)
 return json.loads(p.stdout)
def abort_native(w,env_args,claw):
 sid=w.get('session')
 if w['runtime']=='opencode':
  if not sid:raise RuntimeError('No OpenCode session receipt; refuse overlapping continuation')
  _http(w,'/session/'+urllib.parse.quote(sid,safe='')+'/abort',{})
  for i in range(20):
   status=_http(w,'/session/status').get(sid,{'type':'idle'})
   if status.get('type')=='idle':return
   time.sleep(.25)
  raise RuntimeError('OpenCode session did not settle after cancellation')
 if w['runtime']=='openclaw':
  if not sid:raise RuntimeError('No OpenClaw session receipt')
  resolved=_claw(w,'sessions.resolve',{'sessionId':sid,'agentId':'main','allowMissing':True},env_args,claw)
  if not resolved.get('ok'):raise RuntimeError('Cannot resolve owned OpenClaw session')
  result=_claw(w,'chat.abort',{'sessionKey':resolved['key'],'agentId':'main','preserveSideRuns':True,'discardPendingInput':False},env_args,claw)
  if not result.get('ok'):raise RuntimeError('OpenClaw cancellation was not acknowledged')
  for run_id in result.get('runIds') or []:
   settled=_claw(w,'agent.wait',{'runId':run_id,'timeoutMs':10000},env_args,claw)
   if settled.get('status')=='timeout':raise RuntimeError('OpenClaw run has not settled')
SIGNAL_SCRIPT='''import json,os,signal,sys
token=('SWARM_TURN_ID='+sys.argv[1]).encode();sig=int(sys.argv[2]);matched=[]
for entry in os.scandir('/proc'):
 if not entry.name.isdigit():continue
 try:
  if token not in open(entry.path+'/environ','rb').read().split(b'\\0'):continue
  pid=int(entry.name);matched.append(pid)
  if sig:os.kill(pid,sig)
 except (FileNotFoundError,ProcessLookupError,PermissionError):pass
print(json.dumps({'matched':len(matched)}))
'''
def signal_turn(w,sig):
 token=w.get('turn_token');assert token and len(token)>=24
 d=json.loads(subprocess.check_output(['docker','inspect',w['container']],text=True))[0]
 assert d['Config']['Labels'].get('swarm.autonomous.owner')==OWNER
 assert d['HostConfig'].get('PidMode')!='host','Never signal host processes'
 p=subprocess.run(['docker','exec','-i',w['container'],'/usr/bin/python3','-',token,str(sig)],input=SIGNAL_SCRIPT,capture_output=True,text=True,timeout=10)
 if p.returncode:raise RuntimeError('Owned turn signal helper failed')
 return json.loads(p.stdout)['matched']
def stop_budget_turn(w,process,logpath,env_args,claw):
 if w.get('requests'):raise RuntimeError('Model requests remain in flight; do not overlap continuation')
 capture_session(w,Path(logpath).read_text(errors='replace'))
 abort_native(w,env_args,claw)
 for sig,seconds in [(signal.SIGINT,5),(signal.SIGTERM,3),(signal.SIGKILL,2)]:
  if process.poll() is not None:break
  signal_turn(w,sig)
  try:process.wait(timeout=seconds)
  except subprocess.TimeoutExpired:pass
 if process.poll() is None or signal_turn(w,0):raise RuntimeError('Previous native turn has not settled; refuse continuation')
 return True


def recover_context_rejection(w,text):
 """Clear only the session pointer after an oversized request has settled."""
 rejected=w.pop('context_rejected',False) or ('HTTP 400:' in text and 'Input plus reserved output exceeds enabled target context' in text)
 if not rejected:return False
 if w.get('requests',0):raise RuntimeError('Do not replace a session with requests still in flight')
 import uuid
 w['session']=str(uuid.uuid4()) if w['runtime']=='openclaw' else None
 w['context_tokens']=0
 w['context_recoveries']=w.get('context_recoveries',0)+1
 return True
