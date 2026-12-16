const $=s=>document.querySelector(s),$$=s=>[...document.querySelectorAll(s)],clamp=(v,l,h)=>Math.max(l,Math.min(v,h))
const featured=['ubuntu-05','cfd-01','opencode-05','ubuntu-04','opencode-02','ubuntu-01','windows-01','windows-05','windows-03','ubuntu-02','ubuntu-03','windows-02']
const meta={
'ubuntu-05':['atom',0,'Fusion Reactor'],'cfd-01':['plane',1,'Airfoil CFD'],'opencode-05':['antenna',2,'Urban 6G'],'ubuntu-04':['bot',3,'Robotics Control'],'opencode-02':['warehouse',1,'Warehouse Robotics'],'ubuntu-01':['house',0,'AEC Design'],'windows-01':['car',2,'Automotive Works'],'windows-05':['box',3,'Manufacturing'],'windows-03':['globe',0,'Earth Observation'],'ubuntu-02':['rocket',1,'Spaceflight'],'ubuntu-03':['dna',2,'Drug Discovery'],'windows-02':['cpu',3,'Quantum Lab'],
'hermes-07':['bug',1,'Debugging'],'hermes-08':['data',0],'hermes-09':['chart',3,'Capacity'],'hermes-10':['search',2,'Retrieval'],'opencode-01':['rail',3],'opencode-03':['doc',2,'Knowledge'],'opencode-04':['check',0,'Change Review'],'opencode-06':['nodes',1,'Pipelines'],'opencode-07':['tool',3,'Tooling'],'openclaw-01':['doc',1,'Corpus'],'openclaw-02':['check',3,'Citations'],'openclaw-03':['flask',2,'Experiments'],'openclaw-04':['route',0,'Logistics'],'openclaw-05':['car',1,'Forming'],'openclaw-06':['tire',2,'Airless Tire'],'openclaw-07':['data',1,'Storage'],'windows-04':['nodes',0,'Molecules'],'windows-06':['bolt',2,'Plasma']}
const colors=['#51e6c3','#74baff','#bd9aff','#ffb16c'],states={thinking:'#74baff',ready:'#a3b1be',delayed:'#ffb157',desktop:'#55dec9',working:'#90e755',cooldown:'#8694a9',blocked:'#ffb157'}
const fleet=roster.map(([id,title,agent,status])=>{let [icon,c,name]=meta[id];return{id,title,agent,status,icon,c:colors[c],name:name||title}}), byId=id=>fleet.find(a=>a.id===id),ordered=featured.map(byId).concat(fleet.filter(a=>!featured.includes(a.id)).sort((a,b)=>a.title.localeCompare(b.title)))
const dot=a=>'<span class="status" title="'+a.status+'" aria-label="'+a.status+'"></span>'
const style=a=>'--c:'+a.c+';--state:'+states[a.status]
let group='Featured',filter='All statuses',view=0,hover='',paused=matchMedia('(prefers-reduced-motion:reduce)').matches,t=66.9,chosen='',zoom=1,tx=0,ty=0
const groups=['Featured','All agents','Hermes','OpenCode','OpenClaw']
function selection(key){return key==='Featured'?ordered.slice(0,12):key==='All agents'?ordered:ordered.filter(a=>a.agent===key)}
function highlight(id){needsDraw=true;hover=id;$$('.node,.item').forEach(b=>{b.classList.toggle('hi',id===b.dataset.id);b.classList.toggle('fade',!!id&&b.classList.contains('node')&&id!==b.dataset.id&&selection(group).some(a=>a.id===id))})}
function attach(b,a){b.onclick=()=>show(a.id);b.onmouseenter=()=>{highlight(a.id)};b.onmouseleave=()=>{highlight('')};b.onfocus=()=>highlight(a.id);b.onblur=()=>highlight('')}
function list(){highlight('');
 const q=$('#query').value.toLowerCase().trim(),box=$('#list');box.replaceChildren()
 let shown=ordered.filter(a=>(filter==='All statuses'||filter.toLowerCase()===a.status)&&[a.title,a.agent,a.name].some(x=>x.toLowerCase().includes(q)))
 for(let a of shown){
 const b=document.createElement('button');b.className='item roster-item';b.dataset.id=a.id;b.style=style(a);b.innerHTML='<span class="tile">'+ico(a.icon,18)+'</span><span>'+a.title+'<small>'+a.agent+'</small></span>'+dot(a);attach(b,a);box.append(b)
 }
 if(!shown.length)box.innerHTML='<p class="empty">No matching agents.</p>'
 $('h2 b').textContent=shown.length;$('#filter').classList.toggle('on',filter!=='All statuses')
}
function popup(id,opts,current,act){
 const el=$(id);let show=el.hidden;hideMenus();if(!show)return
 el.hidden=false;el.replaceChildren()
 opts.forEach(k=>{let b=document.createElement('button');b.innerHTML=k+(id==='#groups'?' · '+selection(k).length:'')+(k===current?ico('check',16):'');b.classList.toggle('current',k===current);b.onclick=()=>{hideMenus();act(k)};el.append(b)})
}
function hideMenus(){$$('.pop').forEach(p=>p.hidden=true)}
function updateGroup(){
 let g=selection(group);$('#group').innerHTML=ico('grid',15)+group+'<span>'+g.length+'</span>'+ico('down',15)
 $('#stars').replaceChildren()
 for(let a of g){let b=document.createElement('button');b.dataset.id=a.id;b.className='node';b.style=style(a);b.innerHTML='<span class="badge">'+ico(a.icon,30)+dot(a)+'</span><strong>'+a.name+'</strong>';b.setAttribute('aria-label',a.title);attach(b,a);$('#stars').append(b)}
 reset()
}
const show=launch
const titles=['Decode rate','Active requests','KV cache','Prefix cache hits'],units=['tok/s','','%','%'],inks=['#adf861','#70baff','#b49aff','#50e2ce']
const help=['Generated tokens per second','Requests running on the local model server','Share of KV cache in use','Share of queried prefix tokens served from cache']
if(document.documentElement.dataset.station==='windows'){
 titles.splice(1,0,'Prefill rate');units.splice(1,0,'tok/s');inks.splice(1,0,'#ffb16c')
 help.splice(1,0,'Prompt tokens computed locally per second, excluding cache reads')
 help[4]+=' in the same window as prefill'
}
function number(v){return v==null?'—':v.toLocaleString('en-US',{maximumFractionDigits:1})}
function trend(k,start,n,wide=false){
 let series=Array.from({length:n},(_,j)=>samples[(start+j+90)%90][k])
 if(live)series=series.filter(Number.isFinite)
 if(series.length<2)return ''
 n=series.length
 const color=inks[k],id=(wide?'w':'s')+k
 let min=wide?0:Math.min(...series)*.90,max=Math.max(...series,min+1)
 let v=series.map((y,x)=>(x*200/(n-1)).toFixed(1)+','+(46-42*(y-min)/(max-min)).toFixed(2)).join(' ')
 return '<svg viewBox="0 0 200 50" preserveAspectRatio="none"><defs><linearGradient id="'+id+'" x2="0" y2="1"><stop stop-color="'+color+'" stop-opacity=".28"/><stop offset="1" stop-color="'+color+'" stop-opacity="0"/></linearGradient></defs><polygon points="0,50 '+v+' 200,50" fill="url(#'+id+')"/><polyline points="'+v+'" fill="none" stroke="'+color+'" stroke-linejoin="round" stroke-width="1.5" vector-effect="non-scaling-stroke"/>'+(wide&&!live?'<path stroke="#fff" stroke-opacity=".5" stroke-dasharray="2 2" stroke-width=".4" d="M'+(200*(Math.floor(t)%90)/89)+' 0v50"/>':'')+'</svg>'
}
let last=-1
function metrics(){
 const n=89
 if(last===n)return
 last=n;$('time').textContent='0'+Math.floor(n/60)+':'+String(n%60).padStart(2,'0')
 $$('.metric').forEach((b,k)=>{
 b.querySelector('b').textContent=number(samples[n][k]);b.querySelector('.spark').innerHTML=trend(k,n-25,26)
 })
 if(view===1)updateYard();if(view===2)$$('.trace').forEach((b,k)=>b.innerHTML='<h3><span>'+number(samples[n][k])+' '+units[k]+'</span>'+titles[k]+'</h3>'+trend(k,0,90,true))
}
function tab(i){
 if(live||location.protocol==='file:'){
 const hash=i===1?'#switchyard':''
 if(location.hash!==hash)history.replaceState(null,'',location.href.split('#')[0]+hash)
 }
 view=i;const o=$('#other');o.hidden=!i
 $$('nav button').forEach((b,j)=>b.classList.toggle('active',i===j))
 $('#group').hidden=$('.lower').hidden=$('#universe').hidden=!!i
 o.classList.toggle('routing',i===1)
 if(i===1)makeYard()
 if(i===2)o.innerHTML='<h1>Telemetry</h1><p>'+(linux?'Local inference · recent samples':'Local inference · prefill excludes cached tokens · up to 30 s for prefill and prefix hits')+'</p>'+titles.map((title,i)=>'<div class="trace" title="'+help[i]+'"></div>').join('')
 if(!i)layout();last=-1;metrics()
}
function playback(){ $('#playIcon').innerHTML=ico(paused?'play':'pause',14);$('#replay').setAttribute('aria-label',(paused?'Play':'Pause')+(live?' animation':' recording'));last=-1;metrics()}
function reset(){zoom=1;tx=ty=0;layout()}
function changeZoom(z){zoom=clamp(z,.75,2);if(zoom<=1)tx=ty=0;layout()}
function secretVisitor(){
 const logo=$('.brand svg'),scene=$('#universe')
 let first=0,clicks=0,guest,timer
 function dismiss(){
  clicks=0
  if(!guest)return
  clearTimeout(timer)
  guest.remove()
  guest=null
 }
 logo.addEventListener('click',()=>{
  if(view||guest)return dismiss()
  const now=performance.now()
  if(!clicks||now-first>2500){first=now;clicks=0}
  if(++clicks<5)return
  clicks=0
  guest=new Image(96,96)
  guest.alt=''
  guest.className='visitor'
  guest.src='@dough_man@'
  scene.append(guest)
  if(!paused&&!matchMedia('(prefers-reduced-motion: reduce)').matches){
   guest.animate([
    {transform:'translateY(115%) rotate(-16deg)'},
    {offset:.16,transform:'translateY(50%) rotate(-10deg)'},
    {offset:.30,transform:'translateY(50%) rotate(-10deg)'},
    {offset:.41,transform:'translateY(1%) rotate(6deg)'},
    {offset:.49,transform:'translateY(9%) rotate(0deg)'},
    {offset:.73,transform:'translateY(9%) rotate(0deg)'},
    {offset:.86,transform:'translateY(5%) rotate(-9deg)'},
    {transform:'translateY(115%) rotate(6deg)'}
   ],{duration:4200,easing:'ease-in-out',fill:'forwards'})
  }
  timer=setTimeout(dismiss,4200)
 })
 document.addEventListener('pointerdown',e=>{if(!logo.contains(e.target))dismiss()})
 document.addEventListener('keydown',e=>{
  if(guest&&e.key==='Escape'){e.preventDefault();e.stopImmediatePropagation();dismiss()}
 },true)
}
function init(){
 secretVisitor()
 $$('[data-icon]').forEach(e=>e.insertAdjacentHTML('afterbegin',ico(e.dataset.icon)))
 if(innerWidth<=1030)document.body.classList.add('closed')
 $('#counts').innerHTML=Object.entries(states).map(([k,c])=>'<span style="--state:'+c+'">'+dot({status:k})+ordered.filter(a=>a.status===k).length+' '+k+'</span>').join('')
 matchMedia('(max-width:1030px)').addEventListener('change',e=>document.body.classList.toggle('closed',e.matches))

 list();$('#query').oninput=list
 $('#group').onclick=()=>popup('#groups',groups,group,k=>{group=k;updateGroup()})
 $('#filter').onclick=()=>popup('#filters',['All statuses',...new Set(ordered.map(a=>a.status[0].toUpperCase()+a.status.slice(1)))],filter,k=>{filter=k;list()})
 $('#asideBtn').onclick=$('#scrim').onclick=$('#closeRail').onclick=()=>{document.body.classList.toggle('closed');hideMenus()}
 $('#full').onclick=()=>{const f=document.body.classList.toggle('focus');$('#full').innerHTML=ico(f?'exit':'full',17);$('#full').setAttribute('aria-label',f?'Exit focus view':'Focus view');$('#full').title=f?'Exit focus view':'Focus view'}
 $('#meters').innerHTML=titles.map((t,i)=>'<button class="metric" title="'+help[i]+'"><span><small>'+t+'</small><b></b><em>'+units[i]+'</em></span><span class="spark"></span></button>').join('')
 $$('.metric').forEach(b=>b.onclick=()=>tab(view===2?0:2));$('#hub').onclick=()=>tab(2);$$('nav button').forEach((b,i)=>b.onclick=()=>tab(i))
 $('#replay').onclick=()=>{paused=!paused;playback()}
 $$('#zoom button').forEach((b,i)=>b.onclick=i===1?reset:()=>changeZoom(zoom+.125*(i-1)))
 let drag
 const scene=$('#universe')
 scene.onpointerdown=e=>{if(e.target.closest('button'))return;const scale=displayScale();drag=[e.clientX/scale-tx,e.clientY/scale-ty,scale];scene.setPointerCapture(e.pointerId)}
 scene.onpointermove=e=>{if(drag){tx=clamp(e.clientX/drag[2]-drag[0],-width*.6,width*.6);ty=clamp(e.clientY/drag[2]-drag[1],-height*.6,height*.6);layout()}}
 scene.onpointerup=scene.onpointercancel=()=>drag=null
 scene.ondblclick=e=>{if(!e.target.closest('button'))reset()}
 document.addEventListener('pointerdown',e=>{if(!e.target.closest('.anchor'))hideMenus()})
 document.addEventListener('keydown',e=>{
 if($('dialog').open)return
 if((e.metaKey||e.ctrlKey)&&e.key==='k'){e.preventDefault();document.body.classList.remove('closed','focus');$('#query').focus()}
 else if(e.key==='Escape'){hideMenus();if(document.body.classList.contains('focus'))$('#full').click();else if(innerWidth<=1030)document.body.classList.add('closed');$('#query').blur()}
 else if(e.key==='Enter'&&e.target===$('#query')){e.preventDefault();$('.item')?.click()}
 else if(e.code==='Space'&&e.target===document.body){e.preventDefault();$('#replay').click()}
 })
 updateGroup();playback();connect();new ResizeObserver(layout).observe(scene);requestAnimationFrame(frame)
}
