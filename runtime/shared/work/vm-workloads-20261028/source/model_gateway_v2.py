"""Private VM-only OpenAI endpoint using the deployed NVIDIA Switchyard policy."""
from pathlib import Path
import http.server,json,sys,secrets,threading,time,urllib.request,urllib.error,re,os
ROOT=Path('__DGX_LINUX_HOME__/work/vm-workloads-20261028');sys.path.insert(0,'__DGX_LINUX_HOME__/work/flint-beam-routing-20261027')
from routed_transport import open_request
from context_budget import admit, model_metadata, ContextBudgetError
sys.path.insert(0,'__DGX_LINUX_HOME__/work/autonomous-fleet-20261027')
from stream_events import StreamEvents
MODEL='reflection/Beam-1.0-501B-A23B-NVFP4';gate=threading.BoundedSemaphore(6);locks={str(i).zfill(2):threading.Lock() for i in range(1,7)};ledger=threading.Lock()
class Server(http.server.ThreadingHTTPServer):daemon_threads=True
class Handler(http.server.BaseHTTPRequestHandler):
 protocol_version='HTTP/1.0'
 def log_message(self,*a):pass
 def identity(self):
  key=self.headers.get('Authorization','').removeprefix('Bearer ');tokens=json.loads((ROOT/'model-tokens.json').read_text());return next((id for id,value in tokens.items() if secrets.compare_digest(key,value)),None)
 def do_GET(self):
  identity=self.identity()
  if not identity:self.send_error(401);return
  if self.path=='/api/control-status':
   state={'known':False,'human_control':True}
   try:
    value=json.loads(Path('__DGX_LINUX_HOME__/work/vm-desktop-broker-20261028/control-leases.json').read_text())
    updated=float(value['updatedAt']);updated=updated/1000 if updated>1e12 else updated
    pid=value['pid'];assert type(pid) is int and pid>1
    os.kill(pid,0)
    assert 0<=time.time()-updated<=45 and isinstance(value['leases'],dict)
    lease=value['leases'].get(identity,False);assert type(lease) is bool
    state={'known':True,'human_control':lease}
   except (OSError,ValueError,KeyError,TypeError,AssertionError):pass
   body=json.dumps(state).encode();self.send_response(200);self.send_header('Content-Type','application/json');self.send_header('Cache-Control','no-store');self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body);return
  if self.path!='/v1/models':self.send_error(404);return
  self.send_response(200);self.send_header('Content-Type','application/json');self.end_headers();self.wfile.write(json.dumps({'object':'list','data':[model_metadata(MODEL)]}).encode())
 def do_POST(self):
  id=self.identity()
  if not id:self.send_error(401);return
  if self.path=='/api/status':
   try:
    size=int(self.headers.get('Content-Length','0'));assert 0<size<65536
    data=json.loads(self.rfile.read(size));safe={k:data.get(k) for k in ('name','running','turn','pid','evidence_files','last_artifact_at','messages')};safe.update(id=id,heartbeat_at=time.time())
    folder=ROOT/'vm-status-v2';folder.mkdir(exist_ok=True);tmp=folder/(id+'.tmp');tmp.write_text(json.dumps(safe));tmp.replace(folder/(id+'.json'));self.send_response(204);self.end_headers()
   except Exception:self.send_error(400)
   return
  if self.path!='/v1/chat/completions':self.send_error(404);return
  if not locks[id].acquire(False):self.send_error(409,'This VM already has an inference request');return
  row={'at':time.time(),'worker':'ubuntu-'+id};headers=False;events=StreamEvents('ubuntu-'+id)
  try:
   size=int(self.headers.get('Content-Length','0'))
   if size<=0 or size>8*1024*1024:raise ValueError('Request size limit')
   data=json.loads(self.rfile.read(size));requested=data.pop('max_completion_tokens',None) or data.get('max_tokens') or 32768;data.update(model=MODEL,max_tokens=max(1,min(int(requested),32768)),temperature=.2,reasoning_effort='low')
   if data.get('stream'):data['stream_options']={**(data.get('stream_options') or {}),'include_usage':True}
   count=admit(data)
   row['input_tokens']=count;events.received(data)
   latest=next((str(x.get('content','')) for x in reversed(data.get('messages',[])) if x.get('role')=='user'),'');turn=re.search(r'Current continuation (\d+)',latest);task='vm-turn-'+(turn.group(1) if turn else 'active');row['task']=task
   with gate:
    with open_request({'id':'ubuntu-'+id,'task':task,'case_failures':0},data,count,telemetry=events) as r:
     row['model']=r.selected_model;row['selected_model']=r.selected_model;row['reason']=r.route_reason;self.send_response(200);self.send_header('Content-Type',r.headers.get('Content-Type','application/json'));self.end_headers();headers=True
     if data.get('stream'):
      for chunk in r:
       self.wfile.write(chunk);self.wfile.flush()
       if chunk.startswith(b'data: ') and chunk.strip()!=b'data: [DONE]':
        try:
         packet=json.loads(chunk[6:]);events.delivered(packet)
         if packet.get('usage'):row['usage']=packet['usage']
        except (ValueError,TypeError):pass
     else:
      raw=r.read();packet=json.loads(raw);events.delivered(packet);row['usage']=packet.get('usage');self.wfile.write(raw);self.wfile.flush()
     row['ok']=True
  except Exception as e:
   row['ok']=False;row['error']=type(e).__name__
   if not headers:
    status=400 if isinstance(e,ContextBudgetError) else 503
    body=json.dumps({'error':{'message':str(e) if isinstance(e,ContextBudgetError) else 'VM model request failed; preserve work and retry','type':'invalid_request_error' if status==400 else 'server_error','code':'context_length_exceeded' if status==400 else 'model_transport'}}).encode();self.send_response(status);self.send_header('Content-Type','application/json');self.end_headers();self.wfile.write(body)
  finally:
   events.close();locks[id].release();row['finished_at']=time.time()
   with ledger:
    line=json.dumps(row)+'\n'
    for path in (ROOT/'model-requests.jsonl',Path('__DGX_LINUX_HOME__/work/autonomous-fleet-20261027/model-requests.jsonl')):
     with path.open('a') as f:f.write(line)
if __name__=='__main__':Server(('__DGX_LOOPBACK__',41082),Handler).serve_forever()
