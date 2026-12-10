'use strict';
const $=id=>document.getElementById(id), stage=$('universe'),canvas=$('space'),ctx=canvas.getContext('2d'),flightCanvas=$('flights'),flightCtx=flightCanvas.getContext('2d');
// Configured model cards determine layout; health must never hide an available peer.
let dualCore=document.querySelectorAll('#core > .model-body:not(.cloud-portal)').length>1;document.body.classList.toggle('dual-core',dualCore);const externalModels=new Set(['glm','glm_flash','kimi','deepseek','nemotron']);
const localMotion={entry:560,orbitMs:1250,exit:850};
addEventListener('model-registry-change',({detail})=>{
 const models=detail.models.filter(model=>model.configured);

 document.body.classList.toggle('single-local-model',models.length===1);
});
const cards=new Map(), particles=[], seen=new Map(), constellationOrder=new Map();let fleet=[],yaw=.2,pitch=-.13,zoom=1,focused=null,drag=null,moved=false,connected=false,lastSample=0,paused=matchMedia('(prefers-reduced-motion: reduce)').matches,frame=0,W=0,H=0,dpr=1;
// Stop at either pole without flipping the sphere over.
const pitchLimit=Math.PI/2, clampPitch=value=>Math.max(-pitchLimit,Math.min(pitchLimit,value));
const palette={request:'#6edbff',output:'#58e7b0',reasoning:'#c190ff',tool:'#ffcb72',result:'#ff8caa'};
// Reuse tiny glow textures instead of running a blur for every trail segment.
const flightColors={...palette,pending:'#a8bad3'};
const packetGlows=Object.fromEntries(Object.entries(flightColors).map(([kind,color])=>{
 const sprite=document.createElement('canvas');sprite.width=sprite.height=40;
 const paint=sprite.getContext('2d'),glow=paint.createRadialGradient(20,20,1,20,20,20);
 glow.addColorStop(0,color);glow.addColorStop(.18,color+'bb');glow.addColorStop(1,color+'00');
 paint.fillStyle=glow;paint.fillRect(0,0,40,40);return [kind,sprite];
}));
let sceneKey='',sceneVersion=0;const positions=new Map(),windowRects=new Map();
let eventClockOffset=0;
const externalReleaseTimes=new Map();const pendingRequests=new Map(),reconcileFleet=createFleetContinuity();
document.addEventListener('visibilitychange',()=>{if(document.hidden)deferWaitingExpiry(pendingRequests,performance.now());});
function clearWaiting(){for(const packet of pendingRequests.values())packet.doneAt=performance.now();pendingRequests.clear();}
const realtime=new EventSource('/api/traffic-stream'),receivedEvents=new Set();
realtime.addEventListener('ready',event=>{dispatchEvent(new CustomEvent('cloud-stream-state',{detail:{connected:true}}));swarmActivity.connection(true);eventClockOffset=Date.now()-JSON.parse(event.data).serverNow;$('latest').textContent='Realtime traffic connected · waiting for activity';});
const joiningFlights=new Map();
realtime.addEventListener('inflight',event=>{
 const snapshot=JSON.parse(event.data),outstanding=new Set(snapshot.map(e=>e.request_id));
 joiningFlights.clear();
 for(const [id,p] of pendingRequests){
  if(!outstanding.has(id)){p.doneAt=performance.now();pendingRequests.delete(id);}
  else delete p.reconnectExpiresAt;
 }
 for(const e of snapshot)if(!pendingRequests.has(e.request_id))joiningFlights.set(e.request_id,e);
});
function restoreVisibleFlights(){
 if(paused||document.hidden||!cards.size||!window.ActiveModelRegistry)return;
 for(const [id,e] of joiningFlights){
  joiningFlights.delete(id);
  if(!positions.has(e.worker)||window.ActiveModelRegistry[e.model]?.configured===false)continue;
  const elapsed=Math.max(0,Date.now()-eventClockOffset-e.at);
  const packet={id:e.worker,kind:e.kind,at:performance.now()-elapsed,life:1250,waiting:true,arrived:true,requestId:id,model:e.model};
  pendingRequests.set(id,packet);particles.push(packet);
 }
 limitParticles(particles,pendingRequests);
}
// The server measures in 16-token groups. Use its cumulative watermark so
// batching SSE events cannot multiply launches or replay old progress on reconnect.
function replyWeight(event){
 if(event.kind==='reply_start')return 1;
 const groups=event.groups, tokens=event.meter_tokens;
 if(!Number.isSafeInteger(groups)||groups<1||!Number.isSafeInteger(tokens)||tokens<1)return 0;
 const end=Math.floor((tokens-1)/16), begin=Math.max(0,end-groups);
 return Math.floor(end/4)-Math.floor(begin/4);
}
function addOrbitingReply(event,weight,now){
 const hold=1150+300*CloudMotion.hash(event.request_id||event.id);
 const flight=680;
 particles.push({id:event.worker,requestId:event.request_id,model:event.model,kind:'output',
  replyOrbit:true,tokenGroups:weight,at:now,life:hold+flight,
  orbit:{tilt:-.28,flatten:.78,orbitArc:Math.PI*2,orbitShare:hold/(hold+flight),aimTangent:true}});
 limitParticles(particles,pendingRequests);
}
realtime.onmessage=event=>{
 let e;try{e=JSON.parse(event.data);}catch{return;}
 const streamPacket=e.kind==='reply_start'||e.kind==='reply_progress';
 const countedAtFinish=e.kind==='output'&&e.reply_started;
 const weight=streamPacket?replyWeight(e):0;
 const age=Date.now()-eventClockOffset-e.at;
 const fresh=age>=-250&&age<=1500;
 if(externalModels.has(e.model)&&fresh&&!document.hidden&&!countedAtFinish&&(!streamPacket||weight>0))
  dispatchEvent(new CustomEvent('cloud-inference-event',{detail:{...e,kind:streamPacket?'output':e.kind,clientAt:performance.now()-Math.max(0,age)}}));
 if(!trafficInbound(e.kind))joiningFlights.delete(e.request_id);
 if(!cards.has(e.worker)){if(fresh)swarmActivity.event(e);return;}
 if((!streamPacket&&!palette[e.kind]&&e.kind!=='complete'&&e.kind!=='tool_call')||receivedEvents.has(e.id))return;
 receivedEvents.add(e.id);if(receivedEvents.size>2048)receivedEvents.delete(receivedEvents.values().next().value);
 if(streamPacket){
  const waiting=pendingRequests.get(e.request_id);
  if(waiting){waiting.doneAt=performance.now();pendingRequests.delete(e.request_id);}
  if(fresh&&!document.hidden&&!paused&&window.ActiveModelRegistry?.[e.model]?.configured!==false){
   if(weight>0)addOrbitingReply(e,weight,performance.now());
  }
  return;
 }
 // A streamed reply was already animated as its chunks arrived. Only the
 // successful completion increments the reply counter.
 if(countedAtFinish){if(fresh)swarmActivity.event(e);return;}
 if(e.kind==='output'){
  const pending=pendingRequests.get(e.request_id||e.id.split(':')[0]);
  if(pending){pending.doneAt=performance.now();pendingRequests.delete(pending.requestId);}
  if(fresh){
   swarmActivity.event(e);
   if(!paused&&!document.hidden&&window.ActiveModelRegistry?.[e.model]?.configured!==false)
    addOrbitingReply(e,1,performance.now());
  }
  return;
 }
 if(e.kind==='tool_call'){
  if(age>=-250&&age<=1500){
   swarmActivity.event(e);
   if(!document.hidden&&!paused&&window.ActiveModelRegistry?.[e.model]?.configured!==false){
    const stagger=Math.min(7,Number(e.id.split(':').pop())||0)*85;
    emit(e.worker,'tool',1,'tool call',performance.now()+stagger,e.model);
   }
  }
  return;
 }
 const requestId=e.id.split(':')[0],waiting=pendingRequests.get(requestId);
 const response=!trafficInbound(e.kind)&&e.kind!=='complete';
 const live=fresh&&!document.hidden&&!paused;
 let released=false;
 if(waiting&&(!trafficInbound(e.kind)||waiting.model!==e.model)){
  if(response&&live&&waiting.model===e.model&&externalModels.has(e.model)){const at=Math.max(performance.now(),externalReleaseTimes.get(requestId)||performance.now());particles.push({id:waiting.id,kind:e.kind,at,life:1400,waiting:false,model:e.model});waiting.doneAt=at;released=true;}
  else if(response&&live&&waiting.model===e.model)released=releaseWaitingPacket(waiting,e.kind,performance.now(),localMotion.exit);
  else waiting.doneAt=performance.now();
  pendingRequests.delete(requestId);
 }
 if(e.kind==='complete'){externalReleaseTimes.delete(requestId);return;}
 if(age< -250||age>1500)return;
 swarmActivity.event(e);
 if(window.ActiveModelRegistry?.[e.model]?.configured===false||!(['beam','flint'].includes(e.model)||externalModels.has(e.model))||document.hidden||paused)return;
 let at=performance.now()-Math.max(0,age);if(externalModels.has(e.model)&&!trafficInbound(e.kind))at=Math.max(at,externalReleaseTimes.get(requestId)||at);
 if(trafficInbound(e.kind)){
  const packet={id:e.worker,kind:e.kind,at,life:externalModels.has(e.model)?1700:1250,waiting:true,requestId,model:e.model};if(externalModels.has(e.model)){externalReleaseTimes.set(requestId,at+1700);if(externalReleaseTimes.size>1024)externalReleaseTimes.delete(externalReleaseTimes.keys().next().value);}
  if(waiting)waiting.doneAt=performance.now();pendingRequests.set(requestId,packet);particles.push(packet);limitParticles(particles,pendingRequests);
 }else if(!released)emit(e.worker,e.kind,1,'live event',at,e.model);
};
realtime.onerror=()=>{dispatchEvent(new CustomEvent('cloud-stream-state',{detail:{connected:false}}));swarmActivity.connection(false);deferWaitingExpiry(pendingRequests,performance.now());$('latest').textContent='Realtime traffic reconnecting…';};
let vmWorkerCache=[],windowsWorkerCache=[];
function vmConstellation(agents){return agents;}

