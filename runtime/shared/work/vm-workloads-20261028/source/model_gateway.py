"""Private VM-only OpenAI endpoint using the deployed NVIDIA Switchyard policy."""
from pathlib import Path
import http.server,json,sys,secrets,threading,time,urllib.request,urllib.error
ROOT=Path('__DGX_LINUX_HOME__/work/vm-workloads-20261028');sys.path.insert(0,'__DGX_LINUX_HOME__/work/flint-beam-routing-20261027')
from routed_transport import open_request
MODEL='reflection/Beam-1.0-501B-A23B-NVFP4';gate=threading.BoundedSemaphore(6);locks={str(i).zfill(2):threading.Lock() for i in range(1,7)};ledger=threading.Lock()
class Server(http.server.ThreadingHTTPServer):daemon_threads=True
class Handler(http.server.BaseHTTPRequestHandler):
 protocol_version='HTTP/1.0'
 def log_message(self,*a):pass
 def identity(self):
  key=self.headers.get('Authorization','').removeprefix('Bearer ');tokens=json.loads((ROOT/'model-tokens.json').read_text());return next((id for id,value in tokens.items() if secrets.compare_digest(key,value)),None)
 def do_GET(self):
  if not self.identity():self.send_error(401);return
  if self.path!='/v1/models':self.send_error(404);return
  self.send_response(200);self.send_header('Content-Type','application/json');self.end_headers();self.wfile.write(json.dumps({'object':'list','data':[{'id':MODEL,'object':'model'}]}).encode())
 def do_POST(self):
  id=self.identity()
  if not id:self.send_error(401);return
  if self.path=='/api/status':
   try:
    size=int(self.headers.get('Content-Length','0'));assert 0<size<65536
    data=json.loads(self.rfile.read(size));safe={k:data.get(k) for k in ('name','running','turn','pid','evidence_files','last_artifact_at')};safe.update(id=id,heartbeat_at=time.time())
    folder=ROOT/'vm-status';folder.mkdir(exist_ok=True);tmp=folder/(id+'.tmp');tmp.write_text(json.dumps(safe));tmp.replace(folder/(id+'.json'));self.send_response(204);self.end_headers()
   except Exception:self.send_error(400)
   return
  if self.path!='/v1/chat/completions':self.send_error(404);return
  if not locks[id].acquire(False):self.send_error(409,'This VM already has an inference request');return
  row={'at':time.time(),'worker':'ubuntu-'+id};headers=False
  try:
   size=int(self.headers.get('Content-Length','0'))
   if size<=0 or size>8*1024*1024:raise ValueError('Request size limit')
   data=json.loads(self.rfile.read(size));data.pop('max_completion_tokens',None);data.update(model=MODEL,max_tokens=min(int(data.get('max_tokens') or 16384),32768),temperature=.2,reasoning_effort='low')
   req=urllib.request.Request('http://__DGX_LOOPBACK__:8005/tokenize',data=json.dumps({'model':MODEL,'messages':data['messages'],'tools':data.get('tools',[]),'add_generation_prompt':True}).encode(),headers={'Content-Type':'application/json'})
   with urllib.request.urlopen(req,timeout=90) as r:count=json.load(r)['count']
   if count+data['max_tokens']>131072:raise ValueError('Input plus output exceeds 128K; compact history')
   row['input_tokens']=count
   with gate:
    with open_request({'id':'ubuntu-'+id,'task':'vm-project','case_failures':0},data,count) as r:
     row['model']=r.selected_model;row['reason']=r.route_reason;self.send_response(200);self.send_header('Content-Type',r.headers.get('Content-Type','application/json'));self.end_headers();headers=True
     if data.get('stream'):
      for chunk in r:self.wfile.write(chunk);self.wfile.flush()
     else:self.wfile.write(r.read());self.wfile.flush()
     row['ok']=True
  except Exception as e:
   row['ok']=False;row['error']=type(e).__name__
   if not headers:self.send_error(503,'VM model request failed; preserve work and retry')
  finally:
   locks[id].release();row['finished_at']=time.time()
   with ledger:
    with (ROOT/'model-requests.jsonl').open('a') as f:f.write(json.dumps(row)+'\n')
if __name__=='__main__':Server(('__DGX_LOOPBACK__',41080),Handler).serve_forever()
