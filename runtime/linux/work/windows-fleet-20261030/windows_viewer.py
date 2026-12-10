"""Local live-work viewer: real saved artifacts and redacted native agent events."""
from pathlib import Path
import argparse,hashlib,http.server,json,mimetypes,os,socket,struct,threading,time,urllib.parse
from agent_runner import clean

PAGE=r'''<!doctype html><html><head><meta charset="utf-8"><title>Live Work</title><style>
*{box-sizing:border-box}html,body{margin:0;height:100%;background:#090f18;color:#dce7f2;font:14px 'Segoe UI',sans-serif}body{display:grid;grid-template-rows:64px 1fr}header{display:flex;align-items:center;gap:18px;padding:14px 24px;border-bottom:1px solid #2c4058;background:linear-gradient(110deg,#17283d,#101925)}h1{font-size:22px;margin:0;font-weight:600}#status{font-size:12px;color:#9fb4c8;margin-left:auto}.dot{display:inline-block;width:7px;height:7px;background:#76b900;border-radius:50%;margin-right:7px}main{display:grid;grid-template-columns:minmax(0,1fr) 310px;min-height:0}#work{display:grid;grid-template-rows:42px 1fr 80px;min-height:0;min-width:0}nav{display:flex;gap:8px;align-items:center;padding:7px 14px;border-bottom:1px solid #26394e}button,a{font:inherit;background:#142438;color:#cddcec;border:1px solid #344e69;border-radius:5px;padding:5px 10px;text-decoration:none;cursor:pointer}button.active{border-color:#76b900;color:#b1e46a;background:#182d20}#revision{color:#93b2cb;font-size:11px;margin-left:auto}#preview{position:relative;min-height:0;background:#0b111a}iframe,#code,#mesh{border:0;width:100%;height:100%;display:block}#code{margin:0;padding:20px;white-space:pre-wrap;overflow:auto;font:12px/1.6 Consolas,monospace;color:#dce7f2}#mesh{position:absolute;inset:0}.mesh-note{position:absolute;left:18px;bottom:14px;color:#b4c7d9;font-size:11px;pointer-events:none}#files{overflow:auto;padding:10px 14px;border-top:1px solid #283d54;background:#0e1824}#files strong{font-size:11px;color:#9fb4c8;font-weight:500}#file-list{display:flex;gap:7px;flex-wrap:wrap;margin-top:8px}#file-list button{font-size:11px;padding:5px 8px;max-width:250px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}aside{border-left:1px solid #2c4058;display:grid;grid-template-rows:58px 1fr 108px;min-height:0;background:#0c1520}.agent-head{padding:14px 17px;font-size:16px;color:#a3d95c}.agent-head small{display:block;color:#8199b0;font-size:11px;margin-top:4px}#events{overflow:auto;padding:0 14px}.event{border-left:2px solid #365b80;padding:9px 12px;margin:10px 0;background:#112033;border-radius:0 6px 6px 0}.event.tool{border-color:#76b900}.event time{font-size:10px;color:#7793ac}.event b{display:block;font-size:12px;margin:4px 0;color:#b8d7f4}.event p{font:11px/1.55 Consolas,monospace;white-space:pre-wrap;overflow-wrap:anywhere;max-height:220px;overflow:auto;margin:0;color:#b2c4d6}#changes{padding:12px 16px;border-top:1px solid #263b50;font-size:11px;overflow:auto;color:#a4bed3}.changed{color:#b5df80}#notice{color:#ffce92;font-size:11px} [hidden]{display:none!important}@media(max-width:950px){main{grid-template-columns:minmax(0,1fr) 255px}header{padding:12px 15px}h1{font-size:18px}}
</style></head><body><header><h1 id="title">Live Work</h1><span id="notice"></span><span id="status"><i class="dot"></i>Connecting to saved work</span></header><main><section id="work"><nav><button id="dashboard" class="active">Demo</button><button id="mesh-tab" hidden>3D Model</button><button id="visuals">Visuals</button><button id="refresh">Refresh output</button><span id="revision"></span></nav><div id="preview"><iframe id="frame" sandbox="allow-scripts allow-same-origin allow-downloads"></iframe><pre id="code" hidden></pre><canvas id="mesh" hidden></canvas><span id="mesh-note" class="mesh-note" hidden>Actual saved mesh · drag to orbit · wheel to zoom</span></div><div id="files"><strong>Saved outputs</strong><div id="file-list"></div></div></section><aside><div class="agent-head">Hermes<small id="agent-state">Waiting for the next native step</small></div><div id="events"></div><div id="changes"></div></aside></main>
<script>
const $=id=>document.getElementById(id);let revision='',current='index.html',interacted=0,meshPath='',lastEvents='',lastFiles='',latest=null,meshRenderer=null,focused=false;
const esc=s=>String(s??'');function touch(){interacted=Date.now();}document.addEventListener('pointerdown',touch,{passive:true});document.addEventListener('keydown',touch,{passive:true});
function show(path='index.html'){current=path;$('dashboard').classList.toggle('active',path==='index.html');$('frame').hidden=$('code').hidden=$('mesh').hidden=$('mesh-note').hidden=true;if(/\.(stl|obj)$/i.test(path)){showMesh(path);return;}if(/\.html$/i.test(path)){const url='/output/'+path.split('/').map(encodeURIComponent).join('/')+'?rev='+encodeURIComponent(revision);fetch(url,{cache:'no-store'}).then(r=>{if(!r.ok)throw Error('Output is being saved');return r.text();}).then(html=>{const doc=new DOMParser().parseFromString(html,'text/html');for(const script of doc.querySelectorAll('script:not([src])')){if(!script.type||/^(text|application)\/javascript$/.test(script.type))new Function(script.textContent);}$('frame').hidden=false;$('frame').src=url;$('notice').textContent='';}).catch(e=>{$('notice').textContent='Latest page needs repair · '+e.message;if($('frame').getAttribute('src'))$('frame').hidden=false;else if(meshPath)showMesh(meshPath);else{$('code').hidden=false;$('code').textContent='The latest generated page has a script error. Saved files and live Hermes steps remain available.\n'+e.message;}});return;}if(/\.(svg|png|jpg|jpeg|webp)$/i.test(path)){$('frame').hidden=false;$('frame').src='/output/'+path.split('/').map(encodeURIComponent).join('/')+'?rev='+encodeURIComponent(revision);return;}$('code').hidden=false;fetch('/api/file?path='+encodeURIComponent(path),{cache:'no-store'}).then(r=>r.json()).then(d=>{$('code').textContent=d.text||d.error||'';});}
$('frame').onload=()=>{try{const d=$('frame').contentDocument;const style=d.createElement('style');style.textContent='html,body{min-width:0!important;max-width:100%!important}body{padding:12px!important;font-size:14px!important}header,main{padding:12px!important}h1{font-size:22px!important;margin:0 0 8px!important}canvas,svg{max-width:100%!important}.grid{grid-template-columns:repeat(auto-fit,minmax(min(240px,100%),1fr))!important}';d.head.append(style);d.addEventListener('pointerdown',touch,{passive:true});d.addEventListener('keydown',touch,{passive:true});if(current==='index.html')setTimeout(focusVisual,900);}catch{}};function focusVisual(){try{const d=$('frame').contentDocument,v=d.querySelector('canvas,main svg,.card svg');if(v)(v.closest('.card')||v).scrollIntoView({block:'start',behavior:'smooth'});}catch{}}$('visuals').onclick=()=>{if(current!=='index.html')show();setTimeout(focusVisual,500);};$('dashboard').onclick=()=>show();$('refresh').onclick=()=>show(current);$('mesh-tab').onclick=()=>show(meshPath);
function formatEvent(record){const e=record.event||record,kind=e.type||e.event||'step';let label=kind,text='';if(typeof e.text==='string')text=e.text;if(e.message){const m=e.message;if(typeof m==='string')text=m;else if(Array.isArray(m.content))text=m.content.map(c=>c.text||c.name||'').filter(Boolean).join('\n');else text=m.content||m.text||'';}for(const key of ['tool_name','tool','name'])if(typeof e[key]==='string'&&/tool/i.test(kind))label=e[key];if(e.tool_use){label=e.tool_use.name||label;text=JSON.stringify(e.tool_use.input||e.tool_use.arguments||{});}if(e.delta?.text)text=e.delta.text;if(!text&&e.content)text=typeof e.content==='string'?e.content:JSON.stringify(e.content);if(!text&&e.input)text=JSON.stringify(e.input);if(!text&&e.result)text=typeof e.result==='string'?e.result:JSON.stringify(e.result);if(!text&&e.output)text=typeof e.output==='string'?e.output:JSON.stringify(e.output);if(!text&&e.stdout)text=e.stdout;if(!text&&e.tool_result)text=typeof e.tool_result==='string'?e.tool_result:JSON.stringify(e.tool_result);if(!text&&e.error)text=String(e.error);return {label,text:esc(text).slice(-2600),kind,time:record.observed_at||record.at};}
async function poll(){try{const r=await fetch('/api/state',{cache:'no-store'}),d=await r.json();latest=d;focused=!!d.viewer_focused;$('title').textContent=d.name;document.title=d.name+' | Live Work';$('status').textContent=(d.agent.running?'Working':'Continuing')+' · Turn '+(d.agent.turn||'—')+' · '+d.files.length+' files';$('agent-state').textContent=d.agent.running?'Live native steps · turn '+d.agent.turn:'Checkpoint saved · next turn follows automatically';$('notice').textContent=d.window_policy.open_windows>d.window_policy.limit?'Window budget: save/close protected windows':'';
 const key=JSON.stringify(d.events);if(key!==lastEvents){lastEvents=key;const list=$('events'),follow=list.scrollHeight-list.scrollTop-list.clientHeight<90;list.replaceChildren();for(const raw of d.events){const e=formatEvent(raw);if(!e.text&&!/tool|result|error|start|init|end/i.test(e.kind))continue;const node=document.createElement('div');node.className='event'+(/tool/i.test(e.kind)?' tool':'');const t=document.createElement('time');t.textContent=e.time?new Date(e.time*1000).toLocaleTimeString():'';const b=document.createElement('b');b.textContent=e.label;const p=document.createElement('p');p.textContent=e.text;node.append(t,b,p);list.append(node);}if(!list.children.length){const p=document.createElement('p');p.textContent='Saved work is shown at left. Native step events appear here as the agent runs.';p.style.cssText='color:#829bb0;font-size:12px;line-height:1.6;padding:12px';list.append(p);}if(follow)list.scrollTop=list.scrollHeight;}
 const fk=JSON.stringify(d.files.map(f=>[f.path,f.size]));if(fk!==lastFiles){lastFiles=fk;const files=$('file-list');files.replaceChildren();for(const f of d.files){const b=document.createElement('button');b.textContent=f.path;b.title=f.path+' · '+f.size.toLocaleString()+' bytes';b.onclick=()=>show(f.path);files.append(b);}meshPath=d.files.find(f=>/\.stl$/i.test(f.path))?.path||d.files.find(f=>/\.obj$/i.test(f.path))?.path||'';$('mesh-tab').hidden=!meshPath;}
 $('changes').replaceChildren();for(const c of d.changes.slice(-4).reverse()){const row=document.createElement('div');row.className='changed';row.textContent=new Date(c.at*1000).toLocaleTimeString()+' · '+c.path+' saved';$('changes').append(row);}
 if(revision!==d.revision&&Date.now()-interacted>5000){if(!revision&&meshPath)current=meshPath;revision=d.revision;show(current);$('revision').textContent='Updated '+new Date().toLocaleTimeString();}else if(revision!==d.revision)$('revision').textContent='New output saved · refresh when ready';
 }catch{$('status').textContent='Reconnecting to saved work…';}setTimeout(poll,document.hidden?10000:1500);}poll();
function showMesh(path){$('mesh').hidden=$('mesh-note').hidden=false;const canvas=$('mesh');if(meshRenderer)meshRenderer.stop=true;fetch('/api/mesh?path='+encodeURIComponent(path),{cache:'no-store'}).then(r=>r.json()).then(d=>{if(d.error){$('code').hidden=false;$('code').textContent=d.error;return;}$('mesh-note').textContent=d.preview_note||'Actual saved mesh';const gl=canvas.getContext('webgl',{antialias:true,alpha:false});if(!gl){$('code').hidden=false;$('code').textContent='3D renderer unavailable. Mesh remains available in Saved outputs.';return;}const V='attribute vec3 p;attribute vec3 n;uniform float yaw,pitch,aspect,zoom;varying vec3 normal;varying float elevation;void main(){elevation=clamp(p.y*1.4+.5,0.,1.);float a=cos(yaw),b=sin(yaw),c=cos(pitch),d=sin(pitch);vec3 q=vec3(a*p.x+b*p.z,p.y,-b*p.x+a*p.z);vec3 r=vec3(q.x,c*q.y-d*q.z,d*q.y+c*q.z);vec3 nn=vec3(a*n.x+b*n.z,n.y,-b*n.x+a*n.z);normal=vec3(nn.x,c*nn.y-d*nn.z,d*nn.y+c*nn.z);float depth=3.8-r.z;gl_Position=vec4(r.x*zoom/aspect,r.y*zoom,(depth-3.5)*.25,depth);}';const F='precision mediump float;varying vec3 normal;varying float elevation;uniform float terrain;void main(){float light=.32+.68*abs(dot(normalize(normal),normalize(vec3(.4,.8,1.))));vec3 ground=mix(vec3(.12,.35,.23),vec3(.64,.55,.32),smoothstep(.1,.65,elevation));ground=mix(ground,vec3(.86,.9,.9),smoothstep(.7,1.,elevation));vec3 color=mix(vec3(.35,.66,.19),ground,terrain);gl_FragColor=vec4(color*light+vec3(.04,.06,.08),1.);}';function shader(type,source){const s=gl.createShader(type);gl.shaderSource(s,source);gl.compileShader(s);return s;}const prog=gl.createProgram();gl.attachShader(prog,shader(gl.VERTEX_SHADER,V));gl.attachShader(prog,shader(gl.FRAGMENT_SHADER,F));gl.linkProgram(prog);gl.useProgram(prog);const buf=gl.createBuffer();gl.bindBuffer(gl.ARRAY_BUFFER,buf);gl.bufferData(gl.ARRAY_BUFFER,new Float32Array(d.vertices),gl.STATIC_DRAW);for(const [name,offset]of [['p',0],['n',12]]){const at=gl.getAttribLocation(prog,name);gl.enableVertexAttribArray(at);gl.vertexAttribPointer(at,3,gl.FLOAT,false,24,offset);}gl.enable(gl.DEPTH_TEST);let yaw=.6,pitch=.35,zoom=2.3,drag=null,lastTouch=Date.now();canvas.onpointerdown=e=>{drag=[e.clientX,e.clientY,yaw,pitch];lastTouch=Date.now();canvas.setPointerCapture(e.pointerId);};canvas.onpointermove=e=>{if(drag){yaw=drag[2]+(e.clientX-drag[0])*.01;pitch=drag[3]+(e.clientY-drag[1])*.01;lastTouch=Date.now();}};canvas.onpointerup=()=>drag=null;canvas.onwheel=e=>{e.preventDefault();zoom=Math.max(1,Math.min(7,zoom-e.deltaY*.003));lastTouch=Date.now();};const state=meshRenderer={stop:false};let last=0;function frame(t){if(state.stop){gl.deleteBuffer(buf);gl.deleteProgram(prog);return;}requestAnimationFrame(frame);if($('mesh').hidden||document.hidden||t-last<1000/(focused?30:6))return;if(Date.now()-lastTouch>10000)yaw+=(t-last)*.00008;last=t;const w=canvas.clientWidth,h=canvas.clientHeight;if(canvas.width!==w||canvas.height!==h){canvas.width=w;canvas.height=h;}gl.viewport(0,0,w,h);gl.clearColor(.035,.065,.105,1);gl.clear(gl.COLOR_BUFFER_BIT|gl.DEPTH_BUFFER_BIT);for(const [k,v]of Object.entries({yaw,pitch,aspect:w/h,zoom,terrain:d.terrain?1:0}))gl.uniform1f(gl.getUniformLocation(prog,k),v);gl.drawArrays(gl.TRIANGLES,0,d.vertices.length/6);}requestAnimationFrame(frame);});}
</script></body></html>'''