const nativeSamples=new Map();
addEventListener('message',event=>{if(event.origin!==location.origin||event.data?.type!=='sphere-native-activity'||Math.abs(Date.now()-event.data.at)>5000)return;const card=[...cards.values()].find(c=>c.iframe?.contentWindow===event.source),kind=nativeActivityKind(event.data.eventType);if(!card||!kind)return;nativeSamples.set(card.a.id+':'+kind,performance.now());});
addEventListener('message',event=>{if(event.origin!==location.origin||event.data?.type!=='sphere-follow-session')return;const c=[...cards.values()].find(c=>c.iframe?.contentWindow===event.source);if(!c)return;c.follow=event.data;updateWindowStatus(c);});
function updateWindowStatus(c){if(c.a.viewKind==='vm-desktop'){c.note.textContent=c.a.currentWork;return;}if(c.a.telemetryStale){c.note.textContent='Status delayed · retaining current session';return;}if(!!c.a.viewKind){c.note.textContent=c.a.status+' · '+c.a.active_requests+' active inference · '+c.a.currentWork;return;}c.note.textContent=c.follow?(c.follow.sessionId?((c.follow.recent?'Following recent session':'Latest recorded session · idle')+' · '+c.follow.sessionId):'No recorded sessions yet'):(c.a.status||'ready')+' · '+(c.a.currentWork||'Native UI available');}
// Only assistant text already loaded by the native session view is used here.
const rainColumns=new Map(),corePulse={card:$('core')};
addEventListener('message',event=>{
 if(event.origin!==location.origin||event.data?.type!=='sphere-agent-text'||typeof event.data.text!=='string')return;
 const c=[...cards.values()].find(c=>c.iframe?.contentWindow===event.source);if(!c)return;
 feedAgentText(c,event.data.text);
});
function feedAgentText(c,raw){
 const text=raw.replace(/[\u0000-\u001f]/g,' ').trim().slice(-1600);if(!text)return;
 const snippet=c.a.id+(c.a.counts?' / recorded worker output\n':' / latest recorded assistant text\n')+text;
 if(rainColumns.get(c.a.id)===snippet)return;
 rainColumns.set(c.a.id,snippet);
 const sources=[...rainColumns.values()],rain=$('agent-rain');
 // Fill the entire width even when only a few agents have recorded replies.
 for(let index=0;index<12;index++){
  let column=rain.children[index];
  if(!column){
   column=element('div','agent-rain-column');const duration=45+index%5*7;
   column.style.left=(index*100/12)+'%';column.style.animationDuration=duration+'s';
   column.style.animationDelay=(-duration*((index*.618+.2)%1))+'s';rain.append(column);
  }
  const content=sources[index%sources.length];if(column.textContent!==content)column.textContent=content;
 }
}
const hexCanvas=$('core-hex'),hexCtx=hexCanvas.getContext('2d'),hexCells=[];
// Wrap a honeycomb lattice around a sphere; use the same camera rotation as the fleet.
for(let col=-13;col<=13;col++)for(let row=-7;row<=7;row++){
 const step=.18,lon=col*1.5*step,lat=(row+(col%2)/2)*Math.sqrt(3)*step;
 if(Math.abs(lon)>Math.PI||Math.abs(lat)>Math.PI/2-.13)continue;
 const vertices=Array.from({length:6},(_,i)=>{const a=i*Math.PI/3,u=lon+Math.cos(a)*step,v=lat+Math.sin(a)*step;return {x:Math.cos(v)*Math.cos(u),y:Math.sin(v),z:Math.cos(v)*Math.sin(u)};});hexCells.push(vertices);
}
const modelSurfaces=[...document.querySelectorAll('.model-body:not(.cloud-portal)')].map(body=>{
 const label=element('div','model-label');
 for(const node of [...body.children])label.append(node);
 const surface=element('canvas','model-hex');surface.width=surface.height=192;surface.setAttribute('aria-hidden','true');
 body.append(surface,label);
 return {surface,label,color:body.classList.contains('flint-body')?'136,255,211':'154,192,255'};
});
let lastHexRotation='';
function drawCoreHex(){const key=Math.round(yaw*170)+':'+Math.round(pitch*170);if(key===lastHexRotation)return;lastHexRotation=key;const h=hexCtx;h.setTransform(2,0,0,2,0,0);h.clearRect(0,0,176,176);h.save();h.beginPath();h.arc(88,88,86,0,Math.PI*2);h.clip();
 for(const cell of hexCells){const points=cell.map(p=>rotate(p.x,p.y,p.z)),depth=points.reduce((n,p)=>n+p.z,0)/6;if(depth<=0)continue;
  h.beginPath();points.forEach((p,i)=>{const x=88+p.x*85,y=88+p.y*85;i?h.lineTo(x,y):h.moveTo(x,y);});h.closePath();h.fillStyle=`rgba(93,161,255,${.025+depth*.035})`;h.fill();h.strokeStyle=`rgba(139,210,255,${.15+depth*.38})`;h.lineWidth=.65;h.stroke();
 }h.restore();
 // Render the same spherical surface onto each model, with its own color.
 for(const {surface,color} of modelSurfaces){
  const paint=surface.getContext('2d');paint.setTransform(192/176,0,0,192/176,0,0);paint.clearRect(0,0,176,176);
  paint.drawImage(hexCanvas,0,0,176,176);
  paint.globalCompositeOperation='source-in';paint.fillStyle=`rgb(${color})`;paint.fillRect(0,0,176,176);paint.globalCompositeOperation='source-over';
 }
}
const stars=Array.from({length:160},(_,i)=>({x:((i*127.71)%997)/997,y:((i*93.17)%991)/991,r:i%5===0?1.2:.6}));
let constellationWindowSize=1;
try{const saved=Number(localStorage.getItem('constellation-window-size'));if(Number.isFinite(saved)&&saved>=.5&&saved<=2)constellationWindowSize=saved;}catch{}
const windowSizeSlider=$('window-size'),windowSizeValue=$('window-size-value');
function showWindowSize(){windowSizeSlider.value=String(Math.round(constellationWindowSize*100));windowSizeValue.value=windowSizeSlider.value+'%';}
showWindowSize();
windowSizeSlider.addEventListener('input',()=>{constellationWindowSize=Number(windowSizeSlider.value)/100;showWindowSize();sceneVersion++;try{localStorage.setItem('constellation-window-size',String(constellationWindowSize));}catch{}});
function size(){W=stage.clientWidth;H=stage.clientHeight;dpr=Math.min(devicePixelRatio,2);canvas.width=W*dpr;canvas.height=H*dpr;ctx.setTransform(dpr,0,0,dpr,0,0);flightCanvas.width=W*dpr;flightCanvas.height=H*dpr;flightCtx.setTransform(dpr,0,0,dpr,0,0);}new ResizeObserver(size).observe(stage);
function element(tag,cls,text){const n=document.createElement(tag);if(cls)n.className=cls;if(text!==undefined)n.textContent=text;return n;}
function createCard(a){
 const card=element('article','window');card.dataset.id=a.id;const head=element('header'),dots=element('span','dots');for(let i=0;i<3;i++)dots.append(element('i'));
 const title=element('span','window-title',a.displayName||a.id);title.append(element('small','',a.runtime));const open=element('button','','Enter ↗');open.setAttribute('aria-label','View output for '+(a.displayName||a.id));open.onclick=()=>openAgent(a.id);const outputs=element('button','','Outputs');outputs.setAttribute('aria-label','View outputs for '+(a.displayName||a.id));outputs.onclick=e=>{e.stopPropagation();showOutputs(a.id);};const workerOutput=element('button','see-worker-output','Interact with Agent');workerOutput.setAttribute('aria-label','Interact with Agent for '+(a.displayName||a.id));workerOutput.onclick=e=>{e.stopPropagation();toggleAgentWebUI(a.id);};head.append(dots,title,workerOutput,outputs,open);
 const view=element('div','viewport'),placeholder=element('div','placeholder');placeholder.append(element('strong','',a.runtime),element('span','',['native-runtime','vm-desktop'].includes(a.viewKind)?'Latest worker output':'Native sandbox web UI'));view.append(placeholder);
 const cover=element('button','select-cover');cover.setAttribute('aria-label','Select '+(a.displayName||a.id));cover.onclick=()=>{if(!moved)openAgent(a.id);};view.append(cover);
 const status=element('div','window-status'),dot=element('i','status-dot'),note=element('span','','Connecting');status.append(dot,note);card.append(head,view,status);$('windows').append(card);
 const row=element('button','roster-item'),rdot=element('i','status-dot'),label=element('span','',a.displayName||a.id),sub=element('small','','');label.append(sub);row.append(rdot,label);row.onclick=()=>openAgent(a.id);$('roster').append(row);
 return {card,head,view,placeholder,cover,dot,note,row,rdot,sub,outputs,workerOutput,agentWebUI:false,iframe:null,a};
}
function supportsWorkerOutput(c){return ['native-runtime','vm-desktop'].includes(c.a.viewKind);}
function outputPreview(c){return focused!==c.a.id&&supportsWorkerOutput(c);}
function focusedOutput(c){return supportsWorkerOutput(c)&&focused===c.a.id&&!c.agentWebUI;}
function desiredFrameMode(c){return focusedOutput(c)?'output-live':outputPreview(c)?'output-preview':c.a.viewKind==='native-runtime'&&focused!==c.a.id?'preview':'live';}
function directOutput(id){
 const value=latestLabOutputs.get(id)?.direct_output;
 return /^\/api\/preview\/[a-f0-9]{64}$/.test(value?.url||'') ? value : null;
}
function analysisOutput(id){
 const preview=latestLabOutputs.get(id)?.preview;
 if(latestLabOutputs.get(id)?.result_reader && /^\/api\/preview\/[0-9a-f]{64}$/.test(preview?.url||''))return preview.url;
 if(preview?.kind!=='html'||preview.path!=='index.html'||!/^\/api\/preview\/[0-9a-f]{64}$/.test(preview.url||''))return null;
 if(id==='hermes-10')return '/analysis/retrieval/';
 if(['openclaw-02'].includes(id))return preview.url;
 return null;
}
function outputSource(id){
 if(id==='ubuntu-04')return '/microduck/';
 return analysisOutput(id)||directOutput(id)?.url||'/result-preview.html?agent='+encodeURIComponent(id)+'&interactive=1';
}
function refreshedOutput(c){
 const url=new URL(frameSource(c),location.origin);
 url.searchParams.set('refresh',Date.now());
 return url.pathname+url.search;
}
function frameSource(c){if(focusedOutput(c))return outputSource(c.a.id);if(outputPreview(c))return '/result-preview.html?agent='+encodeURIComponent(c.a.id);return c.a.viewKind==='native-runtime'&&focused!==c.a.id?'/worker/'+c.a.id+'/?preview=1':c.a.url+(c.a.viewKind?'':'sessions');}
function desktopFrame(c){return c.a.viewKind==='vm-desktop'&&c.frameMode==='live'&&!!c.iframe;}
function releaseDesktop(c){if(desktopFrame(c)){c.iframe.contentWindow.postMessage({type:'vm-release-control'},location.origin);c.iframe.contentWindow.postMessage({type:'vm-display-quality',focused:false},location.origin);}}
function frameTitle(c){return (c.a.displayName||c.a.id)+' · '+(['output-preview','output-live'].includes(c.frameMode)?'Worker output':c.a.viewKind==='vm-desktop'?'Live desktop':c.a.runtime+' WebUI');}
function syncWindowActions(c){
 if(focused===c.a.id){let button=$('agent-view-toggle');if(!button){button=element('button');button.id='agent-view-toggle';button.onclick=()=>toggleAgentWebUI(focused);$('current-session').before(button);}button.hidden=!supportsWorkerOutput(c);button.textContent=c.agentWebUI?'See Worker Output':'Interact with Agent';}
 if(!supportsWorkerOutput(c))return;
 c.workerOutput.textContent=c.agentWebUI?'See Worker Output':'Interact with Agent';
 c.workerOutput.setAttribute('aria-label',c.workerOutput.textContent+' for '+c.a.id);
 if(focused===c.a.id){$('open-native').href=focusedOutput(c)?frameSource(c):c.a.url;$('open-native').textContent=focusedOutput(c)?'Open Output ↗':c.a.viewKind==='vm-desktop'?'Open Desktop ↗':'Open Agent WebUI ↗';$('current-session').textContent=focusedOutput(c)?'Refresh output ↻':c.a.viewKind==='vm-desktop'?'Reconnect desktop ↻':'Current session ↻';$('current-session').title=focusedOutput(c)?'Refresh the latest published worker output':'Reopen the worker’s latest session';}
}
function updateFrameMode(c){syncWindowActions(c);if(!c.iframe)return;const mode=desiredFrameMode(c);if(c.frameMode!==mode){releaseDesktop(c);c.frameMode=mode;c.loadedTask=c.a.task;c.loadedSession=c.a.session;c.loadedTurn=c.a.turns;c.iframe.title=frameTitle(c);c.iframe.src=frameSource(c);}}
function pushWorkerPreview(c){if(['output-preview','output-live'].includes(c.frameMode))pushLabPreview(c);if(c.iframe&&c.frameMode==='preview')c.iframe.contentWindow.postMessage({type:'sphere-worker-preview',id:c.a.id,agent:c.a,log:c.a.backgroundText||''},location.origin);}
function mount(c){removeInline(c);removePoster(c);if(c.iframe)return;c.loadedTask=c.a.task;c.loadedTurn=c.a.turns;c.loadedSession=c.a.session;const iframe=element('iframe');c.frameMode=desiredFrameMode(c);iframe.title=frameTitle(c);iframe.src=frameSource(c);iframe.setAttribute('allow',"clipboard-read; clipboard-write; autoplay 'none'");iframe.onload=()=>{observeFrameInteraction(iframe);pushWorkerPreview(c);c.placeholder.hidden=true;if(desktopFrame(c))iframe.contentWindow.postMessage({type:'vm-display-quality',focused:focused===c.a.id},location.origin);};c.view.insertBefore(iframe,c.cover);c.iframe=iframe;iframe.tabIndex=-1;iframe.inert=true;}
let centerTimer, centerSkip=null, centerPendingAt=0;
const autoCenterDelay=5000,idleOrbitDelay=10000;
let lastInteractionAt=performance.now(),lastDrawAt=0,idleOrbiting=false;
function noteInteraction(){lastInteractionAt=performance.now();idleOrbiting=false;clearTimeout(centerTimer);centerPendingAt=0;sceneVersion++;dispatchEvent(new CustomEvent('scene-user-interaction',{detail:{at:lastInteractionAt}}));}
function idleFor(now=performance.now()){return Math.max(0,now-lastInteractionAt);}
window.OrbitalMotion=Object.freeze({noteInteraction,idleFor,lastInteraction:()=>lastInteractionAt});
function trustedInteraction(event){if(event.isTrusted)noteInteraction();}
for(const type of ['pointerdown','pointerup','wheel','keydown','input'])document.addEventListener(type,trustedInteraction,{capture:true,passive:true});
document.addEventListener('pointermove',event=>{if(event.isTrusted&&event.buttons)noteInteraction();},{capture:true,passive:true});
document.addEventListener('visibilitychange',()=>{if(!document.hidden){noteInteraction();lastDrawAt=0;}});
// Native apps and VM canvases live inside frames. Observe only input timing;
// retain no key, pointer, task or screen data. Foreign frames are inaccessible.
const observedInteractionDocs=new WeakSet(),observedInteractionFrames=new WeakSet();
function observeFrameInteraction(iframe){
 if(!observedInteractionFrames.has(iframe)){observedInteractionFrames.add(iframe);iframe.addEventListener('load',()=>observeFrameInteraction(iframe));}
 let doc;try{doc=iframe.contentDocument;}catch{return;}
 if(!doc||observedInteractionDocs.has(doc))return;observedInteractionDocs.add(doc);
 for(const type of ['pointerdown','pointerup','wheel','keydown','input'])doc.addEventListener(type,trustedInteraction,{capture:true,passive:true});
 doc.addEventListener('pointermove',event=>{if(event.isTrusted&&event.buttons)noteInteraction();},{capture:true,passive:true});
 doc.querySelectorAll('iframe').forEach(observeFrameInteraction);
 // Frame loads capture even though they do not bubble. Avoid walking every
 // streamed-token DOM mutation across all native apps.
 doc.addEventListener('load',event=>{if(event.target?.tagName==='IFRAME')observeFrameInteraction(event.target);},true);
}
function autoCenterAllowed(now=performance.now()){const idle=idleFor(now);return !focused&&!drag&&!paused&&!document.hidden&&!window.CloudUI?.isOpen()&&!window.SwitchyardUI?.isOpen()&&!window.ArchitectureUI?.isOpen()&&!idleOrbiting&&idle>=autoCenterDelay&&idle<idleOrbitDelay;}
function scheduleCenterFocus(){
 clearTimeout(centerTimer);centerPendingAt=0;
 centerTimer=setTimeout(()=>{
  if(!autoCenterAllowed())return;centerPendingAt=performance.now();
  centerTimer=setTimeout(()=>{
   if(!autoCenterAllowed()){centerPendingAt=0;return;}
   const g=geometry(),limit=Math.min(W,H)*.085,candidate=[...cards.values()].filter(c=>c.position?.z>0).map(c=>({c,d:Math.hypot(c.position.x-g.cx,c.position.y-g.cy)})).sort((a,b)=>a.d-b.d)[0];
   if(centerSkip){const previous=cards.get(centerSkip)?.position;if(!previous||Math.hypot(previous.x-g.cx,previous.y-g.cy)>limit*1.3)centerSkip=null;}
   if(candidate&&candidate.d<limit&&candidate.c.a.id!==centerSkip)focus(candidate.c.a.id,false);centerPendingAt=0;
  },650);
 },Math.max(0,autoCenterDelay-idleFor()));
}
function advanceIdleOrbit(now){
 const delta=lastDrawAt?Math.min(50,Math.max(0,now-lastDrawAt)):0;lastDrawAt=now;
 idleOrbiting=!paused&&!focused&&!drag&&!document.hidden&&!window.CloudUI?.isOpen()&&!window.SwitchyardUI?.isOpen()&&!window.ArchitectureUI?.isOpen()&&idleFor(now)>=idleOrbitDelay;
 if(idleOrbiting){clearTimeout(centerTimer);centerPendingAt=0;const ramp=Math.min(1,(idleFor(now)-idleOrbitDelay)/1200),ease=ramp*ramp*(3-2*ramp);yaw+=delta*.000024*ease;}
}

