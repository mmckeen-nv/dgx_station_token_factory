import re,hashlib,hmac
import scientific_views
"""Local Windows development adapter. Never contacts the DGX hosts."""
import json,time,urllib.request,urllib.parse,urllib.error,threading,mimetypes,html
from pathlib import Path
import spark_metrics
import model_registry
import analysis_proxy
import external_routing
from http.server import ThreadingHTTPServer,BaseHTTPRequestHandler
R=Path(__file__).resolve().parent;WEB=R/'source/snapshot/work/sphere-dashboard/public';FLEET=R/'fleet'
def read(p,default):
 try:return json.loads(p.read_text(encoding='utf-8-sig'))
 except (OSError,ValueError):return default
import os
AEC_DESKTOP_VIEW=b'<!doctype html>\n<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">\n<title>AEC guest desktop preview</title>\n<style>\n*{box-sizing:border-box}html,body{margin:0;width:100%;height:100%;background:#11191b;color:#e7efee;font:14px system-ui,sans-serif}\nbody{display:flex;flex-direction:column}header{display:flex;align-items:center;gap:12px;padding:7px 12px;background:#192428}\nheader span{margin-right:auto;color:#b4cac7}a{color:inherit;text-decoration:none;border:1px solid #536d6b;border-radius:5px;padding:5px 9px}\nmain span{z-index:1;padding:4px 8px;background:#11191be6;border-radius:3px}main{position:relative;flex:1;min-height:0;display:grid;place-items:center}img{position:absolute;width:100%;height:100%;object-fit:contain}[hidden]{display:none}\n</style>\n<header hidden><strong>AEC guest desktop</strong><span>10-second preview</span><a href="/?interact=ubuntu-01" target="_top">Interact with Agent</a></header>\n<main><img hidden alt="Current AEC Windows desktop"><span role="status">Loading guest preview\xe2\x80\xa6</span></main>\n<script>\n// Each visible preview reads the newest shared guest snapshot once per ten seconds.\nfunction startDesktopPreview(image, endpoint, onState) {\n    const lifetime = new AbortController();\n    let pending = false;\n    let displayed;\n    async function refresh() {\n        if (document.hidden || pending || lifetime.signal.aborted) return;\n        pending = true;\n        let next;\n        try {\n            const response = await fetch(endpoint, {\n                cache: \'no-store\',\n                signal: AbortSignal.any([lifetime.signal, AbortSignal.timeout(6000)])\n            });\n            if (!response.ok) throw new Error(\'Guest preview unavailable\');\n            next = URL.createObjectURL(await response.blob());\n            const test = new Image();\n            test.src = next;\n            await test.decode();\n            if (lifetime.signal.aborted) return;\n            image.src = next;\n            image.hidden = false;\n            if (displayed) URL.revokeObjectURL(displayed);\n            displayed = next;\n            next = null;\n            onState(true);\n        } catch {\n            if (!lifetime.signal.aborted) {\n                image.hidden = !displayed;\n                onState(false, Boolean(displayed));\n            }\n        } finally {\n            if (next) URL.revokeObjectURL(next);\n            pending = false;\n        }\n    }\n    refresh();\n    const timer = setInterval(refresh, 10000);\n    return () => {\n        lifetime.abort();\n        clearInterval(timer);\n        image.hidden = true;\n        image.removeAttribute(\'src\');\n        if (displayed) URL.revokeObjectURL(displayed);\n    };\n}\n\nconst header=document.querySelector(\'header\');\nheader.hidden=window.self!==window.top || new URLSearchParams(location.search).get(\'interactive\')!==\'1\';\nconst image=document.querySelector(\'img\'),statusText=document.querySelector(\'main span\');\nlet stop;\nfunction visibility(){\n    stop?.();\n    if(document.hidden)return;\n    stop=startDesktopPreview(image,\'/api/aec-guest-frame\',(available,hasFrame)=>{\n        statusText.hidden=available;\n        if(!available)statusText.textContent=hasFrame?\'Reconnecting \xc2\xb7 showing last frame\':\'Waiting for guest desktop\xe2\x80\xa6\';\n    });\n}\ndocument.addEventListener(\'visibilitychange\',visibility);visibility();\n</script></html>\n'
CFD_DESKTOP_VIEW=b'<!doctype html>\n<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">\n<title>CFD guest desktop preview</title>\n<style>\n*{box-sizing:border-box}html,body{margin:0;width:100%;height:100%;background:#11191b;color:#e7efee;font:14px system-ui,sans-serif}\nbody{display:flex;flex-direction:column}header{display:flex;align-items:center;gap:12px;padding:7px 12px;background:#192428}\nheader span{margin-right:auto;color:#b4cac7}a{color:inherit;text-decoration:none;border:1px solid #536d6b;border-radius:5px;padding:5px 9px}\nmain{position:relative;flex:1;min-height:0;display:grid;place-items:center}img{position:absolute;width:100%;height:100%;object-fit:contain}[hidden]{display:none}\n</style>\n<header hidden><strong>CFD guest desktop</strong><span>10-second preview</span><a href="/?interact=cfd-01" target="_top">Interact with Agent</a></header>\n<main><img hidden alt="Current CFD Windows desktop"><span role="status">Loading guest preview\xc3\xa2\xe2\x82\xac\xc2\xa6</span></main>\n<script>\n// Each visible preview reads the newest shared guest snapshot once per ten seconds.\nfunction startDesktopPreview(image, endpoint, onState) {\n    const lifetime = new AbortController();\n    let pending = false;\n    let displayed;\n    async function refresh() {\n        if (document.hidden || pending || lifetime.signal.aborted) return;\n        pending = true;\n        let next;\n        try {\n            const response = await fetch(endpoint, {\n                cache: \'no-store\',\n                signal: AbortSignal.any([lifetime.signal, AbortSignal.timeout(6000)])\n            });\n            if (!response.ok) throw new Error(\'Guest preview unavailable\');\n            next = URL.createObjectURL(await response.blob());\n            const test = new Image();\n            test.src = next;\n            await test.decode();\n            if (lifetime.signal.aborted) return;\n            image.src = next;\n            image.hidden = false;\n            if (displayed) URL.revokeObjectURL(displayed);\n            displayed = next;\n            next = null;\n            onState(true);\n        } catch {\n            if (!lifetime.signal.aborted) {\n                image.hidden = !displayed;\n                onState(false,Boolean(displayed));\n            }\n        } finally {\n            if (next) URL.revokeObjectURL(next);\n            pending = false;\n        }\n    }\n    refresh();\n    const timer = setInterval(refresh, 10000);\n    return () => {\n        lifetime.abort();\n        clearInterval(timer);\n        image.hidden = true;\n        image.removeAttribute(\'src\');\n        if (displayed) URL.revokeObjectURL(displayed);\n    };\n}\n\nconst header=document.querySelector(\'header\');\nheader.hidden=window.self!==window.top || new URLSearchParams(location.search).get(\'interactive\')!==\'1\';\nconst image=document.querySelector(\'img\'),statusText=document.querySelector(\'main span\');\n// Show the ParaView region from the same desktop layout as the interactive console.\nconst pane=new URLSearchParams(location.search).get(\'view\');\nif(pane===\'project\'||pane===\'hermes\'){\n    image.alt=pane===\'hermes\'?\'Live Hermes Desktop session\':\'Live ParaView airfoil project\';\n    const viewport=image.parentElement;\n    viewport.style.overflow=\'hidden\';\n    function fitProject(){\n        if(!image.naturalWidth || !viewport.clientWidth || !viewport.clientHeight)return;\n        const width=image.naturalWidth, height=image.naturalHeight;\n        const divider=Math.max(510,Math.round(width*.34));\n        const left=pane===\'hermes\'?0:divider;\n        const visibleWidth=pane===\'hermes\'?divider:width-divider, visibleHeight=height*1032/1080;\n        if(visibleWidth<=0)return;\n        const scale=Math.min(viewport.clientWidth/visibleWidth,viewport.clientHeight/visibleHeight);\n        Object.assign(image.style,{inset:\'auto\',width:width*scale+\'px\',height:height*scale+\'px\',\n            left:(viewport.clientWidth-visibleWidth*scale)/2-left*scale+\'px\',\n            top:(viewport.clientHeight-visibleHeight*scale)/2+\'px\',\n            clipPath:\'inset(0 \'+(width-left-visibleWidth)*scale+\'px \'+(height-visibleHeight)*scale+\'px \'+left*scale+\'px)\'});\n    }\n    image.addEventListener(\'load\',fitProject);\n    new ResizeObserver(fitProject).observe(viewport);\n}\nlet stop;\nfunction visibility(){\n    stop?.();\n    if(document.hidden)return;\n    stop=startDesktopPreview(image,\'/api/cfd-guest-frame\',(available,hasFrame)=>{\n        statusText.hidden=available;\n        if(!available)statusText.textContent=hasFrame?\'Reconnecting to guest desktop\xe2\x80\xa6\':\'Guest preview unavailable\';\n    });\n}\ndocument.addEventListener(\'visibilitychange\',visibility);visibility();\n</script></html>\n'
from functools import lru_cache
from io import BytesIO
from PIL import Image