class WorkState:
    def __init__(self,work,state,name):
        self.work=Path(work);self.output=(self.work/'deliverables/job-000000').resolve();self.state=Path(state);self.name=name;self.previous={};self.changes=[];self.baseline=False;self.cached=None;self.at=0;self.lock=threading.Lock()
    def files(self):
        files=[]
        if self.output.exists():
            for p in self.output.rglob('*'):
                try:
                    if not p.is_file() or any(part.startswith('.') for part in p.relative_to(self.output).parts) or p.suffix.lower() not in {'.html','.css','.js','.json','.csv','.svg','.md','.txt','.py','.stl','.obj','.png','.jpg','.jpeg','.glb','.gltf'}:continue
                    s=p.stat();files.append({'path':p.relative_to(self.output).as_posix(),'size':s.st_size,'mtime':s.st_mtime_ns})
                except OSError:continue
                if len(files)>=1000:break
        return sorted(files,key=lambda f:(f['path']!='index.html',f['path']))
    def snapshot(self):
        with self.lock:
            if self.cached and time.monotonic()-self.at<.7:return self.cached
            files=self.files();now=time.time();current={f['path']:(f['mtime'],f['size']) for f in files}
            if self.baseline:
                for path,stamp in current.items():
                    if self.previous.get(path)!=stamp:self.changes.append({'at':now,'path':path})
            self.baseline=True;self.previous=current;self.changes=self.changes[-80:]
            rev=hashlib.sha256(json.dumps(current,sort_keys=True).encode()).hexdigest()[:16]
            try:agent=json.loads((self.state/'worker.json').read_text(encoding='utf-8-sig'))
            except Exception:agent={}
            try:policy=json.loads((self.state/'window-policy.json').read_text())
            except Exception:policy={'limit':5,'open_windows':0}
            try:control=json.loads((self.state/'control.json').read_text(encoding='utf-8-sig'))
            except Exception:control={}
            events=[];logs=list(self.state.glob('events-*.jsonl'))
            if logs:
                log=max(logs,key=lambda p:p.name)
                try:
                    with log.open('rb') as f:
                        f.seek(max(0,log.stat().st_size-250000));lines=f.read().decode('utf-8',errors='replace').splitlines()
                    for line in lines[-100:]:
                        try:events.append(json.loads(line))
                        except ValueError:pass
                except OSError:pass
            self.cached={'name':self.name,'agent':{k:agent.get(k) for k in ['phase','turn','running']},'revision':rev,'files':files,'changes':self.changes,'events':clean(events),'window_policy':policy,'viewer_focused':control.get('viewer_focused',True)};self.at=time.monotonic();return self.cached
    def resolve(self,name):
        p=(self.output/name).resolve()
        if not p.is_relative_to(self.output) or not p.is_file():raise ValueError('Artifact unavailable')
        return p

