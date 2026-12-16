// Both platforms use the authenticated native sessions and existing project viewers.
// A turn ending must never tear down the project, or start another agent.
const linux=document.documentElement.dataset.station==='linux'
const local=['localhost','127.0.0.1','[::1]'].includes(location.hostname)
const workspace=$('#worker-output-dialog'), workers=new Map(), publications=new Map()
const native=$('.harness-pane .screen'), project=$('.project-pane .screen')
let session,manifest
async function stationFleet(){
 const data=await read('/api/fleet')
 for(const a of data.agents){
  if(desktop(a.id)&&a.status==='unavailable')a.status='desktop'
  workers.set(a.id,a)
 }
 return data
}
async function guestFleet(endpoint,prefix){
 const data=await read(endpoint)
 for(const w of data.workers){
  const id=String(w.id).includes('-')?w.id:prefix+w.id
  const a=byId(id)
  if(!a)continue
  const fresh=Date.now()/1000-w.heartbeat_at<90
  const status=fresh?(w.running?'working':'ready'):'delayed'
  workers.set(id,{id,status,turn:w.turn,currentWork:fresh?w.phase||'Ready':'Status delayed',active_requests:w.active_requests})
  a.status=status
  for(const b of $$('[data-id="'+id+'"]')){
   b.style.setProperty('--state',states[status]||'#879aae')
   const d=b.querySelector('.status');d.title=status;d.setAttribute('aria-label',status)
  }
 }
}
function stationLogin(id){
 const u=new URL('/',location.href)
 u.protocol='https:';u.port='24400'
 if(id)u.searchParams.set('interact',id)
 location.assign(u)
}
async function routes(){
 if(!manifest){
  routes.pending??=read('/operator-lan.json').finally(()=>{routes.pending=null})
  manifest=await routes.pending
 }
 return manifest
}
function stationURL(port,path){
 if(!Number.isInteger(port)||port<1024||port>65535||!/^\/(?![\/\\])/.test(path))throw Error('Missing Station route')
 const url=new URL(location.origin);url.port=port
 return url.origin+path
}
function desktop(id){return !linux&&(id==='ubuntu-01'||id==='cfd-01')}
function linuxGuest(id){return linux&&/^(ubuntu|windows)-0[1-6]$/.test(id)}
async function nativeSource(id,signal){
 if(linux&&!linuxGuest(id)){
  if(id.startsWith('openclaw-'))return '/claw-terminal/'+id+'/'
  return '/native-entry?id='+(id==='cfd-01'?'hermes-06':id)
 }
 if(!local){
  const row=(await routes())[id]
  if(!row)throw Error('Missing operator route')
  return stationURL(row.port,row.path)
 }
 if(linux)return stationURL((id.startsWith('ubuntu-')?44200:44300)+Number(id.slice(-2)),'/__enter')
 if(desktop(id))return stationURL(id==='ubuntu-01'?39109:39119,'/interact?view=hermes')
 const state=await read('/native-agent?id='+id,{signal})
 if(!state.available)throw Error('Session pending')
 const url=new URL(state.url,location.origin)
 if(!['localhost','127.0.0.1','[::1]'].includes(url.hostname))throw Error('Missing local route')
 return stationURL(Number(url.port),url.pathname)
}
function projectSource(id,row){
 if(id==='opencode-02')return '/warehouse-floor.html'
 if(id==='ubuntu-04'){
  if(linux)return '/vm-visualizer/04/'
  if(manifest?.['microduck-project'])return stationURL(manifest['microduck-project'].port,'/')
  return local?stationURL(41088,'/'):'/microduck/'
 }
 if(id==='cfd-01')return linux?'/airfoil/':'/result-preview.html?agent=cfd-01&view=project'
 if(id==='ubuntu-01'&&!linux){
  if(local)return stationURL(39109,'/watch?view=project')
  if(manifest?.[id])return stationURL(manifest[id].port,'/watch?view=project')
 }
 return '/result-preview.html?agent='+id+'&interactive=1'
}
function setNotice(box,text){box.querySelector('.notice').textContent=text}
function clearScreen(box){
 for(const frame of box.querySelectorAll('iframe')){
  frame.contentWindow?.postMessage({type:'vm-release-control'},location.origin)
  frame.remove()
 }
 setNotice(box,'')
}
function mount(box,url,title,s){
 if(session!==s||!workspace.open)return
 const old=box.querySelector('iframe:not([data-loading])'), loading=box.querySelector('iframe[data-loading]')
 if(loading?.dataset.url===url||old?.dataset.url===url&&(box===project||!s.replace))return
 loading?.remove()
 const frame=document.createElement('iframe')
 frame.title=title;frame.referrerPolicy='origin';frame.allow='fullscreen'
 frame.dataset.loading='';frame.dataset.url=url
 const show=()=>{
  clearInterval(check)
  if(session!==s||!frame.isConnected)return
  old?.remove();delete frame.dataset.loading;setNotice(box,'')
  if(box===project)postOutput(s)
 }
 // Keep a full-size viewport while the next session connects. A hidden
 // element would give WebGL, terminal and canvas viewers a zero-size surface.
 const check=setInterval(()=>{
  if(session!==s||!frame.isConnected){clearInterval(check);return}
  const doc=frame.contentDocument
  if(doc&&doc.URL!=='about:blank'&&doc.readyState!=='loading'&&doc.body?.children.length&&
    (box===project||doc.querySelector('canvas,textarea,[contenteditable=true]')))show()
 },180)
 frame.addEventListener('load',()=>{
  clearInterval(check)
  if(session!==s||!frame.isConnected)return
  const doc=frame.contentDocument
  if(box===native&&doc&&/Reconnecting agent UI|Waiting for the next supervised|between native turns|Preparing the current/i.test(doc.title+' '+doc.body?.innerText.slice(0,160))){
   frame.remove();s.retry=Date.now()+3500
   if(!old)setNotice(box,'Waiting for the next session. The project stays live.')
   return
  }
  show()
 },{once:true})
 frame.src=url;box.append(frame)
}
function postOutput(s){
 const frame=project.querySelector('iframe:not([data-loading])')
 if(!frame||!frame.dataset.url.startsWith('/')||!publications.has(s.id))return
 const a=workers.get(s.id)||byId(s.id)
 frame.contentWindow?.postMessage({type:'live-lab-preview',id:s.id,output:publications.get(s.id),
  agent:{displayName:byId(s.id).title,status:a.status,currentWork:a.currentWork,turn_calls:a.turn_calls},active:true},location.origin)
}
function updateProject(s){
 if(session!==s||!workspace.open)return
 const {id}=s, row=publications.get(id), a=workers.get(id)||byId(id)
 if(desktop(id))$('.project-pane h2').textContent=id==='ubuntu-01'?'FreeCAD · guest desktop':'ParaView · guest desktop'
 else {
  window.liveWork?.update(workspace,a,row)

 }
 if(!linux&&!local&&!manifest&&(id==='ubuntu-04'||id==='ubuntu-01')){
  if(!s.resolving){
   s.resolving=true
   routes().then(()=>updateProject(s)).catch(()=>{
    if(session===s)setNotice(project,'Reconnecting to the Station…')
   }).finally(()=>{s.resolving=false})
  }
  return
 }
 mount(project,projectSource(id,row),'Current worker output',s)
 postOutput(s)
}
async function syncNative(s){
 if(s!==session||s.busy||!workspace.open||workspace.dataset.view==='2')return
 const {id}=s, a=workers.get(id)||byId(id)
 const state=a.status==='cooldown'?'Between runs':a.active_requests>0?'Generating':a.status
 $('.harness-pane h2').textContent=byId(id).agent+' · '+state
 if(s.retry>Date.now())return
 const old=native.querySelector('iframe:not([data-loading])')
 const key=linux&&!linuxGuest(id)?a.session:a.turn
 if(old&&!linux&&!desktop(id)&&Date.now()-s.lastCheck>3000){
  s.busy=true
  try{
   const st=await read('/native-agent?id='+id,{signal:s.controller.signal})
   if(session!==s)return
   s.lastCheck=Date.now()
   if(st.available&&st.turn!=null){s.replace=s.replace||s.turn!=null&&s.turn!==st.turn;s.turn=st.turn}
  }catch{}finally{s.busy=false}
 }
 if(key!=null&&linux){s.replace=s.replace||s.turn!=null&&s.turn!==key;s.turn=key}
 if(old&&(!s.replace||document.activeElement===old||linuxGuest(id)&&a.status!=='working'))return
 if(native.querySelector('iframe[data-loading]'))return
 if(['cooldown','paused'].includes(a.status)&&!desktop(id)){
  if(!old){
   const file=publications.get(id)?.current_files?.[0]
   const saved=file?.at&&Number.isFinite(Date.parse(file.at))?'\nLatest save at '+new Date(file.at).toLocaleTimeString():''
   setNotice(native,(a.status==='paused'?'Work paused':'Between runs · reconnecting automatically')+saved)
  }
  return
 }
 s.busy=true
 try{
  const url=await nativeSource(id,s.controller.signal)
  if(s!==session||workspace.dataset.view==='2')return
  updateProject(s)
  mount(native,url,byId(id).agent+' · native agent session',s)
  s.replace=false
 }catch{
  if(session===s&&!old)setNotice(native,'Connecting to the current session…')
  s.retry=Date.now()+3500
 }finally{s.busy=false}
}
function viewMode(i){
 workspace.dataset.view=i;workspace.classList.toggle("with-agent",i===1)
 $$('#views button').forEach((b,k)=>{b.classList.toggle('chosen',i===k);b.setAttribute('aria-pressed',i===k)})
 if(i===2)clearScreen(native)
 else syncNative(session)
}
function endSession(){
 if(!session)return
 session.controller.abort();clearInterval(session.tick);session=null
 clearScreen(native);clearScreen(project);window.liveWork?.close();needsDraw=true
}
function launch(id){
 if(!byId(id))return
 if(!local&&location.protocol!=='https:')return stationLogin(id)
 endSession();hideMenus();highlight('')
 const s=session={id,controller:new AbortController(),retry:0,lastCheck:0}
 workspace.dataset.worker=id;$('#worker-title').textContent=byId(id).title
 setNotice(native,'Connecting to '+byId(id).agent+'…');setNotice(project,'Opening '+byId(id).title+'…')
 if(!workspace.open)workspace.showModal()
 viewMode(1);updateProject(s)
 s.tick=setInterval(()=>{if(!document.hidden){syncNative(s);updateProject(s)}},1600)
 refreshPublications()
}
let fetching=false
async function refreshPublications(){
 if(fetching||document.hidden)return
 fetching=true
 try{
  const data=await read('/api/output-status')
  for(const row of data.agents)publications.set(row.id,row)
  if(session)updateProject(session)
 }catch{}finally{fetching=false}
}
function initWorkspace(){
 const secure=location.protocol==='https:'
 if(!local){
  const auth=document.createElement('button')
  auth.id='operator-access';auth.textContent=secure?'Sign out':'Sign in'
  auth.onclick=()=>{
   if(!secure)return stationLogin()
   const form=document.createElement('form')
   form.method='post';form.action='/__operator/logout';document.body.append(form);form.submit()
  }
  $('.asidehead').append(auth)
  if(secure){
   async function renew(){
    if(document.hidden)return
    try{if((await fetch('/__operator/session',{cache:'no-store'})).status===401)location.reload()}catch{}
   }
   setInterval(renew,3600000);document.addEventListener('visibilitychange',renew)
  }
 }

 if(linux)for(const [endpoint,prefix] of [['/api/vm-workloads','ubuntu-'],['/api/windows-fleet','windows-']]){
  const poll=async()=>{try{if(!document.hidden)await guestFleet(endpoint,prefix)}catch{}finally{setTimeout(poll,6500)}}
  poll()
 }
 const params=new URLSearchParams(location.search)
 const id=params.get('interact')
 if(params.get('grafana')==='1')return location.replace($('#grafana').href)
 if(!local&&location.protocol==='https:')routes().catch(()=>{})
 $('.close-output').onclick=()=>workspace.close()
 workspace.onclose=()=>{if(!workspace.open)endSession()}
 $$('#views button').forEach((b,i)=>b.onclick=()=>viewMode(i))
 if(byId(id)){history.replaceState(null,'','/');launch(id)}
 setInterval(()=>{if(session)refreshPublications()},4000)
 window.addEventListener('pagehide',()=>{workspace.close();endSession()})
}
