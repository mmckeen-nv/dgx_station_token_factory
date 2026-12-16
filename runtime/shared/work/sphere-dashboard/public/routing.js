(()=>{
 const el=id=>document.getElementById(id),stage=el('universe'),keys=['glm',window.ModelCatalog?.gpt_oss?'gpt_oss':'glm_flash','kimi','deepseek','nemotron'],names={glm:'GLM 5.3',gpt_oss:'GPT-OSS 120B',glm_flash:'GLM 5.3 Flash',kimi:'Kimi K2.6',deepseek:'DeepSeek v4 Pro',nemotron:'Nemotron 3 Ultra'},short={glm:'GLM',gpt_oss:'GPT-OSS',glm_flash:'GLM',kimi:'Kimi',deepseek:'DeepSeek',nemotron:'Nemotron'},colors={request:'#6edbff',result:'#ff8caa',reasoning:'#c190ff',tool:'#ffcb72',output:'#58e7b0'};
 let publicPolicy=null;addEventListener('switchyard-policy-state',e=>publicPolicy=e.detail);
 let externalEnabled=false;
 let current=null,busy=false,opened=false,closing=false,selected='glm',yaw=.2,pitch=-.13,turn=0,lastAt=0,drag=null,lastInteraction=performance.now(),transition=null;
 const cloud=el('cloud-core');el('core').append(cloud);cloud.innerHTML='<svg viewBox="0 0 96 64" fill="none" aria-hidden="true"><path d="M27 54h45c12 0 19-8 19-18 0-11-9-19-20-19h-1C65 5 52 1 42 7c-7 3-11 9-12 16C17 19 6 28 6 39c0 9 8 15 21 15Z" stroke="currentColor" stroke-width="2" fill="currentColor" fill-opacity=".09"/></svg><span>NVIDIA Cloud</span>';
 const topButton=document.createElement('button');topButton.id='cloud-view-toggle';topButton.textContent='View NVIDIA Cloud Models';stage.append(topButton);
 const settings=document.createElement('section');settings.className='external-settings';settings.innerHTML='<h4>NVIDIA Switchyard</h4><a id="external-login" target="_blank" rel="noopener" hidden>Sign in to change routing ↗</a><label class="external-switch"><span>Allow external inference</span><input id="external-enabled" type="checkbox" aria-label="Allow external inference" disabled><i></i></label><label class="external-switch"><span>Use hosted models for local overflow</span><input id="external-overflow" type="checkbox" aria-label="Use hosted models for local overflow" disabled><i></i></label><p id="external-summary">Connecting to routing policy…</p><div class="external-actions"><button id="external-browse">View NVIDIA Cloud Models</button><button id="external-test">Test selected model</button><button id="external-rollback">Undo change</button></div><p id="external-feedback" role="status"></p><button type="button" id="external-cancel" hidden>Cancel pending change</button><details class="hosted-controls"><summary>Hosted model controls</summary><div class="hosted-controls-heading"><span>Per-model routing</span><button id="cloud-refresh" aria-label="Refresh hosted models">↻</button></div><div id="cloud-model-list"></div><p id="cloud-model-feedback" role="status"></p></details>';
 document.querySelector('.metric-assumptions>div').prepend(settings);
 const world=document.createElement('section');world.id='cloud-world';world.hidden=true;world.tabIndex=-1;world.setAttribute('aria-label','NVIDIA cloud model constellation');world.innerHTML='<section id="cloud-diagram" aria-label="Drag to orbit the NVIDIA cloud models"><canvas id="cloud-scene" aria-label="Three-dimensional cloud model constellation"></canvas><div id="cloud-labels"></div><button id="cloud-dgx-return" aria-label="Return to DGX Station View" title="Return to DGX Station View"></button><h1 id="cloud-view-title">NVIDIA Cloud Models</h1></section>';stage.append(world);
 const diagram=el('cloud-diagram'),canvas=el('cloud-scene'),ctx=canvas.getContext('2d'),labels=new Map();let W=0,H=0,layout=[];
 for(const key of keys){const n=document.createElement('div');n.className='cloud-model-label';n.innerHTML='<strong></strong><small></small>';el('cloud-labels').append(n);labels.set(key,n);}
 for(const label of labels.values())label.hidden=true;
 keys.splice(0);
 const centerLabel=document.createElement('div');centerLabel.id='cloud-dgx-label';centerLabel.innerHTML='<strong>DGX Station Agents</strong><small>Active fleet → Switchyard → provider</small>';el('cloud-labels').append(centerLabel);
 const models=()=>current?.models||[];
 const context=n=>Number.isFinite(n)?Math.round(n/1024)+'K context':'Context unverified';
 function renderModels(){const list=el('cloud-model-list');list.replaceChildren();for(const model of models()){const card=document.createElement('section');card.className='cloud-catalog-model'+(model.enabled?' in-use':'');card.dataset.model=model.key;const heading=document.createElement('label');heading.className='external-switch';const text=document.createElement('span');text.textContent=model.label;const input=document.createElement('input');input.type='checkbox';input.checked=!!model.enabled;input.disabled=busy||saving||desired!==null||current?.can_manage===false||(!model.available&&!model.enabled);input.setAttribute('aria-label','Enable '+model.label);input.onchange=()=>action('model',{model:model.key,enabled:input.checked});const track=document.createElement('i');heading.append(text,input,track);const detail=document.createElement('p');detail.textContent=context(model.context_window)+(Number.isFinite(model.max_output_tokens)?' · '+Math.round(model.max_output_tokens/1024)+'K output':'')+' · '+(model.max_concurrency||30)+' slots';const state=document.createElement('small');state.textContent=model.active?(model.enabled&&current.config.enabled?'':'Finishing ')+model.active+' active':!model.available?(model.validation_status||'Unavailable'):(model.enabled?(current.config.enabled?'Ready':'External routing disabled'):'Disabled');card.append(heading,detail,state);card.onclick=e=>{if(!e.target.closest('label,input')){selected=model.key;updateSelection();}};list.append(card);}updateSelection();}
 function updateSelection(){for(const card of el('cloud-model-list').children)card.classList.toggle('selected',card.dataset.model===selected);}
// Installed inside the routing view, alongside its existing model catalog and scene.
const master = el('external-enabled');
const login = el('external-login');
const cancelSignIn = el('external-cancel');
let desired = null, saving = false, loginUntil = 0;
let reading = false, generation = 0;
const delayed = 'Routing status is delayed. You can retry the switch.';

function feedback(message) {
 for (const id of ['external-feedback', 'cloud-model-feedback']) el(id).textContent = message;
}
function renderControls() {
 const config = current?.config;
 const signedOut = current?.can_manage === false;
 master.disabled = false;
 master.indeterminate = !config && desired === null;
 master.checked = desired ?? config?.enabled ?? false;
 master.setAttribute('aria-busy', String(saving));
 const locked = busy || saving || desired !== null || signedOut || !config;
 for (const id of ['external-overflow', 'external-test', 'external-rollback']) el(id).disabled = locked;
 el('external-rollback').disabled ||= !config?.revision;
 el('cloud-refresh').disabled = busy;
 login.hidden = !signedOut;
 cancelSignIn.hidden = !loginUntil;
 if (!config) return;
 el('external-overflow').checked = !!config.overflow_enabled;
 applyExternalVisibility(config.enabled === true);
 cloud.classList.toggle('external-off', !config.enabled);
 const selectedModels = models().filter(model => model.enabled);
 el('external-summary').textContent = config.enabled
  ? (current.provider_policy==='provider-first'?'Hosted models first':current.provider_policy==='escalation'?'Hosted escalation for difficult work':'Local models first') + ' · Cloud overflow ' + (config.overflow_enabled ? 'on' : 'off') + ' · ' + selectedModels.filter(model => model.available).length + ' of ' + selectedModels.length + ' selected hosted models available.'
  : 'External inference is off. Hosted model selections and overflow settings are saved.';
 renderModels();
}
function accept(data) {
 if (typeof data.config?.enabled !== 'boolean' || !Number.isInteger(data.config.revision)) throw Error('The board could not confirm the routing settings.');
 if (!current || data.config.revision >= current.config.revision) current = data;
 if(Array.isArray(current.models)){
  const rows=current.models.filter(row=>labels.has(row.key));
  keys.splice(0,keys.length,...rows.map(row=>row.key));
  for(const [key,label] of labels)label.hidden=!keys.includes(key);
  if(!keys.includes(selected))selected=keys[0];
  for(const row of rows){
   names[row.key]=row.label||row.id;
   short[row.key]=current.provider_preset==='custom'?row.id.split('/').pop().slice(0,9):short[row.key];
   if(current.provider_preset==='custom')window.ModelCatalog[row.key]={name:row.id,total:'',source:row.id,configured:true};
  }
  if(current.provider_preset==='custom'){
   cloud.querySelector('span').textContent='Inference provider';
   el('external-browse').textContent='View provider models';
   if(!opened)topButton.textContent='View provider models';
  }
  dispatchEvent(new CustomEvent('fleet-provider-registry',{detail:current}));
 }
 renderControls();
}
async function requestPolicy(url, init = {}) {
 const response = await fetch(url, {cache:'no-store', signal:AbortSignal.timeout(12000), ...init});
 const data = await response.json().catch(() => ({}));
 if (!response.ok) {
  const error = Error(data.error || 'Routing request failed (HTTP ' + response.status + ').');
  error.status = response.status;
  throw error;
 }
 return data;
}
function postAction(action, revision, options) {
 return requestPolicy('/api/routing', {
  method:'POST', headers:{'Content-Type':'application/json','X-Swarm-Action':'routing'},
  body:JSON.stringify({action,revision,options}),
  signal:AbortSignal.timeout(action === 'test' ? 110000 : 15000)
 });
}
function stopWaiting(message) {
 desired = null;
 loginUntil = 0;
 feedback(message);
 renderControls();
}
function waitForLogin(openLogin) {
 if (!legacyLocal) {
  stopWaiting('Open the operator dashboard to change routing.');
  if (openLogin) location.assign(login.href);
  return;
 }
 loginUntil ||= Date.now() + 180000;
 if (current) current = {...current, can_manage:false};
 feedback('Sign in to finish turning external inference ' + (desired ? 'on.' : 'off.'));
 renderControls();
 if (openLogin) login.click();
}
function retryable(error) {
 return !error.status || error.status >= 500 || (error.status === 409 && /configuration changed|operation is already running/i.test(error.message));
}
async function saveMaster() {
 if (saving || desired === null || loginUntil) return;
 saving = true;
 generation++;
 renderControls();
 try {
  if (!current) accept(await requestPolicy('/api/routing-view'));
  if (current.can_manage === false) { waitForLogin(false); return; }
  while (desired !== null) {
   const target = desired;
   feedback('Turning external inference ' + (target ? 'on…' : 'off…'));
   try {
    accept(await postAction(target ? 'enable' : 'disable', current.config.revision));
   } catch (error) {
    if (!retryable(error)) throw error;
    // An interrupted response can follow a committed write. Read the source of
    // truth before replaying this absolute setting or using a newer revision.
    accept(await requestPolicy('/api/routing'));
    if (target !== desired) continue;
    if (current.config.enabled !== target) accept(await postAction(target ? 'enable' : 'disable', current.config.revision));
   }
   if (target !== desired) continue;
   if (current.config.enabled !== target) throw Error('The router did not confirm the change. Try again.');
   desired = null;
   feedback(target ? 'External inference enabled.' : 'External inference disabled. Active requests will finish.');
  }
 } catch (error) {
  if (error.status === 401) waitForLogin(false);
  else stopWaiting(error.message || 'Could not reach the router. Try again.');
 } finally {
  saving = false;
  generation++;
  renderControls();
  if (!loginUntil) void refresh(true);
 }
}
async function refresh(manual = false) {
 if (reading || saving || (!manual && document.hidden)) return;
 const at = generation;
 reading = true;
 try {
  const data = await requestPolicy('/api/routing-view');
  if (at !== generation || saving) return;
  accept(data);
  if (loginUntil) {
   if (Date.now() >= loginUntil) stopWaiting('Sign-in timed out. Use the switch to try again.');
   else if (data.can_manage === true) { loginUntil = 0; void saveMaster(); }
  } else if (el('external-feedback').textContent === delayed) feedback('');
 } catch {
  if (at === generation && !saving && !loginUntil && !busy) feedback(delayed);
 } finally { reading = false; }
}
async function action(type, options) {
 if (busy || saving || desired !== null || !current || current.can_manage === false) return;
 busy = true;
 generation++;
 renderControls();
 feedback(type === 'test' ? 'Testing selected model…' : 'Applying routing change…');
 try {
  const result = await postAction(type, current.config.revision, options);
  if (result.config) accept(result);
  if (!saving && desired === null) feedback(type === 'test' ? (result.ok ? 'Connection and tool calls passed.' : 'Endpoint test failed.') : 'Routing policy updated.');
 } catch (error) {
  if (!saving && desired === null) feedback(error.message);
 } finally {
  busy = false;
  generation++;
  renderControls();
  void refresh(true);
 }
}
const loginAddress = new URL('/', location.href);
const legacyLocal = ['__DGX_LOOPBACK__','localhost','[::1]'].includes(loginAddress.hostname);
if (legacyLocal) {
 loginAddress.port = '13000';
 loginAddress.pathname = '/login';
} else {
 loginAddress.protocol = 'https:';
 loginAddress.port = document.querySelector('meta[name="operator-port"]')?.content || '24400';
 login.target = '_self';
 login.textContent = 'Operator sign in';
}
login.href = loginAddress.href;
master.onchange = () => {
 if (loginUntil) { stopWaiting('Routing change canceled.'); return; }
 desired = master.checked;
 if (current?.can_manage === false) waitForLogin(true);
 else void saveMaster();
};
cancelSignIn.onclick = () => stopWaiting('Routing change canceled.');
el('external-overflow').onchange = e => action('save', {overflow_enabled:e.target.checked});
el('external-test').onclick = () => action('test', {model:selected});
el('external-rollback').onclick = () => action('rollback');
el('cloud-refresh').onclick = () => refresh(true);
renderControls();
 const touch=()=>{lastInteraction=performance.now();window.OrbitalMotion?.noteInteraction();};addEventListener('scene-user-interaction',e=>lastInteraction=e.detail?.at??performance.now());
 const fade=document.createElement('div');fade.id='cloud-view-fade';fade.hidden=true;fade.setAttribute('aria-hidden','true');document.body.append(fade);
 function positionNavigation(){const bounds=stage.getBoundingClientRect(),center=opened?diagram.getBoundingClientRect().x-bounds.x+diagram.clientWidth/2:(stage.clientWidth-(stage.clientWidth<850?150:205))/2;topButton.style.left=center+'px';}
 function commitView(next){opened=next;world.hidden=!next;document.body.classList.toggle('cloud-focused',next);for(const n of document.querySelectorAll('#windows,#core,.orbit-controls'))n.inert=next;topButton.textContent=next?'Return to DGX Station View':el('external-browse').textContent;dispatchEvent(new CustomEvent('cloud-view-change',{detail:{open:next}}));resize();if(next){world.focus({preventScroll:true});refresh();}else topButton.focus({preventScroll:true});}
 async function changeView(next){if(next&&!externalEnabled)return;if(closing||opened===next)return;touch();closing=true;document.querySelector('.metric-assumptions').open=false;if(reduced()){commitView(next);closing=false;return;}fade.hidden=false;try{transition=fade.animate([{opacity:0},{opacity:1}],{duration:110,easing:'linear',fill:'forwards'});await transition.finished;commitView(next);transition=fade.animate([{opacity:1},{opacity:0}],{duration:110,easing:'linear',fill:'forwards'});await transition.finished;}finally{fade.hidden=true;fade.getAnimations().forEach(a=>a.cancel());transition=null;closing=false;if(!externalEnabled&&opened)commitView(false);}}
 function open(){return changeView(true);}
 function close(){return changeView(false);}
 function applyExternalVisibility(enabled){const changed=externalEnabled!==enabled;externalEnabled=enabled;document.body.classList.toggle('external-inference-enabled',enabled);for(const n of [cloud,topButton,el('external-browse')])n.hidden=!enabled;if(!enabled&&opened)close();if(changed)dispatchEvent(new CustomEvent('external-inference-visibility',{detail:{enabled}}));}
 window.ExternalInferenceUI={isEnabled:()=>externalEnabled};
 applyExternalVisibility(false);
 function pulsePortal(kind){if(!externalEnabled)return;const color=colors[kind]||colors.request;cloud.getAnimations().forEach(a=>a.cancel());cloud.animate([{filter:'brightness(1) drop-shadow(0 0 2px '+color+')'},{filter:'brightness(2) drop-shadow(0 0 16px '+color+')',offset:.18},{filter:'brightness(1) drop-shadow(0 0 2px '+color+')'}],{duration:550});}
 window.CloudUI={isOpen:()=>opened,open,close,pulsePortal};cloud.onclick=open;topButton.onclick=()=>opened?close():open();el('external-browse').onclick=open;el('cloud-dgx-return').onclick=close;el('cloud-dgx-return').addEventListener('pointerdown',e=>e.stopPropagation());for(const type of ['pointerdown','wheel','keydown'])world.addEventListener(type,touch,{passive:true});topButton.addEventListener('pointerdown',touch);
 addEventListener('keydown',e=>{if(opened){if(e.key==='Escape')close();if(!e.target.closest('.metric-assumptions'))e.stopImmediatePropagation();}},true);
 diagram.addEventListener('pointerdown',e=>{if(e.target.closest('button,input'))return;drag={x:e.clientX,y:e.clientY,yaw,pitch};diagram.setPointerCapture(e.pointerId);});diagram.addEventListener('pointermove',e=>{if(!drag)return;touch();yaw=drag.yaw+(e.clientX-drag.x)*.005;pitch=Math.max(-1.35,Math.min(1.35,drag.pitch+(e.clientY-drag.y)*.004));});diagram.addEventListener('pointerup',()=>drag=null);diagram.addEventListener('pointercancel',()=>drag=null);
 const packets=[],sessions=new Map(),seen=new Set(),pulses=new Map();let dgxPulse=null,machineMasks=[];
 document.addEventListener('visibilitychange',()=>{if(document.hidden){packets.length=0;sessions.clear();}});addEventListener('cloud-stream-state',e=>{if(!e.detail.connected){packets.length=0;sessions.clear();}});
 function modelKey(value){if(keys.includes(value))return value;const m=models().find(m=>m.id===value);return m?.key||null;}
 addEventListener('cloud-inference-event',({detail:e})=>{if(!externalEnabled)return;const key=modelKey(e.model);if(!key||seen.has(e.id))return;seen.add(e.id);if(seen.size>4096)seen.delete(seen.values().next().value);const id=e.id.split(':')[0],now=e.clientAt??performance.now();if(colors[e.kind]&&!['request','result'].includes(e.kind))pulses.set(key,{at:now,kind:e.kind});let s=sessions.get(id);if(e.kind==='request'||e.kind==='result'){if(!s){s={worker:e.worker,model:key,start:now,lastOutput:-Infinity,complete:false,seed:CloudMotion.hash(id),orbit:randomOrbit()};sessions.set(id,s);packets.push({session:s,kind:e.kind,direction:'in',at:now,duration:1000});}}else if(e.kind==='complete'){if(s)s.complete=true;}else if(colors[e.kind]){if(!s){s={worker:e.worker,model:key,start:now-1000,lastOutput:-Infinity,complete:false,seed:CloudMotion.hash(id),orbit:randomOrbit()};sessions.set(id,s);}if(now-s.lastOutput>433){s.lastOutput=now;const at=Math.max(now,s.start+1050);s.releaseAt=s.releaseAt??at;packets.push({session:s,kind:e.kind,direction:'out',at,duration:1900,releaseElapsed:at-s.start});pulsePortal(e.kind);}}
  while(packets.length>270)packets.shift();for(const[k,v]of sessions)if(now-v.start>600000||(v.complete&&now-v.start>15000))sessions.delete(k);
 });
 function reduced(){return matchMedia('(prefers-reduced-motion: reduce)').matches;}
 function cloudFrame(){const top=105,height=Math.max(1,H-top),center={x:W/2,y:top+height*.46,z:0};return{top,height,center};}
 function resize(){positionNavigation();if(!opened)return;W=diagram.clientWidth;H=diagram.clientHeight;el('cloud-dgx-return').style.top=cloudFrame().center.y+'px';const d=Math.min(devicePixelRatio,2);canvas.width=Math.max(1,Math.round(W*d));canvas.height=Math.max(1,Math.round(H*d));ctx.setTransform(d,0,0,d,0,0);}const viewResize=new ResizeObserver(resize);viewResize.observe(diagram);viewResize.observe(stage);resize();
 const mesh=CloudMotion.triangularMesh();let frameMesh=[],meshKey='';const glows=Object.fromEntries(Object.entries(colors).map(([kind,color])=>{const c=document.createElement('canvas');c.width=c.height=32;const x=c.getContext('2d'),g=x.createRadialGradient(16,16,0,16,16,16);g.addColorStop(0,color+'cc');g.addColorStop(1,color+'00');x.fillStyle=g;x.fillRect(0,0,32,32);return[kind,c];}));
 function sphere(node,model,now){const enabled=current?current.config.enabled&&model.enabled:publicPolicy?.externalEnabled&&publicPolicy.models?.find(m=>m.key===model.key)?.enabled,alpha=enabled?1:.5,pulse=pulses.get(model.key),strength=pulse?Math.max(0,1-(now-pulse.at)/600):0,r=node.r;ctx.save();ctx.translate(node.x,node.y);const gradient=ctx.createRadialGradient(-r*.3,-r*.35,0,0,0,r);gradient.addColorStop(0,enabled?'#264766':'#243540');gradient.addColorStop(.65,enabled?'#10283e':'#14202b');gradient.addColorStop(1,enabled?'#081725':'#283b4b');ctx.globalAlpha=alpha;ctx.fillStyle=gradient;ctx.beginPath();ctx.arc(0,0,r,0,Math.PI*2);ctx.fill();
  if(strength){ctx.shadowColor=colors[pulse.kind];ctx.shadowBlur=20*strength;ctx.strokeStyle=colors[pulse.kind];ctx.globalAlpha=strength;ctx.lineWidth=2;ctx.beginPath();ctx.arc(0,0,r+2,0,Math.PI*2);ctx.stroke();ctx.shadowBlur=0;}
  const tris=frameMesh;
  for(const tri of tris){ctx.beginPath();tri.points.forEach((p,i)=>i?ctx.lineTo(p.x*r,p.y*r):ctx.moveTo(p.x*r,p.y*r));ctx.closePath();ctx.globalAlpha=alpha*(.035+tri.z*.07);ctx.fillStyle=strength?colors[pulse.kind]:'#96baf1';ctx.fill();ctx.strokeStyle='#b4c9ff';ctx.globalAlpha=alpha*(.25+tri.z*.38);ctx.lineWidth=.55;ctx.stroke();}ctx.globalAlpha=alpha;ctx.fillStyle='#e2edff';ctx.textAlign='center';ctx.font='600 '+(model.key==='nemotron'?15:model.key==='deepseek'?17:23)+'px "NVIDIA Sans",sans-serif';ctx.fillText(short[model.key],0,2);ctx.font='8px "NVIDIA Sans",sans-serif';ctx.fillStyle='#b3c8e6';ctx.fillText(current?.provider_preset==='custom'?'':model.key==='glm'?'5.3':model.key==='gpt_oss'?'120B':model.key==='glm_flash'?'5.3 FLASH':model.key==='kimi'?'K2.6':model.key==='deepseek'?'V4 PRO':'3 ULTRA',0,19);ctx.restore();
 }
 function cube(now,c){const angle=yaw*.35+turn*.4,p=.26+pitch*.3,verts=[];for(const z of[-1,1])for(const y of[-1,1])for(const x of[-1,1]){const v=CloudMotion.rotate({x:x*61,y:y*61,z:z*61},angle,p);verts.push({x:c.x+v.x,y:c.y+v.y,z:v.z});}const faces=[[0,1,3,2],[4,6,7,5],[0,4,5,1],[2,3,7,6],[0,2,6,4],[1,5,7,3]].map(ids=>({ids,z:ids.reduce((n,i)=>n+verts[i].z,0)/4})).sort((a,b)=>a.z-b.z),pulse=dgxPulse,strength=pulse?Math.max(0,1-(now-pulse.at)/650):0;
  for(const face of faces){ctx.beginPath();face.ids.forEach((i,j)=>j?ctx.lineTo(verts[i].x,verts[i].y):ctx.moveTo(verts[i].x,verts[i].y));ctx.closePath();ctx.fillStyle='rgba(110,180,195,.025)';ctx.fill();ctx.strokeStyle=strength?colors[pulse.kind]:'rgba(169,219,220,'+(face.z>0?.42:.16)+')';ctx.globalAlpha=strength?Math.max(.35,strength):1;ctx.lineWidth=.8;ctx.stroke();}ctx.globalAlpha=1;
  // Actual rotated chassis prisms share the transparent enclosure's camera.
  machineMasks=[];const project=p=>{const q=CloudMotion.rotate(p,angle,pitch*.3+.26);return{x:c.x+q.x,y:c.y+q.y,z:q.z};},panels=[],front=CloudMotion.rotate({x:0,y:0,z:1},angle,pitch*.3+.26).z>0;
  for(let i=0;i<3;i++){const y=-26+i*26,vs=[];for(const z of[-22,22])for(const yy of[-9,9])for(const x of[-34,34])vs.push(project({x,y:y+yy,z}));machineMasks.push({points:CloudMotion.hull(vs),z:vs.reduce((n,p)=>n+p.z,0)/vs.length});for(const ids of [[0,1,3,2],[4,6,7,5],[0,4,5,1],[2,3,7,6],[0,2,6,4],[1,5,7,3]])panels.push({vs,ids,z:ids.reduce((n,j)=>n+vs[j].z,0)/4});}
  for(const face of panels.sort((a,b)=>a.z-b.z)){ctx.beginPath();face.ids.forEach((j,k)=>k?ctx.lineTo(face.vs[j].x,face.vs[j].y):ctx.moveTo(face.vs[j].x,face.vs[j].y));ctx.closePath();ctx.fillStyle=face.z>0?'#17343d':'#101e29';ctx.fill();ctx.strokeStyle=strength?colors[pulse.kind]:'#95bdc5';ctx.lineWidth=.8;ctx.stroke();}
  if(front)for(let i=0;i<3;i++){const y=-26+i*26,a=project({x:-26,y,z:23}),b=project({x:8,y,z:23}),led=project({x:24,y,z:23});ctx.strokeStyle='#a7cbd0';ctx.beginPath();ctx.moveTo(a.x,a.y);ctx.lineTo(b.x,b.y);ctx.stroke();ctx.fillStyle=strength?colors[pulse.kind]:'#a5d682';ctx.beginPath();ctx.arc(led.x,led.y,1.7,0,Math.PI*2);ctx.fill();}

 }
 function clipDepth(z,box,nodes,c){for(const node of nodes)if(node.z>z){const dx=box.x+box.w/2-node.x,dy=box.y+box.h/2-node.y;if(Math.abs(dx)>node.r+box.w||Math.abs(dy)>node.r+box.h)continue;ctx.beginPath();ctx.rect(0,0,W,H);ctx.moveTo(node.x+node.r,node.y);ctx.arc(node.x,node.y,node.r,0,Math.PI*2);ctx.clip('evenodd');}for(const mask of machineMasks)if(z<mask.z){ctx.beginPath();ctx.rect(0,0,W,H);mask.points.forEach((p,i)=>i?ctx.lineTo(p.x,p.y):ctx.moveTo(p.x,p.y));ctx.closePath();ctx.clip('evenodd');}}
 function waiting(elapsed,node,c,s){const p=waitingPoint(elapsed,node,{x:c.x,y:c.y,z:0},{radius:node.r+8,...s.orbit,depthScale:1});p.z+=(node.z||0)*Math.min(1,elapsed/900);p.scale=1;return p;}
 function packetPoint(packet,now,node,c){const age=(now-packet.at)/packet.duration,s=packet.session;if(packet.direction==='in')return waiting(Math.max(0,now-s.start),node,c,s);const end=CloudMotion.spiral(0,c,s.seed,65);if(age<.65){const start=waiting(packet.releaseElapsed,node,c,s),before=waiting(Math.max(0,packet.releaseElapsed-1),node,c,s),after=waiting(packet.releaseElapsed+1,node,c,s);return CloudMotion.curve(age/.65,start,before,after,end,packet.duration*.65);}return CloudMotion.spiral((age-.65)/.35,c,s.seed,65);}
 function packet(packet,now,node,c,nodes){const age=(now-packet.at)/packet.duration;if(age<0)return;const s=packet.session;if(packet.direction==='in'&&s.releaseAt!==undefined&&now>=s.releaseAt)return;if(packet.direction==='out'&&age>=1){if(!packet.arrived&&age<1.15){packet.arrived=true;dgxPulse={at:now,kind:packet.kind};}return;}if(packet.direction==='in'&&now-s.start>=900&&!packet.arrived){packet.arrived=true;if(now-s.start<1600){pulses.set(s.model,{at:now,kind:packet.kind});pulsePortal(packet.kind);}}
  const color=colors[packet.kind]||colors.output;ctx.strokeStyle=color;ctx.lineWidth=2;ctx.lineCap='round';for(let i=10;i>0;i--){const a=packetPoint(packet,now-i*14,node,c),b=packetPoint(packet,now-(i-1)*14,node,c);ctx.save();clipDepth((a.z+b.z)/2,{x:Math.min(a.x,b.x)-2,y:Math.min(a.y,b.y)-2,w:Math.abs(a.x-b.x)+4,h:Math.abs(a.y-b.y)+4},nodes,c);ctx.globalAlpha=(1-i/11)*.65*(a.scale??1);ctx.beginPath();ctx.moveTo(a.x,a.y);ctx.lineTo(b.x,b.y);ctx.stroke();ctx.restore();}const h=packetPoint(packet,now,node,c),scale=h.scale??1;if(scale<=0)return;ctx.save();clipDepth(h.z,{x:h.x-14,y:h.y-14,w:28,h:28},nodes,c);ctx.globalAlpha=scale;ctx.drawImage(glows[packet.kind]||glows.output,h.x-13,h.y-13,26,26);ctx.fillStyle=color;ctx.beginPath();ctx.arc(h.x,h.y,3.4*scale,0,Math.PI*2);ctx.fill();ctx.restore();}
 function draw(now){requestAnimationFrame(draw);if(document.hidden){lastAt=now;return;}const delta=lastAt?Math.min(.05,(now-lastAt)/1000):0;lastAt=now;for(let i=packets.length-1;i>=0;i--){const p=packets[i];if(p.direction==='out'&&now-p.at>p.duration+150||p.direction==='in'&&(p.session.releaseAt!==undefined&&now>p.session.releaseAt||p.session.complete&&now-p.at>3500))packets.splice(i,1);}if(!opened)return;const paused=stage.classList.contains('motion-paused')||reduced();const idle=window.OrbitalMotion?.idleFor()??now-lastInteraction;if(!paused&&!drag&&idle>=10000){const ramp=Math.min(1,(idle-10000)/1200);turn+=delta*.024*ramp*ramp*(3-2*ramp);}ctx.clearRect(0,0,W,H);const frame=cloudFrame();layout=CloudMotion.constellation(W,frame.height,yaw,pitch,turn,keys.length).map(n=>({...n,r:n.r*1.32,y:n.y+frame.top}));const key=yaw+':'+pitch+':'+turn;if(key!==meshKey){meshKey=key;frameMesh=mesh.map(tri=>tri.map(p=>CloudMotion.rotate(p,yaw+turn*.4,pitch))).map(points=>({points,z:points.reduce((s,p)=>s+p.z,0)/3})).filter(t=>t.z>0).sort((a,b)=>a.z-b.z);}const c=frame.center,all=models(),nodes=layout.map((n,i)=>({...n,key:keys[i]}));
  for(const n of nodes){ctx.beginPath();ctx.moveTo(c.x,c.y);ctx.quadraticCurveTo((c.x+n.x)/2+15,(c.y+n.y)/2-15,n.x,n.y);ctx.strokeStyle='#7096d326';ctx.lineWidth=.7;ctx.stroke();}
  for(const n of nodes.filter(n=>n.z<0).sort((a,b)=>a.z-b.z))sphere(n,all.find(m=>m.key===n.key),now);cube(now,c);for(const n of nodes.filter(n=>n.z>=0).sort((a,b)=>a.z-b.z))sphere(n,all.find(m=>m.key===n.key),now);
  for(const n of nodes){const label=labels.get(n.key);label.style.transform=`translate(${n.x}px,${n.y+n.r+16}px)`;label.style.opacity=String(.5+(n.depth+1)*.25);const spec=window.ModelCatalog[n.key];label.firstChild.textContent=(n.key==='gpt_oss'&&spec.total?'GPT-OSS':names[n.key])+(spec.total?' · '+spec.total:'');label.lastChild.textContent=spec.active?spec.active+' active parameters':(spec.total?'Total parameters':(all.find(m=>m.key===n.key)?.id||''));label.title=spec.source;}
  centerLabel.style.transform=`translate(${c.x}px,${c.y+97}px)`;
  if(!paused)for(const p of packets){const n=nodes.find(n=>n.key===p.session.model);if(n)packet(p,now,n,c,nodes);}for(let i=packets.length-1;i>=0;i--){const p=packets[i];if(p.direction==='out'&&now-p.at>p.duration+150||p.direction==='in'&&(p.session.releaseAt!==undefined&&now>p.session.releaseAt||p.session.complete&&now-p.at>3500))packets.splice(i,1);}ctx.globalAlpha=1;
 }
 addEventListener('focus',()=>refresh(true));
 addEventListener('online',()=>refresh(true));
 document.addEventListener('visibilitychange',()=>{if(!document.hidden)refresh(true);});
 document.querySelector('.metric-assumptions').addEventListener('toggle',e=>{if(e.currentTarget.open)refresh(true);});
 requestAnimationFrame(draw);refresh();setInterval(refresh,5000);
})();
