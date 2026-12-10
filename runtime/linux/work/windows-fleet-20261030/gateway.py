"""Six authenticated Windows workers on the existing local-first inference core."""
from pathlib import Path
import select,socket
from worker_request_queue import WorkerRequestQueue
import base64,fcntl,hashlib,http.server,json,mimetypes,os,re,secrets,sys,threading,time
ROOT=Path(__file__).resolve().parent
sys.path[:0]=['__DGX_LINUX_HOME__/work/flint-beam-routing-20261027','__DGX_LINUX_HOME__/work/autonomous-fleet-20261027']
from routed_transport import open_request
from context_budget import admit,model_metadata,ContextBudgetError
from stream_events import StreamEvents
from factory_feedback import prepare as factory_feedback_prepare, acknowledge as factory_feedback_ack
MODEL='flint-nvfp4';ROLES=json.loads((ROOT/'roles.json').read_text());IDS={r['id']:r for r in ROLES};LOCKS={i:WorkerRequestQueue() for i in IDS};LEDGER=threading.Lock();ACTIVE={}
ALLOWED={'.html','.css','.js','.json','.csv','.svg','.md','.txt','.py','.stl','.obj','.ply','.png','.jpg','.jpeg','.gltf','.glb'}
def atomic(p,d):
 p.parent.mkdir(parents=True,exist_ok=True);tmp=p.with_suffix(p.suffix+'.tmp');tmp.write_text(json.dumps(d,indent=2)+'\n');tmp.replace(p)
def operator_feedback(id):
 try:return json.loads((ROOT/'operator-feedback.json').read_text()).get(id,'Continue the saved project and improve actual visual evidence.')
 except (OSError,ValueError):return 'Continue the saved project and preserve evidence.'
def factory_resume(id):
 if id != 'windows-01': return False
 try:
  permit=json.loads((ROOT.parent/'automotive-factory/resume.json').read_text())
  drain=ROOT.parent/'autonomous-fleet-20261027/DRAIN'
  return permit.get('authorized') and abs(drain.stat().st_mtime*1000-permit['drain_mtime_ms'])<1
 except (OSError,ValueError,KeyError,TypeError):return False
def control(id):
 try:c=json.loads((ROOT/'deployment-state.json').read_text())
 except (OSError,ValueError):c={}
 try:
  scoped=json.loads((ROOT/'worker-reset-control'/f'{id}.json').read_text())
  if scoped.get('base_generation',c.get('reset_generation'))==c.get('reset_generation'):
   if scoped.get('start_workers') is False:c['start_workers']=False
   if scoped.get('reset_generation'):c['reset_generation']=scoped['reset_generation']
 except (OSError,ValueError):pass
 try:lease=json.loads((ROOT/'control'/f'{id}.json').read_text());human=float(lease.get('until',0))>time.time()
 except (OSError,ValueError,TypeError):human=False
 return {'enabled':c.get('start_workers',False) and not (ROOT/'STOP').exists() and not (Path('__DGX_LINUX_HOME__/work/autonomous-fleet-20261027')/'STOP').exists() and (not (Path('__DGX_LINUX_HOME__/work/autonomous-fleet-20261027')/'DRAIN').exists() or factory_resume(id)),'human_control':human,'updated_at':time.time(),'task':'job-000000','reset_generation':c.get('reset_generation'),'reset_protocol':1,'feedback':operator_feedback(id)}
def admission_client_error(worker,error):
 # Preserve other workers' behavior; only this confirmed admission failure is
 # non-retryable. Correct classification lets the existing Hermes compact.
 if not isinstance(error,ContextBudgetError):return None
 message=str(error)
 if worker=='windows-03':
  # Let Hermes compact an oversized turn or retry a rejected image as text.
  # Tokenizer outages and temporary routing failures still use the 503 path.
  if not message.startswith(('Input plus reserved output exceeds enabled target context.',
                             'No enabled, verified vision endpoint can admit this request',
                             'Image cannot be safely admitted;', 'At most eight inline images',
                             'Vision admission requires bounded inline PNG/JPEG/WebP')):return None
 elif worker not in ('windows-05','windows-06'):return None
 if message.startswith('Input plus reserved output exceeds enabled target context.'):
  return 400,{'error':{'message':message,'type':'invalid_request_error','param':'messages','code':'context_length_exceeded'}}
 return 400,{'error':{'message':message,'type':'invalid_request_error','param':'messages','code':'invalid_context'}}
