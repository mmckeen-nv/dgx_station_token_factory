const live=true,samples=Array.from({length:90},()=>Array(titles.length).fill(null)),flights=[],receipts=new Map()
let policy=null,saving=false,feedbackTimer,feedUp=false,observed={},lastStats=0
const cloudModels=[['glm','GLM 5.3'],linux?['glm_flash','GLM 5.3 Flash']:['gpt_oss','GPT-OSS 120B'],['kimi','Kimi K2.6'],['deepseek','DeepSeek V4 Pro'],['nemotron','Nemotron 3 Ultra']]
const localKey='flint'
function notify(message){
 clearTimeout(feedbackTimer)
 $('#feedback').hidden=false;$('#feedback').textContent=message
 feedbackTimer=setTimeout(()=>$('#feedback').hidden=true,4200)
}
function syncControls(){
 const active=policy?.config.enabled,overflow=policy?.config.overflow_enabled
 for(const [id,on] of [['external',active],['overflow',overflow]]){
 const b=$('#'+id);if(!b)continue
 b.setAttribute('aria-checked',String(!!on))
 b.disabled=saving||!policy?.can_manage
 b.title=(live?'Station-wide · ':'Preview only · ')+(id==='overflow'?'Allow cloud overflow when local capacity is full. Requires external inference.':'Allow NVIDIA Cloud for eligible requests. Local inference stays available.')
 if(policy&&!policy.can_manage)b.title='Sign in to manage routing.'
 }
 if(view===1)updateYard()
 syncCloud()
 needsDraw=true
}
async function read(url,options={}){
 const res=await fetch(url,{cache:'no-store',signal:AbortSignal.timeout(12000),...options})
 if(res.status===401)throw Error('Sign in to the Station again.')
 const data=await res.json()
 if(!res.ok)throw Error(data.error||'Station error '+res.status)
 return data
}
function acceptPolicy(data){
 if(typeof data?.config?.enabled!=='boolean'||!Number.isInteger(data.config.revision))throw Error('No routing confirmation received.')
 if(!policy||data.config.revision>=policy.config.revision)policy=data
 syncControls()
}
async function refreshPolicy(){
 if(saving)return
 try{const data=await read('/api/routing-view');if(!saving)acceptPolicy(data)}
 catch{if(policy?.can_manage){policy.can_manage=false;syncControls();notify('Routing controls unavailable. Retrying…')}}
}
async function changeSetting(key){
 if(saving||!policy?.can_manage)return
 const target=!policy.config[key],master=key==='enabled',revision=policy.config.revision
 const message=master?'External inference '+(target?'on. Local inference remains available.':'off. Active requests can finish.'):'Cloud overflow '+(target?'on.':'off.')
 saving=true;syncControls()
 try{
 const body=master?{action:target?'enable':'disable',revision}:{action:'save',revision,options:{overflow_enabled:target}}
 const data=await read('/api/routing',{method:'POST',headers:{'Content-Type':'application/json','X-Swarm-Action':'routing'},body:JSON.stringify(body),signal:AbortSignal.timeout(16000)})
 acceptPolicy(data)
 if(policy.config[key]!==target)throw Error('Station did not confirm the change.')
 notify(message)
 }catch(err){notify('Checking routing again. '+err.message)}
 finally{saving=false;syncControls();void refreshPolicy()}
}
let yardNodes=[],yardPaths={},yardTexture,yardContext,yardWidth,yardHeight,yardObserver
function makeYard(){
 $('#other').innerHTML='<div id="yard"><canvas aria-hidden="true"></canvas><div class="details"></div><div class="key"><span>Requests</span><span>Responses</span></div><button class="ext" id="overflow" role="switch" aria-checked="false">Cloud overflow<em></em></button></div>'
 $('#overflow').onclick=()=>changeSetting('overflow_enabled')
 yardNodes=[]
 const add=(key,title,x,y,type,icon)=>{
 const el=document.createElement('div');el.className='y-node '+type
 el.innerHTML=(icon?ico(icon):'')+'<span>'+title+'<small></small></span>'
 $('#yard').append(el);yardNodes.push({key,x,y,type,el})
 }
 cloudModels.forEach(([key,name],i)=>add(key,name,.105+i*.1975,.158,'hosted'))
 add('cloud','NVIDIA Cloud',.5,.405,'cloud','cloud')
 add('flint',$('#hub span').textContent,.246,.51,'local')
 if(linux)add('beam','Beam',.754,.51,'local')
 add('gate','NVIDIA Switchyard',.5,.645,'gate','fork')
 add('rack','DGX Station',.5,.872,'rack','rack')
 yardObserver?.disconnect();yardObserver=new ResizeObserver(resizeYard);yardObserver.observe($('#yard'))
 resizeYard();syncControls()
}
function updateYard(){
 if(!$('#yard'))return
 const cfg=policy?.config,on=cfg?.enabled
 $('#yard').classList.toggle('off',!on)
 const counts=observed
 const sum=cloudModels.reduce((a,[m])=>a+(counts[m]||0),0)
 const ready=!!lastStats||!live
 const qty=n=>!ready?'—':(n||0)+' request'+(n===1?'':'s')
 const status={cloud:on?qty(sum):live&&sum?'Off · '+qty(sum):'External off',gate:!cfg?'Checking policy':on?(cfg.overflow_enabled?'Escalations + overflow':'Escalations only'):'Local only',rack:fleet.length+' agents',beam:'Local · '+qty(counts.beam),flint:'Local · '+qty(counts.flint)}
 const detail=(feedUp?'Live routes':'Connecting')+' · last 5 min'
 if($('#yard .details').textContent!==detail)$('#yard .details').textContent=detail
 for(const node of yardNodes){
 const m=policy?.models?.find(o=>o.key===node.key)
 node.dim=node.type==='hosted'&&(!on||m?.enabled===false||m?.available===false)
 const value=status[node.key]??(m?.enabled===false?'Disabled':m?.available===false?'Unavailable':!on&&!live?'Standby':qty(counts[node.key]))
 const el=node.el.querySelector('small');if(el.textContent!==value)el.textContent=value
 }
}
function resizeYard(){
 if(!$('#yard'))return
 const w=yardWidth=$('#yard').clientWidth,h=yardHeight=$('#yard').clientHeight,s=Math.min(h/745,w/1130,1.55)
 const scale=Math.min(devicePixelRatio*displayScale(),2),cv=$('#yard canvas')
 cv.width=w*scale;cv.height=h*scale
 yardContext=cv.getContext('2d');yardContext.scale(scale,scale)
 const bg=yardTexture=document.createElement('canvas');bg.width=cv.width;bg.height=cv.height
 const g=bg.getContext('2d');g.scale(scale,scale)
 let rand=rnd(129)
 for(let j=0;j<w*h/800;j++)circle(g,w*rand(),h*rand(),rand()*.85,'rgba(127,190,245,'+rand()*.43+')')
 for(const n of yardNodes){
 n.cx=n.x*w;n.cy=n.y*h;n.rad=({cloud:31,gate:27,rack:23,hosted:39,local:61})[n.type]*s
 Object.assign(n.el.style,{left:n.cx+'px',top:n.cy+'px',width:n.rad*(n.type==='gate'?4:2)+'px',height:n.rad*2+'px'})
 }
 const index=k=>yardNodes.find(n=>n.key===k)
 function route(k,a,b){
 const A=index(a),B=index(b),pts=[]
 let x0=A.cx,y0=A.cy-A.rad,x1=B.cx,y1=B.cy+B.rad
 if(B.type==='local'){const side=b==='beam'?-1:1;x0-=side*A.rad*1.85;y0=A.cy;x1+=side*B.rad*.92;y1=B.cy+B.rad*.27}
 else if(B.type==='hosted'&&B.x!==.5){x1+=Math.sign(.5-B.x)*B.rad*.8;y1-=B.rad*.45}
 else y1+=Math.max(34,39*s)
 if(a==='cloud'){x0+=(B.x-.5)*A.rad*1.85;y0+=A.rad*.4}
 const mx=(x0+x1)*.5,my=(y0+y1)*.5
 for(let i=0;i<=160;i++){
 const u=i/160,v=1-u
 const lerp=(a,b,c,d)=>v*v*v*a+3*v*v*u*b+3*v*u*u*c+u*u*u*d
 const bend=B.type==='local'
 if(a==='cloud'&&B.x!==.5){
 const dx=x1-x0,dy=y1-y0
 pts.push([x0+dx*(.18*u+.82*u*u*(3-2*u)),y0+dy*(.48*u+.52*u*u*u)])
 continue
 }
 pts.push([lerp(x0,bend?mx:x0,bend?mx:x1,x1),lerp(y0,bend?y0:my,bend?y1:my,y1)])
 }
 yardPaths[k]=pts
 g.beginPath();pts.forEach(([x,y])=>g.lineTo(x,y));g.strokeStyle=b==='flint'?'#80dd9270':'#76baf54a';g.lineWidth=1.2;g.stroke()
 }
 if(linux)route('beam','gate','beam');route('base','rack','gate');route('flint','gate','flint');route('cloud','gate','cloud')
 for(const [key] of cloudModels)route(key,'cloud',key)
 needsDraw=true
}
function paintYard(){
 const g=yardContext,w=yardWidth,h=yardHeight
 if(!g||!core.length)return
 g.clearRect(0,0,w,h);g.drawImage(yardTexture,0,0,w,h)
 const on=policy?.config.enabled
 const lit=new Set()
 function move(key,age,reply){
 const cloud=isHosted(key)
 if(age<0||age>(cloud?3.2:2.3)||(!live&&cloud&&!on))return
 let p=reply?(cloud?3.2:2.3)-age:age
 const section=p<.85?'base':cloud&&p<1.85?'cloud':key
 const path=yardPaths[section];if(!path)return
 const u=p<.85?p/.85:!cloud?(p-.85)/1.45:p<1.85?p-.85:(p-1.85)/1.35
 const i=clamp(Math.round(u*160),0,160),[x,y]=path[i], [x0,y0]=path[clamp(i+(reply?26:-26),0,160)]
 const c=reply?'#b5ff76':'#67c6ff'
 const grad=g.createLinearGradient(x0,y0,x,y);grad.addColorStop(0,c+'00');grad.addColorStop(1,c+'ee')
 g.strokeStyle=grad;g.lineWidth=2;g.beginPath();g.moveTo(x0,y0);g.lineTo(x,y);g.stroke()
 glow(g,x,y,13,c+'88');circle(g,x,y,3,c);circle(g,x,y,1.35,'#fff')
 if(section===key)lit.add(key)
 }
 if(live){
 // Coalesce only overlapping streamed replies on a shared route.
 const drawn=new Map()
 for(const e of flights){
 if(e.reply&&e.at-(drawn.get(e.model)??-Infinity)<.145)continue
 if(e.reply)drawn.set(e.model,e.at)
 move(e.model,t-e.at,e.reply)
 }
 }
 for(const n of yardNodes){
 const {cx:x,cy:y,rad:r}=n,local=n.type==='local'
 if(!local&&n.type!=='hosted')continue
 g.save();g.translate(x,y)
 const col=local?'#7dff9a':'#75bfff'
 if(n.dim)g.globalAlpha=.4
 glow(g,0,0,r*2.1,col+(lit.has(n.key)?'66':'25'))
 circle(g,0,0,r*.96,local?'#0c241e':'#10233d')
 ring(g,0,0,r,r,0,col+'70')
 g.rotate(t*.13+n.x*5)
 if(!local)g.filter='hue-rotate(90deg)'
 g.drawImage(core[0],-1.34*r,-1.34*r,r*2.68,r*2.68)
 g.restore()
 }
}
function connect(){
 $('#replay').addEventListener('click',()=>{if(live)$('#replaytxt').textContent=paused?'Paused':feedUp?'Live':'Connecting'})
 $('#cloudHub').onclick=()=>tab(1)
 initWorkspace()
 $('#external').onclick=()=>changeSetting('enabled')
 if(location.hash==='#switchyard'||new URLSearchParams(location.search).get('interact')==='switchyard'){history.replaceState(null,'',location.pathname+'#switchyard');tab(1)}
 document.body.id='live'

 $('#replay').title='Pause animation · inference continues'
 const stream=new EventSource('/api/traffic-stream')
 let delta=0,boot=null
 function feed(up){
 feedUp=up;$('#replaytxt').textContent=up?'Live':'Connecting'
 if(view===1)updateYard()
 syncCloud()
 }
 feed(false)
 stream.addEventListener('ready',ev=>{delta=Date.now()-JSON.parse(ev.data).serverNow;feed(true)})
 stream.onerror=()=>feed(false)
 const seen=new Set()
 stream.onmessage=ev=>{
 const e=JSON.parse(ev.data);window.liveWork?.record(e,Date.now()-delta-e.at)
 const reply=['reply_progress','reply_start'].includes(e.kind)||e.kind==='output'&&!e.reply_started
 if(!reply&&!['request','result','tool_result'].includes(e.kind))return
 if(seen.has(e.id))return
 seen.add(e.id);if(seen.size>2048)seen.delete(seen.values().next().value)
 const age=(Date.now()-delta-e.at)/1000
 if(age>2||age<-.5||document.hidden||paused)return
 const now=performance.now()/1000
 if(isHosted(e.model)){
 drainUntil=now+3.8
 if(!cloudVisible)syncCloud()
 }
 while(flights.length&&(now-flights[0].at>4||flights.length>350))flights.shift()
 for(let i=0;i<Math.min(4,e.groups||1);i++)flights.push({at:now-Math.max(0,age)+.14*i,worker:e.worker,model:e.model,reply})
 }
 const repeat=(fn,interval)=>{
 const run=async()=>{try{if(!document.hidden)await fn()}catch(e){console.warn(e.message)}finally{setTimeout(run,interval)}}
 run()
 }
 repeat(refreshPolicy,6000)
 repeat(async()=>{
 const data=await stationFleet()
 let changed=false
 for(const item of data.agents){
 const a=byId(item.id)
 if(!a||a.status===item.status||!(/^[a-z_-]{1,30}$/i.test(item.status)))continue
 changed=true;a.status=item.status
 for(const el of $$('[data-id="'+a.id+'"]')){
 el.style.setProperty('--state',states[a.status]||'#879aae')
 const dot=el.querySelector('.status');dot.title=a.status;dot.setAttribute('aria-label',a.status)
 }
 }
 if(changed&&filter!=='All statuses')list()
 $('#counts').innerHTML=[...new Set(ordered.map(a=>a.status))].sort().map(k=>'<span style="--state:'+(states[k]||'#879aae')+'">'+dot({status:k})+ordered.filter(a=>a.status===k).length+' '+k+'</span>').join('')
 },3500)
 repeat(async()=>{
 const data=await read('/api/metrics?view=dashboard').catch(()=>({}))
 const models=(data.engineMetrics?.models||[]).filter(m=>['measured','ready'].includes(m.state))
 const sum=fn=>models.reduce((n,m)=>n+(fn(m)??0),0)
 const pct=fn=>models.every(m=>Number.isFinite(fn(m)))?Math.round(sum(fn)*1000/models.length)/10:null
 const row=models.length?[sum(m=>m.tokensPerSecond),sum(m=>m.running??m.requests?.running),pct(m=>m.kvCachePressure)]:[null,null,null]
 if(linux)row.push(models.length?pct(m=>m.cacheHitRate??data.engineMetrics.cacheHitRate):null)
 else{
  const complete=key=>models.length&&models.every(m=>Number.isFinite(m[key]))?sum(m=>m[key]):null
  const hits=complete('prefixHits'),queries=complete('prefixQueries')
  row.splice(1,0,complete('prefillTokensPerSecond'))
  row.push(queries>0&&hits!=null?Math.round(1000*hits/queries)/10:null)
  const seconds=Math.round(Math.min(...models.map(m=>m.windowSeconds||0)))
  const detail=queries>0&&hits!=null?number(hits)+' of '+number(queries)+' prefix tokens reused in '+seconds+' s':'Waiting for prefix queries'
  $('.metric:last-child').title=detail
  if(view===2)$('#other .trace:last-child').title=detail
 }
 samples.shift();samples.push(row)
 last=-1;metrics()
 },1500)
 repeat(async()=>{
 if(view!==1&&!policy?.config.enabled)return
 const data=await read('/api/switchyard-overview?after='+Math.max(0,lastStats-2))
 if(boot!==null&&boot!==data.boot){receipts.clear();lastStats=0;boot=data.boot;return}
 boot=data.boot
 // The server snapshots the window before it stamps the response. Use its
 // counts for the cutoff, including when a slow poll crosses the boundary.
 for(const e of data.events){
 if(e.phase==='route'&&e.model!==localKey&&e.model!=='beam')
 receipts.set(e.id||e.request_id,{model:e.model,at:e.at})
 }
 const cloud=[...receipts.entries()].sort((a,b)=>b[1].at-a[1].at)
 for(const [id] of cloud.slice(data.stats.cloudRoutes))receipts.delete(id)
 if(receipts.size!==data.stats.cloudRoutes){lastStats=0;receipts.clear();return}
 observed={...data.stats.routesByModel}
 for(const e of receipts.values())observed[e.model]=(observed[e.model]||0)+1
 lastStats=data.cursor
 updateYard();syncCloud()
 },3000)
}