def mesh_data(path):
    raw=path.read_bytes()
    if len(raw)>32*1024*1024:raise ValueError('Mesh is larger than the local preview limit')
    triangles=[]
    if path.suffix.lower()=='.obj':
        points=[]
        for line in raw.decode(errors='replace').splitlines():
            if line.startswith('v '):points.append(tuple(map(float,line.split()[1:4])))
            elif line.startswith('f '):
                ids=[int(x.split('/')[0])-1 for x in line.split()[1:]]
                for i in range(1,len(ids)-1):triangles.append([points[ids[0]],points[ids[i]],points[ids[i+1]]])
    elif len(raw)>=84 and 84+50*struct.unpack_from('<I',raw,80)[0]==len(raw):
        for off in range(84,len(raw),50):triangles.append([struct.unpack_from('<fff',raw,off+12+i*12) for i in range(3)])
    else:
        import re
        points=[tuple(map(float,m)) for m in re.findall(rb'vertex\s+([-\deE+.]+)\s+([-\deE+.]+)\s+([-\deE+.]+)',raw)];triangles=[points[i:i+3] for i in range(0,len(points)-2,3)]
    terrain=path.name.lower()=='terrain.obj'
    if terrain and triangles:
        # SRTM export stores x/y as grid indices and z as scaled elevation.
        # Fit display proportions explicitly; preserve the downloadable source.
        lo=[min(p[i] for tri in triangles for p in tri) for i in range(3)];hi=[max(p[i] for tri in triangles for p in tri) for i in range(3)];horizontal=max(hi[0]-lo[0],hi[1]-lo[1],1e-12);gain=.35*horizontal/max(hi[2]-lo[2],1e-12)
        triangles=[[(x,z*gain,-y) for x,y,z in tri] for tri in triangles]
    if not triangles:raise ValueError('No triangles found in saved mesh')
    if len(triangles)>200000:raise ValueError('Mesh is too detailed for the local preview')
    mins=[min(p[i] for tri in triangles for p in tri) for i in range(3)];maxs=[max(p[i] for tri in triangles for p in tri) for i in range(3)];center=[(a+b)/2 for a,b in zip(mins,maxs)];scale=2/max(1e-12,max(maxs[i]-mins[i] for i in range(3)));vertices=[]
    for tri in triangles:
        a,b,c=tri;u=[b[i]-a[i] for i in range(3)];v=[c[i]-a[i] for i in range(3)];n=[u[1]*v[2]-u[2]*v[1],u[2]*v[0]-u[0]*v[2],u[0]*v[1]-u[1]*v[0]];length=sum(x*x for x in n)**.5 or 1;n=[x/length for x in n]
        for p in tri:vertices.extend([(p[i]-center[i])*scale for i in range(3)]+n)
    return {'vertices':vertices,'triangles':len(triangles),'terrain':terrain,'preview_note':'Real SRTM mesh · display proportions normalized · drag to orbit' if terrain else 'Actual saved mesh · drag to orbit · wheel to zoom'}