async function openAgent(id){noteInteraction();if(window.ArchitectureUI?.isOpen())await window.ArchitectureUI.close();if(window.SwitchyardUI?.isOpen())await window.SwitchyardUI.close();if(window.CloudUI?.isOpen())await window.CloudUI.close();const c=cards.get(id);if(c)c.agentWebUI=false;focus(id);}
function focus(id,interact=true,native=false){
 if(interact&&!native&&cards.has(id)){openPublishedOutput(id);return;}
 if(interact)noteInteraction();clearTimeout(centerTimer);centerPendingAt=0;const c=cards.get(id);if(!c)return;if(focused===id){if(interact)activate(c);return;}const before=c.card.getBoundingClientRect();if(focused){const old=cards.get(focused);old?.focusAnimation?.cancel();old?.card.classList.remove('focused','interactive');if(old?.iframe){old.iframe.inert=true;old.iframe.tabIndex=-1;}}c.returning=null;c.agentWebUI=false;focused=id;stage.classList.add('focusing');c.card.classList.add('focused');c.card.style.transform='none';const after=c.card.getBoundingClientRect();if(!matchMedia('(prefers-reduced-motion: reduce)').matches)c.focusAnimation=c.card.animate([{transform:`translate(${before.left-after.left}px,${before.top-after.top}px) scale(${before.width/after.width},${before.height/after.height})`},{transform:'none'}],{duration:420,easing:'cubic-bezier(.2,.8,.2,1)'});mount(c);for(const item of cards.values())updateFrameMode(item);c.card.classList.toggle('interactive',interact);c.iframe.inert=!interact;c.iframe.tabIndex=interact?0:-1;if(desktopFrame(c))c.iframe.contentWindow.postMessage({type:'vm-display-quality',focused:true},location.origin);$('focus-tools').hidden=false;$('focus-name').textContent=(c.a.displayName||id)+' / '+c.a.runtime;$('open-native').href=focusedOutput(c)?frameSource(c):c.a.url;$('open-native').textContent=focusedOutput(c)?'Open Output ↗':'Open in tab ↗';syncWindowActions(c);if(interact)$('back').focus();for(const [key,item]of cards)item.row.classList.toggle('selected',key===id);}