class Server(http.server.ThreadingHTTPServer):daemon_threads=True
class Handler(http.server.BaseHTTPRequestHandler):
 def log_message(self,*a):pass
 def allowed(self):
  if self.client_address[0] not in ('__DGX_PEER_HOST__','__DGX_CORE_HOST__','__DGX_LOOPBACK__'):self.send_error(403);return False
  return True
 def identity(self):
  token=self.headers.get('Authorization','').removeprefix('Bearer ')
  values=json.loads((ROOT/'worker-tokens.json').read_text())
  return next((i for i,k in values.items() if secrets.compare_digest(token,k)),None)
 def connected(self):
  try:return not select.select([self.connection],[],[],0)[0] or bool(self.connection.recv(1,socket.MSG_PEEK|socket.MSG_DONTWAIT))
  except (OSError,ValueError):return False
 def retry(self,code,message):
  self.send_response(code);self.send_header('Content-Type','application/json');self.send_header('Retry-After','3');self.end_headers();self.wfile.write(json.dumps({'error':{'message':message,'type':'rate_limit_error' if code==429 else 'service_unavailable'}}).encode())
 def reply(self,code,obj):
  raw=json.dumps(obj).encode();self.send_response(code);self.send_header('Content-Type','application/json');self.send_header('Cache-Control','no-store');self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw)
 def do_GET(self):
  if not self.allowed():return
  name=self.path.lstrip('/')
  if name in ('prepare-base.ps1','bootstrap.ps1','heartbeat.ps1','repair-startup.ps1','diagnostics.ps1','clock-sync.ps1','restart-worker.ps1','display-ready.ps1','reset-worker.ps1','windows_viewer.py','agent_runner.py','window_budget.py','viewer.html'):
   raw=(ROOT/name).read_bytes();self.send_response(200);self.send_header('Content-Type','text/plain; charset=utf-8');self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw);return
  if self.path=='/health':self.reply(200,{'ok':True,'workers':6});return
  if self.path=='/api/workers':
   workers=[]
   for role in ROLES:
    try:s=json.loads((ROOT/'status'/f'{role["id"]}.json').read_text())
    except (OSError,ValueError):s={}
    workers.append({**role,**{k:v for k,v in s.items() if k in ['heartbeat_at','phase','running','turn','evidence_files','last_artifact_at','active_requests','selected_model','window_count','window_limit','window_excess_protected','reset_protocol','reset_generation','reset_at','reset_error']},'fresh':time.time()-s.get('heartbeat_at',0)<45, 'active_requests':int(LOCKS[role['id']].locked()),'queued_requests':LOCKS[role['id']].waiting(),'selected_model':ACTIVE.get(role['id'],{}).get('model'),'last_inference_at':ACTIVE.get(role['id'],{}).get('delivered_at')})
   self.reply(200,{'workers':workers,'enabled':control('windows-01')['enabled']});return
  id=self.identity()
  if not id:self.send_error(401);return
  if self.path=='/api/factory-view':
   if id!='windows-01':self.send_error(403);return
   try:
    with (ROOT.parent/'automotive-factory/latest-view.json').open('rb') as f:
     data=json.load(f);data['desktop_snapshot_at']=os.fstat(f.fileno()).st_mtime
   except (OSError,ValueError):
    self.reply(503,{'error':'Factory snapshot temporarily unavailable'});return
   self.reply(200,data);return
  if self.path=='/api/lab-input':
   p=ROOT/'demo-inputs'/(id+'.json')
   if not p.is_file():self.send_error(404);return
   self.reply(200,json.loads(p.read_text()));return
  if self.path=='/v1/models':self.reply(200,{'object':'list','data':[{'id':'muse-glimmer-nvfp4','object':'model','context_window':131072,'context_length':131072,'max_model_len':131072,'max_tokens':32768,'max_output_tokens':32768,'max_input_tokens':98304}]})
  elif self.path=='/api/control':
   atomic(ROOT/'control-polls'/f'{id}.json',{'at':time.time()});self.reply(200,control(id))
  else:self.send_error(404)
 def do_POST(self):
  if not self.allowed():return
  try:size=int(self.headers.get('Content-Length','0'))
  except ValueError:self.send_error(400);return
  if not 0<size<=16*1024*1024:self.send_error(413);return
  try:data=json.loads(self.rfile.read(size))
  except (ValueError,UnicodeDecodeError):self.send_error(400);return
  if self.path=='/api/base-status':
   target=ROOT/'guest-receipts'/f"{data['id']}.json" if data.get('id') in IDS else ROOT/'base-guest-status.json';atomic(target,{'at':time.time(),'status':data});self.reply(200,{'ok':True});return
  id=self.identity()
  if not id:self.send_error(401);return
  if self.path=='/api/status':
   safe={k:data.get(k) for k in ['phase','running','turn','evidence_files','last_artifact_at','computer_name','machine_guid','session','error','window_count','window_limit','window_excess_protected','reset_protocol','reset_generation','reset_at','reset_error']};safe.update(id=id,heartbeat_at=time.time());atomic(ROOT/'status'/f'{id}.json',safe);self.reply(200,control(id));return
  if self.path=='/api/artifact':
   if not control(id)['enabled']:self.reply(503,{'error':{'message':'Artifacts held during reset or operator pause'}});return
   name=data.get('path','');task=data.get('task','job-000000');p=Path(name)
   if not isinstance(name,str) or p.is_absolute() or not p.parts or any(x.startswith('.') or ':' in x or '\\' in x for x in p.parts) or p.suffix.lower() not in ALLOWED or not re.fullmatch(r'job-\d{6}',task):self.send_error(400);return
   try:raw=base64.b64decode(data['content'],validate=True)
   except (ValueError,KeyError):self.send_error(400);return
   if len(raw)>8*1024*1024 or hashlib.sha256(raw).hexdigest()!=data.get('sha256','').lower():self.send_error(400);return
   target=ROOT/'workers'/id/'workspace'/'deliverables'/task/p;target.parent.mkdir(parents=True,exist_ok=True);tmp=target.with_suffix(target.suffix+'.upload');tmp.write_bytes(raw);tmp.replace(target)
   self.reply(200,{'ok':True,'sha256':hashlib.sha256(raw).hexdigest()});return
  if self.path!='/v1/chat/completions':self.send_error(404);return
  if not control(id)['enabled']:self.reply(503,{'error':{'message':'Windows worker is held for deployment or operator control'}});return
  arrived_at=time.time();result=LOCKS[id].acquire(timeout=120,enabled=lambda:control(id)['enabled'],connected=self.connected)
  if result!='acquired':
   with LEDGER:
    with (ROOT/'admission-events.jsonl').open('a') as f:f.write(json.dumps({'at':time.time(),'worker':id,'result':result,'wait_seconds':time.time()-arrived_at})+'\n')
   if result!='disconnected':self.retry(503 if result=='held' else 429,'Worker is paused' if result=='held' else 'This worker is busy; retry after the current request finishes')
   return
  row={'at':time.time(),'worker':id,'runtime':'hermes-windows','task':'job-000000'};headers=False;events=None;ACTIVE[id]={'at':row['at'],'phase':'admission'}
  try:
   feedback_receipt=factory_feedback_prepare(id,data,control(id))
   events=StreamEvents(id)
   with LEDGER:
    with (ROOT/'request-starts.jsonl').open('a') as f:f.write(json.dumps({'at':row['at'],'worker':id,'wait_seconds':time.time()-arrived_at})+'\n')
   requested=data.pop('max_completion_tokens',None) or data.get('max_tokens') or 32768;data.update(model=MODEL,max_tokens=min(max(int(requested),1),32768));count=admit(data);events.received(data)
   with open_request({'id':id,'task':'job-000000','case_failures':0},data,count,telemetry=events) as r:
    row.update(model=r.selected_model,reason=r.route_reason);ACTIVE[id].update(model=r.selected_model,phase='inference');self.send_response(200);self.send_header('Content-Type',r.headers.get('Content-Type','application/json'));self.end_headers();headers=True
    if data.get('stream'):
     for chunk in r:
      self.wfile.write(chunk);self.wfile.flush()
      if chunk.startswith(b'data: ') and chunk.strip()!=b'data: [DONE]':
       try:
        packet=json.loads(chunk[6:]);events.delivered(packet);ACTIVE[id]['delivered_at']=time.time()
        if packet.get('usage'):row['usage']=packet['usage']
       except (ValueError,TypeError):pass
    else:
     raw=r.read();packet=json.loads(raw);events.delivered(packet);row['usage']=packet.get('usage');ACTIVE[id]['delivered_at']=time.time();self.wfile.write(raw)
    row['ok']=True
    if feedback_receipt:
     factory_feedback_ack(feedback_receipt);row['factory_feedback_id']=feedback_receipt['id']
  except Exception as e:
   row.update(ok=False,error=type(e).__name__)
   if not headers:
    client_error=admission_client_error(id,e)
    if client_error:
     code,body=client_error;row.update(http_status=code,error_code=body['error']['code']);self.reply(code,body)
    else:self.reply(503,{'error':{'message':'Inference temporarily unavailable; preserve work and retry'}})
  finally:
   try:
    if events is not None:events.close()
   except Exception as e:row['telemetry_error']=type(e).__name__
   finally:LOCKS[id].release()
   row['finished_at']=time.time()
   with LEDGER:
    line=json.dumps(row)+'\n'
    for p in (ROOT/'model-requests.jsonl',Path(os.environ.get('SWARM_WINDOWS_FLEET_LEDGER','__DGX_LINUX_HOME__/work/autonomous-fleet-20261027/model-requests.jsonl'))):
     with p.open('a') as f:f.write(line)
if __name__=='__main__':
 ROOT.mkdir(exist_ok=True);f=(ROOT/'gateway.lock').open('w');fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
 p=ROOT/'worker-tokens.json'
 if not p.exists():atomic(p,{i:secrets.token_urlsafe(32) for i in IDS});p.chmod(0o600)
 Server(('__DGX_CORE_HOST__',41100),Handler).serve_forever()
