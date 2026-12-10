let RFB,rfbModule;
const $=id=>document.getElementById(id),id=/^\/vm\/(0[1-6])\/$/.exec(location.pathname)?.[1];
let focused=parent===window,sceneMode=false;
let rfb=null,control=false,live=false,revision=0,timer,failures=0;
const names={'01':'Architecture','02':'Earth','03':'Molecules','04':'MicroDuck','05':'Plasma','06':'Security'};$('name').textContent=names[id]||'Workspace';
function setScene(want){sceneMode=id==='04'&&want&&!control;$('scene').hidden=!sceneMode;$('desktop').hidden=sceneMode;$('scene-mode').classList.toggle('active',sceneMode);$('desktop-mode').classList.toggle('active',!sceneMode);if(sceneMode&&!$('scene').src)$('scene').src='/vm-visualizer/04/?darkMode&fixedDpr=0.75';if(!sceneMode){$('scene').removeAttribute('src');$('render-fps').textContent='';}}
if(id==='04'){$('scene-mode').hidden=$('desktop-mode').hidden=false;$('scene-mode').onclick=()=>setScene(true);$('desktop-mode').onclick=()=>setScene(false);}
// A VM opens on its complete desktop. Scene-only viewing is an explicit choice.
function quality(){if(!focused&&sceneMode)setScene(false);if(rfb)rfb.qualityLevel=focused?9:3;wakeDesktop();}

// Request-driven framebuffer updates: full rate only for the selected desktop.
// Do not advertise continuous push updates, which bypass request pacing.
function paceDesktop(RFB,getClient,isFocused){
 const encodings=RFB.messages.clientEncodings,request=RFB.messages.fbUpdateRequest;
 let last=0,timer,pending,requests=0,reportedAt=-Infinity;
 RFB.messages.clientEncodings=function(sock,list){return encodings.call(this,sock,list.filter(n=>n!==-313));};
 function flush(){clearTimeout(timer);timer=null;if(!pending||document.hidden)return;
  const client=getClient();if(!client||client._sock!==pending.sock){pending=null;return;}
  const wait=1000/(isFocused()?30:2)-(performance.now()-last);
  if(wait>1){timer=setTimeout(flush,wait);return;}
  const p=pending;pending=null;last=performance.now();document.documentElement.dataset.desktopRequests=String(++requests);document.documentElement.dataset.desktopTargetFps=String(isFocused()?30:2);request.call(RFB.messages,p.sock,true,...p.args);if(parent!==window&&last-reportedAt>=2000){reportedAt=last;parent.postMessage({type:'vm-render-metrics',targetFps:isFocused()?30:2,requests},location.origin);}
 }
 RFB.messages.fbUpdateRequest=function(sock,incremental,...args){
  if(!incremental)return request.call(this,sock,incremental,...args);
  pending={sock,args};flush();
 };
 document.addEventListener('visibilitychange',flush);
 return flush;
}