function activate(c){updateFrameMode(c);if(desktopFrame(c))c.iframe.contentWindow.postMessage({type:'vm-display-quality',focused:true},location.origin);c.card.classList.add('interactive');c.iframe.inert=false;c.iframe.tabIndex=0;}
function unfocus(restoreFocus=true){clearTimeout(centerTimer);if(!focused)return;const id=focused,c=cards.get(id);centerSkip=id;if(c){const rect=c.card.getBoundingClientRect(),bounds=stage.getBoundingClientRect();c.focusAnimation?.cancel();c.returning={at:performance.now(),x:rect.left-bounds.left,y:rect.top-bounds.top,width:rect.width,height:rect.height};c.card.classList.remove('focused','interactive');if(c.iframe){c.iframe.inert=true;c.iframe.tabIndex=-1;if(!c.a.viewKind)try{if(c.iframe.contentWindow.location.pathname!==c.a.url+'sessions')c.iframe.src=c.a.url+(!!c.a.viewKind?'':'sessions');}catch{c.iframe.src=c.a.url+(!!c.a.viewKind?'':'sessions');}}}focused=null;for(const item of cards.values())updateFrameMode(item);stage.classList.remove('focusing');$('focus-tools').hidden=true;if(restoreFocus)c?.row.focus();}
$('current-session').onclick=()=>{const c=cards.get(focused);if(c?.iframe){releaseDesktop(c);c.iframe.src=focusedOutput(c)?refreshedOutput(c):c.a.viewKind?c.a.url+(c.a.url.includes('?')?'&':'?')+'refresh='+Date.now():c.a.url+'sessions';}};
$('back').onclick=unfocus;addEventListener('keydown',e=>{if(window.CloudUI?.isOpen())return;if(e.key==='Escape')unfocus();if(/INPUT|IFRAME/.test(document.activeElement.tagName))return;if(focused){if(cards.get(focused)?.card.classList.contains('interactive'))return;if(e.key.startsWith('Arrow'))unfocus(false);else return;}if(e.key==='ArrowLeft'){yaw-=.14;e.preventDefault();}if(e.key==='ArrowRight'){yaw+=.14;e.preventDefault();}if(e.key==='ArrowUp'){pitch=clampPitch(pitch-.1);e.preventDefault();}if(e.key==='ArrowDown'){pitch=clampPitch(pitch+.1);e.preventDefault();}if(e.key.startsWith('Arrow'))scheduleCenterFocus();});
function setZoom(v){zoom=Math.max(.65,Math.min(1.55,v));$('zoom-value').textContent=Math.round(zoom*100)+'%';$('core').style.transform=`translate(-50%,-50%) scale(${zoom})`;}
$('zoom-out').onclick=()=>setZoom(zoom-.1);$('zoom-in').onclick=()=>setZoom(zoom+.1);$('reset').onclick=()=>{yaw=.2;pitch=-.13;setZoom(1);};
function motion(){clearWaiting();paused=!paused;particles.length=0;joiningFlights.clear();updateMotion();}function updateMotion(){stage.classList.toggle('motion-paused',paused);$('motion').textContent=paused?'Resume motion':'Pause motion';$('motion').setAttribute('aria-pressed',String(paused));}$('motion').onclick=motion;updateMotion();
$('search').oninput=()=>{const q=$('search').value.toLowerCase();for(const c of cards.values())c.row.hidden=!`${c.a.id} ${c.a.displayName||''} ${c.a.runtime}`.toLowerCase().includes(q);};
stage.addEventListener('pointerdown',e=>{if(window.CloudUI?.isOpen())return;if((focused&&e.target.closest('.window.interactive'))||e.target.closest('.rail,.orbit-controls,#focus-tools')||e.target.closest('button:not(.select-cover)'))return;clearTimeout(centerTimer);centerPendingAt=0;drag={x:e.clientX,y:e.clientY,yaw,pitch};moved=false;stage.setPointerCapture(e.pointerId);stage.classList.add('dragging');});
stage.addEventListener('pointermove',e=>{if(!drag)return;const dx=e.clientX-drag.x,dy=e.clientY-drag.y;if(Math.abs(dx)+Math.abs(dy)>5){moved=true;if(focused)unfocus(false);}yaw=drag.yaw+dx*.005;pitch=clampPitch(drag.pitch+dy*.004);});
stage.addEventListener('pointerup',e=>{const wasDrag=drag;drag=null;stage.classList.remove('dragging');if(stage.hasPointerCapture(e.pointerId))stage.releasePointerCapture(e.pointerId);if(wasDrag&&!moved){const target=document.elementFromPoint(e.clientX,e.clientY)?.closest('.window');if(target)focus(target.dataset.id);}if(wasDrag&&moved)scheduleCenterFocus();setTimeout(()=>moved=false,0);});stage.addEventListener('pointercancel',()=>{drag=null;stage.classList.remove('dragging');});
stage.addEventListener('wheel',e=>{if(window.CloudUI?.isOpen())return;if(e.target.closest('.rail')||(focused&&e.target.closest('.window.interactive')))return;if(focused)unfocus(false);e.preventDefault();setZoom(zoom-e.deltaY*.0007);},{passive:false});
function emit(id,kind,amount,unit,eventAt,model){
 if(paused)return;
 particles.push({id,kind,amount,at:eventAt,life:externalModels.has(model)?2200:1050,model});
 limitParticles(particles,pendingRequests);
 $('latest').textContent=(trafficInbound(kind)?id+' → core':'core → '+id)+' · '+kind+' · +'+amount+' '+unit;
}
const modelPulses={beam:{card:document.querySelector('.beam-body')},flint:{card:document.querySelector('.flint-body')},glm:{card:document.querySelector('.glm-body')}};
function pulseArrival(id,kind,model='beam'){
 if(id===null&&externalModels.has(model)){window.CloudUI?.pulsePortal(kind);return;}
 const c=id===null?(dualCore?modelPulses[model]:corePulse):cards.get(id);if(!c)return;
 // One completion can include reasoning and tool calls a few frames later.
 // Keep its arrival visible independently of those other signals.
 if(kind==='output'&&id!==null){
  if(!c.replyPulse){
   c.replyPulse=element('div','arrival-pulse reply-arrival');
   c.replyPulse.setAttribute('aria-hidden','true');
   c.replyPulse.style.color=palette.output;
   c.card.append(c.replyPulse);
  }
  c.replyAnimation?.cancel();
  c.replyAnimation=c.replyPulse.animate([{opacity:.95},{opacity:.8,offset:.4},{opacity:0}],{duration:1250,easing:'ease-out'});
  return;
 }
 if(!c.arrivalPulse){c.arrivalPulse=element('div','arrival-pulse');c.arrivalPulse.setAttribute('aria-hidden','true');c.card.append(c.arrivalPulse);}
 c.arrivalAnimation?.cancel();
 c.arrivalPulse.style.color=palette[kind];
 c.arrivalAnimation=c.arrivalPulse.animate([{opacity:0},{opacity:1,offset:.15},{opacity:0}],{duration:550,easing:'ease-out'});
}
let restartPoll;
async function refreshAgentRestart(){
 try{
  const r=await fetch('/api/agents/restart');if(!r.ok)throw Error();const state=await r.json();
  $('reset-agents').disabled=state.status==='restarting';
  $('reset-agents').textContent=state.status==='restarting'?'Restarting agents…':'Reset all agents';
  $('agent-reset-status').textContent=state.message||'';
  restartPoll=setTimeout(refreshAgentRestart,state.status==='restarting'?2000:5000);
 }catch{$('agent-reset-status').textContent='Restart status unavailable. Rechecking…';restartPoll=setTimeout(refreshAgentRestart,5000);}
}
$('reset-agents').onclick=async()=>{
 clearTimeout(restartPoll);$('reset-agents').disabled=true;$('agent-reset-status').textContent='Requesting restart…';
 try{const r=await fetch('/api/agents/restart',{method:'POST',headers:{'X-Swarm-Action':'restart-agents'}});if(!r.ok&&r.status!==409)throw Error();await refreshAgentRestart();}
 catch{$('agent-reset-status').textContent='Could not confirm the request. Checking restart status…';await refreshAgentRestart();}
};
refreshAgentRestart();
$('reset-costs').onclick=async()=>{
 const button=$('reset-costs');button.disabled=true;button.textContent='Resetting…';$('cost-reset-status').textContent='';
 try{const r=await fetch('/api/costs/reset',{method:'POST'});const result=await r.json();if(!r.ok)throw Error(result.detail||'Reset failed. Try again.');$('cloud-cost').textContent='$0.00';$('decode-total').textContent=Number.isFinite(result.totalDecodeTokens)?result.totalDecodeTokens.toLocaleString('en-US'):'—';$('decode-total-note').textContent='Since cost reset · completed calls';await poll();$('cost-reset-status').textContent='New cost period started';}
 catch(error){$('cost-reset-status').textContent=error.message;}
 finally{button.disabled=false;button.textContent='Reset costs';}
};
function renderMetrics(data){

 $('input-total').textContent=Number.isFinite(data.totalInputTokens)?data.totalInputTokens.toLocaleString('en-US'):'—';
 $('input-total-note').textContent=Number.isFinite(data.cloudCost?.inputUsd)?'Est. input cost '+new Intl.NumberFormat('en-US',{style:'currency',currency:'USD',maximumFractionDigits:0}).format(data.cloudCost.inputUsd):'Since cost reset · completed calls';
 $('input-total').title='Recorded prompt tokens since '+(data.costResetAt||'the first recorded call')+'. Repeated context is counted for each request.';

 $('cost-cache-detail').textContent=data.cloudCost?'Estimated cached input: '+(data.cloudCost.cacheFraction*100).toFixed(1)+'%. Cache-write volume is estimated.':'Cache-adjusted cost unavailable: awaiting usage and cache telemetry.';
 $('reset-costs').title=data.costResetAt?'Cost period started '+new Date(data.costResetAt).toLocaleString():'Start a new cost period without deleting historical totals';
 const rate=data.outputRate||{},stamp=Date.parse(rate.sampledAt),stale=rate.state==='stale'||!Number.isFinite(stamp)||Date.now()-stamp>15000,number=v=>typeof v==='number'&&Number.isFinite(v),money=v=>number(v)?new Intl.NumberFormat('en-US',{style:'currency',currency:'USD'}).format(v):'—';
 $('decode-tps').textContent=number(rate.tokensPerSecond)?rate.tokensPerSecond.toFixed(1):'—';$('decode-note').textContent=stale?'Stale · last reading':rate.state==='unavailable'?'Model telemetry unavailable':rate.state==='warming'?'Sampling model…':(data.profile==='windows-dgx-station'?((window.ActiveModelRegistry?.models||[]).map(m=>m.name).join(' + ')||'Local inference')+' · output tokens / second':'Beam + Muse-Glimmer · tokens / second');
 for(const model of ['beam','flint']){const m=rate.models?.find(m=>m.model===model);$(model+'-tps').textContent=number(m?.tokensPerSecond)?m.tokensPerSecond.toFixed(1):m?.state==='warming'?'Sampling…':'Unavailable';}
 for(const model of ['beam','flint']){
  const m=(data.engineMetrics||rate).models?.find(m=>m.model===model),at=Date.parse(m?.sampledAt),old=!Number.isFinite(at)||Date.now()-at>15000;
  $(model+'-kv-pressure').textContent=number(m?.kvCachePressure)?(m.kvCachePressure*100).toFixed(1)+'%':'—';
  $(model+'-kv-note').textContent=!number(m?.kvCachePressure)?'Telemetry unavailable':old?'Stale · last reading':'Allocated cache in use';
 }
 $('cache-usage').textContent=number(rate.cacheHitRate)?(rate.cacheHitRate*100).toFixed(1)+'%':'—';$('cache-note').textContent=stale?'Prefix cache · stale':(data.profile==='windows-dgx-station'?'Measured vLLM prefix cache hit rate':'Both models · average hit rate');
 $('cloud-cost').textContent=money(data.cloudCost?.usd);$('cloud-note').textContent=data.cloudCost?(data.cloudCost.source==='active-swarm'?'Astra / Fable · cache estimate':data.cloudCost.partial?'API equivalent · partial':'Estimated API equivalent'):'Recorded usage unavailable';
 const power=data.powerCost,powerStale=!power?.sampledAt||Date.now()-Date.parse(power.sampledAt)>20000;
 $('local-cost').textContent=money(power?.usd);$('local-note').textContent=powerStale?'Electricity · stale':power?.partial?'Electricity · partial coverage':'Estimated electricity';
 if(data.profile==='windows-dgx-station'){
  const h=data.hardware||{},lat=data.latency||{},fmt=x=>Number.isFinite(x)?x.toFixed(2)+'s':'—';
  const measured=h.state==='ready';
  $('local-cost').textContent=measured&&Number.isFinite(h.energyKWh)?h.energyKWh.toFixed(3)+' kWh':'—';
  $('local-cost').parentElement.querySelector('.eyebrow').textContent='GPU ENERGY';
  $('local-note').textContent=measured?Math.round(h.powerWatts)+' W · sampled GPUs only':'GPU power unavailable';
  $('cloud-note').textContent='API equivalent · scenario only';
  $('cost-cache-detail').textContent='Configured comparison rates; estimated caching, not an actual cloud bill. '+(data.cloudCost?'Cache hit estimate '+(data.cloudCost.cacheFraction*100).toFixed(1)+'%.':'');
  $('decode-tps').parentElement.title='Last 5 min averages: broker queue '+fmt(lat.queue_s?.mean)+' · first token '+fmt(lat.time_to_first_token_s?.mean)+' · end-to-end '+fmt(lat.end_to_end_s?.mean);
  const panel=$('station-live-telemetry');
  panel.textContent='Measured inference: queue '+fmt(lat.queue_s?.mean)+' · TTFT '+fmt(lat.time_to_first_token_s?.mean)+' · end-to-end '+fmt(lat.end_to_end_s?.mean)+'. '+(h.gpus||[]).map(g=>g.name+': '+Math.round(g.memoryUsedMiB/1024)+' / '+Math.round(g.memoryTotalMiB/1024)+' GiB VRAM, '+g.utilizationPercent+'% busy').join(' · ');
 }

}
function shouldFollowNativeSession(c,a,focusId,idleMs){
 if(['preview','output-preview','output-live'].includes(c.frameMode)||!c.iframe||a.viewKind!=='native-runtime'||!a.task||a.turn_calls<=0)return false;
 const changed=a.session?c.loadedSession!==a.session:c.loadedTask!==a.task;
 return changed&&(focusId!==a.id||idleMs>=5000);
}
async function readWorkers(url, cached){
 try{
  const response=await fetch(url,{signal:AbortSignal.timeout(12000)});
  if(response.ok){const data=await response.json();if(Array.isArray(data.workers))return data.workers;}
 }catch{}
 return cached;
}
async function poll(){
 if(document.hidden){setTimeout(poll,3000);return;}
 try{
  const [data,windowsWorkers,vmWorkersSnapshot]=await Promise.all([
   fetch('/api/fleet',{signal:AbortSignal.timeout(20000)}).then(r=>{if(!r.ok)throw Error('Fleet connection unavailable');return r.json();}),
   readWorkers('/api/windows-fleet',windowsWorkerCache),
   readWorkers('/api/vm-workloads',vmWorkerCache)
  ]);
  windowsWorkerCache=windowsWorkers;vmWorkerCache=vmWorkersSnapshot;
  const allAgents=data.agents;const vmWorkers=vmWorkerCache.map(w=>({...w,fresh:Date.now()/1000-w.heartbeat_at<45}));const windows=windowsWorkerCache.map(w=>({...w,fresh:Number.isFinite(w.heartbeat_at)&&Date.now()/1000-w.heartbeat_at<45}));data.agents=vmConstellation(allAgents,vmWorkers,windows);fleet=reconcileFleet(data);connected=true;lastSample=Date.now();swarmActivity.fleet(data.agents);sceneVersion++;
  const ids=new Set(fleet.map(a=>a.id));for(const [id,c]of cards)if(!ids.has(id)){if(focused===id)unfocus();c.card.remove();c.row.remove();cards.delete(id);seen.delete(id);}
  for(const a of fleet){let c=cards.get(a.id);if(c&&c.a.viewKind!==a.viewKind){c.card.remove();c.row.remove();cards.delete(a.id);c=null;}if(!c){c=createCard(a);cards.set(a.id,c);}c.a=a;pushWorkerPreview(c);if(shouldFollowNativeSession(c,a,focused,idleFor())){c.iframe.src=a.url;c.loadedTask=a.task;c.loadedTurn=a.turns;c.loadedSession=a.session;}if(a.backgroundText)feedAgentText(c,a.backgroundText);updateWindowStatus(c);c.dot.className=c.rdot.className='status-dot '+(a.status||'');c.sub.textContent=a.viewKind==='vm-desktop'?'Hermes · '+(a.status==='working'?'Working':'Continuing'):a.displayName?`${a.displayName} · ${a.status}`:a.runtime+' · '+(a.status||'ready');
   const sample=a.tokens?.cumulative;const counts=sample?.counts;const old=seen.get(a.id);
   // Fleet polling updates metrics only; model-tagged SSE owns live animation.
   if(counts)seen.set(a.id,{counts,at:sample.sampledAt});
  }
  followWorkerLink();
  const name=data.model?.name;$('model').textContent=name?name.split('/').at(-1):'Model unavailable';$('model-status').textContent=name?'':'No model metadata';
  $('native-count').textContent=$('count').textContent=fleet.length;$('working-count').textContent=data.agents.filter(a=>a.status==='working').length;$('empty').hidden=!!fleet.length;$('search').oninput();
 }catch(e){console.warn('Fleet refresh:',e?.message);connected=false;$('model-status').textContent='Telemetry unavailable · preserving last scene';}
 finally{setTimeout(poll,3000);}
}
function rotate(x,y,z){const a=x*Math.cos(yaw)+z*Math.sin(yaw),b=z*Math.cos(yaw)-x*Math.sin(yaw);return {x:a,y:y*Math.cos(pitch)-b*Math.sin(pitch),z:y*Math.sin(pitch)+b*Math.cos(pitch)};}
function geometry(){const cx=W/2,cy=H/2,baseRadius=Math.min((W-(W<850?160:230))*.38,H*.47);return {cx,cy,r:baseRadius*zoom,ry:Math.min(H*.35,baseRadius*1.15)*zoom};}
// Convert the displayed model geometry into canvas coordinates, including CSS zoom.
let layoutKey='',modelGeometry={};
function flightTargets(){
 const key=[W,H,zoom,window.ActiveModelRegistry?.models.map(m=>m.key).join(','),window.ExternalInferenceUI?.isEnabled()].join(':');
 if(layoutKey===key)return modelGeometry;
 const bounds=stage.getBoundingClientRect(),xScale=W/bounds.width,yScale=H/bounds.height;
 modelGeometry={};
 for(const [key,selector] of [['flint','.flint-body'],['beam','.beam-body'],['cloud','.cloud-portal']]){
  const box=document.querySelector('#core > '+selector)?.getBoundingClientRect();
  if(box?.width)modelGeometry[key]={x:(box.left+box.width/2-bounds.left)*xScale,y:(box.top+box.height/2-bounds.top)*yScale,r:box.width*xScale/2};
 }
 layoutKey=key;
 return modelGeometry;
}
function projected(x,y,z,g){const v=rotate(x,y,z);return {x:g.cx+v.x*g.r,y:g.cy+v.y*g.ry,z:v.z};}
// Model labels stay screen-aligned while the spherical meshes rotate.
function draw(now){
 requestAnimationFrame(draw);
 advanceIdleOrbit(now);
 if(document.hidden||window.CloudUI?.isOpen())return;
 frame++;
 const g=geometry();
 const nextSceneKey=[yaw,pitch,zoom,W,H,focused,centerSkip,centerPendingAt,!!drag,autoCenterAllowed(now),sceneVersion].join(':');
 const animatingScene=!!centerPendingAt||[...cards.values()].some(c=>c.returning);
 if(nextSceneKey!==sceneKey||animatingScene){
 sceneKey=nextSceneKey;drawCoreHex();ctx.clearRect(0,0,W,H);
 for(const s of stars){ctx.fillStyle='#b4d3ff';ctx.globalAlpha=.13+(s.r*.09);ctx.beginPath();ctx.arc(s.x*W,s.y*H,s.r,0,Math.PI*2);ctx.fill();}ctx.globalAlpha=1;
 ctx.lineWidth=.7;for(let lat=-2;lat<=2;lat++){ctx.beginPath();for(let i=0;i<=96;i++){const a=i/96*Math.PI*2,y=lat*.32,r=Math.sqrt(1-y*y),p=projected(Math.cos(a)*r,y,Math.sin(a)*r,g);if(i===0)ctx.moveTo(p.x,p.y);else ctx.lineTo(p.x,p.y);}ctx.strokeStyle='#597fa630';ctx.stroke();}
 for(let lon=0;lon<6;lon++){ctx.beginPath();for(let i=0;i<=96;i++){const a=i/96*Math.PI*2,b=lon/6*Math.PI,p=projected(Math.cos(a)*Math.cos(b),Math.sin(a),Math.cos(a)*Math.sin(b),g);if(i===0)ctx.moveTo(p.x,p.y);else ctx.lineTo(p.x,p.y);}ctx.strokeStyle='#597fa622';ctx.stroke();}
 // Random ranks mix runtime types while keeping each agent in a stable slot during polling.
 for(const a of fleet)if(!constellationOrder.has(a.id))constellationOrder.set(a.id,Math.random());
 const constellation=[...fleet].sort((a,b)=>constellationOrder.get(a.id)-constellationOrder.get(b.id));
 positions.clear();windowRects.clear();constellation.forEach((a,i)=>{
  const y=1-2*(i+.5)/fleet.length,phi=i*2.3999632297,r=Math.sqrt(1-y*y),p=projected(Math.cos(phi)*r,y,Math.sin(phi)*r,g),baseScale=(.24+(p.z+1)*.105)*zoom*constellationWindowSize*Math.max(.4,Math.min(1.15,Math.min(innerWidth/3200,innerHeight/1800)));
  const c=cards.get(a.id);if(!c)return;c.position=p;
  const distance=Math.hypot(p.x-g.cx,p.y-g.cy),threshold=Math.min(W,H)*.085,approach=autoCenterAllowed(now)&&p.z>0&&a.id!==centerSkip?Math.max(0,1-distance/(threshold*2.5)):0,settle=autoCenterAllowed(now)&&centerPendingAt&&distance<threshold&&a.id!==centerSkip?Math.min(1,(now-centerPendingAt)/650):0;
  const progress=Math.min(1,approach+settle*(1-approach)),growth=progress*progress*(3-2*progress),s=baseScale*(1+growth);
  c.card.dataset.approachScale=(1+growth).toFixed(3);
  const glow=focused===a.id?0:progress;c.card.classList.toggle('centering',glow>.02);c.card.style.setProperty('--approach',glow.toFixed(3));
  const toward={x:g.cx-p.x,y:g.cy-p.y},edge=Math.min(215*s/Math.max(Math.abs(toward.x),.001),145*s/Math.max(Math.abs(toward.y),.001),1);
  const anchor={x:p.x+toward.x*edge,y:p.y+toward.y*edge,z:p.z};windowRects.set(a.id,{x:p.x-215*s,y:p.y-145*s,w:430*s,h:290*s,z:p.z*g.r});positions.set(a.id,anchor);
  if(focused!==a.id){let x=p.x-215*s,y=p.y-145*s,sx=s,sy=s;const back=c.returning;if(back){const t=matchMedia('(prefers-reduced-motion: reduce)').matches?1:Math.min(1,(now-back.at)/360),ease=1-Math.pow(1-t,3);x=back.x+(x-back.x)*ease;y=back.y+(y-back.y)*ease;sx=back.width/430+(s-back.width/430)*ease;sy=back.height/290+(s-back.height/290)*ease;if(t===1)c.returning=null;}c.card.style.transform=`translate(${x}px,${y}px) scale(${sx},${sy})`;c.card.style.zIndex=String(c.returning?100:Math.round(20+p.z*15));c.card.style.opacity=focused?'.08':String(.35+(p.z+1)*.325);}
  ctx.beginPath();ctx.moveTo(g.cx,g.cy);ctx.quadraticCurveTo((g.cx+anchor.x)/2+20,(g.cy+anchor.y)/2-20,anchor.x,anchor.y);ctx.strokeStyle=a.status==='working'?'#64bfff65':'#7096d326';ctx.lineWidth=a.status==='working'?1.1:.7;ctx.stroke();
 });
 }
 // Mount native windows progressively without tying their lifecycle to scene repainting.

 restoreVisibleFlights();
 const targets=flightTargets(),cores=[targets.flint,targets.beam].filter(Boolean);
 if(particles.length||draw.hadParticles)flightCtx.clearRect(0,0,W,H);
 draw.hadParticles=particles.length>0;
 for(let i=particles.length-1;i>=0;i--){
  const packet=particles[i],target=positions.get(packet.id),age=(now-packet.at)/packet.life;
  if(packet.waiting&&packet.doneAt===undefined&&now>=packet.reconnectExpiresAt)packet.doneAt=now;
  if(age<0)continue;
  const ended=packet.doneAt!==undefined,fade=ended?Math.min(1,Math.max(0,1-(now-packet.doneAt)/220)):1;
  if(packet.waiting&&now-packet.at>=(externalModels.has(packet.model)?900:localMotion.entry)&&!packet.arrived){packet.arrived=true;if(!focused)pulseArrival(null,packet.kind,packet.model||'beam');}
  if((packet.waiting?(fade===0||now-packet.at>600000):age>=1)||!target){
   if(packet.requestId&&pendingRequests.get(packet.requestId)===packet)pendingRequests.delete(packet.requestId);
   // Pulse the actual destination: requests/results land at the core.
   // Ignore stale arrivals after a background tab resumes.
   if(!packet.waiting&&target&&age>=1&&age<1.15&&!focused)pulseArrival(trafficInbound(packet.kind)?null:packet.id,packet.kind,packet.model||'beam');
   particles.splice(i,1);continue;
  }
  if(focused)continue;
  const center=targets[externalModels.has(packet.model)?'cloud':packet.model]||{x:g.cx,y:g.cy,r:48*zoom};
  // Anchor on the target's near edge relative to the selected model.
  const rect=windowRects.get(packet.id);let destination=target;
  if(rect){const x=rect.x+rect.w/2,y=rect.y+rect.h/2,dx=center.x-x,dy=center.y-y,e=Math.min(rect.w/2/Math.max(Math.abs(dx),.001),rect.h/2/Math.max(Math.abs(dy),.001),1);destination={x:x+dx*e,y:y+dy*e,z:target.z};}
  const kindIndex=Object.keys(palette).indexOf(packet.orbitKind||packet.kind),options={radius:center.r+(14+kindIndex*4)*zoom,...localMotion,...(packet.orbit||(packet.orbit=randomOrbit())),inbound:trafficInbound(packet.kind),depthScale:g.r};
  const external=externalModels.has(packet.model),sourcePoint={...destination,z:(destination.z||0)*g.r};
  const point=t=>packet.replyOrbit?slingshotPoint(t,center,destination,options):external?(packet.waiting&&packet.releaseElapsed===undefined?CloudMotion.point(t,sourcePoint,{...center,z:0},CloudMotion.hash(packet.requestId||packet.id),48*zoom):CloudMotion.transit(t,{...center,z:0},sourcePoint)):(packet.releaseElapsed!==undefined?releasedPoint(t,packet.releaseElapsed,center,destination,{...options,duration:packet.life}):packet.waiting?waitingPoint(t*packet.life,center,destination,options):slingshotPoint(t,center,destination,options));
  const holding=packet.waiting&&packet.arrived,visualKind=holding?'pending':packet.kind,color=flightColors[visualKind];
  const opacity=holding ? 0.65 : 1;

  // Clip the whole sprite/stroke, not just its center. Separate clips form a
  // union of occluders, so overlapping windows cannot punch holes in each other.
  function clipDepth(z,box){
   const x=box.x-1,y=box.y-1,width=box.w+2,height=box.h+2;
   const overlaps=(left,top,w,h)=>x<left+w&&x+width>left&&y<top+h&&y+height>top;
   const begin=()=>{flightCtx.beginPath();flightCtx.rect(x,y,width,height);};
   for(const r of windowRects.values()){
    if(r.z<=z+.01||!overlaps(r.x,r.y,r.w,r.h))continue;
    if(x>=r.x&&y>=r.y&&x+width<=r.x+r.w&&y+height<=r.y+r.h)return false;
    begin();flightCtx.rect(r.x,r.y,r.w,r.h);flightCtx.clip('evenodd');
   }
   if(z>=0)return true;
   if(external&&overlaps(center.x-39*zoom,center.y-22*zoom,78*zoom,48*zoom)){
    begin();flightCtx.ellipse(center.x,center.y+2*zoom,39*zoom,24*zoom,0,0,Math.PI*2);flightCtx.clip('evenodd');
   }
   for(const c of cores){
    if(!overlaps(c.x-c.r,c.y-c.r,2*c.r,2*c.r))continue;
    begin();flightCtx.moveTo(c.x+c.r,c.y);flightCtx.arc(c.x,c.y,c.r,0,Math.PI*2);flightCtx.clip('evenodd');
   }
   return true;
  }
  flightCtx.strokeStyle=color;flightCtx.lineWidth=holding?1.6:packet.kind==='output'?2.3:2.6;flightCtx.lineCap='round';
  for(let band=0;band<4;band++)for(let step=0;step<3;step++){
   const slice=packet.replyOrbit ? .0035 : .009;
   const t=age-(12-band*3-step)*slice;if(t<0)continue;const a=point(t),b=point(t+slice);
   flightCtx.save();if(!clipDepth((a.z+b.z)/2,{x:Math.min(a.x,b.x)-2,y:Math.min(a.y,b.y)-2,w:Math.abs(a.x-b.x)+4,h:Math.abs(a.y-b.y)+4})){flightCtx.restore();continue;}
   flightCtx.globalAlpha=(band+1)*.2*fade*opacity*(a.scale??1);flightCtx.beginPath();flightCtx.moveTo(a.x,a.y);flightCtx.lineTo(b.x,b.y);flightCtx.stroke();flightCtx.restore();
  }
  const head=point(age);flightCtx.save();if(!clipDepth(head.z,{x:head.x-20,y:head.y-20,w:40,h:40})){flightCtx.restore();continue;}flightCtx.globalAlpha=fade*opacity*(head.scale??1);
  const glow=holding?12:packet.kind==='output'?14+Math.min(4,Math.log2(packet.tokenGroups||1)*1.5):18;
  flightCtx.drawImage(packetGlows[visualKind],head.x-glow,head.y-glow,glow*2,glow*2);
  flightCtx.fillStyle=color;flightCtx.beginPath();
  flightCtx.arc(head.x,head.y,(holding?3:packet.kind==='output'?3.8:4.4)*(head.scale??1),0,Math.PI*2);
  flightCtx.fill();flightCtx.restore();
 }

 flightCtx.globalAlpha=1;
}
setInterval(()=>{$('freshness').textContent=lastSample?(connected?'Updated ':'Last connection ')+Math.floor((Date.now()-lastSample)/1000)+'s ago':'Waiting for telemetry';},1000);
// VM desktops remain present even before native telemetry is available.
fleet=vmConstellation([],[]);for(const a of fleet){const c=createCard(a);cards.set(a.id,c);updateWindowStatus(c);}sceneVersion++;
size();poll();requestAnimationFrame(draw);

