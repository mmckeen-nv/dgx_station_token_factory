(()=>{'use strict';const $=id=>document.getElementById(id),params=new URLSearchParams(location.search),id=params.get('agent')||(params.get('solver')==='current'?'windows-06':null),interactive=params.get('interactive')==='1';let frame='',goodImage='',row=null,active=false,revision='',imageSerial=0,pending=null;

 // Standalone output tabs keep the viewer open when entering the agent session.
function currentWorkerPublication(value) {
 if (!value) return null;
 const row = {...value};
 for (const key of ['preview', 'direct_output', 'thumbnail', 'card_capture', 'current_draft']) {
  const item = row[key];
  if (item && (!row.current_task || item.task !== row.current_task || item.previous)) row[key] = null;
 }
 return row;
}

 function nativeAgentUrl(agent){return agent?'/?interact='+encodeURIComponent(agent):null;}
 function addAgentInteraction(){
  if(parent!==window||$('interact-with-agent'))return;
  const href=nativeAgentUrl(id);if(!href)return;
  const generic=$('lab')&&$('summary'),container=generic?document.querySelector('footer'):id==='windows-01'?document.querySelector('main > header'):id==='ubuntu-05'?document.querySelector('nav[aria-label="Experiment history"]'):null;
  if(!container)return;
  if(!generic&&id==='ubuntu-05')container.style.flexWrap='wrap';
  const link=document.createElement('a');link.id='interact-with-agent';link.href=href;link.textContent='Interact with Agent';link.title='Open the agent session beside its current project';
  link.style.cssText='display:inline-flex;align-items:center;justify-content:center;flex:0 0 auto;padding:4px 9px;border:1px solid #668a45;border-radius:5px;background:#203227;color:#d7efbe;font:600 11px/1.2 system-ui;text-decoration:none;white-space:nowrap';
  container.append(link);
 }
 addAgentInteraction();
 // The factory and fusion wrappers own their renderers and only share this link.
 if(!$('lab')||!$('summary'))return;
 if (id === 'ubuntu-04' && interactive && params.get('station')!=='windows') {
  const scene = $('lab');
  const nativeFrame = document.createElement('iframe');
  nativeFrame.id = scene.id;
  nativeFrame.title = 'Live MicroDuck policy in Isaac Lab';
  nativeFrame.style.cssText = 'width:100%;height:100%;transform:none';
  nativeFrame.src = '/vm-visualizer/04/';
  scene.replaceWith(nativeFrame);
  $('summary').hidden = true;
  $('stamp').textContent = 'MicroDuck policy playback · Isaac Lab';
  return;
 }
 const safe=url=>/^\/(?:api\/preview|viewer)\/[a-f0-9]{64}$/.test(url||'');
 const stamp=at=>at?'Saved '+new Date(at).toLocaleString([],{month:'short',day:'numeric',hour:'2-digit',minute:'2-digit'}):'Awaiting saved output';
 function scale(){const e=$('lab'),box=document.querySelector('main');if(interactive){e.style.width='100%';e.style.height='100%';e.style.left='0';e.style.transform='none';return}const s=Math.min(box.clientWidth/1280,box.clientHeight/720);e.style.transform=`scale(${s})`;e.style.left=((box.clientWidth-1280*s)/2)+'px'}new ResizeObserver(scale).observe(document.querySelector('main'));
 // A checkpoint can precede the HTML report. Show only current catalog objects.
 const titles={"hermes-07": "Production Debugging", "hermes-08": "Data Quality", "hermes-09": "Capacity Engineering", "hermes-10": "Retrieval Evaluation", "opencode-01": "Rail Dispatch", "opencode-02": "Warehouse Robotics", "opencode-03": "Temporal Knowledge", "opencode-04": "Engineering Change Review", "opencode-05": "Urban 6G Radio Lab", "opencode-06": "Experiment Pipelines", "opencode-07": "Injection Tooling", "openclaw-01": "Corpus Engineering", "openclaw-02": "Citation Assurance", "openclaw-03": "Experiment Operations", "openclaw-04": "Global Logistics", "openclaw-05": "Automotive Forming", "openclaw-06": "Airless Tire Engineering", "openclaw-07": "Storage Reliability", "ubuntu-01": "AEC Design Studio", "ubuntu-02": "Spaceflight Mission Lab", "ubuntu-03": "Drug Discovery", "ubuntu-04": "Robotics Control Lab", "ubuntu-05": "Fusion Reactor Lab", "windows-01": "Automotive Works", "windows-02": "Quantum Lab", "windows-03": "Earth Observation", "windows-04": "Molecular Properties", "windows-05": "Manufacturing Design", "windows-06": "Plasma Transport", "cfd-01": "Airfoil CFD Lab"};
 const assignment={"hermes-07": "Reproduce a retry bug, repair the order handler and measure database reads.", "hermes-08": "Detect injected data faults and verify repairs against the original records.", "hermes-09": "Check the resource limits under load and compare capacity decisions.", "hermes-10": "Measure recall and ranking quality against a reference set.", "opencode-01": "Reschedule delayed trains around a closed platform. Minimize passenger delay.", "opencode-02": "Compile the robot planner, then replay picks, charging, crossing and packing.", "opencode-03": "Resolve conflicting facts at the requested point in time.", "opencode-04": "Match a service question to a released revision and the correct serial range.", "opencode-05": "Trace signal paths and redistribute towers to improve street coverage.", "opencode-06": "Replay the experimental pipeline and test recovery from failures.", "opencode-07": "Check tooling geometry against manufacturing constraints.", "openclaw-01": "Build the searchable corpus and check the index against the source records.", "openclaw-02": "Check claims against their cited passages.", "openclaw-03": "Compare scheduling policies across workloads and resource limits.", "openclaw-04": "Evaluate shipment routes, capacity and delays.", "openclaw-05": "Evaluate forming constraints and inspect the generated parts.", "openclaw-06": "Build a new spoke topology and compare its deformation under load.", "openclaw-07": "Exercise recovery and consistency under storage faults.", "ubuntu-01": "Inspect the current architectural model and verify the latest revision.", "ubuntu-02": "Check orbital trajectories and mission constraints.", "ubuntu-03": "Measure molecular property predictions on held-out structures.", "ubuntu-04": "Train a walking policy in Isaac Lab and measure its performance.", "ubuntu-05": "Compare plasma transport and heat balance across reactor designs.", "windows-01": "Balance assembly capacity and order delivery.", "windows-02": "Measure quantum circuit accuracy under noise and finite sampling.", "windows-03": "Analyze features in current satellite observations.", "windows-04": "Evaluate structure and property predictions.", "windows-05": "Compare machining constraints, mass and cost.", "windows-06": "Measure how heat spreads and check numerical stability.", "cfd-01": "Compare pressure fields for a reference profile and the new geometry."};
 const el=(root,name,value,css)=>{const n=document.createElement(name);n.textContent=value;n.style.cssText=css||'';root.append(n);return n};
 let draftKey='',liveAgent;
 // Display the recorded grid itself. No interpolation or synthetic samples.
 function renderRecords(box,d,item){
  const safeText=v=>typeof v==='string'&&!/(password|token|credential|https?:|api.?key|authorization|private.key|bearer |sk-[a-z0-9]{12})/i.test(v)?v.slice(0,280):'';
  const caption=title=>{
   el(box,'h3',title,'margin-bottom:3px;color:#effaff');
   el(box,'div',item.path,'overflow-wrap:anywhere;color:#81b2c5;font:12px monospace;margin-bottom:14px');
  };
  if(id==='opencode-05' && [d?.start_served,d?.final_served,d?.street_samples].every(Number.isInteger)
      && d.street_samples>0 && [d.start_served,d.final_served].every(n=>n>=0&&n<=d.street_samples)){
   caption('Coverage replay · '+safeText(d.city));
   el(box,'p','Street samples served before and after the agent’s changes. Each bar uses the same '+d.street_samples+' samples.');
   for(const [name,n,color] of [['Starting network',d.start_served,'#77a3cf'],['Agent plan',d.final_served,'#62e5be']]){
    el(box,'strong',name+'   '+n+' / '+d.street_samples);
    const track=el(box,'div','','margin:7px 0 20px;background:#1e3549;border-radius:4px');
    el(track,'div','','height:26px;border-radius:4px;background:'+color+';width:'+100*n/d.street_samples+'%');
   }
   if(Number.isInteger(d.accepted_changes_replayed))el(box,'p',d.accepted_changes_replayed+' accepted changes replayed. The 3D view opens when the current plan and geometry are published together.');
   return true;
  }
  if(Array.isArray(d?.checks)&&d.checks.some(c=>typeof(c?.ok??c?.pass)==='boolean')){
   caption('Checks on the agent’s changes');
   for(const check of d.checks.slice(0,12)){
    const ok=check?.ok??check?.pass;
    if(typeof ok!=='boolean')continue;
    const name=safeText(check.metric)||safeText(check.id).replace(/_/g,' ');
    const line=el(box,'details','','border-top:1px solid #274457;padding:10px 0;overflow-wrap:anywhere');
    el(line,'summary',(ok?'Passed   ':'Failed   ')+name,'cursor:pointer;color:'+(ok?'#92f6cd':'#ffc084'));
    const info=safeText(check.detail)||safeText(check.tolerance);
    if(info)el(line,'p',info);
    if(check.recomputed){
     const data=JSON.stringify(check.recomputed,null,2);
     el(line,'pre',safeText(data),'white-space:pre-wrap');
    }
    if(!ok)line.open=true;
   }
   return true;
  }
  if(id==='openclaw-05' && d && typeof d==='object'){
   const rows=Object.entries(d).filter(([k,v])=>/^\d+$/.test(k)&&Number.isFinite(v?.band_active)&&v.band_active>=0).slice(0,32);
   if(rows.length>1){
    caption('Active band by sample');
    const max=Math.max(...rows.map(([,v])=>v.band_active))||1;
    for(const [k,v] of rows){
     const row=el(box,'div','','display:grid;grid-template-columns:3em 1fr 8em;gap:12px;align-items:center;padding:5px 0;font:13px monospace');
     el(row,'span',k);const bar=el(row,'div','','background:#153349');
     el(bar,'div','','background:#6bd5c9;height:14px;width:'+100*v.band_active/max+'%');
     el(row,'span',v.band_active.toPrecision(4));
    }
    return true;
   }
  }
  return false;
 }
 function heatReplay(metrics,data,file){
  const frames=data?.snapshots,grid=frames?.[0]?.field;
  if(!Array.isArray(frames)||frames.length<2||!Array.isArray(grid)||!Array.isArray(grid[0]))return false;
  const w=grid[0].length,h=grid.length;
  if(w<2||h<2||w*h*frames.length>1000000)return false;
  let lo=Infinity,hi=-Infinity,prev=-Infinity;
  for(const {t,field} of frames){
   if(!Number.isFinite(t)||t<=prev||!Array.isArray(field)||field.length!==h)return false;
   prev=t;
   for(const line of field){
    if(!Array.isArray(line)||line.length!==w)return false;
    for(const x of line){
     if(!Number.isFinite(x))return false;
     lo=Math.min(lo,x);hi=Math.max(hi,x);
    }
   }
  }
  const section=el(metrics,'section','','background:#08192a;padding:15px;border-radius:10px');
  el(section,'strong','Recorded diffusion field · '+file.path,'color:#f0f9ff;overflow-wrap:anywhere');
  const canvas=el(section,'canvas','','display:block;width:min(100%,390px);margin:12px auto;aspect-ratio:'+w+'/'+h+';image-rendering:pixelated');
  canvas.width=w;canvas.height=h;
  const ctx=canvas.getContext('2d'),pixels=ctx.createImageData(w,h);
  const colors=[[14,26,65],[35,75,145],[24,176,184],[254,182,88],[255,244,196]];
  const legend=el(section,'div','','display:flex;align-items:center;gap:8px;font:12px monospace');
  el(legend,'span',lo.toPrecision(3));
  el(legend,'div','','height:8px;flex:1;background:linear-gradient(to right,'+colors.map(c=>'rgb('+c.join(',')+')').join(',')+')');
  el(legend,'span',hi.toPrecision(3));
  const controls=el(section,'div','','display:flex;align-items:center;gap:10px;margin-top:12px');
  const play=el(controls,'button','Pause','cursor:pointer;color:#97f3dd;background:#133044;border:1px solid #476176;padding:6px;border-radius:4px');
  const slider=el(controls,'input','','flex:1;min-width:50px;accent-color:#67decb');
  const stamp=el(controls,'output','','font:12px monospace');
  slider.type='range';slider.min=0;slider.max=frames.length-1;slider.setAttribute('aria-label','Saved field frame');
  let i=0,running=!matchMedia('(prefers-reduced-motion: reduce)').matches;
  function draw(){
   const frame=frames[i];
   for(let y=0;y<h;y++)for(let x=0;x<w;x++){
    const q=Math.min(3.99999,4*(frame.field[y][x]-lo)/(hi-lo||1)),a=Math.floor(q),j=((h-y-1)*w+x)*4;
    for(let n=0;n<3;n++)pixels.data[j+n]=colors[a][n]+(colors[a+1][n]-colors[a][n])*(q-a);
    pixels.data[j+3]=255;
   }
   ctx.putImageData(pixels,0,0);slider.value=i;
   stamp.textContent='t = '+frame.t.toPrecision(4);
   play.textContent=running?'Pause':'Play';
  }
  slider.oninput=()=>{i=+slider.value;running=false;draw()};
  play.onclick=()=>{running=!running;draw()};
  draw();
  const timer=setInterval(()=>{
   if(!canvas.isConnected||$('summary').hidden){clearInterval(timer);return}
   if(document.hidden||!running)return;
   i=(i+1)%frames.length;draw();
  },Math.max(48,Math.min(350,10000/frames.length)));
  return true;
 }
 function fallback(){
  if(goodImage){$('picture').src=goodImage;$('picture').hidden=false;$('summary').hidden=true;return}
  $('picture').hidden=true;$('summary').hidden=false;
  const key=[row?.current_task,row?.run_started_at,row?.revision,row?.current_files?.map(f=>f.id).join(),row?.field_record?.id,row?.starter?.score,liveAgent?.status].join('/');
  if(row?.starter&&!row?.current_files?.length)$('stamp').textContent='Benchmark baseline · awaiting agent replay';
  if(id==='windows-03'&&row?.terrain_input)$('stamp').textContent='SRTM input · awaiting analysis';
  if(draftKey===key)return;
  draftKey=key;
  const files=row?.current_files||[],box=$('activity');
  $('summary').style.cssText='justify-content:flex-start;overflow:auto;padding:clamp(16px,4vw,58px)';
  $('kind').textContent=(liveAgent?.status||'Current work').toUpperCase()+'   /   '+(row?.current_task||'Workspace');
  $('title').textContent=titles[id]||liveAgent?.displayName||id;
  $('note').textContent=row?.meshPending?'The current mesh cannot enclose a solid. Showing the worker’s draft while the export is repaired.':assignment[id]||'Current experiment';
  $('note').style.cssText='font:16px/1.55 system-ui;max-width:66ch';
  box.replaceChildren();box.style.cssText='font:14px/1.5 system-ui;max-height:none;overflow:visible;color:#bfd6e7';
  const metrics=el(box,'div','');
  if(id==='windows-03'&&row?.terrain_input){
   const raw=Uint8Array.from(atob(row.terrain_input),ch=>ch.charCodeAt(0));
   if(raw.length===91*91*2){
    const values=new DataView(raw.buffer);
    el(metrics,'h3','N37W123 · source terrain · elevation in metres');
    const canvas=el(metrics,'canvas','','display:block;width:min(100%,440px);aspect-ratio:1;border-radius:8px');
    canvas.width=canvas.height=91;
    const ctx=canvas.getContext('2d');
    let low=Infinity,high=-Infinity;
    for(let i=0;i<91*91;i++){
     const h=values.getInt16(2*i,false);
     if(h===-32768)continue;
     low=Math.min(low,h);high=Math.max(high,h);
     const f=Math.max(0,Math.min(1,h/900));
     ctx.fillStyle=h<=0?'#153d5a':'hsl('+(154-124*f)+' 42% '+(31+53*f)+'%)';
     ctx.fillRect(i%91,Math.floor(i/91),1,1);
    }
    el(metrics,'p','North up · every 40th sample · '+low+' to '+high+' m · blue ≤ 0 m · voids transparent');
    $('stamp').textContent='SRTM input · awaiting analysis';
   }
  }
  const starter=row?.starter;
  if(starter&&!files.length){
   $('stamp').textContent='Benchmark baseline · awaiting agent replay';
   el(metrics,'h2',Number(starter.score).toLocaleString()+' '+starter.unit,'color:#94d1ff;margin-bottom:6px');
   el(metrics,'div',starter.extra);
   el(metrics,'h3',starter.detail,'color:#e3f3ff;margin-bottom:8px');
   const max=Math.max(1,...starter.rows.map(r=>Number(r[1])||0));
   for(const [label,value] of starter.rows){
    const line=el(metrics,'div','','padding:5px 0');
    el(line,'span',label,'color:#b4cddd;display:inline-block;min-width:30%;margin-right:10px');
    if(typeof value==='number'){
     el(line,'span','','display:inline-block;background:#65bfe5;height:10px;border-radius:2px;width:'+(44*value/max)+'%;margin-right:10px');
    }else el(line,'br','');
    el(line,'span',String(value),'color:#f2f7ff');
   }
  }
  const recent=el(box,'div','', 'margin:20px 0 12px;border-top:1px solid #354958');
  if(files.length){
   el(recent,'h3','Latest saves','margin:14px 0;color:#f2f7ff');
   for(const file of files){
    const a=el(recent,'div','','display:flex;justify-content:space-between;gap:15px;align-items:center;padding:9px 0;border-bottom:1px solid #294052');
    el(a,'span',file.path,'overflow-wrap:anywhere;font:14px monospace;color:#7edaca');
    el(a,'span',new Date(file.at).toLocaleTimeString()+' · '+Math.ceil(file.size/1024)+' kB','white-space:nowrap');
   }
  }else{
   el(recent,'h3',liveAgent?.currentWork||'Waiting for the first save in this run');
   if(liveAgent?.turn_calls!=null)el(recent,'div',liveAgent.turn_calls+' model calls this turn');
  }
  if(!interactive)return;
  // A strictly bounded numeric inspection. Do not execute markup from data files.
  (async()=>{
   const records=row?.field_record ? [row.field_record,...(row.measurements||[]).filter(f=>f.id!==row.field_record.id)] : row?.measurements||[];
   for(const item of records){
    if(!/^[a-f0-9]{64}$/.test(item.id)||!item.size||item.size>(item===row?.field_record?16000000:512000))continue;
    try{
     const response=await fetch('/api/artifacts/'+item.id,{signal:AbortSignal.timeout(3000)});
     if(!response.ok)continue;
     const data=await response.json();
     if(key!==draftKey||$('summary').hidden)return;
     if(renderRecords(metrics,data,item)||(id==='windows-06' && heatReplay(metrics,data,item)))break;
     let pairs=[],series=[],left=320;
     function read(v,k,depth){
      if(depth>4||--left<0||!v||typeof v!=='object')return;
      if(Array.isArray(v)&&v.length>=4&&v.every(Number.isFinite)){series.push([k,v.slice(0,256)]);return}
      for(let [name,x] of Object.entries(v).slice(0,30)){
       if(/hash|token|secret|passw|api.key|time.?stamp|seed|version|^id$|^index$/i.test(name))continue;
       const label=(k?k+' / ':'')+name.replace(/_/g,' ');
       if(typeof x==='number'&&Number.isFinite(x))pairs.push([label,x]);
       else if(typeof x==='boolean')pairs.push([label,x?'Yes':'No']);
       else read(x,label,depth+1)
      }
     }
     if(id==='windows-06'&&Array.isArray(data?.grid_ladder)){
      const points=data.grid_ladder.filter(p=>Number.isFinite(p?.nx)&&Number.isFinite(p?.fundamental_eigenvalue));
      if(points.length>=3){
       el(metrics,'h3','Grid convergence','color:white');
       el(metrics,'p',String(data.title||'').slice(0,250));
       for(const p of points)el(metrics,'div','N = '+p.nx+'    ·    λ = '+p.fundamental_eigenvalue,'font:15px/1.7 monospace;color:#7edaca');
       series.push(['Solver eigenvalue by increasing grid size',points.map(p=>p.fundamental_eigenvalue)]);
       read(data.convergence_fit,'Fit',0)
      }
     }
     if(!series.length)read(data,'',0);
     series=series.filter(([label])=>!/(times?|indices|timestamps?|steps?)$/i.test(label));
     if(!series.length&&!pairs.length)continue;
     el(metrics,'h3','Current measurements','color:#f1f8ff;margin:14px 0 4px');
     el(metrics,'div',item.path,'margin-bottom:12px;overflow-wrap:anywhere;color:#86a8bc');
     if(series.length){
      const [label,arr]=series[0],min=Math.min(...arr),max=Math.max(...arr);
      el(metrics,'div',label+'  ·  '+arr.length+' samples');
      const canvas=el(metrics,'canvas','','width:100%;height:125px;background:#091724;margin:8px 0');
      canvas.width=960;canvas.height=220;let ctx=canvas.getContext('2d');
      ctx.strokeStyle='#61e1c1';ctx.lineWidth=3;ctx.beginPath();
      arr.forEach((x,i)=>ctx.lineTo(10+940*i/(arr.length-1),200-180*(x-min)/(max-min||1)));
      ctx.stroke();el(metrics,'div','Range  '+min.toPrecision(4)+'  —  '+max.toPrecision(4));
     }
     if(series.length)break;
     const tiles=el(metrics,'div','','display:grid;grid-template-columns:repeat(auto-fit,minmax(min(180px,100%),1fr));gap:8px');
     for(const [name,x] of pairs.slice(0,3)){
      const tile=el(tiles,'div','','background:#142e42;border-radius:8px;padding:16px');
      el(tile,'div',name.slice(-70),'overflow-wrap:anywhere');
      el(tile,'strong',typeof x==='number'?Number(x.toPrecision(6)).toString():x,'font-size:24px;color:#85ebd1')
     }
     break;
    }catch{}
   }
   // Keep source visible alongside the latest measurements.
   const src=files.find(f=>/\.(py|cpp|ts|scad|js|md)$/.test(f.path)&&f.size>0&&f.size<160000&&/^[a-f0-9]{64}$/.test(f.id));
   if(!src)return;
   try{
    const response=await fetch('/api/artifacts/'+src.id,{signal:AbortSignal.timeout(3000)});
    if(!response.ok)return;
    const lines=(await response.text()).split(/\r?\n/);
    if(key!==draftKey||$('summary').hidden)return;
    const start=Math.max(0,lines.findIndex(l=>/^\s*(?:def |class |function |int |void |module )/.test(l)));
    const body=lines.slice(start,start+26).filter(l=>!/(token|password|secret|credential|https?:|api.?key|authorization)/i.test(l)).map(l=>l.slice(0,154)).join('\n');
    if(body.trim()){
     el(metrics,'h3',(/\.md$/i.test(src.path)?'Current draft · ':'Current source · ')+src.path,'color:#f1f8ff;overflow-wrap:anywhere');
     el(metrics,'pre',body,'text-align:left;color:#85ebd1;background:#071823;padding:16px;white-space:pre-wrap;overflow-wrap:anywhere;font:14px/1.6 monospace');
    }
   }catch{}
  })();
 }
 let radioKey='',radioReady=false;
 async function radioGrid(publication){
  const key=publication.current_task+'/'+publication.revision;
  if(key===radioKey)return;
  radioKey=key;
  const host=$('radio-map')||document.querySelector('main').appendChild(document.createElement('section'));
  host.id='radio-map';host.hidden=true;
  try{
   async function gridFiles(task){
    if(!/^job-\d{6}$/.test(task))return [];
    const response=await fetch('/api/work/'+encodeURIComponent(id)+'/'+task);
    if(!response.ok)return [];
    return (await response.json()).artifacts.filter(f=>f.latest&&/^raw\/grid_pr_[\w-]+\.csv$/.test(f.path)&&f.size_bytes<6e6&&/^\/api\/artifacts\/[a-f0-9]{64}$/.test(f.download_url));
   }
   let sourceTask=publication.current_task,entries=await gridFiles(sourceTask);
   if(!entries.length)return;
   const grids=await Promise.all(entries.map(async file=>{
    const response=await fetch(file.download_url);if(!response.ok)throw Error('Grid unavailable');
    const cells=(await response.text()).trim().split(/\r?\n/).map(line=>line.split(',').map(v=>v.trim()?Number(v):NaN));
    const width=cells[0].length;if(width<2||width>2048||cells.length<2||cells.length>2048||cells.some(r=>r.length!==width||r.some(x=>!Number.isFinite(x))))throw Error('Invalid grid');
    return {name:file.path.slice(12,-4),cells,width,height:cells.length};
   }));
   if(key!==radioKey||row?.preview?.task===row?.current_task)return;
   let lo=Infinity,hi=-Infinity;
   for(const g of grids)for(const r of g.cells)for(const x of r){lo=Math.min(lo,x);hi=Math.max(hi,x)}
   host.style.cssText='position:absolute;inset:0;z-index:2;background:#091922;color:#e8f5f5;padding:2% 4%;box-sizing:border-box;overflow:auto;font:500 clamp(11px,1.5vw,20px) system-ui';
   host.innerHTML='<div style="display:flex;align-items:center;justify-content:space-between;gap:1em"><h2 style="margin:.2em 0">Street-level received power</h2><select aria-label="Propagation scenario"></select></div><div style="height:76%;display:grid;place-items:center;background:#101f2a"><canvas style="width:100%;height:100%;object-fit:contain;image-rendering:pixelated"></canvas></div><div style="display:flex;justify-content:space-between;gap:1em;margin-top:.5em"><span class="scale"></span><span class="cell"></span></div>';
   const select=host.querySelector('select'),canvas=host.querySelector('canvas'),ctx=canvas.getContext('2d');
   for(const g of grids)select.add(new Option(g.name,g.name));
   const colors=[[24,22,72],[46,66,144],[17,147,164],[99,204,137],[251,224,107]];
   function draw(){
    const g=grids[select.selectedIndex];canvas.width=g.width;canvas.height=g.height;
    const img=ctx.createImageData(g.width,g.height);
    for(let y=0;y<g.height;y++)for(let x=0;x<g.width;x++){
     const pos=Math.min(3.99999,4*(g.cells[y][x]-lo)/(hi-lo||1)),i=Math.floor(pos),a=pos-i,k=4*(y*g.width+x);
     for(let c=0;c<3;c++)img.data[k+c]=colors[i][c]*(1-a)+colors[i+1][c]*a;
     img.data[k+3]=255;
    }
    ctx.putImageData(img,0,0);host.querySelector('.scale').textContent='Received power · '+lo.toFixed(1)+' to '+hi.toFixed(1)+' dBm';
    host.querySelector('.cell').textContent=g.width+' × '+g.height+' samples · '+sourceTask+(sourceTask===publication.current_task?'':' · current '+publication.current_task);
   }
   select.onchange=draw;draw();radioReady=true;host.hidden=false;
  }catch{if(key===radioKey)radioKey=''}
 }
 // A guest report may contain only a thumbnail. Open its published solid in
 // the same sandboxed viewer, retaining the agent's own report as a second view.
 let meshKey='',meshFile,meshButton,reportSelected=false;
 function currentSolid(output){
  if(id!=='openclaw-06'||!interactive||Object.hasOwn(output,'run_started_at'))return null;
  const task=output.current_task,key=task+'/'+output.revision;
  if(!/^job-\d{6}$/.test(task)){
   meshKey='';meshFile=null;if(meshButton)meshButton.hidden=true;
   return null;
  }
  if(key!==meshKey){
   if(!meshKey.startsWith(task+'/')){meshFile=null;reportSelected=false;if(meshButton)meshButton.hidden=true}
   meshKey=key;
   fetch('/api/work/'+id+'/'+task,{signal:AbortSignal.timeout(5000)}).then(r=>r.json()).then(x=>{
    if(key!==meshKey||x.agent_id!==id||x.task_id!==task)return;
    const file=x.artifacts?.find(f=>f.latest&&f.kind==='model3d'&&f.path==='design-review/tire.stl'&&f.size_bytes>=284&&f.size_bytes<=32*1024**2&&/^[0-9a-f]{64}$/.test(f.id));
    meshFile=file?{kind:'model3d',task,url:'/viewer/'+file.id,saved_at:file.saved_at,revision:file.id}:null;
    if(!meshButton){
     meshButton=el(document.querySelector('footer'),'button','');
     meshButton.onclick=()=>{reportSelected=!reportSelected;show({output:row,active:true})};
    }
    show({output:row,active:true});
   }).catch(()=>{if(key===meshKey)meshKey=''});
  }
  if(meshButton){
   meshButton.hidden=!meshFile||!output.preview;
   meshButton.textContent=reportSelected?'3D model':'Study report';
  }
  return output.meshPending||reportSelected&&output.preview?null:meshFile;
 }
 // ESOL publishes plots and metrics independently of its interactive report.
 // Use only complete pairs from the current task and keep the report accessible.
 let studyToggle,studyInput,studyMode=false,studyRun,studyKey,studyFiles=[];
 // The short save list can roll over before a plot and its metrics arrive together.
 function studyArtifacts(d,next,run){
  studyInput=d;
  const task=next.current_task;
  const key=run+'/'+(next.revision||next.preview?.revision||next.current_files?.[0]?.id);
  if(key!==studyKey&&/^job-\d{6}$/.test(task)){
   studyKey=key;
   fetch('/api/work/'+id+'/'+task,{signal:AbortSignal.timeout(5000)})
    .then(r=>{if(!r.ok)throw Error();return r.json()})
    .then(data=>{
     if(key!==studyKey||data.agent_id!==id||data.task_id!==task)return;
     studyFiles=data.artifacts.filter(f=>f.latest).map(f=>({
      path:f.path,size:f.size_bytes,id:f.id,at:f.saved_at
     }));
     show(studyInput);
    }).catch(()=>{if(key===studyKey)studyKey=null});
  }
  return [...(next.current_files||[]),...studyFiles];
 }
 function currentStudy(d,next){
  const run=[next.current_task,next.run_started_at].join('/');
  if(run!==studyRun){studyMode=false;studyRun=run;studyFiles=[]}
  const files=studyArtifacts(d,next,run), report=next.preview;
  const cutoff=Date.parse(report?.entry_saved_at||report?.saved_at);
  const plot=files.filter(f=>{
   const m=/^plot_e(\d+)_mae\.png$/.exec(f.path);
   return m && /^[a-f0-9]{64}$/.test(f.id) && f.size>1024 && f.size<2000000 &&
    Date.parse(f.at)>cutoff && files.some(x=>x.path==='metrics_e'+m[1]+'.json'&&x.size>2);
  }).sort((a,b)=>Date.parse(b.at)-Date.parse(a.at))[0];
  if(!plot||!next.current_task||report?.kind!=='html'||!safe(report.url)){
   if(studyToggle)studyToggle.hidden=true;
   studyMode=false;return;
  }
  if(!studyToggle){
   studyToggle=document.createElement('button');
   studyToggle.onclick=()=>{studyMode=!studyMode;show(studyInput,true)};
   $('refresh').before(studyToggle);
  }
  studyToggle.hidden=false;
  studyToggle.textContent=studyMode?'Latest plot':'Interactive report';
  if(studyMode)return;
  next.direct_output=null;
  next.preview={kind:'image',path:plot.path,url:'/api/preview/'+plot.id,
   task:next.current_task,revision:plot.id,saved_at:plot.at};
 }

 // Both platforms serve this viewer from an explicit route list. Keep Corpus bundled.
 function mountCorpusView(){
  // Current-task records only. Keep the worker's full report mounted behind this view.
  const worker = 'openclaw-01';
  const num = n => n.toLocaleString('en-US');
  const tag = (root, name, text, cls) => {
    const e = document.createElement(name);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    root.append(e);
    return e;
  };
  const styles = `
  #corpus {position:absolute;inset:0;overflow:auto;padding:clamp(16px,4vw,50px);background:linear-gradient(148deg,#102938,#07121f 58%);color:#e9f5ff;line-height:1.5;font-size:clamp(14px,1.7vw,21px);z-index:2}
  #corpus article {max-width:1250px;margin:auto}
  #corpus h1 {font:600 clamp(24px,3.6vw,44px)/1.15 system-ui;margin:.38em 0}
  #corpus h2 {font-size:1.02em;margin:1.6em 0 .6em}
  #corpus p {font-size:1em;line-height:1.5;max-width:74ch;color:#b4cfdd;margin:.4em 0 1em}
  #corpus .eyebrow {text-transform:uppercase;letter-spacing:.11em;font-weight:600;color:#74d9cc;font-size:.83em}
  #corpus .stats {display:grid;grid-template-columns:repeat(auto-fit,minmax(min(134px,100%),1fr));gap:1em;margin:1.2em 0;font-size:.92em;color:#b4cfdd}
  #corpus .stats div {border-top:1px solid #335369;padding-top:.6em}
  #corpus strong {display:block;color:#e3fdff;font-size:1.65em;font-weight:500;font-variant-numeric:tabular-nums}
  #corpus .chart {background:#081522;border:1px solid #264051;border-radius:9px;padding:.8em 1em;margin:1em 0;overflow-wrap:anywhere}
  #corpus canvas {width:100%;display:block;margin:.65em 0;image-rendering:pixelated;cursor:crosshair}
  #corpus .axis {display:flex;justify-content:space-between;color:#a2bfce;font-size:.82em}
  #corpus input {width:100%;accent-color:#7de4c8;cursor:pointer}
  #corpus output {color:#89edd4;font-variant-numeric:tabular-nums}
  #corpus .grid {display:grid;grid-template-columns:repeat(auto-fit,minmax(50px,1fr));gap:6px;margin:.65em 0}
  #corpus button,#corpus-toggle {background:#142c3c;color:#d4eaf5;border:1px solid #426070;border-radius:5px;cursor:pointer;font:inherit;padding:.36em .45em}
  #corpus button {font:500 .83em/1.4 system-ui}
  #corpus .selected,#corpus button:hover {border-color:#8ee5d0;background:#21514f;color:white}
  #corpus .line {display:grid;grid-template-columns:1fr auto;gap:10px;padding:.6em 0;border-bottom:1px solid #264555;font-variant-numeric:tabular-nums}
  #corpus .excerpt {line-height:1.8;white-space:pre-wrap;margin:.5em 0}
  #corpus .shared {color:#8ee5d0;text-decoration:underline;text-underline-offset:.24em}
  #corpus .legend {color:#b4cfdd;font-size:.84em}
  #corpus .warn {color:#ffca89}
  #corpus .ok {color:#84e3bd}
  #corpus .meta {font-size:.85em;color:#9bb9ca;overflow-wrap:anywhere;margin-top:1.25em}
  #corpus a {color:#9ae3f5}
  #corpus-toggle {flex-shrink:0}
  `;
  function stats(root, pairs) {
    const list = tag(root,'div',null,'stats');
    for(const [label,value] of pairs){
      const cell = tag(list,'div');
      tag(cell,'strong',num(value));
      cell.append(label);
    }
  }

  function indexView(root,d){
    let docs = Array.isArray(d) ? d : d.doc_stats || d.docs;
    if(!docs && d.lineage && typeof d.lineage==='object'){
      docs=Object.values(d.lineage).flatMap(items=>Array.isArray(items)?items.map(x=>{
        if(typeof x!=='string')return x;
        const match=/^([\w]+)-([\w-]+)-v(\d+)$/.exec(x);
        return match?{tenant:match[1],asset_id:match[2],version:Number(match[3]),doc_id:x}:null;
      }):[]);
    }
    const currentIds=new Set();
    for(const lookup of [d.latest_per_asset,d.current_versions]){
      for(const v of Object.values(lookup||{})){
        const id=typeof v==='string'?v:v?.doc_id;
        if(id)currentIds.add(id);
      }
    }
    if(!Array.isArray(docs) || !docs.length || docs.length>5000) return false;
    const groups = new Map(), byId = new Map();
    for(const doc of docs){
      if(typeof doc?.doc_id!=='string'||!/^[-A-Za-z0-9_.]{1,96}$/.test(doc.doc_id)||
          !/^[-A-Za-z0-9_.]{1,64}$/.test(doc.asset_id||'')||!Number.isInteger(doc.version)) return false;
      const tenant = /^[-A-Za-z0-9_.]{1,40}$/.test(doc.tenant||'') ? doc.tenant : doc.doc_id.split('-')[0];
      const key=tenant+'|'+doc.asset_id;
      if(!groups.has(key))groups.set(key,[]);
      groups.get(key).push(doc);
      byId.set(doc.doc_id,doc);
    }
    if(groups.size>400||byId.size!==docs.length)return false;
    const removed=new Set((Array.isArray(d.tombstones)?d.tombstones:[]).map(x=>typeof x==='string'?x:x?.doc_id).filter(v=>byId.has(v)));
    const chunks=new Map();
    const records=Array.isArray(d.chunk_records)?d.chunk_records:d.chunks;
    if(Array.isArray(records))for(const c of records){
      if(!byId.has(c?.doc_id))continue;
      const a=chunks.get(c.doc_id)||[];
      a.push(c);chunks.set(c.doc_id,a);
    }
    tag(root,'h1','Which manual revision is current?');
    tag(root,'p','Select a manual to trace its revisions. A retired revision stays in the audit trail and should be excluded from current search results.');
    const totals=[['Manuals',groups.size],['Revisions',docs.length]];
    if(chunks.size)totals.push(['Reported chunks',Array.from(chunks.values()).reduce((n,x)=>n+x.length,0)]);
    const hashes=Array.from(chunks.values()).flat().map(c=>c.hash);
    const hashed=hashes.length>0&&hashes.every(h=>typeof h==='string'&&/^[a-f0-9]{64}$/.test(h));
    if(hashed)totals.push(['Unique chunks',new Set(hashes).size]);
    if(removed.size)totals.push(['Retired',removed.size]);
    stats(root,totals);
    if(chunks.size && chunks.size<docs.length){
      tag(root,'p','The worker provided chunk records for '+num(chunks.size)+' of '+num(docs.length)+' revisions. Search coverage is unverified.','warn');
    }
    const detail=tag(root,'div',null,'chart');
    function select(button,key){
      root.querySelectorAll('.selected').forEach(b=>{b.classList.remove('selected');b.setAttribute('aria-pressed','false')});
      button.classList.add('selected');button.setAttribute('aria-pressed','true');
      detail.replaceChildren();
      tag(detail,'div',key.replace('|','   /   '),'eyebrow');
      const versions=groups.get(key).slice().sort((a,b)=>a.version-b.version);
      let currentChunks;
      for(const doc of versions){
        const line=tag(detail,'div',null,'line');
        const current=currentIds.has(doc.doc_id);
        const retired=removed.has(doc.doc_id);
        const list=chunks.get(doc.doc_id);
        if(current&&!retired&&list)currentChunks=list;
        const n=list?.length??doc.n_chunks;
        const duplicates=list?.filter(c=>c.duplicate===true).length;
        tag(line,'span','v'+doc.version+(/^\d{4}-\d\d-\d\d$/.test(doc.valid_from)?'  ·  '+doc.valid_from:'')+
          (Number.isInteger(n)?'  ·  '+n+' chunks':'')+(duplicates?'  ·  '+duplicates+' duplicate':''));
        tag(line,'span',retired&&current?'Conflict':retired?'Retired':current?'Current':doc===versions.at(-1)?'Latest version':'Earlier version',retired?'warn':current?'ok':'');
      }
      if(hashed&&currentChunks?.length && currentChunks.length<=128){
        const ordered=currentChunks.slice().sort((a,b)=>a.chunk_idx-b.chunk_idx);
        if(ordered.every((c,i)=>i===c.chunk_idx && typeof c.text==='string' && c.text.length<=256)){
          const text=ordered.map(c=>c.text).join('');
          if(text.startsWith('SYNTHETIC MANUAL.')&&text.length<=1200){
            tag(detail,'h2','Current text');
            const excerpt=tag(detail,'div',null,'excerpt');
            for(const c of ordered){
              const span=tag(excerpt,'span',c.text,c.duplicate?'shared':'unique');
              span.title=(c.duplicate?'Shared':'Unique')+' · SHA-256 '+c.hash;
            }
            tag(detail,'div','Underlined text also appears in other revisions or manuals.','legend');
          }
        }
      }
    }
    const tenants=new Map();
    for(const key of groups.keys()){
      const [tenant,id]=key.split('|');
      if(!tenants.has(tenant)){
        tag(root,'h2','Tenant  /  '+tenant);
        tenants.set(tenant,tag(root,'div',null,'grid'));
      }
      const button=tag(tenants.get(tenant),'button',id);
      button.setAttribute('aria-label',tenant+' '+id);
      button.setAttribute('aria-pressed','false');
      button.onclick=()=>select(button,key);
      if(!detail.childElementCount)select(button,key);
    }
    return true;
  }

  function recoveryView(root,d){
    const width=d.n_events+1, height=d.n_perms;
    const designs=['ephemeral','durable'];
    if(!Number.isInteger(width)||width<2||width>2048||!Number.isInteger(height)||height<1||height>128||
        !Number.isInteger(d.n_lineages)||d.n_lineages<=0)return false;
    const runs=[];
    for(const name of designs){
      const rows=d.results?.[name]?.d_mid_sweep;
      if(!Array.isArray(rows)||rows.length!==width*height)return false;
      const grid=new Array(rows.length);
      let correct=0, peak=0;
      for(const r of rows){
        if(![r?.perm,r?.cut,r?.n_divergent].every(Number.isInteger)||r.cut<0||r.cut>=width||
           r.perm<0||r.perm>=height||r.n_divergent<0||r.n_divergent>d.n_lineages)return false;
        const i=r.perm*width+r.cut;
        if(grid[i]!==undefined)return false;
        grid[i]=r.n_divergent;
        if(!grid[i])correct++;
        peak=Math.max(peak,grid[i]);
      }
      runs.push({grid,correct,peak});
    }
    tag(root,'h1','Can the index recover after a crash?');
    tag(root,'p','Each row replays a different event order. Each column interrupts the run after one more event. A match means every manual agrees with the uninterrupted reference.');
    const peak=Math.max(...runs.map(r=>r.peak));
    const readouts=[];
    const slice=tag(root,'div',null,'axis');
    tag(slice,'span','●  Match','ok');
    if(peak)tag(slice,'span','●  Mismatch  ·  up to '+peak+' manuals','warn');
    for(const [i,run] of runs.entries()){
      const box=tag(root,'div',null,'chart');
      const line=tag(box,'div',null,'line');
      tag(line,'span',i?'Pending changes saved to disk':'Pending changes kept in memory');
      tag(line,'span',num(run.correct)+' / '+num(run.grid.length)+' match',run.correct===run.grid.length?'ok':'warn');
      const canvas=tag(box,'canvas');
      canvas.width=width;canvas.height=height;canvas.style.height='clamp(76px,12vh,172px)';
      canvas.setAttribute('aria-label',line.innerText+' by event order and interruption point');
      const ctx=canvas.getContext('2d');
      for(const [j,n] of run.grid.entries()){
        ctx.fillStyle=n?'hsl('+(43-34*n/peak)+' 90% '+(71-18*n/peak)+'%)':'#52d4b7';
        ctx.fillRect(j%width,Math.floor(j/width),1,1);
      }
      const axis=tag(box,'div',null,'axis');
      tag(axis,'span','Before first event');tag(axis,'span','After '+d.n_events+' events');
      readouts.push(tag(box,'output'));
      canvas.onpointermove=canvas.onclick=e=>{
        const rect=canvas.getBoundingClientRect();
        cut.value=Math.floor((e.clientX-rect.left)*width/rect.width);
        order.value=Math.floor((e.clientY-rect.top)*height/rect.height);
        inspect();
      };
    }
    const info=tag(root,'div');
    function slider(label,max){
      const s=tag(root,'input');
      s.type='range';s.min=0;s.max=max;s.value=0;s.setAttribute('aria-label',label);s.oninput=inspect;return s;
    }
    const cut=slider('Interrupt after this many events',width-1);
    const order=slider('Replay order',height-1);
    function inspect(){
      info.textContent='Inspect interruption after '+cut.value+' events   ·   Order '+(Number(order.value)+1)+' of '+height;
      runs.forEach(({grid},i)=>{
        const n=grid[Number(order.value)*width+Number(cut.value)];
        readouts[i].textContent=n+' of '+d.n_lineages+' manuals differ';
      });
    }
    const worst=runs[0].grid.indexOf(runs[0].peak);
    cut.value=worst%width;order.value=Math.floor(worst/width);inspect();
    return true;
  }

  function cancellationView(root,d){
    const rows=Object.entries(d.results||{}).filter(([k])=>/^[a-zA-Z0-9_-]{1,40}$/.test(k))
      .map(([k,r])=>[k,r?.global_permutations]).filter(([,r])=>r&&Number.isInteger(r.k)&&r.k>0&&
        Number.isInteger(r.converged)&&r.converged>=0&&r.converged<=r.k);
    if(!rows.length||rows.length>15)return false;
    tag(root,'h1','Does event order change the index?');
    tag(root,'p','Each bar shows how many event orders ended with the same records as the reference.');
    for(const [name,r] of rows){
      const box=tag(root,'div',null,'chart');
      tag(box,'div',name.replaceAll('_',' ')+'   ·   '+r.converged+' / '+r.k+' matched');
      const track=tag(box,'div');
      track.style.cssText='margin-top:.65em;height:1.3em;background:#c96b44';
      const bar=tag(track,'div');bar.style.cssText='height:100%;background:#58d3b5;width:'+100*r.converged/r.k+'%';
    }
    return true;
  }

  const isResult=path=>/^raw\/(?:ingest|lineage|index|version_index|ingested_index|corpus_index|[a-z0-9_-]+_study)\.json$/i.test(path);
  const valid=f=>f.latest&&/^[a-f0-9]{64}$/.test(f.sha256)&&/^[a-f0-9]{64}$/.test(f.id)&&f.size_bytes>1&&f.size_bytes<=4194304;
  async function read(file,signal){
    const response=await fetch('/api/artifacts/'+file.id,{signal,cache:'no-store'});
    if(!response.ok)throw Error('Artifact unavailable');
    const data=await response.arrayBuffer();
    if(data.byteLength!==file.size_bytes)throw Error('Incomplete artifact');
    if(globalThis.crypto?.subtle){
      const digest=await crypto.subtle.digest('SHA-256',data);
      const hash=Array.from(new Uint8Array(digest),x=>x.toString(16).padStart(2,'0')).join('');
      if(hash!==file.sha256)throw Error('Artifact digest mismatch');
    }
    return JSON.parse(new TextDecoder().decode(data));
  }

  function mount(){
    tag(document.head,'style',styles);
    const host=tag(document.querySelector('main'),'section');host.id='corpus';
    const toggle=document.createElement('button');toggle.id='corpus-toggle';
    document.getElementById('refresh').before(toggle);
    let run='',revision='',serial=0,controller,last=0,shown='',inspect=true;
    const display=()=>{
      host.hidden=!inspect||!shown;
      toggle.hidden=!shown;
      document.getElementById('stamp').hidden=!host.hidden;
      toggle.textContent=inspect?'Worker files':'View results';
    };
    toggle.onclick=()=>{inspect=!inspect;display()};
    const clear=()=>{host.replaceChildren();shown='';display()};
    clear();
    return async function update(row,force){
      const task=row.current_task;
      const key=[task,row.run_started_at].join('/');
      if(run!==key){
        run=key;serial++;controller?.abort();clear();revision='';inspect=true;
      }
      if(!/^job-\d{6}$/.test(task)||row.id!==worker)return;
      const rev=[row.revision,row.last_saved_at,row.current_files?.[0]?.id].join('/');
      if(!force&&revision===rev&&Date.now()-last<60000)return;
      revision=rev;last=Date.now();
      const ticket=++serial;
      controller?.abort();controller=new AbortController();
      const signal=controller.signal;
      const controllerForRequest=controller;
      const timeout=setTimeout(()=>controllerForRequest.abort(),12000);
      try{
        const response=await fetch('/api/work/'+worker+'/'+task,{signal,cache:'no-store'});
        if(!response.ok)throw Error('Catalog unavailable');
        const meta=await response.json();
        if(ticket!==serial)return;
        if(meta.agent_id!==worker||meta.task_id!==task||!Array.isArray(meta.artifacts))return clear();
        const files=meta.artifacts.filter(f=>valid(f)&&Date.parse(f.saved_at)>=Number(row.run_started_at||0)*1000);
        const candidates=files.filter(f=>isResult(f.path)).sort((a,b)=>Date.parse(b.saved_at)-Date.parse(a.saved_at));
        const file=candidates[0];
        if(!file)return clear();
        const check=files.find(f=>f.path===file.path.replace(/_study\.json$/,'_validation_checks.json')&&f.id!==file.id&&f.size_bytes<150000);
        const identity=file.id+'/'+(check?.id||'');
        if(shown===identity&&!force){host.querySelector('.sync')?.remove();return}
        const [d,validation]=await Promise.all([read(file,signal),check?read(check,signal):null]);
        if(ticket!==serial)return;
        if(!d||(d.task&&d.task!==task)||(d.worker&&d.worker!==worker))return clear();
        const article=document.createElement('article');
        const exp=/^[a-z0-9_-]{1,36}$/i.test(d.experiment||'')?'   /   '+d.experiment:'';
        tag(article,'div','Corpus Engineering   /   '+task+exp,'eyebrow');
        if(validation&&validation.experiment===d.experiment&&Array.isArray(validation.failed)&&Array.isArray(validation.passed)){
          const old=Date.parse(check.saved_at)<Date.parse(file.saved_at);
          const line=tag(article,'details',null,validation.failed.length||old?'warn':'ok');
          tag(line,'summary',(old?'Earlier checks':'Worker checks')+'   ·   '+validation.passed.length+' passed, '+validation.failed.length+' failed'+(old?'   ·   Newer data available':''));
          for(const f of validation.failed.slice(0,10))if(typeof f?.check==='string')tag(line,'div',f.check.slice(0,170));
        }
        const render=file.path.endsWith('_study.json')?(d.results?.durable?recoveryView:cancellationView):indexView;
        if(!render(article,d))return clear();
        const metaLine=tag(article,'div',null,'meta');
        const link=tag(metaLine,'a',file.path);
        link.href='/api/artifacts/'+file.id;link.download=file.path.split('/').pop();
        metaLine.append('   ·   '+new Date(file.saved_at).toLocaleString()+'   ·   '+file.sha256.slice(0,10));
        article.dataset.artifact=file.id;
        host.replaceChildren(article);host.scrollTop=0;shown=identity;display();
      }catch{
        if(ticket!==serial)return;
        revision='';
        if(shown&&!host.querySelector('.sync'))host.prepend(tag(document.createDocumentFragment(),'div','Last verified save · retrying update','warn sync'));
      }finally{clearTimeout(timeout)}
    };
  }
  return mount();
 }
 let corpusView;
 function showCorpus(next,force){
  if(!corpusView)corpusView=mountCorpusView();
  corpusView(next,force);
 }
 function show(d,force=false){
  if(d.agent)liveAgent=d.agent;
  if(!d.output&&row)return;
  const next=currentWorkerPublication(d.output)||{id,current_task:null};
  // Keep the user's interactive scene intact while it has focus; refresh on demand.
  let draftLink=$('current-draft');if(!draftLink){draftLink=document.createElement('a');draftLink.id='current-draft';draftLink.target='_blank';draftLink.rel='noopener';draftLink.style.cssText='color:#bceba0;text-decoration:underline;white-space:nowrap';$('refresh').before(draftLink)}
  const draft=next.current_draft;draftLink.hidden=!interactive||!draft||!safe(draft.url)||draft.task!==next.current_task;if(!draftLink.hidden){draftLink.href=draft.url;draftLink.textContent='Current draft ↗';draftLink.title=draft.task+' · '+draft.path+' · '+stamp(draft.saved_at)}
  // An STL smaller than four binary facets cannot enclose a solid.
  // A one-triangle placeholder must never replace the worker's actual draft.
  if(id==='openclaw-06'){
   const invalid=(next.current_files||[]).find(f=>f.path==='design-review/tire.stl' && f.size<284);
   if(invalid){
    for(const name of ['preview','direct_output']){
     if(next[name]?.path===invalid.path)next[name]=null;
    }
    next.thumbnail=null;next.card_capture=null;
    next.meshPending=true;
   }
  }
  if(interactive&&id==='ubuntu-03')currentStudy(d,next);
  if(interactive&&id==='openclaw-01')showCorpus(next,force);
  const nextRevision=next.preview?.revision||next.revision;
  const newRun=next.current_task!==row?.current_task||next.run_started_at!==row?.run_started_at;
  const changed=newRun||nextRevision!==revision||next.preview?.url!==row?.preview?.url;
  if(newRun){if(frame){$('lab').onload=null;$('lab').src='about:blank'}frame='';radioKey='';radioReady=false}
  row=next;active=interactive||!!d.active;if(changed){revision=nextRevision;goodImage='';imageSerial++;$('picture').hidden=true}
  if(changed){draftKey='';$('activity').replaceChildren();}
  $('count').textContent=(row.preview&&row.preview.task!==row.current_task?'Latest visual: '+row.preview.task+' · Current: ': '')+(row.current_task?row.current_task+' · ':'')+(row.preview?.file_count??row.file_count??0)+' published files';
  if(id==='opencode-05'&&!row.preview_is_current_task)radioGrid(row);
  else if($('radio-map')){$('radio-map').hidden=true;radioKey='';radioReady=false}
  const direct=currentSolid(row)||row.direct_output;const p=interactive&&['html','model3d'].includes(direct?.kind)&&safe(direct.url)?direct:row.preview,t=row.thumbnail,view=p&&safe(p.url)&&['html','model3d'].includes(p.kind),image=!active&&new RegExp('^/api/card-image/'+id+'/[a-f0-9]{64}\\.jpg$').test(row.card_capture?.url||'')?row.card_capture:p?.kind==='image'&&safe(p.url)?p:t&&safe(t.url)?t:null;
  $('stamp').textContent=stamp((active&&view?p:image||p)?.saved_at)+(p&&p.task!==row.current_task?' · awaiting current task visual':'')+(row.publication_state!=='current'?' · sync delayed':'');
  if(view&&(active||!image)){
   const src=p.url+'?revision='+encodeURIComponent(p===direct?(direct.revision||revision||direct.url):revision);
   if(force||frame!==src){
    // Keep the current work visible while the authenticated bundle resolves.
    // A detached frame cannot finish a later navigation or flash about:blank.
    const old=$('lab'),lab=old.cloneNode(false);
    frame=src;
    lab.hidden=false;lab.style.visibility='hidden';
    lab.onload=()=>{
     if(lab!==$('lab')||frame!==src)return;
     lab.style.visibility='visible';$('picture').hidden=true;$('summary').hidden=true;
     scale();
    };
    lab.src=src;
    old.replaceWith(lab);scale();
    if(!$('summary').hidden||!old.hidden)fallback();
   }
   return;
  }
  if(frame){frame='';$('lab').onload=null;$('lab').src='about:blank'}
  $('lab').hidden=true;
  if(image){if(goodImage===image.url){$('picture').hidden=false;$('summary').hidden=true;return}const serial=++imageSerial,loading=new Image();loading.onload=()=>{if(serial!==imageSerial)return;if(loading.naturalWidth<320||loading.naturalHeight<180){fallback();return}goodImage=image.url;$('picture').src=image.url;$('picture').hidden=false;$('summary').hidden=true};loading.onerror=()=>{if(serial===imageSerial)fallback()};loading.src=image.url;return}
  fallback();
 }
 if(interactive&&id==='ubuntu-02'){
  const manual=document.createElement('a');manual.href='/spaceflight-manual.html';manual.textContent='Manual mode ↗';manual.target='_blank';manual.rel='noopener';manual.style.cssText='color:#bceba0;white-space:nowrap';$('refresh').before(manual);
 }
 $('refresh').hidden=!interactive;$('refresh').onclick=()=>{if(pending){const d=pending;pending=null;show(d,true)}else poll(true);$('refresh').textContent='Refresh output'};
 let lastParent=0;addEventListener('message',e=>{if(e.origin!==location.origin||e.source!==parent||e.data?.type!=='live-lab-preview'||e.data.id!==id)return;lastParent=Date.now();show(e.data)});
 let polling=false;async function poll(force=false){if(polling||document.hidden)return;polling=true;try{const r=await fetch('/api/output-status',{cache:'no-store',signal:AbortSignal.timeout(12000)});if(!r.ok)throw Error();const d=await r.json();show({output:d.agents.find(x=>x.id===id),active:true},force)}catch{$('stamp').textContent='Connection delayed'}finally{polling=false}}
 if(interactive||parent===window){fallback();poll();setInterval(()=>{if(Date.now()-lastParent>4500)poll()},5000)}
})();