@lru_cache(maxsize=4)
def guest_thumbnail(raw):
 with Image.open(BytesIO(raw)) as image:
  image.draft('RGB',(480,270))
  image.thumbnail((480,270),Image.Resampling.BILINEAR)
  out=BytesIO()
  image.convert('RGB').save(out,format='JPEG',quality=80)
  return out.getvalue()

import robotics_view

class Handler(BaseHTTPRequestHandler):
 def can_manage(self):
  # Windows port forwarding can make LAN peers look local to WSL.
  # After enrollment only the authenticated gateway holds the shared proof.
  path=R/'private-routing'/'operator-gateway'
  try:
   expected=path.read_bytes().strip()
  except FileNotFoundError:
   return self.client_address[0] in ('__DGX_LOOPBACK__','::1') and self.headers.get('Host','').split(':')[0] in ('__DGX_LOOPBACK__','localhost')
  except OSError:
   return False
  proof=self.headers.get('X-Station-Operator','').encode()
  return len(expected)==64 and hmac.compare_digest(expected,proof)
 def log_message(self,*args):pass
 def send(self,data,status=200,mime='application/json'):
  raw=data if isinstance(data,bytes) else json.dumps(data).encode()
  self.send_response(status);self.send_header('Content-Type',mime);self.send_header('Content-Length',str(len(raw)));self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff');
  if self.path.startswith('/fusion-live/') and '.html' in self.path:self.send_header('Content-Security-Policy',"sandbox allow-scripts allow-downloads; default-src 'none'; img-src data:; style-src 'unsafe-inline'; script-src 'unsafe-inline'; frame-ancestors 'self'")
  self.end_headers()
  if self.command!='HEAD':self.wfile.write(raw)
 def proxy(self,port):
  class NoRedirect(urllib.request.HTTPRedirectHandler):
   def redirect_request(self,*args,**kwargs):return None
  try:
   headers={'X-Forwarded-Host':self.headers.get('Host','localhost:3110')}
   if port==13108 and self.headers.get('Accept-Encoding'):headers['Accept-Encoding']=self.headers['Accept-Encoding']
   if self.headers.get('Range'):headers['Range']=self.headers['Range']
   req=urllib.request.Request('http://__DGX_LOOPBACK__:'+str(port)+self.path,method=self.command,headers=headers)
   try:r=urllib.request.build_opener(NoRedirect).open(req,timeout=60)
   except urllib.error.HTTPError as e:r=e
   with r:
    self.send_response(r.code)
    for k,v in r.headers.items():
     if port==13108 and k.lower() in ('content-encoding','vary'):self.send_header(k,v)
     if k.lower() in ('content-type','content-length','location','content-range','content-security-policy','content-disposition','access-control-allow-origin','accept-ranges','cache-control'):self.send_header(k,v)
    self.end_headers()
    if self.command!='HEAD':
     while chunk:=r.read(65536):self.wfile.write(chunk)
  except (BrokenPipeError,ConnectionResetError):pass
  except Exception as e:self.send({'error':str(e)},503)
 def grafana(self):
  from http.client import HTTPConnection, HTTPException
  import shutil
  host=self.headers.get('Host','')
  allowed=['localhost','__DGX_LOOPBACK__',*read(R/'config/network.json',{}).get('allowed_hosts',[])]
  if host.split(':')[0] not in allowed:return self.send({'error':'Unrecognized host'},403)
  headers={k:self.headers[k] for k in ('Accept','Accept-Encoding','Content-Type','If-None-Match') if self.headers.get(k)}
  body=None
  if self.command=='POST':
   origin=self.headers.get('Origin')
   if origin and urllib.parse.urlsplit(origin).netloc!=host:return self.send({'error':'Unexpected origin'},403)
   try:size=int(self.headers.get('Content-Length','0'))
   except ValueError:return self.send({'error':'Invalid request size'},400)
   if size<0 or size>4*1024*1024:return self.send({'error':'Query too large'},413)
   body=self.rfile.read(size)
  upstream=HTTPConnection('__DGX_WINDOWS_HOST__',3311,timeout=20)
  try:
   upstream.request(self.command,self.path,body=body,headers=headers)
   reply=upstream.getresponse()
  except (HTTPException,OSError):
   upstream.close()
   return self.send({'error':'Windows Grafana is unavailable'},502)
  try:
   self.send_response(reply.status)
   for name,value in reply.getheaders():
    if name.lower() in ('content-type','content-encoding','content-length','etag','vary','cache-control','content-security-policy','last-modified'):
     self.send_header(name,value)
    elif name.lower()=='location':
     target=urllib.parse.urlsplit(value)
     if target.path.startswith('/grafana/'):
      self.send_header(name,urllib.parse.urlunsplit(('','',target.path,target.query,target.fragment)))
   self.end_headers()
   if self.command!='HEAD':shutil.copyfileobj(reply,self.wfile,64*1024)
  except (HTTPException,OSError):pass
  finally:upstream.close()
 def do_HEAD(self):self.do_GET()
 def do_GET(self):
  if self.path.startswith('/grafana/'):
   if not self.can_manage():return self.send({'error':'Operator sign-in required'},401)
   return self.grafana()
  if self.headers.get('Host','').split(':')[0] not in ('localhost','__DGX_LOOPBACK__',*read(R/'config/network.json',{}).get('allowed_hosts',[])):return self.send({'error':'Loopback host required'},403)
  if analysis_proxy.handle(self):return
  u=urllib.parse.urlsplit(self.path);p=u.path
  if robotics_view.handle(self, u):return
  if p=='/native-agent':
   wid=urllib.parse.parse_qs(u.query).get('id',[''])[0]
   roster=read(Path('__DGX_STATE_ROOT__/roster.json'),[])
   for i,row in enumerate(roster):
    if row['id']!=wid:continue
    if (R/'state/PAUSE').exists():return self.send({'available':False,'reason':'The operator has paused this worker.'})
    if (Path('__DGX_STATE_ROOT__/workers')/wid/'state/windows-guest-owner').exists():break
    if not read(R/'state/workers.json',{}).get(wid,{}).get('turn'):return self.send({'available':False,'reason':'The supervisor has not assigned a turn yet.'})
    import socket
    port=24201+i
    try:
     with socket.create_connection(('__DGX_LOOPBACK__',port),timeout=.3):pass
    except OSError:return self.send({'available':False,'reason':'The native session bridge is offline.'})
    host=self.headers.get('Host','').split(':')[0]
    url='http://'+host+':'+str(port)+'/__enter' if host in ('localhost','__DGX_LOOPBACK__') else '/?interact='+urllib.parse.quote(wid,safe='')
    return self.send({'available':True,'runtime':row['runtime'],'turn':read(R/'state/workers.json',{}).get(wid,{}).get('turn'),'url':url})
   return self.send({'available':False,'reason':'No WSL harness is assigned to this worker.'},404)
  if p=='/result-preview.html' and urllib.parse.parse_qs(u.query).get('agent')==['cfd-01']:
   return self.send(CFD_DESKTOP_VIEW,mime='text/html; charset=utf-8')
  if p=='/api/cfd-guest-frame':
   frame=Path('/mnt/c/tools/cfd-pilot/live/desktop.jpg')
   try:
    with frame.open('rb') as stream:
     if not 0<=time.time()-os.fstat(stream.fileno()).st_mtime<25:raise OSError('stale')
     raw=stream.read(16*1024*1024+1)
    if len(raw)>16*1024*1024 or raw[:2]!=bytes.fromhex('ffd8') or raw[-2:]!=bytes.fromhex('ffd9'):raise ValueError()
   except (OSError,ValueError):return self.send({'error':'Live guest desktop unavailable'},503)
   if urllib.parse.parse_qs(u.query).get('size')==['card']:
    try:raw=guest_thumbnail(raw)
    except (OSError,ValueError):return self.send({'error':'Live guest desktop unavailable'},503)
   return self.send(raw,mime='image/jpeg')
  # __DGX_AEC_VM__ physical desktop captured in the worker's interactive guest.
  if p=='/result-preview.html' and urllib.parse.parse_qs(u.query).get('agent')==['ubuntu-01']:
   return self.send(AEC_DESKTOP_VIEW, mime='text/html; charset=utf-8')
  if p=='/api/aec-guest-frame':
   frame=Path('/mnt/c/tools/aec-pilot/live/desktop.jpg')
   try:
    with frame.open('rb') as stream:
     if not 0<=time.time()-os.fstat(stream.fileno()).st_mtime<25:raise OSError('stale')
     raw=stream.read(16*1024*1024+1)
    if len(raw)>16*1024*1024 or raw[:2]!=bytes.fromhex('ffd8') or raw[-2:]!=bytes.fromhex('ffd9'):raise ValueError()
   except (OSError,ValueError):return self.send({'error':'Live guest desktop unavailable'},503)
   if urllib.parse.parse_qs(u.query).get('size')==['card']:
    try:raw=guest_thumbnail(raw)
    except (OSError,ValueError):return self.send({'error':'Live guest desktop unavailable'},503)
   return self.send(raw,mime='image/jpeg')
  local_states=read(R/'state/workers.json',{})
  requested_worker=urllib.parse.parse_qs(u.query).get('agent',[''])[0]
  has_local_preview=(FLEET/'workers'/requested_worker/'workspace/deliverables/job-900001/artifact-manifest.json').is_file() if re.fullmatch(r'[a-z]+-\d{2}',requested_worker) else False
  if p=='/result-preview.html' and 'raw' not in urllib.parse.parse_qs(u.query):
   special={'windows-01':'automotive-worker.html','ubuntu-02':'spaceflight-worker.html','ubuntu-05':'fusion-shell.html','windows-06':'plasma-transport.html'}.get(urllib.parse.parse_qs(u.query).get('agent',[''])[0])
   if special:return self.send((WEB/special).read_bytes(),mime='text/html')
  if p.startswith('/spaceflight-lab/'):
   root=FLEET/'workers/ubuntu-02/workspace/deliverables/job-900001'
   if not all((root/n).is_file() for n in ('space.html','fleet.js','fleet-data.json','artifact-manifest.json')):return self.send({'error':'Waiting for the current Spaceflight lab'},404)
   file=(root/urllib.parse.unquote(p[len('/spaceflight-lab/'):])).resolve()
   if not file.is_relative_to(root.resolve()) or not file.is_file():return self.send({'error':'Not found'},404)
   payload=file.read_bytes()
   if file==root/'fleet.js':payload=scientific_views.space_script(payload)
   return self.send(payload,mime=mimetypes.guess_type(str(file))[0] or 'application/octet-stream')
  if p=='/api/lab-publication':
   agent=urllib.parse.parse_qs(u.query).get('agent',[''])[0]
   current=FLEET/'workers'/agent/'workspace/deliverables/job-900001' if agent in ('ubuntu-02','ubuntu-05') else None
   fresh=False
   if current:
    if agent=='ubuntu-02':fresh=all((current/n).is_file() for n in ('space.html','fleet.js','fleet-data.json','artifact-manifest.json'))
    else:
     pair=read(current/'latest.json',{});fresh=pair.get('status')=='published' and bool(pair.get('native_submission')) and (current/'index.html').is_file()
   revision=None
   if fresh:
    evidence=current/('fleet-data.json' if agent=='ubuntu-02' else 'latest.json')
    try:revision=str(evidence.stat().st_mtime_ns)+'-'+str((current/'artifact-manifest.json').stat().st_mtime_ns)
    except OSError:fresh=False
   extra={}
   if agent=='ubuntu-05':
    pair_id=pair.get('pair_id') if isinstance(pair,dict) else None
    analysis=scientific_views.fusion_analysis(R,current,pair_id)
    extra={'pair_id':pair_id,'analysis':analysis}
   return self.send({'source':'station' if fresh else 'pending','worker':agent,'revision':revision,**extra})
  if p.startswith('/fusion-live/'):
   current=FLEET/'workers/ubuntu-05/workspace/deliverables/job-900001';pair=read(current/'latest.json',{});page=current/'index.html'
   if pair.get('status')=='published' and pair.get('native_submission') and page.is_file():
    raw=page.read_bytes();sha=hashlib.sha256(raw).hexdigest()
    if p=='/fusion-live/latest.json':return self.send({'worker':'ubuntu-05','page_sha256':sha,'entrypoint':'/fusion-live/'+sha+'.html','source':'station','pair_id':pair.get('pair_id')})
    if p=='/fusion-live/'+sha+'.html':return self.send(raw,mime='text/html')
   return self.send({'error':'No current Fusion experiment matches this request'},404)
  if p=='/api/work/control':return self.send({'phase':'paused' if (R/'state/PAUSE').exists() else 'running','can_manage':self.can_manage(),'busy':False,'message':'Workers paused' if (R/'state/PAUSE').exists() else 'Local worker supervisors active','errors':[]})
  if p=='/api/factory-live':return self.proxy(13108)
  if p=='/result-preview.html' and not has_local_preview and urllib.parse.parse_qs(u.query).get('agent')==['windows-01']:
   return self.send({'error':'Waiting for the current factory publication'},404)
  if p=='/api/dev-health':
   self.path='/health';return self.proxy(18110)
  if p=='/api/fleet':
   roster=read(FLEET/'roster.json',{'workers':[]})['workers'];states=read(R/'state/workers.json',{});active_workers=spark_metrics.fleet_activity()
   guest=read(Path('/mnt/c/tools/aec-pilot/live/worker.json'),{})
   live=0<=time.time()-guest.get('at',0)<40
   status='unavailable' if not live or not guest.get('desktop') else 'working' if guest.get('active') else 'idle'
   summary='Hermes Desktop · '+('guest status unavailable' if not live else 'app closed' if not guest.get('desktop') else 'agent working' if guest.get('active') else 'ready for a message')
   if live and guest.get('desktop') and guest.get('cad'):summary+=' · FreeCAD open'
   states['ubuntu-01']={**states.get('ubuntu-01',{}),'runtime':'hermes','status':status,'summary':summary}
   cfd_frame=Path('/mnt/c/tools/cfd-pilot/live/desktop.jpg')
   try:cfd_live=0<=time.time()-cfd_frame.stat().st_mtime<25
   except OSError:cfd_live=False
   cfd_active='cfd-01' in active_workers
   roster=[w for w in roster if w['id']!='ubuntu-06']+[{'id':'cfd-01','title':'Airfoil CFD Lab','task':'NACA 0012 external aerodynamics'}]
   cfd_observed=read(Path('/mnt/c/tools/cfd-pilot/live/worker.json'),{})
   fresh=0<=time.time()-cfd_observed.get('at',0)<45
   apps=[]
   if fresh and cfd_observed.get('desktop'):apps.append('Hermes Desktop')
   if fresh and cfd_observed.get('solving'):apps.append('SU2 solving on CPU')
   if fresh and cfd_observed.get('paraview'):
    apps.append('ParaView · two pressure fields' if cfd_observed.get('fieldCount')==2 else 'ParaView open')
   states['cfd-01']={'runtime':'hermes','status':'unavailable' if not cfd_live else 'working' if cfd_active or (fresh and cfd_observed.get('solving')) else 'ready','summary':' · '.join(apps) or ('Windows guest desktop available' if cfd_live else 'Desktop unavailable')}
   return self.send({'agents':[{'id':w['id'],'executionHost':'hyperv' if w['id'] in ('ubuntu-01','cfd-01') else 'wsl','runtime':states.get(w['id'],{}).get('runtime','Local agent'),'viewKind':'native-runtime','url':'/agent?id='+w['id'],'displayName':w.get('title',w['id']),'status':('paused' if (R/'state/PAUSE').exists() else states.get(w['id'],{}).get('status','staged')),'available':True,'active_requests':active_workers.count(w['id']),'task':states.get(w['id'],{}).get('task',w.get('task')),'currentWork':states.get(w['id'],{}).get('summary','Imported DGX output · local workload not yet qualified')} for w in roster],'model':{'name':model_registry.snapshot()['flint']['name']}})
  if p in ('/api/windows-fleet','/api/vm-workloads'):return self.send({'workers':[]})
  if p=='/api/models':return self.send(model_registry.snapshot())
  if p=='/api/traffic-stream':
   import local_traffic
   self.send_response(200);self.send_header('Content-Type','text/event-stream');self.send_header('Cache-Control','no-store');self.end_headers()
   try:local_traffic.serve(self.wfile)
   except (BrokenPipeError,ConnectionResetError):pass
   return
  if p=='/api/switchyard-overview':return self.send(spark_metrics.overview(float(urllib.parse.parse_qs(u.query).get('after',['0'])[0])))
  if p=='/api/telemetry':return self.send({'telemetryReset':spark_metrics.reset(),'can_manage':self.can_manage()})
  if p=='/api/quality':return self.send({**spark_metrics.quality(),'can_manage':self.can_manage()})
  if p=='/api/routing' and not self.can_manage():return self.send({'error':'Operator sign-in required'},401)
  if p in ('/api/routing','/api/routing-view'):return self.send({**external_routing.status(),'can_manage':self.can_manage()})
  if p.startswith(('/api/output-status','/api/work','/api/agents/','/api/artifacts/','/api/preview/','/api/lab-view/','/api/card-image/','/viewer/')):return self.proxy(13107)
  if p=='/api/metrics':
   data=spark_metrics.snapshot()
   if urllib.parse.parse_qs(u.query).get('view')==['dashboard']:
    data={k:v for k,v in data.items() if k!='recent'}
   return self.send(data)
  if p.startswith('/api/'):return self.send({'available':False,'development':True},200)
  if p=='/agent':
   wid=urllib.parse.parse_qs(u.query).get('id',[''])[0]
   if wid not in read(R/'config/task-names.json',{}):return self.send({'error':'Unknown worker'},404)
   self.send_response(302);self.send_header('Cache-Control','no-store');self.send_header('Location','/?interact='+urllib.parse.quote(wid,safe=''));self.end_headers();return
  if p=='/work':p='/work.html'
  file=(WEB/urllib.parse.unquote(p.lstrip('/') or 'index.html')).resolve()
  if not file.is_relative_to(WEB.resolve()) or not file.is_file():return self.send({'error':'Not found'},404)
  self.send(file.read_bytes(),mime=mimetypes.guess_type(str(file))[0] or 'application/octet-stream')
 def do_POST(self):
  if not self.can_manage():return self.send({'error':'Operator sign-in required'},401)
  if self.path.startswith('/grafana/'):return self.grafana()
  if self.path.startswith('/analysis/retrieval/'):
   if self.headers.get('Host','').split(':')[0] not in ('localhost','__DGX_LOOPBACK__',*read(R/'config/network.json',{}).get('allowed_hosts',[])):return self.send({'error':'Unrecognized host'},403)
   if analysis_proxy.handle(self):return
  if self.path=='/api/routing':
   host=self.headers.get('Host','')
   if host.split(':')[0] not in ('localhost','__DGX_LOOPBACK__',*read(R/'config/network.json',{}).get('allowed_hosts',[])) or self.headers.get('Origin')!='http://'+host or self.headers.get('X-Swarm-Action')!='routing':return self.send({'error':'Same-origin routing action required'},403)
   try:
    size=int(self.headers.get('Content-Length','0'))
    if not 0<size<=2048:raise ValueError('Invalid request size')
    data=json.loads(self.rfile.read(size));action=data.get('action');options=data.get('options') or {}
    if action=='catalog':return self.send(external_routing.catalog())
    if action=='test':return self.send(external_routing.canary(options.get('model','glm')))
    return self.send(external_routing.update(action,data.get('revision'),options))
   except (ValueError,KeyError,TypeError) as e:return self.send({'error':str(e)},409)
  if self.path=='/api/factory-live':
   host=self.headers.get('Host','')
   if host.split(':')[0] not in ('localhost','__DGX_LOOPBACK__',*read(R/'config/network.json',{}).get('allowed_hosts',[])) or self.headers.get('Origin')!='http://'+host:return self.send({'error':'Same-origin action required'},403)
   size=int(self.headers.get('Content-Length','0'))
   if not 0<size<=2048:return self.send({'error':'Invalid control body size'},413)
   body=self.rfile.read(size)
   try:
    req=urllib.request.Request('http://__DGX_LOOPBACK__:13108/api/factory-live',data=body,headers={'Content-Type':'application/json'},method='POST')
    try:r=urllib.request.urlopen(req,timeout=20)
    except urllib.error.HTTPError as e:r=e
    with r:return self.send(r.read(),status=r.code,mime='application/json')
   except Exception as e:return self.send({'error':str(e)},503)
  if self.path in ('/api/work/pause','/api/work/resume'):
   action=self.path.rsplit('/',1)[-1]
   if self.headers.get('Origin')!='http://'+self.headers.get('Host','') or self.headers.get('X-Swarm-Action')!=action+'-work':return self.send({'error':'Same-origin action required'},403)
   flag=R/'state/PAUSE'
   if action=='pause':flag.write_text(str(time.time()))
   else:flag.unlink(missing_ok=True)
   return self.send({'phase':'paused' if flag.exists() else 'running'})
  if self.path=='/api/costs/reset':
   if self.headers.get('Origin')!='http://'+self.headers.get('Host',''):return self.send({'error':'Same-origin action required'},403)
   value={'at':int(time.time()*1000)};(R/'state/cost-period.json').write_text(json.dumps(value));return self.send({'totalInputTokens':0,'totalDecodeTokens':0,'costResetAt':value['at']})
  if self.path=='/api/telemetry/reset':
   if self.headers.get('Origin')!='http://'+self.headers.get('Host','') or self.headers.get('X-Swarm-Action')!='reset-telemetry':return self.send({'error':'Same-origin action required'},403)
   value={'at':int(time.time()*1000)};(R/'state/telemetry-reset.json').write_text(json.dumps(value));return self.send({'telemetryReset':value})
  self.send({'error':'This control is not qualified in the Windows development profile'},409)
ThreadingHTTPServer((read(R/'config/network.json',{}).get('bind','__DGX_LOOPBACK__'),int(os.environ.get('SPHERE_PORT','3110'))),Handler).serve_forever()
