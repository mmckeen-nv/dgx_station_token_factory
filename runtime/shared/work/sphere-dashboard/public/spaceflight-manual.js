import {plan,parsePrompt,AU,EPOCH} from './spaceflight-planner.js';
import {simulate} from './advanced-flight.js';
const $=id=>document.getElementById(id), form=document.querySelector('form'), submit=form.querySelector('[type=submit]');
const date=t=>new Date(t).toISOString().slice(0,10);
const cap=s=>s[0].toUpperCase()+s.slice(1);
let source, mission;
function status(text,error=false){$('status').textContent=text;$('status').classList.toggle('error',error);}
async function checked(url){
 const r=await fetch(url,{signal:AbortSignal.timeout(20000)});
 if(!r.ok)throw Error('The lab’s saved ephemeris is temporarily unavailable. Try again shortly.');
 return r;
}
async function load(){
 const output=(await (await checked('/api/output-status')).json()).agents.find(a=>a.id==='ubuntu-02');
 const url=output?.preview?.url;
 if(!/^\/api\/preview\/[a-f0-9]{64}$/.test(url||''))throw Error('The lab has no published ephemeris yet.');
 const entry=await checked(url);
 if(!/^\/api\/lab-view\/[a-f0-9]{64}\/space\.html$/.test(new URL(entry.url).pathname))throw Error('The published Spaceflight entry changed.');
 await entry.body?.cancel();
 const archive=await checked(new URL('fleet-index.bin',entry.url));
 const fleet=await new Response(archive.body.pipeThrough(new DecompressionStream('gzip'))).json();
 return {objects:fleet.objects,revision:output.preview.revision,labURL:new URL('manual-space.html',entry.url).href};
}
function draw(){
 const i=Number($('time').value),{points,from,to}=mission;
 $('date').textContent=date(mission.launch+(mission.arrival-mission.launch)*i/240);
 const extent=Math.max(AU,...[...points,...from,...to].map(p=>Math.max(Math.abs(p[0]),Math.abs(p[1])))),s=185/extent;
 const xy=p=>[320+p[0]*s,210-p[1]*s];
 const svg=$('map');svg.replaceChildren();
 const node=(tag,attrs,text)=>{const e=document.createElementNS('http://www.w3.org/2000/svg',tag);for(const [k,v] of Object.entries(attrs))e.setAttribute(k,v);if(text)e.textContent=text;svg.append(e);};
 for(const r of [.25,.5,.75,1])node('circle',{cx:320,cy:210,r:185*r,fill:'none',stroke:'#263445','stroke-dasharray':'3 6'});
 for(const [list,color] of [[from,'#619dd5'],[to,'#cb9976'],[points,'#b7e89b']])node('polyline',{points:list.map(p=>xy(p).join(',')).join(' '),stroke:color,'stroke-width':list===points?2.4:1,fill:'none'});
 for(const [p,label,color,r] of [[[0,0],'Sun','#fbd28a',5],[from[i],cap(mission.origin),'#8bc8ff',5],[to[i],cap(mission.target),'#ffc29c',5],[points[i],'Spacecraft','#cbffa8',4]]){
  const [x,y]=xy(p);node('circle',{cx:x,cy:y,r,fill:color});node('text',{x:x+8,y:y+(label==='Spacecraft'?-8:15),fill:color,'font-size':13},label);
 }
}
document.querySelectorAll('[data-prompt]').forEach(b=>b.onclick=()=>{$('prompt').value=b.dataset.prompt;$('prompt').focus();});
form.addEventListener('submit',async e=>{
 e.preventDefault();if($('hermes').disabled)return;let spec;try{spec=parsePrompt($('prompt').value);}catch(err){status(err.message,true);return;}
 submit.disabled=true;$('hermes').disabled=true;status('Loading saved ephemerides and calculating transfer…');
 try{
  source ||= await load();
  const calculated=plan(spec,source.objects);
  mission={...calculated,revision:source.revision,prompt:$('prompt').value.trim()};
  $('route').textContent=cap(spec.origin)+' → '+cap(spec.target);
  $('time').value=0;$('details').hidden=false;const dl=$('metrics');dl.replaceChildren();
  for(const [label,value] of [['Flight duration',spec.flightDays+' days'],['Departure excess speed',mission.departureSpeed.toFixed(2)+' km/s'],['Arrival excess speed',mission.arrivalSpeed.toFixed(2)+' km/s'],['Integration residual',mission.residual.toFixed(2)+' km']]){
   const block=document.createElement('div'),term=document.createElement('dt'),detail=document.createElement('dd');
   term.textContent=label;detail.textContent=value;block.append(term,detail);dl.append(block);
  }
  $('time').parentElement.querySelector('label').hidden=false;$('time').hidden=false;$('map').hidden=false;draw();status('Transfer calculated. Drag the timeline to explore the flight.');
 }catch(err){status(err.message,true);}finally{submit.disabled=false;$('hermes').disabled=false;}
});
$('time').oninput=draw;
$('download').onclick=()=>{
 if(mission.segments){
  saveMission({...mission,timeScale:'TDB',epoch:date(EPOCH),frame:'heliocentric ICRF',units:['s','km','km','km','km/s','km/s','km/s']});
  return;
 }
 const {points,from,to,launch,arrival,...metadata}=mission;
 saveMission({...metadata,launch:date(launch),arrival:date(arrival),timeScale:'TDB',frame:'heliocentric ICRF',model:'single-revolution prograde Lambert, solar point mass; no capture',positionUnit:'km',samples:points.map((positionKm,i)=>({elapsedSeconds:mission.flightDays*86400*i/240,positionKm}))});
};
function saveMission(data){
 const url=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:'application/json'}));
 const a=document.createElement('a');a.href=url;a.download='spaceflight-'+mission.origin+'-'+mission.target+'.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
}