async function pollDecodeTotal(){try{const r=await fetch('/api/metrics?view=dashboard');if(!r.ok)throw Error();const data=await r.json();renderMetrics(data);if(!Number.isFinite(data.totalDecodeTokens))throw Error();$('decode-total').textContent=data.totalDecodeTokens.toLocaleString('en-US');$('decode-total-note').textContent=Number.isFinite(data.cloudCost?.outputUsd)?'Est. output cost '+new Intl.NumberFormat('en-US',{style:'currency',currency:'USD',maximumFractionDigits:0}).format(data.cloudCost.outputUsd):(data.costResetAt?'Since cost reset · completed calls':'Recorded completed calls');}catch{$('input-total-note').textContent='Stale · usage unavailable';$('decode-total-note').textContent='Stale · usage unavailable';for(const model of ['beam','flint'])$(model+'-kv-note').textContent='Stale · telemetry unavailable';}finally{setTimeout(pollDecodeTotal,3000);}}pollDecodeTotal();

// Preserve the known cluster topology through health-check failures; status labels still update.
async function pollModels(){try{const r=await fetch('/api/models');if(!r.ok)throw Error();const data=await r.json();window.applyModelRegistry?.(data);const escalation=$('quality-escalations')?.parentElement;
 if(escalation)escalation.hidden=!data.routingEnabled;
 for(const name of ['flint','beam']){
  const label=$('routing-'+name+'-count')?.parentElement?.querySelector('.switchyard-brand');
  if(label)label.textContent=data.routingEnabled?'Switchyard Routing':'Forwarded requests';
 }
 document.querySelector('.cluster-caption small').textContent=data.routingEnabled?'Switchyard · adaptive routing':data.router?.mode==='local-passthrough'?'Local model · pass-through':data.router?.mode==='cloud-passthrough'?'Cloud model · pass-through':'Routing unavailable';document.querySelector('.beam-body small').textContent=data.beam.available?'ONLINE':'UNAVAILABLE';document.querySelector('.flint-body small').textContent=data.flint.available?'ONLINE':'UNAVAILABLE';}catch{document.querySelector('.cluster-caption small').textContent='Model status unavailable';document.querySelectorAll('#core > .model-body:not(.cloud-portal) small').forEach(label=>label.textContent='UNKNOWN');}finally{setTimeout(pollModels,5000);}}pollModels();

