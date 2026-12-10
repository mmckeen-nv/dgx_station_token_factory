"""Persistent CPU factory operated by the existing windows-01 Hermes worker."""
import gzip, hashlib, json, subprocess, sys, time, threading, os
from urllib.parse import parse_qs, urlsplit
from pathlib import Path
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
R=Path('__DGX_SERVICE_ROOT__');B=Path('__DGX_STATE_ROOT__/workers/windows-01')
root=Path('__DGX_OPT_ROOT__/lab-tools/automotive-factory');folder=B/'workspace/deliverables/job-900001/automotive-factory'
live=R/'state/factory-live.json';control=R/'state/factory-worker-control';control.mkdir(exist_ok=True)
state=json.loads(live.read_text()) if live.exists() else None
view={'commissioning':True,'error':'Starting local CPU simulation'};lock=threading.RLock()
generation='station-migration-20261124'
def save(p,data):
 tmp=p.with_name(p.name+'.tmp');tmp.write_text(json.dumps(data));os.replace(tmp,p)
def observe(paused):
 now=time.time();workers=json.loads((R/'state/workers.json').read_text()) if (R/'state/workers.json').exists() else {};worker=workers.get('windows-01',{})
 view.update(desktop_snapshot_at=now,worker={'id':'windows-01','turn':worker.get('turn'),'phase':worker.get('status','waiting'),'seen':worker.get('heartbeat_at')},paused=paused)
 save(control/'live-view.json',view)
 save(control/'control.json',{'enabled':not paused,'human_control':False,'updated_at':now,'reset_generation':generation})
 save(control/'instance.json',{'id':'windows-01'})
 save(control/'worker.json',{'id':'windows-01','turn':worker.get('turn')})
 save(control/'reset-complete.json',{'generation':generation,'migration':True})
 publish_snapshot(view)
def encode(value):
 return json.dumps(value, separators=(',', ':')).encode()

def publish_snapshot(data):
 # Replace one immutable reference after every successful update, including operator changes.
 # HTTP readers never acquire the simulation lock or observe partially updated dictionaries.
 global published
 geometry = {key:data[key] for key in ('floor','network') if key in data}
 layout_key = hashlib.sha256(encode(geometry)).hexdigest()
 dynamic = {k:v for k,v in data.items() if k not in ('floor','network','accepted_plan_json')}
 dynamic['display_layout'] = layout_key
 delta = encode(dynamic)
 initial = encode({**dynamic, **geometry})
 published = (layout_key, encode(data), (initial,gzip.compress(initial,compresslevel=1)),
              (delta,gzip.compress(delta,compresslevel=1)))

publish_snapshot(view)

def accepts_gzip(header):
 for entry in header.lower().split(','):
  coding, _, parameters = entry.strip().partition(';')
  if coding == 'gzip':
   if not parameters:return True
   try:return float(parameters.strip().removeprefix('q=')) > 0
   except ValueError:return False
 return False

def engine(request):
 p=subprocess.run([sys.executable,str(root/'engine.py')],input=json.dumps({'folder':str(folder),**request}),text=True,capture_output=True,timeout=30)
 if p.returncode:raise ValueError(p.stderr.strip().splitlines()[-1])
 return json.loads(p.stdout)
def loop():
 global state,view
 while True:
  with lock:
   paused=(R/'state/PAUSE').exists()
   try:
    data=engine({'state':state,'seconds':6,'paused':paused});state=data['state'];view={**data['view'],'paused':paused,'speed':3,'playback_mode':'normal','warning':data.get('held',''),'provenance':{'baseline':'Migrated Linux operating state','operation':'Station CPU simulation','decisions':'windows-01 Hermes'}}
    save(live,state);save(R/'state/factory-view.json',view)
   except Exception as e:view={**view,'warning':str(e)}
   observe(paused)
  time.sleep(2)
class H(BaseHTTPRequestHandler):
 def log_message(self,*a):pass
 def reply(self,data,status=200):
  raw=json.dumps(data).encode();self.send_response(status);self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(raw)));self.send_header('Cache-Control','no-store');self.end_headers();self.wfile.write(raw)
 def do_POST(self):
  global state,view
  if self.path.split('?')[0]!='/api/factory-live':return self.send_error(404)
  length=int(self.headers.get('Content-Length','0'))
  if not 0<length<=2048:return self.reply({'error':'Invalid request size'},400)
  try:request=json.loads(self.rfile.read(length))
  except Exception:return self.reply({'error':'Invalid JSON'},400)
  with lock:
   if (R/'state/PAUSE').exists():return self.reply({'error':'Factory paused by operator'},409)
   if not state or request.get('revision')!=state['revision']:return self.reply({'error':'Revision changed'},409)
   try:
    if request.get('operation')=='customer_order':
     data=engine({'state':state,'operation':'customer_order','revision':request['revision'],'model':request.get('model'),'color':request.get('color'),'quantity':request.get('quantity')});state=data['state'];view.update(data['view'])
    else:
     if request.get('material') not in state['plan']['raw_materials'] or not all(type(request.get(k)) is int and 0<=request[k]<=maximum for k,maximum in [('demand',800),('supply',200),('absence',100)]):raise ValueError('Invalid controls')
     state['controls']={k:request[k] for k in ['demand','material','supply','absence']};state['revision']+=1;view.update(controls=state['controls'],revision=state['revision'])
    save(live,state);observe(False);self.reply(view)
   except Exception as e:self.reply({'error':str(e)},400)
 def do_GET(self):
  if self.path.split('?')[0]!='/api/factory-live':return self.send_error(404)
  key,full,initial,delta = published
  query = parse_qs(urlsplit(self.path).query)
  display = query.get('view') == ['display']
  compressed = display and accepts_gzip(self.headers.get('Accept-Encoding',''))
  if display:
   result = delta if query.get('layout') == [key] else initial
   raw = result[int(compressed)]
  else:
   raw = full
  self.send_response(200)
  self.send_header('Content-Type','application/json')
  self.send_header('Content-Length',str(len(raw)))
  self.send_header('Cache-Control','no-store')
  if display:self.send_header('Vary','Accept-Encoding')
  if compressed:self.send_header('Content-Encoding','gzip')
  self.end_headers()
  try:self.wfile.write(raw)
  except (BrokenPipeError,ConnectionResetError):pass
threading.Thread(target=loop,daemon=True).start();ThreadingHTTPServer(('__DGX_LOOPBACK__',13108),H).serve_forever()