class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self,*a):pass
    def send(self,status,body,kind='application/json'):
        if not isinstance(body,bytes):body=json.dumps(body,ensure_ascii=False).encode() if kind=='application/json' else body.encode()
        self.send_response(status);self.send_header('Content-Type',kind+('; charset=utf-8' if kind.startswith('text/') or kind=='application/json' else ''));self.send_header('Cache-Control','no-store, max-age=0');self.send_header('Pragma','no-cache');self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body)
    def do_POST(self):
        if self.path in ['/api/visual-error','/api/visual-ok']:
            if self.headers.get('Origin')!='http://__DGX_LOOPBACK__:8765':return self.send(403,{'error':'Local viewer only'})
            try:size=int(self.headers.get('Content-Length','0'))
            except ValueError:return self.send(400,{'error':'Invalid diagnostic size'})
            if not 0<size<=4096:return self.send(400,{'error':'Invalid diagnostic size'})
            try:d=json.loads(self.rfile.read(size))
            except (ValueError,UnicodeError):return self.send(400,{'error':'Invalid diagnostic JSON'})
            if not isinstance(d,dict):return self.send(400,{'error':'Expected object'})
            state=self.server.store.state
            record={'at':time.time(),'active':self.path.endswith('visual-error'),'message':clean(str(d.get('message',''))[:1800]),'path':str(d.get('path',''))[:200]}
            (state/'visual-error.json').write_text(json.dumps(record));return self.send(200,{'ok':True})
        if self.path!='/api/paint' or self.headers.get('Origin')!='http://__DGX_LOOPBACK__:8765':return self.send(403,{'error':'Local viewer only'})
        self.server.last_paint=time.monotonic();self.send(200,{'ok':True})
    def do_GET(self):
        parsed=urllib.parse.urlsplit(self.path);query=urllib.parse.parse_qs(parsed.query);store=self.server.store
        try:
            if parsed.path=='/':
                shell=Path(__file__).with_name('viewer.html');return self.send(200,shell.read_text(encoding='utf-8') if shell.exists() else PAGE,'text/html')
            if store.work.name=='windows-01' and parsed.path=='/factory-floor':
                return self.send(200,Path(__file__).with_name('factory-floor.html').read_bytes(),'text/html')
            if store.work.name=='windows-01' and parsed.path=='/api/factory-live':
                from factory_desktop import read_snapshot
                try:return self.send(200,read_snapshot(store.state))
                except (OSError,ValueError):return self.send(503,{'error':'Waiting for first factory snapshot'})
            if parsed.path=='/health':return self.send(200,{'ok':True,'viewer':'live-work-v2','renderer_age_seconds':round(time.monotonic()-getattr(self.server,'last_paint',self.server.started_at)),'pid':os.getpid()})
            if parsed.path=='/api/state':return self.send(200,store.snapshot())
            if parsed.path=='/api/file':
                p=store.resolve(query.get('path',[''])[0]);return self.send(200,{'text':clean(p.read_text(encoding='utf-8-sig',errors='replace')[:400000])})
            if parsed.path=='/api/mesh':return self.send(200,mesh_data(store.resolve(query.get('path',[''])[0])))
            if parsed.path.startswith('/output/'):
                p=store.resolve(urllib.parse.unquote(parsed.path[len('/output/'):]))
                if p.suffix.lower() not in {'.html','.css','.js','.json','.csv','.svg','.md','.txt','.py','.stl','.obj','.png','.jpg','.jpeg','.glb','.gltf'}:raise ValueError('Unsupported artifact')
                raw=p.read_bytes()
                if p.suffix.lower()=='.html':
                    text=raw.decode('utf-8-sig',errors='replace');hook="<script>(()=>{let failed=false;const path=PATH;function send(type,message){parent.postMessage({type,path,message},'*')}addEventListener('error',e=>{failed=true;send('artifact-render-error',String(e.message||'Resource failed')+' at line '+(e.lineno||0))});addEventListener('unhandledrejection',e=>{failed=true;send('artifact-render-error',String(e.reason).slice(0,1500))});addEventListener('load',()=>setTimeout(()=>{if(!failed)send('artifact-render-ok','')},2500))})();</script>".replace('PATH',json.dumps(str(p.relative_to(store.work/'deliverables/job-000000'))));i=text.lower().find('<script');i=i if i>=0 else text.lower().find('</body>');i=i if i>=0 else len(text);raw=(text[:i]+hook+text[i:]).encode()
                return self.send(200,raw,mimetypes.guess_type(p.name)[0] or 'application/octet-stream')
            self.send(404,{'error':'Not found'})
        except (ValueError,OSError,KeyError) as e:self.send(400,{'error':str(e)[:160]})
class ViewerServer(http.server.ThreadingHTTPServer):
    allow_reuse_address=False
    def server_bind(self):
        if os.name=='nt':self.socket.setsockopt(socket.SOL_SOCKET,socket.SO_EXCLUSIVEADDRUSE,1)
        super().server_bind()

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--work',required=True);p.add_argument('--state',required=True);p.add_argument('--name',required=True);a=p.parse_args();server=ViewerServer(('__DGX_LOOPBACK__',8765),Handler);server.daemon_threads=True;server.started_at=time.monotonic();server.store=WorkState(a.work,a.state,a.name)
    from window_budget import run
    threading.Thread(target=run,args=(a.state,a.work),daemon=True).start();server.serve_forever()