let wakeDesktop=()=>{};
function loadRFB(){return rfbModule||(rfbModule=import('/vendor/novnc/core/rfb.js').then(module=>{
 RFB=module.default;
 wakeDesktop=paceDesktop(RFB,()=>rfb,()=>focused);
 return RFB;
}));}
function scheduleReconnect(){clearTimeout(timer);if(document.hidden)return;const delay=Math.min(30000,1000*2**Math.min(++failures,5));timer=setTimeout(()=>connect(false),delay);}
function ui(message){$('message').textContent=message;$('control').textContent=control?'Release control':'Take control';$('control').classList.toggle('active',control);$('cad').disabled=$('paste').disabled=!(control&&live);$('hint').textContent=control?'Controlling · Click the desktop to type. Release control before leaving.':'View only · Take control to use keyboard and mouse. One controller per VM.';}
async function connect(wantControl=false){
 clearTimeout(timer);const current=++revision;const old=rfb;rfb=null;old?.disconnect();control=wantControl;if(wantControl)setScene(false);live=false;ui('Connecting…');
 try{
  const response=await fetch('/api/vms',{cache:'no-store'});if(current!==revision)return;
  if(response.status===401){control=false;ui('Dashboard sign-in required');$('signin').hidden=false;return;}
  if(!response.ok)throw Error('Inventory unavailable');$('signin').hidden=true;
  // Wait for the previous WebSocket close to release its exclusive lease.
  if(wantControl)await new Promise(r=>setTimeout(r,150));if(current!==revision)return;
  let importTimeout;try{await Promise.race([loadRFB(),new Promise((_,reject)=>{importTimeout=setTimeout(()=>reject(Error('Desktop renderer initialization timed out')),8000);})]);}finally{clearTimeout(importTimeout);}if(current!==revision)return;
  $('desktop').replaceChildren();const client=new RFB($('desktop'),`${location.protocol==='https:'?'wss:':'ws:'}//${location.host}/api/vms/${id}/desktop${wantControl?'?control=1':''}`);rfb=client;
  client.viewOnly=!wantControl;client.scaleViewport=true;client.resizeSession=false;client.qualityLevel=focused?9:3;client.compressionLevel=2;
  client.addEventListener('connect',()=>{if(current!==revision)return;failures=0;live=true;ui(wantControl?'Control active':'Live · View only');});
  client.addEventListener('disconnect',()=>{if(current!==revision)return;live=false;rfb=null;if(wantControl){control=false;ui('Control unavailable or released · another viewer may own it');timer=setTimeout(()=>connect(false),1400);}else{ui('Reconnecting…');scheduleReconnect();}});
 }catch(error){if(current===revision){control=false;ui(error?.message==='Desktop renderer initialization timed out'?'Desktop initialization timed out · Live scene remains available':'Desktop unavailable · Retrying automatically');scheduleReconnect();}}
}
function release(){if(control)connect(false);}
$('control').onclick=()=>connect(!control);$('reconnect').onclick=()=>connect(false);$('cad').onclick=()=>{if(control&&live){rfb.sendCtrlAltDel();rfb.focus();}};
$('paste').onclick=()=>{if(control&&live)$('paste-dialog').showModal();};
$('paste-dialog').addEventListener('close',()=>{if($('paste-dialog').returnValue==='send'&&control&&live){rfb.clipboardPasteFrom($('paste-text').value);rfb.focus();}$('paste-text').value='';});
addEventListener('message',e=>{if(e.origin===location.origin&&e.source===$('scene').contentWindow&&e.data?.type==='vm-scene-fps'){$('render-fps').textContent=e.data.fps.toFixed(1)+' scene fps';if(sceneMode&&e.data.fps<=15.5)$('hint').textContent='Live scene running below target · Desktop view remains available';else if(sceneMode)$('hint').textContent='Live Isaac Lab scene · Drag to orbit · Desktop for keyboard and mouse';return;}if(e.origin===location.origin&&e.source===parent&&e.data?.type==='vm-display-quality'){focused=!!e.data.focused;quality();return;}if(e.origin===location.origin&&e.source===parent&&e.data?.type==='vm-release-control')release();});
addEventListener('blur',()=>{if(control)rfb?.blur();});
document.addEventListener('visibilitychange',()=>{if(document.hidden){revision++;clearTimeout(timer);rfb?.disconnect();rfb=null;control=false;live=false;ui('Paused');}else connect(false);});
addEventListener('pagehide',()=>{revision++;rfb?.disconnect();});connect(false);quality();

let conversationKey='';
async function pollAgent(){
 try{const r=await fetch('/api/vm-workloads',{cache:'no-store'});if(!r.ok)throw Error();const d=await r.json(),w=d.workers.find(x=>x.id===id);if(!w)throw Error();
 $('agent-state').textContent=w.fresh?(w.running?'Working':'Continuing'):'Reconnecting';$('agent-meta').textContent=`${w.evidence_files||0} saved artifacts · Turn ${w.turn||'—'}`;
 parent.postMessage({type:'sphere-vm-progress',id:'ubuntu-'+id,fresh:w.fresh,running:w.running,evidenceFiles:w.evidence_files,lastArtifactAt:w.last_artifact_at,turn:w.turn},location.origin);
 const messages=w.messages||[],key=JSON.stringify(messages);if(key!==conversationKey){conversationKey=key;const list=$('messages'),follow=list.scrollHeight-list.scrollTop-list.clientHeight<70;list.replaceChildren();
  for(const m of messages){if(m.role==='assistant'&&!m.text&&!m.tools?.length)continue;const entry=document.createElement('article');entry.className='entry '+m.role;const label=document.createElement('b');label.textContent=m.role==='assistant'?'Hermes':m.role==='user'?'Work order':m.tool||'Tool';entry.append(label);
   if(m.role==='tool'){const details=document.createElement('details'),summary=document.createElement('summary'),pre=document.createElement('pre');summary.textContent=(m.text||'').replace(/\s+/g,' ').slice(0,110)||'View tool result';pre.textContent=m.text;details.append(summary,pre);entry.append(details);}else{if(m.text){const text=document.createElement('p');text.textContent=m.text;entry.append(text);}if(m.tools?.length){const tool=document.createElement('p');tool.textContent=m.tools.join(' · ');tool.style.color='#8ca4b5';entry.append(tool);}}list.append(entry);}
  if(!messages.length){const note=document.createElement('p');note.textContent='Hermes is preparing the next step.';list.append(note);}if(follow)list.scrollTop=list.scrollHeight;
 }
 }catch{$('agent-state').textContent='Reconnecting';}finally{setTimeout(pollAgent,document.hidden?30000:focused?3000:12000);}
}pollAgent();

addEventListener('online',()=>{failures=0;if(!live&&!control)connect(false);});
$('outputs').onclick=()=>{if(parent!==window)parent.postMessage({type:'sphere-show-outputs',id:'ubuntu-'+id},location.origin);else window.open('/work?agent=ubuntu-'+id,'_blank','noopener');};