$('decode-breakdown-toggle').onclick=()=>{const panel=$('decode-breakdown');panel.hidden=!panel.hidden;$('decode-breakdown-toggle').setAttribute('aria-expanded',String(!panel.hidden));};

window.cloudSceneAnchors=()=>({zoom,cloud:{x:(W-(W<=850?140:200))/2,y:H*.53-94*zoom},dgx:{x:(W-(W<=850?140:200))/2,y:H*.53+48*zoom},agents:positions});
for(const viewEvent of ['cloud-view-change','switchyard-view-change'])addEventListener(viewEvent,e=>{noteInteraction();clearWaiting();particles.length=0;if(e.detail.open){if(focused)unfocus(false);clearTimeout(centerTimer);centerPendingAt=0;drag=null;}});

{const panel=document.querySelector('.rail');if(panel){const b=element('button','','Explore outputs');b.style.cssText='width:100%;margin:8px 0;padding:9px;background:#1a2b21;color:#b1dd79;border:1px solid #4a6639;border-radius:6px;cursor:pointer';b.onclick=()=>showOutputs();panel.prepend(b);}}

// Actual saved revisions drive output counts; a failed refresh retains the last good snapshot.
async function pollOutputStatus(){
 if(document.hidden){setTimeout(pollOutputStatus,5000);return;}
 try{const r=await fetch('/api/output-status',{cache:'no-store',signal:AbortSignal.timeout(12000)});if(!r.ok)throw Error();const d=await r.json();latestLabOutputs=new Map((d.agents||[]).map(x=>[x.id,currentWorkerPublication(x)]));
 const dialog=document.getElementById("worker-output-dialog");if(dialog?.open){projectFrame(dialog);followOpenSession(dialog);}
 for(const c of cards.values()){
  if(c.iframe&&focusedOutput(c)&&(directOutput(c.a.id)||analysisOutput(c.a.id))&&c.iframe.getAttribute('src')?.startsWith('/result-preview.html?')){
   if(c.card.classList.contains('interactive')){
    unfocus(false);
    openPublishedOutput(c.a.id);
   }else{
    c.iframe.src=outputSource(c.a.id);
    syncWindowActions(c);
   }
  }
  pushWorkerPreview(c);
 }
 for(const a of d.agents||[]){const c=cards.get(a.id);if(!c?.outputs)continue;c.outputs.textContent=a.file_count?'Outputs · '+a.file_count:'Outputs';c.outputs.title=a.last_saved_at?'Last saved '+new Date(a.last_saved_at).toLocaleString()+(a.publication_state!=='current'?' · Sync delayed; saved work available':''):'Awaiting the first saved output';}
 }catch{}finally{setTimeout(pollOutputStatus,document.hidden?30000:10000);}
}pollOutputStatus();
addEventListener('message',event=>{
 if(event.origin!==location.origin||event.data?.type!=='sphere-show-outputs')return;
 const c=[...cards.values()].find(c=>c.iframe?.contentWindow===event.source);
 if(c&&c.a.id===event.data.id)showOutputs(c.a.id);
});