let waitTimer;
const panel=$('lab-panel'),frame=$('lab-frame');
const labStatus=text=>{$('lab-status').textContent=text;};
const panels=Array.from(document.querySelectorAll('main > section')).filter(s=>s!==panel);
function openLab(){
 if(!mission||!source)return;
 panels.forEach(s=>s.hidden=true);panel.hidden=false;panel.parentElement.classList.add('lab-mode');
 labStatus('Opening the custom flight in the 3D lab…');
 frame.src=source.labURL;
 clearTimeout(waitTimer);waitTimer=setTimeout(()=>labStatus('The 3D lab could not load the mission. Return to the planner and try again.'),25000);
}
$('send').onclick=openLab;
$('back').onclick=()=>{
 clearTimeout(waitTimer);frame.removeAttribute('src');panel.hidden=true;panel.parentElement.classList.remove('lab-mode');panels.forEach(s=>s.hidden=false);$('send').focus();
};
addEventListener('message',e=>{
 if(panel.hidden||e.source!==frame.contentWindow||e.origin!=='null')return;
 if(e.data?.type==='spaceflight-manual-ready'){
  const {origin,target,launch,arrival,points,residual,departureSpeed,arrivalSpeed}=mission;
  // The lab is deliberately sandboxed with an opaque origin; send only to this frame.
  frame.contentWindow.postMessage({type:'spaceflight-manual-flight',mission:mission.segments?mission:{origin,target,start:(launch-EPOCH)/1000,end:(arrival-EPOCH)/1000,points,residual,departureSpeed,arrivalSpeed}},'*');
 }else if(e.data?.type==='spaceflight-manual-loaded'||e.data?.type==='spaceflight-manual-rejected'){
  clearTimeout(waitTimer);labStatus(e.data.type.endsWith('loaded')?'Custom flight loaded.':'The lab rejected this trajectory.');
 }
});

$('hermes').onclick=async()=>{
 const prompt=$('prompt').value.trim();
 if(!prompt){status('Describe your mission first.',true);$('prompt').focus();return;}
 submit.disabled=true;$('hermes').disabled=true;status('Hermes is interpreting your mission…');
 try{
  const response=await fetch('/api/spaceflight/hermes',{method:'POST',headers:{'Content-Type':'application/json'},
   body:JSON.stringify({prompt}),signal:AbortSignal.timeout(115000)});
  const spec=await response.json();
  if(!response.ok)throw Error(spec.error||'Hermes is temporarily unavailable.');
  status('Calculating the trajectory…');
  await new Promise(requestAnimationFrame);
  source ||= await load();
  mission=simulate(spec,source.objects);
  $('route').textContent=cap(mission.origin)+' → '+cap(mission.target);
  $('map').hidden=true;$('details').hidden=false;$('time').hidden=true;$('time').parentElement.querySelector('label').hidden=true;
  $('metrics').textContent=mission.note;
  status('Hermes mission simulated.');
  openLab();
 }catch(error){status(error.message,true);}
 finally{submit.disabled=false;$('hermes').disabled=false;}
};
