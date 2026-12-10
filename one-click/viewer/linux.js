(()=>{'use strict';const $=id=>document.getElementById(id),params=new URLSearchParams(location.search),id=params.get('agent'),interactive=params.get('interactive')==='1';let frame='',goodImage='',row=null,active=false,revision='',imageSerial=0,pending=null;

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
 if (id === 'ubuntu-04' && interactive) {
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
 function fallback(){if(goodImage){$('picture').src=goodImage;$('picture').hidden=false;$('summary').hidden=true}else{$('picture').hidden=true;$('summary').hidden=false;$('kind').textContent=row?.preview?(row.preview.task===row.current_task?'CURRENT SAVED WORK':'LAST PUBLISHED VISUAL'):'WORK IN PROGRESS';$('note').textContent=row?.preview?(row.preview.task===row.current_task?row.preview.path:row.preview.task+' · working on '+row.current_task):'No visual has been published for the current task yet.'}}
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
 function show(d,force=false){
  const next=currentWorkerPublication(d.output)||{id,current_task:null};
  // Keep the user's interactive scene intact while it has focus; refresh on demand.
  let draftLink=$('current-draft');if(!draftLink){draftLink=document.createElement('a');draftLink.id='current-draft';draftLink.target='_blank';draftLink.rel='noopener';draftLink.style.cssText='color:#bceba0;text-decoration:underline;white-space:nowrap';$('refresh').before(draftLink)}
  const draft=next.current_draft;draftLink.hidden=!interactive||!draft||!safe(draft.url)||draft.task!==next.current_task;if(!draftLink.hidden){draftLink.href=draft.url;draftLink.textContent='Current draft ↗';draftLink.title=draft.task+' · '+draft.path+' · '+stamp(draft.saved_at)}
  const nextRevision=next.preview?.revision||next.revision;
  const changed=next.current_task!==row?.current_task||nextRevision!==revision||next.preview?.url!==row?.preview?.url;
  row=next;active=interactive||!!d.active;if(changed){revision=nextRevision;goodImage='';imageSerial++;$('picture').hidden=true}
  $('title').textContent=d.agent?.displayName||id;$('activity').textContent=d.agent?.currentWork||'';
  $('count').textContent=(row.preview&&row.preview.task!==row.current_task?'Latest visual: '+row.preview.task+' · Current: ': '')+(row.current_task?row.current_task+' · ':'')+(row.preview?.file_count??row.file_count??0)+' published files';
  if(id==='opencode-05'&&!row.preview_is_current_task)radioGrid(row);
  else if($('radio-map')){$('radio-map').hidden=true;radioKey='';radioReady=false}
  const direct=row.direct_output;const p=interactive&&direct?.kind==='html'&&safe(direct.url)?direct:row.preview,t=row.thumbnail,view=p&&safe(p.url)&&['html','model3d'].includes(p.kind),image=!active&&new RegExp('^/api/card-image/'+id+'/[a-f0-9]{64}\\.jpg$').test(row.card_capture?.url||'')?row.card_capture:p?.kind==='image'&&safe(p.url)?p:t&&safe(t.url)?t:null;
  $('stamp').textContent=stamp((active&&view?p:image||p)?.saved_at)+(p&&p.task!==row.current_task?' · awaiting current task visual':'')+(row.publication_state!=='current'?' · sync delayed':'');
  if(view&&(active||!image)){const src=p.url+'?revision='+encodeURIComponent(p===direct?direct.url:revision);if(frame!==src){$('lab').src=src;frame=src} $('lab').hidden=false;$('picture').hidden=true;$('summary').hidden=true;scale();return}
  if(frame){$('lab').src='about:blank';frame=''}$('lab').hidden=true;
  if(image){if(goodImage===image.url){$('picture').hidden=false;$('summary').hidden=true;return}const serial=++imageSerial,loading=new Image();loading.onload=()=>{if(serial!==imageSerial)return;if(loading.naturalWidth<320||loading.naturalHeight<180){fallback();return}goodImage=image.url;$('picture').src=image.url;$('picture').hidden=false;$('summary').hidden=true};loading.onerror=()=>{if(serial===imageSerial)fallback()};loading.src=image.url;return}
  fallback();
 }
 if(interactive&&id==='ubuntu-02'){
  const manual=document.createElement('a');manual.href='/spaceflight-manual.html';manual.textContent='Manual mode ↗';manual.target='_blank';manual.rel='noopener';manual.style.cssText='color:#bceba0;white-space:nowrap';$('refresh').before(manual);
 }
 $('refresh').hidden=!interactive;$('refresh').onclick=()=>{if(pending){const d=pending;pending=null;show(d,true)}else poll(true);$('refresh').textContent='Refresh output'};
 addEventListener('message',e=>{if(e.origin!==location.origin||e.source!==parent||e.data?.type!=='live-lab-preview'||e.data.id!==id)return;show(e.data)});
 let polling=false;async function poll(force=false){if(polling||document.hidden)return;polling=true;try{const r=await fetch('/api/output-status',{cache:'no-store',signal:AbortSignal.timeout(12000)});if(!r.ok)throw Error();const d=await r.json();show({output:d.agents.find(x=>x.id===id),active:true},force)}catch{$('stamp').textContent='Connection delayed'}finally{polling=false}}
 if(interactive||parent===window){poll();setInterval(()=>poll(),10000)}
})();
