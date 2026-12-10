const {PreviewPopout}=require('./preview-popout.cjs')
const {sendPreviewWindow}=require('./preview-window.cjs')
const {LiveEvents}=require('./live-events.cjs')
const {teamFlow}=require('./team-flow.cjs')
const { readAgentLiveFeed } = require('./agent-live-feed')
'use strict'
const http = require('node:http')
const fs = require('node:fs/promises')
const path = require('node:path')
const { execFile } = require('node:child_process')
const { promisify } = require('node:util')
const { randomBytes, timingSafeEqual, createHmac } = require('node:crypto')
const { pathToFileURL } = require('node:url')
const { buildAgentDashboardSnapshot, dashboardHtml, aggregateUsage, usageFor } = require('./agent-dashboard')
const { OutputRate } = require('./output-rate')
const rateTracker = new OutputRate()
const { PowerCost } = require('./power-cost')
let powerTracker
const { LeadChat } = require('./lead-chat')
const { ProjectRequests } = require('./project-requests')
const { teamFor, RecordedAgentRates } = require('./team-activity')
const agentRates = new RecordedAgentRates()
let resetCsrf
const { ProjectPreview, filesAt } = require('./project-preview')
const { readJson, readActiveSupervisorJobs, readActiveWorkerJobs, parseSandboxList, loadAgentActivity } = require('./dashboard-data')
const run = promisify(execFile)
const {renderProductPlan,productPlanText,productPlanPage}=require('./product-plan.cjs')
const root = process.env.SWARM_IDE_PROJECT_ROOT || '__DGX_LINUX_HOME__/work/code-agent-swarm'
const home = process.env.SWARM_DASHBOARD_HOME || '__DGX_LINUX_HOME__'
const resetRunner = new (require('./dashboard-reset').DashboardReset)({statusFile:`${home}/.local/state/swarm-ide/dashboard-reset-status.json`})
const leadChat = new LeadChat({home, requests:new ProjectRequests({home,root}), controllerRoot: process.env.OPENSHELL_CONTROLLER_ROOT || `${home}/openshell_controller`})
const debugControls = new (require('./debug-controls.cjs').DebugControls)({home,resume:project=>leadChat.requests.resume(project),telemetry:async()=>rateTracker.sample()})
let imageCache={projectId:null,at:0,latest:null}
let commitCache={projectId:null,at:0,items:[]}
let modelInfo = { name: null, sampledAt: 0 }, teamAssignments = []
async function model() {
 if(Date.now()-modelInfo.sampledAt>60000) {
  try {
   const configured=JSON.parse(await fs.readFile(process.env.SWARM_INFERENCE_CONFIG || path.join(home,'.config/swarm-ide/inference.json'),'utf8'))
   if(typeof configured.model!=='string'||typeof configured.endpoint!=='string')throw new Error('Invalid inference metadata')
   const endpoint=new URL(configured.endpoint)
   const hosted=!['localhost','__DGX_LOOPBACK__','[::1]'].includes(endpoint.hostname)
   // Never return credentials, request parameters, or arbitrary configuration fields.
   modelInfo={name:configured.model,provider:typeof configured.provider==='string'?configured.provider:null,hosted,sampledAt:Date.now()}
  }catch(error) {
   if(error.code!=='ENOENT'){modelInfo={name:null,hosted:true,sampledAt:Date.now(),state:'configuration-unavailable'}}
   else try {const r=await fetch('http://__DGX_LOOPBACK__:8000/v1/models',{signal:AbortSignal.timeout(2000)});const v=await r.json();modelInfo={name:v.data?.[0]?.id||null,hosted:false,sampledAt:Date.now()}}catch{modelInfo={name:null,hosted:false,sampledAt:Date.now()}}
  }
 }
 return modelInfo
}
const host = process.env.SWARM_DASHBOARD_HOST || '__DGX_HOST_BRIDGE__'
const port = Number(process.env.SWARM_DASHBOARD_PORT || 3101)
const tokenFile = process.env.SWARM_DASHBOARD_TOKEN_FILE || `${home}/.config/swarm-ide/dashboard-token`
const config = { coordinatorState: `${home}/.local/state/swarm-coordinator/state.json`, controllerLog: `${home}/openshell_controller/.runtime/dashboard.log`, workerJobs: `${home}/.nemoclaw-dashboard/worker-jobs`, supervisorJobs: `${home}/.nemoclaw-dashboard/supervisor-jobs` }
const names = Array.from({ length: Number(process.env.SWARM_SIZE || 96) }, (_, i) => `hermes-${String(i + 1).padStart(2, '0')}`)
const preview = new ProjectPreview({ serveOnly: true })
let token, telemetry, cachedSandboxes = [], runtimeAt = 0, usage = new Map(), sampled = new Map(), refreshing = null
function equal(a, b) { const x = Buffer.from(a || ''), y = Buffer.from(b || ''); return x.length === y.length && timingSafeEqual(x, y) }
function authorized(req) { const cookie = req.headers.cookie?.split(';').map(s => s.trim()).find(s => s.startsWith('swarm_dashboard='))?.slice('swarm_dashboard='.length); return equal(cookie, token) }
let telemetryEpoch = null, usageRefresh = null, latestTelemetryBase=null, latestTelemetryPacket=null, telemetrySequence=0, fastTelemetryBusy=false
async function snapshot(selected) {
  const ledger = await telemetry.readLedger(`${home}/.local/state/swarm-agent-activity/token-usage.json`)
  if (ledger.resetAt && ledger.resetAt !== telemetryEpoch) {
    telemetryEpoch = ledger.resetAt; usage.clear(); sampled.clear(); rateTracker.reset(telemetryEpoch)
    await Promise.all(names.map(async name => { usage.set(name, await telemetry.readAgentTokenState(name, { ledgerFile: `${home}/.local/state/swarm-agent-activity/token-usage.json`, refresh: false })); sampled.set(name, Date.now()) }))
  }
  const registry = await readJson(`${home}/.local/state/swarm-ide/projects.json`, {})
  const project = registry.projects?.find(p => p.id === registry.activeProjectId) || {}
  if (Date.now() - runtimeAt >= 15000) {
    try { const { stdout } = await run(`${home}/.local/bin/openshell`, ['sandbox', 'list', '--gateway', process.env.OPENSHELL_GATEWAY || 'nemoclaw'], { timeout: 12000, maxBuffer: 1024 * 1024 }); cachedSandboxes = parseSandboxList(stdout); runtimeAt = Date.now() } catch { cachedSandboxes = []; runtimeAt = Date.now() }
  }
  const activeModel=await model()
  rateTracker.configure({mode:activeModel.hosted?'api':'vllm',url:activeModel.hosted?(process.env.SWARM_API_METRICS_URL||'http://__DGX_CONTAINER_GATEWAY__:8003/metrics'):(process.env.SWARM_LOCAL_METRICS_URL||'http://__DGX_LOOPBACK__:8000/metrics')})
  const [state, activity, workerJobs, supervisorJobs, projectPreview, outputRate] = await Promise.all([
    readJson(config.coordinatorState, {}), loadAgentActivity(config, project), readActiveWorkerJobs(config.workerJobs), readActiveSupervisorJobs(config.supervisorJobs, { includeTerminalFailure: false }), preview.snapshot(project), currentOutputRate(),
  ])
  const refreshNames = names.filter(name => Date.now() - (sampled.get(name) || 0) >= ((activity.get(name)?.working || name === selected) ? 1000 : 60000))
  // Sampling the full fleet must not block snapshot/preview delivery.
  if (!usageRefresh && refreshNames.length) {
    usageRefresh = (async () => {
      for (let i = 0; i < refreshNames.length; i += 8) await Promise.all(refreshNames.slice(i, i + 8).map(async name => {
        try { usage.set(name, await telemetry.readAgentTokenState(name, { ledgerFile: `${home}/.local/state/swarm-agent-activity/token-usage.json`, refresh: true })); sampled.set(name, Date.now()) } catch { /* Preserve timestamped samples. */ }
      }))
    })().finally(() => { usageRefresh = null })
  }
  if (projectPreview.kind === 'web') projectPreview.url = `http://${host}:${port}${new URL(projectPreview.url).pathname}`
  const {organization,members}=await import(path.join(root,'scripts/team-organization.mjs'))
  const org=organization(project),roster=members(org)
  const activeNames=org?roster.map(m=>m.agent):names
  const value = buildAgentDashboardSnapshot({ agentNames: activeNames, sandboxes: cachedSandboxes, activity, state, workerJobs, supervisorJobs, usage, projectId: project.id || 'current' })
  value.organization = org
  const {taskBoards}=await import(path.join(root,'scripts/team-board.mjs'))
  value.taskBoards=taskBoards(state,project)
  value.stageStatus=(await import(path.join(root,"scripts/dashboard-stage-status.mjs"))).dashboardStageStatus(state,project)
  const chatStore=await readJson(`${home}/.nemoclaw-dashboard/inter-sandbox-chat.json`,{})
  if(commitCache.projectId!==project.id||Date.now()-commitCache.at>5000){
    let items=[]
    try{const {stdout}=await run('git',['-C',project.path,'log','-8','--format=%H|%ct|%s'],{timeout:2000,maxBuffer:16000});items=stdout.trim().split('\n').filter(Boolean).map(line=>{const [hash,at,...subject]=line.split('|');return {hash,at:new Date(Number(at)*1000).toISOString(),subject:subject.join('|')}})}catch{}
    commitCache={projectId:project.id,at:Date.now(),items}
  }
  if(imageCache.projectId!==project.id||Date.now()-imageCache.at>5000){
    const imageRoot=path.join(home,'.local/state/swarm-coordinator/generated-images')
    const ids=(await fs.readdir(imageRoot).catch(()=>[])).filter(id=>/^[0-9a-f-]{36}$/.test(id))
    const records=await Promise.all(ids.map(id=>readJson(path.join(imageRoot,id,'record.json'),null)))
    const recent=records.filter(r=>r?.projectId===project.id&&/^[0-9a-f-]{36}$/.test(r.imageId)).sort((a,b)=>Date.parse(b.createdAt)-Date.parse(a.createdAt)).slice(0,3)
    const images=recent.map(image=>({imageId:image.imageId,agent:image.agent,taskId:image.taskId,createdAt:image.createdAt,width:image.width,height:image.height,url:'/api/generated-image/'+image.imageId}));imageCache={projectId:project.id,at:Date.now(),latest:images[0]||null,images}
  }
  value.latestGeneratedImage=imageCache.latest;value.generatedImages=imageCache.images||[]
  if(!imageCache.videoAt||Date.now()-imageCache.videoAt>5000){
    const videoRoot=path.join(home,'.local/state/swarm-coordinator/generated-videos'),ids=(await fs.readdir(videoRoot).catch(()=>[])).filter(id=>/^[0-9a-f-]{36}$/.test(id));const records=await Promise.all(ids.map(id=>readJson(path.join(videoRoot,id,'record.json'),null)));const latest=records.filter(r=>r?.projectId===project.id&&r.status==='complete').sort((a,b)=>Date.parse(b.createdAt)-Date.parse(a.createdAt))[0];imageCache.latestVideo=latest?{videoId:latest.videoId,agent:latest.agent,taskId:latest.taskId,createdAt:latest.createdAt,url:'/api/generated-video/'+latest.videoId}:null;imageCache.videoAt=Date.now()
  }
  value.latestGeneratedVideo=imageCache.latestVideo||null
  const imageEvents=(state.events||[]).filter(e=>e.projectId===project.id&&e.type?.startsWith('image.'))
  const completed=new Set(imageEvents.filter(e=>e.type!=='image.requested').map(e=>e.requestId))
  value.imageGeneration={pending:imageEvents.filter(e=>e.type==='image.requested'&&!completed.has(e.requestId)&&Date.now()-Date.parse(e.at)<600000).length}
  value.teamFlow=teamFlow({state,messages:chatStore.rooms?.[project.room]?.messages||[],organization:org,projectId:project.id,commits:commitCache.items})
  value.standbyAgents = names.length-activeNames.length
  value.preview = projectPreview
  value.outputRate = outputRate
  value.powerCost = powerTracker?.result || null
  value.reset = resetRunner.status
  value.model = activeModel
  if(leadChat.pending.has(project.id)){
    const lead=value.agents.find(a=>a.identity==='A01')
    if(lead){lead.status='working';lead.currentWork='Responding to your message';value.status.working+=1}
  }
  try { teamAssignments = JSON.parse(await fs.readFile(path.join(root,'demo/travel-website/work-packets/initial.json'),'utf8')).assignments || [] } catch { teamAssignments = [] }
  for (const agent of value.agents) {
    const name = 'hermes-' + agent.identity.slice(1)
    const planned = project.id === 'travel-website-baseline' ? teamAssignments.find(a=>a.assignee===name) : null
    const paths = state.tasks?.[agent.task?.id]?.paths || planned?.paths || []
    agent.ownedPaths = paths
    const organizationalRole=roster.find(m=>m.agent===name)
    agent.team = organizationalRole?.name || teamFor(name, paths)
    if(organizationalRole){agent.teamId=organizationalRole.teamId||'leadership';agent.groupId=organizationalRole.groupId;agent.reportsTo=organizationalRole.reportsTo;agent.role=({'lead':'Product Manager','supervisor':'Supervisor','middle-manager':'Middle Manager','team-manager':'Team Manager','qa':'QA Engineer','developer':'Developer','staff-engineer':'Staff Engineer'})[organizationalRole.role]}
    agent.specialty = paths.join(', ')
  }
  value.telemetryEpoch=ledger.resetAt
  if(latestTelemetryPacket?.projectId===value.projectId && latestTelemetryPacket.epoch===ledger.resetAt) applyTelemetry(value,latestTelemetryPacket)
  latestTelemetryBase=value
  return value
}
const liveEvents=new LiveEvents({read:async()=>{
 const registry=await readJson(`${home}/.local/state/swarm-ide/projects.json`,{}),project=registry.projects?.find(p=>p.id===registry.activeProjectId)
 if(!project)return {projectId:null,teamFlow:[],taskBoards:[]}
 const [state,chat]=await Promise.all([readJson(config.coordinatorState,{}),readJson(`${home}/.nemoclaw-dashboard/inter-sandbox-chat.json`,{})])
 const {organization}=await import(path.join(root,'scripts/team-organization.mjs'))
 const {taskBoards}=await import(path.join(root,'scripts/team-board.mjs'))
 return {stageStatus:(await import(path.join(root,"scripts/dashboard-stage-status.mjs"))).dashboardStageStatus(state,project),projectId:project.id,teamFlow:teamFlow({state,messages:chat.rooms?.[project.room]?.messages||[],organization:organization(project),projectId:project.id,commits:commitCache.items}),taskBoards:taskBoards(state,project)}
}})
function applyTelemetry(value,packet){
 value.aggregateTokens=packet.aggregateTokens;value.outputRate=packet.outputRate;value.telemetrySequence=packet.sequence;value.telemetryEpoch=packet.epoch;
 const byId=new Map(packet.agents.map(a=>[a.identity,a]));for(const agent of value.agents){const update=byId.get(agent.identity);if(update){agent.tokens=update.tokens;agent.outputRate=update.outputRate}}
}
function currentOutputRate(){rateTracker.sample().catch(()=>{});return rateTracker.lastResult||{state:'warming',tokensPerSecond:null,history:[],mode:rateTracker.mode,sampledAt:null}}
const fastTelemetryTimer=setInterval(async()=>{
 if(fastTelemetryBusy||!liveEvents.clients.size||!latestTelemetryBase||!telemetry)return
 fastTelemetryBusy=true
 try{
  const ledger=await telemetry.readLedger(`${home}/.local/state/swarm-agent-activity/token-usage.json`)
  rateTracker.reset(ledger.resetAt)
  const agents=await Promise.all(latestTelemetryBase.agents.map(async a=>{const value=await telemetry.readAgentTokenState('hermes-'+a.identity.slice(1),{refresh:false,ledgerSnapshot:ledger});return {...a,tokens:usageFor(value,['working','working-on-debt'].includes(a.status))}}))
  agentRates.sample(agents,ledger.resetAt)
  const outputRate=currentOutputRate()
  latestTelemetryPacket={sequence:++telemetrySequence,epoch:ledger.resetAt,projectId:latestTelemetryBase.projectId,aggregateTokens:aggregateUsage(agents),outputRate,agents:agents.map(a=>({identity:a.identity,tokens:a.tokens,outputRate:a.outputRate}))}
  const data=JSON.stringify(latestTelemetryPacket)
  for(const response of liveEvents.clients)if(!response.write('event: telemetry\ndata: '+data+'\n\n')){liveEvents.clients.delete(response);response.end()}
 }catch(error){console.error('Fast telemetry:',error.message)}finally{fastTelemetryBusy=false}
},250)
fastTelemetryTimer.unref()
const liveWatchers=[]
for(const file of [config.coordinatorState,`${home}/.nemoclaw-dashboard/inter-sandbox-chat.json`,`${home}/.local/state/swarm-ide/projects.json`]){
 try{const watcher=require('node:fs').watch(path.dirname(file),(_,name)=>{if(!name||String(name)===path.basename(file))liveEvents.markDirty()});watcher.on('error',()=>liveEvents.markDirty());liveWatchers.push(watcher)}catch{}
}
function page(nonce, csrf = resetCsrf) {
  const bridge = `window.swarmDebugToken=${JSON.stringify(csrf)};const dashboardChatEnabled=true;let liveSource;function connectLive(){if(liveSource||document.hidden)return;liveSource=new EventSource('/api/live');liveSource.addEventListener('telemetry',e=>window.dispatchEvent(new MessageEvent('message',{data:{type:'telemetryUpdate',value:JSON.parse(e.data)}})));liveSource.addEventListener('live',e=>window.dispatchEvent(new MessageEvent('message',{data:{type:'liveUpdate',value:JSON.parse(e.data)}})))}connectLive();document.addEventListener('visibilitychange',()=>{if(document.hidden){liveSource?.close();liveSource=null}else connectLive()});async function pollChat(){try{const r=await fetch('/api/lead-chat');if(r.ok)window.dispatchEvent(new MessageEvent('message',{data:{type:'leadChat',value:await r.json()}}))}catch{}}async function sendChat(message,mode){try{const r=await fetch('/api/lead-chat',{method:'POST',headers:{'Content-Type':'application/json','X-Swarm-Chat':'${csrf}'},body:JSON.stringify({message,mode})});const value=await r.json().catch(()=>({error:r.status===403?'Refresh this dashboard tab and try again. Your message has not been sent.':'Message could not be sent ('+r.status+')'}));if(!r.ok)throw new Error(value.error||'Message could not be sent');window.dispatchEvent(new MessageEvent('message',{data:{type:'leadChat',value}}));window.dispatchEvent(new MessageEvent('message',{data:{type:'chatAccepted'}}))}catch(e){window.dispatchEvent(new MessageEvent('message',{data:{type:'chatError',message:e.message}}))}}setInterval(pollChat,1000);const previewPopout=new (${PreviewPopout.toString()})({url:'/preview-window',onChange:open=>window.dispatchEvent(new MessageEvent('message',{data:{type:'previewPopout',open}}))});const acquireVsCodeApi=()=>({postMessage:m=>{if(m.type==='popoutPreview'){previewPopout.open();return}if(m.type==='chatSend'){sendChat(m.message,m.mode);return}if(m.type==='chatRead'){pollChat();return}if(m.type==='feed'){pollFeed();return}if(m.type==='reset'){resetSwarm();return}if(m.type==='select')selectedAgent=m.identity?('hermes-'+m.identity.slice(1)):null;if(m.type==='ready'||m.type==='refresh'||m.type==='select')poll()}});const debugScript=document.createElement('script');debugScript.src='/debug-menu.js';debugScript.nonce=document.currentScript.nonce;document.head.append(debugScript);let selectedAgent=null,polling=false,feeding=false,previewPolling=false;async function pollPreview(){if(previewPolling||document.hidden)return;previewPolling=true;try{const r=await fetch('/api/preview');if(r.ok)window.dispatchEvent(new MessageEvent('message',{data:{type:'projectPreview',value:await r.json()}}))}finally{previewPolling=false}}setInterval(pollPreview,250);async function pollFeed(){if(!selectedAgent||feeding)return;feeding=true;try{const r=await fetch('/api/agent-feed?agent='+encodeURIComponent(selectedAgent));if(r.ok)window.dispatchEvent(new MessageEvent('message',{data:{type:'agentFeed',value:await r.json()}}))}finally{feeding=false}}async function resetSwarm(){try{const r=await fetch('/api/reset',{method:'POST',headers:{'Content-Type':'application/json','X-Swarm-Reset':'${csrf}'},body:JSON.stringify({confirmed:true,scope:'all-primary-workspace'})});if(!r.ok)throw new Error((await r.text())||'Reset request rejected ('+r.status+'). Refresh this tab and retry.');const value=await r.json();window.dispatchEvent(new MessageEvent('message',{data:{type:'resetStatus',value}}))}catch(e){document.getElementById('reset').disabled=false;const n=document.getElementById('reset-status');n.dataset.requestError=e.message;n.hidden=false;n.textContent=e.message}};async function poll(){if(polling||document.hidden)return;polling=true;try{const r=await fetch('/api/snapshot?agent='+encodeURIComponent(selectedAgent||''));if(!r.ok)throw new Error('Dashboard connection '+r.status);window.dispatchEvent(new MessageEvent('message',{data:{type:'snapshot',value:await r.json()}}))}catch(e){document.getElementById('model-name').textContent=e.message}finally{polling=false}}setInterval(poll,1000);document.addEventListener('visibilitychange',()=>{if(!document.hidden){pollPreview();poll();pollFeed();pollChat()}});`
  return dashboardHtml(nonce).replace('frame-src http://__DGX_LOOPBACK__:3102;', "frame-src 'self'; connect-src 'self';")
    .replace('const vscode=acquireVsCodeApi();', bridge + 'const vscode=acquireVsCodeApi();')
    .replace("/^http:\\/\\/__DGX_LOOPBACK_REGEX2__:3102\\/[a-f0-9]{48}\\/index\\.html$/.test(p.url||'')", "(()=>{try{const u=new URL(p.url);return u.origin===location.origin&&/^\\/[a-f0-9]{48}\\/index\\.html$/.test(u.pathname)}catch{return false}})()")
}
async function main() {
  const powerConfig = await readJson(`${home}/.config/swarm-ide/power-cost.json`, {})
  const stations = powerConfig.stations || [{id:'local'}]
  if (!Array.isArray(stations) || !stations.length || new Set(stations.map(s=>s.id)).size !== stations.length || new Set(stations.map(s=>s.sshHost||'local')).size !== stations.length) throw new Error('Power stations must be unique')
  const electricityRate = powerConfig.usdPerKwh ?? 0.18
  if (!Number.isFinite(electricityRate) || electricityRate < 0) throw new Error('Invalid electricity rate')
  const stationMultiplier = powerConfig.estimatedStationMultiplier ?? 2
  if (!Number.isFinite(stationMultiplier) || stationMultiplier < 1) throw new Error('Invalid station power multiplier')
  powerTracker = new PowerCost({file:`${home}/.local/state/swarm-ide/power-cost.json`, stations, rate:electricityRate, expectedStations:powerConfig.expectedStations ?? 2, estimatedStationMultiplier:stationMultiplier, epochProvider:async()=>(await readJson(`${home}/.local/state/swarm-agent-activity/token-usage.json`,{})).resetAt||null})
  powerTracker.start()
  token = (await fs.readFile(tokenFile, 'utf8')).trim()
  resetCsrf = createHmac('sha256', token).update('swarm-dashboard-write-v1').digest('hex').slice(0,48)
  if (token.length < 32) throw new Error('Dashboard token must contain at least 32 characters')
  telemetry = await import(pathToFileURL(path.join(root, 'scripts/agent-token-telemetry.mjs')).href)
  const server = http.createServer(async (req, res) => {
    try {
      const url = new URL(req.url, `http://${host}:${port}`)
      res.setHeader('Cache-Control', 'no-store'); res.setHeader('Referrer-Policy', 'no-referrer'); res.setHeader('X-Content-Type-Options', 'nosniff')
      if (!['GET', 'HEAD'].includes(req.method) && !(req.method === 'POST' && ['/api/reset','/api/lead-chat','/api/debug'].includes(url.pathname))) { res.writeHead(405); res.end(); return }
      if (preview.acceptsPath(url.pathname)) { await preview.serve(req, res); return }
      if (url.searchParams.has('tkn')) {
        // Saved authenticated links must also work when this demo disables login.
        if (process.env.SWARM_DASHBOARD_AUTH === 'disabled') { res.writeHead(303, { Location: '/' }); res.end(); return }
        if (!equal(url.searchParams.get('tkn'), token)) { res.writeHead(401); res.end('Invalid token'); return }
        res.writeHead(303, { Location: '/', 'Set-Cookie': `swarm_dashboard=${token}; HttpOnly; SameSite=Strict; Path=/` }); res.end(); return
      }
      if (process.env.SWARM_DASHBOARD_AUTH !== "disabled" && !authorized(req)) { res.writeHead(401, { 'Content-Type': 'text/plain' }); res.end('Open the dashboard using its authenticated link.'); return }
      if(url.pathname==='/preview-window'){sendPreviewWindow(req,res,{pollPath:'/api/preview'});return}
      if (['/api/product-plan','/product-plan','/product-plan.txt'].includes(url.pathname)) {
        const [registry,state]=await Promise.all([fs.readFile(`${home}/.local/state/swarm-ide/projects.json`,'utf8').then(JSON.parse),fs.readFile(config.coordinatorState,'utf8').then(JSON.parse)])
        const project=registry.projects?.find(p=>p.id===registry.activeProjectId)
        const {readDashboardProductPlan}=await import(path.join(root,'scripts/dashboard-product-plan.mjs'))
        const model=await readDashboardProductPlan(state,project),plain=url.pathname.endsWith('.txt'),api=url.pathname.startsWith('/api/')
        const content=api?JSON.stringify({projectId:model.projectId,runCreatedAt:model.runCreatedAt,revision:model.revision,sampledAt:new Date().toISOString(),html:renderProductPlan(model),text:productPlanText(model),counts:model.counts,taskCounts:model.taskCounts}):plain?productPlanText(model):productPlanPage(model,url.searchParams.get('theme')==='dark')
        res.setHeader('Content-Security-Policy',"default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'self'")
        res.writeHead(200,{'Content-Type':api?'application/json; charset=utf-8':plain?'text/plain; charset=utf-8':'text/html; charset=utf-8','Cache-Control':'no-store'});res.end(req.method==='HEAD'?undefined:content);return
      }
      if (['/api/project-files','/api/project-commits'].includes(url.pathname)) {
        const registry=await readJson(`${home}/.local/state/swarm-ide/projects.json`,{}),project=registry.projects?.find(p=>p.id===registry.activeProjectId)
        if(!project?.path){res.writeHead(404,{'Content-Type':'application/json'});res.end(JSON.stringify({error:'No active project.'}));return}
        let items=[],note=''
        if(url.pathname==='/api/project-files'){
          items=(await filesAt(project.path)).sort((a,b)=>a.path.localeCompare(b.path));note='Project files, excluding dependency and cache folders. Up to 2,500 files, eight directory levels.'
        }else{
          try{const {stdout}=await run('git',['-C',project.path,'log','-100','--format=%H|%ct|%s'],{timeout:3000,maxBuffer:128000});items=stdout.trim().split('\n').filter(Boolean).map(line=>{const [hash,at,...subject]=line.split('|');return {hash,at:new Date(Number(at)*1000).toISOString(),subject:subject.join('|')}});note='Latest 100 commits, newest first.'}
          catch{note='No commit history available for this project.'}
        }
        res.writeHead(200,{'Content-Type':'application/json'});res.end(JSON.stringify({projectId:project.id,items,note}));return
      }
      if(url.pathname==='/api/live'){liveEvents.connect(req,res);return}
      if(url.pathname.startsWith('/api/generated-video/')){
        const id=url.pathname.slice('/api/generated-video/'.length)
        if(!/^[0-9a-f-]{36}$/.test(id)){res.writeHead(404);res.end();return}
        const registry=await readJson(`${home}/.local/state/swarm-ide/projects.json`,{})
        try{const {readVideo}=await import(path.join(root,'mcp/generated-videos.mjs'));const {record,directory}=await readVideo(path.join(home,'.local/state/swarm-coordinator'),id,registry.activeProjectId);if(record.status!=='complete')throw Error('Pending');const bytes=await fs.readFile(path.join(directory,'video.mp4'));if(require('node:crypto').createHash('sha256').update(bytes).digest('hex')!==record.sha256)throw Error('Integrity');res.writeHead(200,{'Content-Type':'video/mp4','Content-Length':bytes.length});res.end(req.method==='HEAD'?undefined:bytes)}catch{res.writeHead(404);res.end()}
        return
      }
      if(url.pathname.startsWith('/api/generated-image/')){
        const id=url.pathname.slice('/api/generated-image/'.length)
        if(!/^[0-9a-f-]{36}$/.test(id)){res.writeHead(404);res.end();return}
        const registry=await readJson(`${home}/.local/state/swarm-ide/projects.json`,{})
        try{const {readGenerated}=await import(path.join(root,'mcp/generated-images.mjs'));const {bytes}=await readGenerated(path.join(home,'.local/state/swarm-coordinator'),id,registry.activeProjectId);res.writeHead(200,{'Content-Type':'image/png','Cache-Control':'private, max-age=60'});res.end(req.method==='HEAD'?undefined:bytes)}catch{res.writeHead(404);res.end()}
        return
      }
      if(url.pathname==='/api/readiness'&&req.method==='GET'){res.writeHead(200,{'Content-Type':'application/json','Cache-Control':'no-store'});res.end(JSON.stringify(await debugControls.readiness()));return}
      if(url.pathname==='/api/debug'){
        try {
          if(req.method==='POST'){
            if(req.headers.origin!==`http://${host}:${port}`||!equal(req.headers['x-swarm-debug'],resetCsrf)||req.headers['content-type']!=='application/json'){res.writeHead(403);res.end();return}
            let body='';for await(const chunk of req){body+=chunk;if(Buffer.byteLength(body)>2048){res.writeHead(413);res.end();return}}
            if(resetRunner.status.state==='running')throw Object.assign(Error('Wait for Reset to finish.'),{status:409});
            const value=await debugControls.action(JSON.parse(body));modelInfo.sampledAt=0;res.writeHead(200,{'Content-Type':'application/json'});res.end(JSON.stringify(value));return
          }
          res.writeHead(200,{'Content-Type':'application/json'});res.end(JSON.stringify(await debugControls.status()));return
        }catch(error){res.writeHead(error.status||400,{'Content-Type':'application/json'});res.end(JSON.stringify({error:error.message}));return}
      }
      if(url.pathname==='/debug-menu.js'){res.writeHead(200,{'Content-Type':'application/javascript'});res.end(await fs.readFile(path.join(__dirname,'debug-menu.js'),'utf8'));return}
      if (url.pathname === '/api/lead-chat') {
        const registry=await readJson(`${home}/.local/state/swarm-ide/projects.json`,{}),project=registry.projects?.find(p=>p.id===registry.activeProjectId)
        if(!project?.room){res.writeHead(400,{'Content-Type':'application/json'});res.end(JSON.stringify({error:'Select a project first.'}));return}
        if(req.method==='POST'){
          if(req.headers.origin!==`http://${host}:${port}`||!equal(req.headers['x-swarm-chat'],resetCsrf)||req.headers['content-type']!=='application/json'){res.writeHead(403);res.end();return}
          let body='';for await(const chunk of req){body+=chunk;if(Buffer.byteLength(body)>20000){res.writeHead(413);res.end();return}}
          try{if(resetRunner.status.state==='running')throw Object.assign(new Error('Wait for Reset to finish.'),{status:409});const request=JSON.parse(body);const value=await leadChat.send(project,request.message,request.mode||'ask');res.writeHead(202,{'Content-Type':'application/json'});res.end(JSON.stringify(value))}
          catch(error){res.writeHead(error.status||400,{'Content-Type':'application/json'});res.end(JSON.stringify({error:error.message}))}
        }else{const value=await leadChat.view(project);res.writeHead(200,{'Content-Type':'application/json'});res.end(JSON.stringify(value))}
        return
      }
      if (req.method === 'POST' && url.pathname === '/api/reset') {
        console.info('[dashboard reset request]',new Date().toISOString(),JSON.stringify({originMatches:req.headers.origin===`http://${host}:${port}`,tokenMatches:equal(req.headers['x-swarm-reset'],resetCsrf),json:req.headers['content-type']==='application/json'}))
        if (req.headers.origin !== `http://${host}:${port}` || !equal(req.headers['x-swarm-reset'], resetCsrf) || req.headers['content-type'] !== 'application/json') { res.writeHead(403); res.end(); return }
        let body = ''
        for await (const chunk of req) { body += chunk; if (body.length > 1024) { res.writeHead(413); res.end(); return } }
        try { if(debugControls.busy||(await readJson(`${home}/.local/state/swarm-ide/model-switch.json`,{})).state==='running')throw Error('Wait for the debug action to finish.');const status = resetRunner.start(JSON.parse(body)); res.writeHead(202, { 'Content-Type': 'application/json' }); res.end(JSON.stringify(status)) }
        catch (error) { res.writeHead(resetRunner.status.state === 'running' ? 409 : 400); res.end('Reset not started: ' + error.message) }
        return
      }
      if (url.pathname === '/api/preview') {
        const registry=await readJson(`${home}/.local/state/swarm-ide/projects.json`,{});const project=registry.projects?.find(p=>p.id===registry.activeProjectId);const value=await preview.snapshot(project);if(value.kind==='web')value.url=`http://${host}:${port}${new URL(value.url).pathname}`;res.writeHead(200,{'Content-Type':'application/json'});res.end(JSON.stringify(value));return
      }
      if (url.pathname === '/api/agent-feed') {
        const registry = await readJson(`${home}/.local/state/swarm-ide/projects.json`, {})
        const project = registry.projects?.find(p=>p.id===registry.activeProjectId)
        const feed = await readAgentLiveFeed({agent:url.searchParams.get('agent'),projectId:project?.id,room:project?.room,home})
        if(!feed){res.writeHead(400);res.end('Select a valid agent');return}
        res.writeHead(200,{'Content-Type':'application/json','Cache-Control':'no-store'});res.end(JSON.stringify(feed));return
      }
      if (url.pathname === '/api/snapshot') {
        const selected = /^hermes-(?:0[1-9]|[12]\d|30)$/.test(url.searchParams.get('agent') || '') ? url.searchParams.get('agent') : null
        refreshing ||= snapshot(selected).finally(() => { refreshing = null })
        const base = await refreshing
        const registry = await readJson(`${home}/.local/state/swarm-ide/projects.json`, {})
        const project = registry.projects?.find(p=>p.id===base.projectId)
        const value = {...base,agentFeed:await readAgentLiveFeed({agent:selected,projectId:base.projectId,room:project?.room,home})}
        res.writeHead(200, { 'Content-Type': 'application/json' }); res.end(JSON.stringify(value)); return
      }
      if (url.pathname !== '/') { res.writeHead(404); res.end(); return }
      res.writeHead(200, { 'Content-Type': 'text/html' }); res.end(page(randomBytes(18).toString('base64')))
    } catch (error) { console.error('Dashboard request failed:', error.message); if (!res.headersSent) res.writeHead(503); res.end('Dashboard temporarily unavailable') }
  })
  server.listen(port, host, () => console.log(`Swarm dashboard listening at http://${host}:${port}`))
  process.on('SIGTERM', () => { powerTracker.stop(); clearInterval(fastTelemetryTimer);liveEvents.close();for(const w of liveWatchers)w.close();preview.dispose(); server.closeAllConnections(); server.close(() => process.exit(0)) })
}
if (require.main === module) main().catch(error => { console.error(error.message); process.exit(1) })
module.exports = { page, equal }