addEventListener('message',e=>{if(e.origin!==location.origin||e.data?.type!=='vm-render-metrics')return;const c=[...cards.values()].find(c=>c.iframe?.contentWindow===e.source);if(!c||c.a.viewKind!=='vm-desktop')return;c.card.dataset.desktopTargetFps=String(e.data.targetFps);c.card.dataset.desktopRequests=String(e.data.requests);});

// One shared publication poll; no independent thirty-client request storm.
let latestLabOutputs=new Map(),liveLabIds=new Set();
// Prefer the selected publication's own image. A previous capture stays usable
// while the renderer is working, including across a worker's task transition.
function posterFor(c){
 if(c.a.id==='ubuntu-04')return null;
 const output=latestLabOutputs.get(c.a.id);
 if(!output||!supportsWorkerOutput(c))return null;
 const direct=directOutput(c.a.id);
 const capture=output.card_capture;
 const ownCapture=value=>value?.url?.startsWith('/api/card-image/'+c.a.id+'/')&&/^\/api\/card-image\/[a-z0-9-]+\/[a-f0-9]{64}\.jpg$/.test(value.url);
 const published=(value,task)=>value?.task===task&&/^\/api\/preview\/[a-f0-9]{64}$/.test(value?.url||'');
 const candidates=[
  published(direct?.thumbnail,direct?.task)&&direct?.thumbnail,
  !direct&&output.preview?.kind==='image'&&published(output.preview,output.preview.task)&&output.preview,
  ownCapture(capture)&&capture,
  !direct&&published(output.thumbnail,output.current_task)&&output.thumbnail
 ];
 return candidates.find(value=>value&&!(c.failedImages?.get(value.url)>Date.now()))||null;
}

function inlinePreview(c){
 if(c.a.id==='ubuntu-04')return '/microduck/?card=1';
 const row=latestLabOutputs.get(c.a.id);
 if(!row)return null;
 if(['ubuntu-05','windows-01'].includes(c.a.id))return outputSource(c.a.id);
 const source=directOutput(c.a.id)||row.preview||row.current_draft;
 return analysisOutput(c.a.id)||(/^\/(?:api\/preview|viewer)\/[a-f0-9]{64}$/.test(source?.url||'')?source.url:null);
}
function showInline(c,url){
 if(c.inline?.getAttribute('src')===url)return;
 const frame=element('iframe','card-output-fallback');
 frame.title=c.a.id+' · Saved output preview';
 frame.inert=true;
 frame.tabIndex=-1;
 frame.onload=()=>{if(c.inline===frame)c.placeholder.hidden=true;};
 removeInline(c);
 c.inline=frame;
 frame.src=url;
 c.view.insertBefore(frame,c.cover);
}
function removeInline(c){
 if(c.inline){c.inline.remove();c.inline=null;c.placeholder.hidden=!!(c.iframe||c.poster?.naturalWidth);}
}
function showPoster(c,poster){
 const caption=c.a.id+' · '+(poster.previous?'Last captured output':poster.path||'Published worker output')+
  (poster.saved_at?' · '+new Date(poster.saved_at).toLocaleString():'');
 if(c.poster?.getAttribute('src')===poster.url){c.cover.title=caption;return;}
 if(c.pendingPoster?.getAttribute('src')===poster.url||c.failedImages?.get(poster.url)>Date.now())return;
 const image=element('img','worker-poster');
 image.alt=caption;
 image.decoding='async';image.draggable=false;
 c.pendingPoster=image;
 image.onload=()=>{
  if(c.pendingPoster!==image||focused===c.a.id)return;
  if(!image.naturalWidth||!image.naturalHeight){image.onerror();return;}
  c.pendingPoster=null;
  c.poster?.remove();
  c.poster=image;c.view.insertBefore(image,c.cover);c.cover.title=caption;
  removeInline(c);
  c.placeholder.hidden=true;
  if(c.iframe&&c.frameMode==='output-preview'){c.iframe.remove();c.iframe=null;}
 };
 image.onerror=()=>{
  if(c.pendingPoster!==image)return;
  c.pendingPoster=null;
  c.failedImages??=new Map();
  for(const [url,until] of c.failedImages)if(until<=Date.now())c.failedImages.delete(url);
  c.failedImages.set(poster.url,Date.now()+60000);
 };
 image.src=poster.url;
}
function removePoster(c){
 c.pendingPoster=null;
 if(c.poster){c.poster.remove();c.poster=null;c.cover.removeAttribute('title');c.placeholder.hidden=!!(c.iframe||c.inline);}
}
function unmountPreview(c){
 if(c.iframe&&c.frameMode==='output-preview'){
  c.iframe.remove();c.iframe=null;
  c.placeholder.hidden=!!c.poster?.naturalWidth;
 }
}
function describeOutput(c){
 const output=latestLabOutputs.get(c.a.id),preview=output?.preview;
 const title=c.a.displayName||c.a.title||c.a.runtime;
 const detail=preview?[preview.path,preview.task].filter(Boolean).join(' · '):(c.a.currentWork||'Waiting for published output');
 const [heading,description]=c.placeholder.children;
 if(heading.textContent!==title)heading.textContent=title;
 if(description.textContent!==detail)description.textContent=detail;
}
function schedulePreviews(){
 const ordered=[...cards.values()].sort((a,b)=>(b.position?.z||0)-(a.position?.z||0));
 const isOverview=!document.hidden&&!document.getElementById("worker-output-dialog")?.open&&!focused&&!window.CloudUI?.isOpen()&&!window.SwitchyardUI?.isOpen()&&!window.ArchitectureUI?.isOpen();
 // Full project pages can create WebGL contexts and poll large datasets.
 // Start a fallback page only while its card has the visitor’s attention.
 const hovered=isOverview&&ordered.find(c=>c.card.matches(':hover')&&supportsWorkerOutput(c)&&!posterFor(c));
 liveLabIds=new Set(hovered&&!inlinePreview(hovered)?[hovered.a.id]:[]);

 let next;
 for(const c of ordered){
  if(focused===c.a.id)continue;
  if(c.a.id==='ubuntu-01'||c.a.id==='cfd-01'){
   unmountPreview(c);
   if(isOverview){
    const guest=c.a.id==='cfd-01'?'cfd':'aec';
    const url='/api/'+guest+'-guest-frame?size=card&t='+Math.floor(Date.now()/10000);
    if(c.failedPoster!==url)showPoster(c,{url,path:'Live guest desktop'});
   }
   continue;
  }
  if(liveLabIds.has(c.a.id)){
   removePoster(c);
   if(!c.iframe&&!next)next=c;
   continue;
  }
  unmountPreview(c);
  const poster=posterFor(c);
  if(poster){showPoster(c,poster);continue;}
  const url=inlinePreview(c);
  if(url&&(hovered===c||(isOverview&&url==='/microduck/?card=1'))){
   showInline(c,url);
   continue;
  }
  removeInline(c);removePoster(c);describeOutput(c);
 }
 if(next)mount(next);
}
setInterval(schedulePreviews,800);
document.addEventListener('visibilitychange',schedulePreviews);
function pushLabPreview(c){if(c.iframe&&['output-preview','output-live'].includes(c.frameMode))c.iframe.contentWindow.postMessage({type:'live-lab-preview',id:c.a.id,agent:c.a,output:latestLabOutputs.get(c.a.id)||null,active:liveLabIds.has(c.a.id)&&!document.hidden&&!focused&&!window.CloudUI?.isOpen()&&!window.SwitchyardUI?.isOpen()&&!window.ArchitectureUI?.isOpen()},location.origin)}
setInterval(()=>{if(!document.hidden)for(const c of cards.values())pushLabPreview(c)},2000);

