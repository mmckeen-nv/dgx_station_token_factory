(()=>{'use strict';
const $=id=>document.getElementById(id),escId=encodeURIComponent;
if(window.top!==window){document.body.classList.add('embedded');document.querySelector('.back').hidden=true;}
let missions=[],selected=null,tasks=[],fleet=[],outputs=[],files=[],selectedPath=null,selectedHash=null,selectedRelease=null;
let generation=0,previewSerial=0,following=true,busy=false,pollTimer,releaseRevision='',releaseRead=0;
const safe=x=>/^\/(?:viewer\/[a-f0-9]{64}|api\/(?:artifacts|preview)\/[a-f0-9]{64})$/.test(x||'');
function choosePublishedRelease(tasks,output,selectedRelease,following){if(!following)return tasks.find(t=>t.task_id===selectedRelease)||tasks[0];return tasks.find(t=>t.task_id===output?.preview?.task)||tasks.find(t=>t.task_id===output?.current_task)||tasks[0];}
const text=(tag,value)=>{const n=document.createElement(tag);n.textContent=value;return n;};
// Give the actual result enough screen space; gallery controls remain available on return.
const expandButton=text('button','Expand Output');expandButton.id='expand-output';expandButton.type='button';expandButton.className='button';expandButton.setAttribute('aria-pressed','false');$('preview-head').insertBefore(expandButton,$('download'));
const expandedStyle=document.createElement('style');expandedStyle.textContent='.preview.output-expanded{position:fixed;inset:12px;z-index:10000;height:auto!important;border:1px solid var(--line);border-radius:12px;box-shadow:0 0 0 30px #050a12ed;}.preview.output-expanded #viewer{flex:1;min-height:0;height:0;}#preview-head #filename{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;}#expand-output{flex-shrink:0;padding:6px 10px;font-size:12px;}';document.head.append(expandedStyle);
function setExpanded(value){document.querySelector('.preview').classList.toggle('output-expanded',value);expandButton.textContent=value?'Return to Gallery':'Expand Output';expandButton.setAttribute('aria-pressed',String(value));}
expandButton.onclick=()=>setExpanded(expandButton.getAttribute('aria-pressed')!=='true');document.addEventListener('keydown',e=>{if(e.key==='Escape')setExpanded(false);});
const age=value=>{const seconds=Math.max(0,(Date.now()-new Date(value).getTime())/1000);return seconds<60?'just now':seconds<3600?Math.floor(seconds/60)+'m ago':seconds<86400?Math.floor(seconds/3600)+'h ago':Math.floor(seconds/86400)+'d ago';};
async function json(url){const r=await fetch(url,{cache:'no-store',signal:AbortSignal.timeout(16000)});if(!r.ok)throw Error('Connection interrupted · retaining saved output');return r.json();}
function list(){
 const group=$('theme').value,query=$('search').value.trim().toLowerCase(),scroll=$('missions').scrollTop;
 $('missions').replaceChildren();
 for(const m of missions.filter(m=>(group==='all'||m.workload_type===group)&&(!query||(m.id+' '+m.title+' '+m.workload_type).toLowerCase().includes(query)))){
  const b=document.createElement('button');b.className=selected?.id===m.id?'selected':'';
  const live=fleet.find(w=>w.id===m.id),output=outputs.find(w=>w.id===m.id),label=text('span',m.id);label.className='agent-id';b.append(label);
  if(m.vm){const badge=text('span',m.os==='Windows'?'WINDOWS VM':'UBUNTU VM');badge.className='vm-badge';b.append(badge);}
  b.append(text('b',m.title));
  if(live){const state=text('span',live.status||'');state.className='state '+(live.status==='working'?'working':'');b.append(state);}
  if(output){const stamp=text('span',output.file_count?(output.last_saved_at?'Saved '+age(output.last_saved_at):'Saved outputs'):'Awaiting first output');stamp.className='saved-stamp';if(output.publication_state!=='current')stamp.textContent+=' · sync delayed';b.append(stamp);}
  b.onclick=()=>choose(m);$('missions').append(b);
 }
 $('missions').scrollTop=scroll;
}
function followButton(){ $('follow-live').textContent=following?'Live latest':'Pinned release';$('follow-live').classList.toggle('active',following);$('follow-live').setAttribute('aria-pressed',String(following));}
function reset(){previewSerial++;for(const id of ['viewer','text-preview','report-preview','image-preview','data-preview'])$(id).hidden=true;$('viewer').src='about:blank';$('image-preview').removeAttribute('src');$('empty').hidden=false;$('empty').textContent='Choose a saved artifact.';$('download').hidden=true;$('filename').textContent='Saved outputs';}
async function choose(m){
 if(!m)return;setExpanded(false);generation++;releaseRead++;selected=m;tasks=[];files=[];selectedPath=null;selectedHash=null;selectedRelease=null;releaseRevision='';following=true;followButton();
 const url=new URL(location.href);url.searchParams.set('agent',m.id);history.replaceState(null,'',url);list();$('missions').querySelector('.selected')?.scrollIntoView({block:'nearest',inline:'nearest'});
 $('intro').hidden=true;$('project').hidden=false;$('title').textContent=m.title;$('description').textContent=m.summary;$('scope').textContent=m.scope;$('activity').textContent='Loading saved work…';$('sync-state').textContent='';$('files').replaceChildren();$('release').replaceChildren();$('file-count').textContent='';reset();
 $('desktop').hidden=!m.vm;if(m.vm)$('desktop').href=(m.os==='Windows'?'/windows/':'/vm/')+m.vm+'/';await refreshOutputs(generation);
}
function renderReleases(){const value=selectedRelease;$('release').replaceChildren();for(const t of tasks){const o=text('option',(selected.vm?t.title:t.task_id)+' · '+t.artifact_count+' files');o.value=t.task_id;$('release').append(o);}if(value)$('release').value=value;}
function showFreshness(){const output=outputs.find(x=>x.id===selected?.id);if(!output)return;$('sync-state').textContent=output.publication_state==='current'?(output.last_saved_at?'Saved '+age(output.last_saved_at):'Waiting for saved output'):'Sync delayed · showing last saved output';$('sync-state').classList.toggle('delayed',output.publication_state!=='current');}
async function refreshOutputs(own=generation){
 if(!selected)return;const id=selected.id;
 try{
  const d=await json('/api/agents/'+escId(id)+'/work');if(own!==generation||selected.id!==id)return;
  tasks=d.projects.filter(t=>t.artifact_count>0);
  if(selected.vm)tasks.sort((a,b)=>(a.title==='Workstation overview')-(b.title==='Workstation overview')||(b.modified_at||b.indexed_at).localeCompare(a.modified_at||a.indexed_at));
  // Keep pinned older releases available; a live refresh must never throw the user into another task.
  const current=tasks.find(t=>t.task_id===selectedRelease);tasks=tasks.slice(0,40);if(current&&!tasks.includes(current))tasks.push(current);
  const output=outputs.find(w=>w.id===id);const target=choosePublishedRelease(tasks,output,selectedRelease,following);
  if(!target){$('activity').textContent='Waiting for the first saved output';$('validation').textContent='No published artifacts yet';return;}
  const preferred=output?.preview;const changed=selectedRelease!==target.task_id||releaseRevision!==target.revision||(following&&preferred?.task===target.task_id&&preferred.path!==selectedPath);
  selectedRelease=target.task_id;renderReleases();if(changed)await loadRelease(target,own);showFreshness();
 }catch(e){if(own===generation)$('sync-state').textContent=e.message;}
}
function artifactRenderRevision(a){const p=outputs.find(w=>w.id===selected?.id)?.preview;return a.kind==='html'?(p?.task===selectedRelease&&p.path===a.path&&p.revision?p.revision:releaseRevision):'';}
function rank(a){if(selected?.id!=='ubuntu-06'&&a.kind==='html')return a.path==='index.html'?-3:a.path.endsWith('/index.html')?-2:-1;if(/\.(stl|obj)$/i.test(a.path))return 0;if(a.kind==='html')return 1;if(a.kind==='image'||/\.svg$/i.test(a.path))return 2;if(/\.(csv|tsv)$/i.test(a.path))return 3;return ({report:4,data:5,source:6,model3d:7,pdf:8})[a.kind]??9;}
async function loadRelease(t,own=generation){
 const read=++releaseRead;
 try{
  const d=await json(t.artifact_url);if(own!==generation||read!==releaseRead||selectedRelease!==t.task_id)return;
  const oldPath=selectedPath;files=d.artifacts.filter(a=>a.latest).sort((a,b)=>rank(a)-rank(b)||a.path.localeCompare(b.path));releaseRevision=t.revision;
  $('validation').textContent=selected.vm?'Saved VM evidence · not independently validated':t.validation_status==='verified'?'Host reproduction checks passed · domain qualification not established':'Draft · checks incomplete';
  $('scope').textContent=selected.scope+' Saved release: '+t.title;$('file-count').textContent=files.length;const live=outputs.find(w=>w.id===selected.id);$('activity').textContent=files.length+' saved files'+(selected.vm?' · '+(selected.os||'Ubuntu')+' workstation':' · '+t.task_id)+(live?.current_task&&live.current_task!==t.task_id?' · Worker now on '+live.current_task+'; showing latest published visual':'');
  const scroll=$('files').scrollTop;$('files').replaceChildren();
  for(const a of files){const b=document.createElement('button');b.dataset.path=a.path;b.append(text('small',a.kind==='model3d'?'3D MODEL':/\.(csv|tsv)$/i.test(a.path)?'CHART + DATA':a.kind.toUpperCase()),text('span',a.path));b.onclick=()=>{following=false;followButton();preview(a);};$('files').append(b);}$('files').scrollTop=scroll;
  const preferred=outputs.find(w=>w.id===selected.id)?.preview;const next=(following&&preferred?.task===t.task_id?files.find(a=>a.path===preferred.path):null)||files.find(a=>a.path===oldPath)||files[0];if(next){if(next.id+artifactRenderRevision(next)!==selectedHash)await preview(next);else highlight();}else{reset();$('empty').textContent='No published files yet.';}
 }catch(e){if(own===generation&&read===releaseRead)$('sync-state').textContent=e.message;}
}
function highlight(){for(const b of $('files').children)b.classList.toggle('selected',b.dataset.path===selectedPath);}
async function preview(a){
 if(!safe(a.preview_url)||!safe(a.download_url))return;reset();const serial=++previewSerial;selectedPath=a.path;selectedHash=a.id+artifactRenderRevision(a);highlight();$('filename').textContent=a.path;$('download').href=a.download_url;$('download').hidden=false;$('empty').hidden=true;
 const failed=()=>{if(serial!==previewSerial)return;$('empty').hidden=false;$('empty').textContent='Preview interrupted · retrying on the next refresh';selectedHash=null;releaseRevision='';};
 if(a.kind==='image'||/\.svg$/i.test(a.path)){$('image-preview').onerror=failed;$('image-preview').src=a.preview_url;$('image-preview').hidden=false;}
 else if(a.kind==='html'||a.kind==='pdf'||/\.(stl|obj)$/i.test(a.path)){$('viewer').src=a.preview_url+(a.kind==='html'?'?revision='+encodeURIComponent(artifactRenderRevision(a)):'');$('viewer').hidden=false;}
 else if(a.kind==='model3d'){$('empty').hidden=false;$('empty').textContent='Download the native CAD file. Open an STL or OBJ export in this viewer for interactive 3D.';}
 else try{
  const table=/\.(csv|tsv)$/i.test(a.path),partial=a.size_bytes>2*1024*1024;
  if(partial&&!table)throw Error('Large file · Download contains the complete artifact.');
  const r=await fetch(a.preview_url,{headers:partial?{Range:'bytes=0-2097151'}:{},signal:AbortSignal.timeout(16000)});if(!r.ok)throw Error('Preview unavailable · use Refresh to retry');let value=await r.text();if(partial)value=value.slice(0,value.lastIndexOf('\n')+1);if(serial!==previewSerial)return;
  if(/\.md$/i.test(a.path)){renderReport(value);$('report-preview').hidden=false;}
  else if(/\.(csv|tsv)$/i.test(a.path)&&renderData(value,a.path,partial)){$('data-preview').hidden=false;}
  else{$('text-preview').textContent=value;$('text-preview').hidden=false;}
 }catch(e){if(serial===previewSerial){$('empty').textContent=e.message;$('empty').hidden=false;}}
}
function renderReport(value){const root=$('report-preview');root.replaceChildren();let code=null;for(const line of value.split('\n')){if(line.trim().startsWith('```')){if(code){root.append(code);code=null;}else code=document.createElement('pre');continue;}if(code){code.textContent+=line+'\n';continue;}const h=/^(#{1,4})\s+(.+)/.exec(line);if(h){root.append(text('h'+Math.min(h[1].length+1,5),h[2]));continue;}if(line.trim())root.append(text(/^\s*[-*]\s/.test(line)?'div':'p',line.replace(/^\s*[-*]\s/,'• ')));}if(code)root.append(code);}
function parseTable(value,delimiter){const rows=[];let row=[],field='',quoted=false;for(let i=0;i<value.length;i++){const c=value[i];if(c==='"'){if(quoted&&value[i+1]==='"'){field+='"';i++;}else quoted=!quoted;}else if(c===delimiter&&!quoted){row.push(field);field='';}else if(c==='\n'&&!quoted){row.push(field.replace(/\r$/,''));if(row.some(x=>x.trim()))rows.push(row);row=[];field='';}else field+=c;}if(!quoted&&(field||row.length)){row.push(field.replace(/\r$/,''));rows.push(row);}return rows;}
function renderData(value,name,partial=false){
 const rows=parseTable(value,/\.tsv$/i.test(name)?'\t':','),headers=rows.shift();if(!headers||!rows.length)return false;
 const numeric=headers.map((h,i)=>({h:h.trim()||'Column '+(i+1),i})).filter(c=>{const vs=rows.slice(0,200).map(r=>r[c.i]).filter(v=>v!=null&&v.trim()!=='');return vs.length>0&&vs.filter(v=>Number.isFinite(Number(v))).length/vs.length>.9;});if(!numeric.length)return false;
 const root=$('data-preview');root.replaceChildren();const bar=document.createElement('div');bar.className='chart-controls';const xSelect=document.createElement('select'),ySelect=document.createElement('select');xSelect.setAttribute('aria-label','Horizontal axis');ySelect.setAttribute('aria-label','Vertical axis');
 const index=text('option','Row');index.value='-1';xSelect.append(index);
 for(const c of numeric){for(const select of [xSelect,ySelect]){const o=text('option',c.h);o.value=c.i;select.append(o);}}
 if(numeric.length>1){xSelect.value=numeric[0].i;ySelect.value=numeric[1].i;}bar.append(text('label','X'),xSelect,text('label','Y'),ySelect);root.append(bar);
 const stats=text('div','');stats.className='chart-stats';root.append(stats);const ns='http://www.w3.org/2000/svg',svg=document.createElementNS(ns,'svg');svg.setAttribute('viewBox','0 0 920 480');svg.setAttribute('role','img');svg.classList.add('data-chart');root.append(svg);const note=text('p',(partial?'Large-file prefix preview: first 2 MiB only, not the full experiment. Download the complete dataset. ':'')+'Charted from the saved dataset. Blank or nonnumeric pairs are omitted; values are not fitted or smoothed. Column names carry the source units.');note.className='chart-note';root.append(note);
 const table=document.createElement('table'),thead=document.createElement('thead'),tr=document.createElement('tr');headers.slice(0,10).forEach(h=>tr.append(text('th',h)));thead.append(tr);table.append(thead);const tbody=document.createElement('tbody');for(const row of rows.slice(0,12)){const tr=document.createElement('tr');row.slice(0,10).forEach(v=>tr.append(text('td',v)));tbody.append(tr);}table.append(tbody);const wrap=document.createElement('div');wrap.className='data-table';wrap.append(table);root.append(wrap);
 function draw(){
  svg.replaceChildren();const xi=Number(xSelect.value),yi=Number(ySelect.value),pairs=rows.map((r,i)=>[xi<0?i:r[xi]?.trim()===''?NaN:Number(r[xi]),r[yi]?.trim()===''?NaN:Number(r[yi])]).filter(p=>p.every(Number.isFinite));if(!pairs.length){stats.textContent='No numeric pairs in this selection';return;}
  let xmin=Infinity,xmax=-Infinity,ymin=Infinity,ymax=-Infinity;for(const [x,y]of pairs){xmin=Math.min(xmin,x);xmax=Math.max(xmax,x);ymin=Math.min(ymin,y);ymax=Math.max(ymax,y);}const rangeX=xmax-xmin||1,rangeY=ymax-ymin||1,xlo=xmax===xmin?xmin-.5:xmin,ylo=ymax===ymin?ymin-.5:ymin;const sx=x=>82+(x-xlo)/rangeX*800,sy=y=>404-(y-ylo)/rangeY*350;
  const add=(tag,attrs,content)=>{const e=document.createElementNS(ns,tag);for(const [k,v]of Object.entries(attrs))e.setAttribute(k,v);if(content!=null)e.textContent=content;svg.append(e);return e;};
  for(let i=0;i<=5;i++){const y=54+i*70;add('line',{x1:82,y1:y,x2:882,y2:y,stroke:'#304050','stroke-width':1});add('text',{x:70,y:y+4,'text-anchor':'end',fill:'#a8b9ce','font-size':12},(ylo+rangeY-i*rangeY/5).toPrecision(4));const x=82+i*160;add('text',{x,y:430,'text-anchor':'middle',fill:'#a8b9ce','font-size':12},(xlo+i*rangeX/5).toPrecision(4));}
  const stride=Math.max(1,Math.ceil(pairs.length/2400)),sample=pairs.filter((_,i)=>i%stride===0||i===pairs.length-1),ordered=pairs.every((p,i)=>i===0||p[0]>=pairs[i-1][0]);
  if(ordered)add('polyline',{points:sample.map(([x,y])=>sx(x)+','+sy(y)).join(' '),fill:'none',stroke:'#8ed7e6','stroke-width':2,'stroke-linecap':'round','stroke-linejoin':'round'});
  else for(const [x,y]of sample){const dot=add('circle',{cx:sx(x),cy:sy(y),r:2.4,fill:'#9bd676',opacity:.75});const title=document.createElementNS(ns,'title');title.textContent=x+', '+y;dot.append(title);}
  add('text',{x:480,y:466,'text-anchor':'middle',fill:'#dae8f4','font-size':14},xi<0?'Row':headers[xi]);svg.setAttribute('aria-label',headers[yi]+' by '+(xi<0?'row':headers[xi]));stats.textContent=pairs.length.toLocaleString()+(partial?' preview pairs · ':' valid pairs · ')+(ordered?'Line':'Scatter')+' · '+headers[yi]+' '+ymin.toPrecision(4)+' → '+ymax.toPrecision(4)+(stride>1?' · display sampled every '+stride+' rows':'');
 }xSelect.onchange=ySelect.onchange=draw;draw();return true;
}
$('release').onchange=()=>{following=false;followButton();selectedRelease=$('release').value;releaseRevision='';loadRelease(tasks.find(t=>t.task_id===selectedRelease));};
$('follow-live').onclick=()=>{following=!following;followButton();if(following)refreshOutputs();};$('theme').onchange=list;$('search').oninput=list;
$('refresh').onclick=()=>{releaseRevision='';poll();};
async function poll(){
 if(busy)return;busy=true;clearTimeout(pollTimer);
 try{
  // Resolve the canonical presentation before choosing a release.
  const results=await Promise.allSettled([json('/api/fleet'),json('/api/vm-workloads'),json('/api/output-status'),json('/api/windows-fleet')]);
  if(results[0].status==='fulfilled')fleet=results[0].value.agents||[];
  fleet=fleet.filter(w=>!w.id.startsWith('ubuntu-'));if(results[1].status==='fulfilled')for(const w of results[1].value.workers||[])fleet.push({id:'ubuntu-'+w.id,status:w.fresh?(w.running?'working':'continuing'):'status delayed'});
  if(results[3].status==='fulfilled')for(const w of results[3].value.workers||[])fleet.push({id:w.id,status:w.fresh?(w.running?'working':'continuing'):'status delayed'});
  if(results[2].status==='fulfilled')outputs=results[2].value.agents||[];
  list();showFreshness();await refreshOutputs();
 }finally{busy=false;pollTimer=setTimeout(poll,10000);}
}
addEventListener('online',()=>poll());document.addEventListener('visibilitychange',()=>{if(!document.hidden)poll();});
json('/missions.json').then(async d=>{missions=d;$('agent-count').textContent=d.length+' agents';for(const workload of [...new Set(missions.map(m=>m.workload_type))].sort()){const o=text('option',workload);o.value=workload;$('theme').append(o);}list();const id=new URLSearchParams(location.search).get('agent');try{outputs=(await json('/api/output-status')).agents||[]}catch{}if(id)await choose(missions.find(m=>m.id===id)||missions[0]);poll();}).catch(()=>{$('intro').textContent='Task list unavailable · refresh to retry.';});
})();