function openPublishedOutput(id){
 const existing=document.getElementById('worker-output-dialog');
 if(existing?.open&&existing.dataset.worker===id)return;
 showWorkerOutput(id);
}
function currentWorkerPublication(value) {
 if (!value) return null;
 const row = {...value};
 for (const key of ['preview', 'direct_output', 'thumbnail', 'card_capture', 'current_draft']) {
  const item = row[key];
  if (item && (!row.current_task || item.task !== row.current_task || item.previous)) row[key] = null;
 }
 return row;
}

function toggleAgentWebUI(id) {
 if (cards.has(id)) showWorkerOutput(id, true);
}

function projectFrame(dialog) {
 const pane = dialog.querySelector('.project-pane');
 let frame = pane.querySelector('iframe');
 if (!frame) {
  frame = document.createElement('iframe');
  frame.title = 'Current worker output';
  pane.append(frame);
 }
 const url = projectSource(dialog.dataset.worker);
 if (url !== frame.getAttribute('src')) frame.src = url;
}

function dismissNative(dialog) {
 dialog.nativeRequest?.abort();
 const pane = dialog.querySelector('.harness-pane');
 const frame = pane.querySelector('iframe');
 if (frame) {
  frame.contentWindow?.postMessage({type:'vm-release-control'}, location.origin);
  frame.remove();
 }
 pane.querySelector('.native-state').replaceChildren();
 pane.hidden = true;
 dialog.classList.remove('with-agent','guest-chat');
 const button = dialog.querySelector('.interact-agent');
 button.textContent = 'Interact with Agent';
 button.setAttribute('aria-expanded', 'false');
}

async function attachNative(dialog, card) {
 dismissNative(dialog);
 const pane = dialog.querySelector('.harness-pane');
 const status = pane.querySelector('.native-state');
 const button = dialog.querySelector('.interact-agent');
 const id = card.a.id;
 pane.hidden = false;
 dialog.classList.add('with-agent');
 projectFrame(dialog);
 button.textContent = 'Project only';
 button.setAttribute('aria-expanded','true');
 status.textContent = 'Connecting to the worker’s session…';
 const request = new AbortController();
 dialog.nativeRequest = request;
 try {
  const target = await resolveNativeWorker(card, request.signal);
  if (request.signal.aborted || !dialog.open || dialog.dataset.worker !== id) return;
  if (!target.url) throw Error(target.reason || 'The worker has no available native session.');
  projectFrame(dialog);
  const url = new URL(target.url, location.href);
  const sameStation = url.hostname === location.hostname && url.protocol === location.protocol;
  if (!sameStation || !['http:', 'https:'].includes(url.protocol)) throw Error('Invalid Station session address.');
  const frame = document.createElement('iframe');
  frame.title = id + ' · native agent session';
  frame.allow = 'fullscreen';
  frame.referrerPolicy = 'origin';
  frame.src = url.href;
  status.replaceChildren();
  pane.append(frame);
  dialog.turn=target.turn;
 } catch (err) {
  if (!request.signal.aborted) status.textContent = err.message || 'Native session unavailable.';
 }
}

function showWorkerOutput(id, withAgent=(id === 'ubuntu-04' || id === 'cfd-01')) {
 if (withAgent && !localStation() && location.protocol !== 'https:') {
  const target = new URL('/',location.href);
  target.protocol = 'https:';
  target.port = document.querySelector('meta[name="operator-port"]')?.content || '24400';
  target.searchParams.set('interact',id);
  location.assign(target.href);
  return;
 }
 const card = cards.get(id);
 if (!card) return;
 noteInteraction();
 let dialog = document.getElementById('worker-output-dialog');
 if (!dialog) {
  dialog = document.createElement('dialog');
  dialog.id = 'worker-output-dialog';
  dialog.setAttribute('aria-labelledby','worker-session-title');
  dialog.innerHTML = '<header><strong id="worker-session-title"></strong><button class="interact-agent" aria-controls="worker-harness" aria-expanded="false" type="button">Interact with Agent</button><button class="close-output" type="button">Back to constellation</button></header><div class="worker-panes"><section class="harness-pane" id="worker-harness" hidden><h2>Agent session</h2><p class="native-state" role="status"></p></section><section class="project-pane"><h2>Current project</h2></section></div>';
  document.body.append(dialog);
  dialog.querySelector('.close-output').onclick = () => dialog.close();
  dialog.querySelector('.interact-agent').onclick = () => {
   if (dialog.classList.contains('with-agent')) { dismissNative(dialog); projectFrame(dialog); }
   else showWorkerOutput(dialog.dataset.worker,true);
  };
  dialog.addEventListener('close', () => {
   if (dialog.open) return;
   dismissNative(dialog);
   dialog.querySelector('.project-pane iframe')?.remove();
   noteInteraction();
  });
 }
 if (dialog.dataset.worker !== id) dismissNative(dialog);
 dialog.dataset.worker = id;
 dialog.classList.toggle('desktop-project', typeof desktopPort === 'function' && !!desktopPort(id));
 dialog.querySelector('strong').textContent = card.a.displayName || id;
 dialog.style.zoom = 'calc(1 / var(--dashboard-density, 1))';
 if (!dialog.open) dialog.showModal();
 if (withAgent) attachNative(dialog, card);
 else projectFrame(dialog);
}

function followWorkerLink() {
 const url = new URL(location.href), id = url.searchParams.get('interact');
 if (!id || !cards.has(id)) return;
 url.searchParams.delete('interact');
 history.replaceState(history.state,'',url);
 showWorkerOutput(id,true);
}

function showOutputs(id) {
 if (id) { showWorkerOutput(id); return; }
 let dialog = document.getElementById('current-projects');
 if (!dialog) {
  dialog = document.createElement('dialog');
  dialog.id = 'current-projects';
  dialog.setAttribute('aria-label','Current worker projects');
  dialog.innerHTML='<header><strong>Current worker projects</strong><button type="button">Close</button></header><div></div>';
  dialog.querySelector('button').onclick=()=>dialog.close();
  document.body.append(dialog);
 }
 const list = dialog.querySelector('div');
 list.replaceChildren();
 for (const card of cards.values()) {
  const button = document.createElement('button');
  button.type='button';
  button.textContent=(card.a.displayName || card.a.id) + ' · ' + card.a.runtime;
  button.onclick=()=>{dialog.close();showWorkerOutput(card.a.id);};
  list.append(button);
 }
 if (!dialog.open) dialog.showModal();
}

async function followOpenSession(dialog) {
 if (!dialog?.open || !dialog.classList.contains('with-agent') || dialog.sessionCheckPending) return;
 const card=cards.get(dialog.dataset.worker);
 if (!card) return;
 const frame=dialog.querySelector('.harness-pane iframe');
 if (!frame) return;
 const request=dialog.nativeRequest;
 dialog.sessionCheckPending=true;
 try {
  const current=await resolveNativeWorker(card,request.signal);
  if (!request.signal.aborted && dialog.open && frame.isConnected && current.turn!=null && dialog.turn!=null && current.turn!==dialog.turn) {
   await attachNative(dialog,card);
  }
 } catch {} finally {dialog.sessionCheckPending=false;}
}
function localStation() { return ['localhost', '127.0.0.1', '[::1]'].includes(location.hostname); }
let operatorManifest;
async function lanWorker(id, signal) {
 if (!operatorManifest) {
  const res = await fetch('/operator-lan.json',{signal,cache:'no-store'});
  if (!res.ok) throw Error('The Station operator gateway is unavailable.');
  operatorManifest = await res.json();
 }
 const row = operatorManifest[id];
 if (!row) return null;
 if (!Number.isInteger(row.port) || row.port < 1024 || row.port > 65535 ||
     typeof row.path !== 'string' || !row.path.startsWith('/') || row.path.startsWith('//')) {
  throw Error('Invalid native session route.');
 }
 const target = new URL(location.origin);
 target.port = String(row.port);
 return {url:target.origin+row.path};
}
function isGuestChat(id) { return id==='ubuntu-01' || id==='cfd-01' || id==='windows-01'; }
function desktopPort(id) { return id === 'ubuntu-01' ? 39109 : id === 'cfd-01' ? 39119 : null; }
function projectSource(id) {
 if (id === 'cfd-01') return '/result-preview.html?agent=cfd-01&view=project';
 if (localStation() && location.port === '23110') {
  if (id === 'ubuntu-04') return location.protocol+'//'+location.hostname+':41088/';
  if (desktopPort(id)) return location.protocol+'//'+location.hostname+':'+desktopPort(id)+'/watch?view=project';
 }
 if (location.protocol === 'https:' && operatorManifest) {
  const stream = id === 'ubuntu-04' ? operatorManifest['microduck-project'] : null;
  const desktop = desktopPort(id) && operatorManifest[id];
  if (stream || desktop) return location.protocol+'//'+location.hostname+':'+(stream||desktop).port+(stream?'/':'/watch?view=project');
 }
 return outputSource(id);
}
async function resolveNativeWorker(card, signal) {
 const id = card.a.id;
 if (!localStation()) {
  const target=await lanWorker(id,signal);
  if (!target) throw Error('This worker has no configured operator route.');
  if (desktopPort(id)) return target;
  const res=await fetch('/native-agent?id='+encodeURIComponent(id),{signal,cache:'no-store'});
  if (!res.ok) throw Error('The Station could not locate the native session.');
  const state=await res.json();
  return state.available ? {...target,turn:state.turn} : {reason:state.reason};
 }
 if (desktopPort(id)) return {url:location.protocol+'//'+location.hostname+':'+desktopPort(id)+'/interact?view=hermes'};
 const response = await fetch('/native-agent?id=' + encodeURIComponent(id), {cache:'no-store',signal});
 if (!response.ok) throw Error('The station could not connect to this worker’s native interface.');
 const entry = await response.json();
 if (!entry.available) return {reason:entry.reason};
 const local=new URL(entry.url, location.href);local.hostname=location.hostname;return {url:local.href,turn:entry.turn};
}
