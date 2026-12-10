'use strict'
const fs=require('node:fs/promises'),path=require('node:path')
const {randomUUID}=require('node:crypto')
const {execFile}=require('node:child_process'),{promisify}=require('node:util')
const run=promisify(execFile)
const error=(message,status=400)=>Object.assign(new Error(message),{status})
class ProjectRequests {
 constructor({home,root,execute=run,kickoff}={}){this.home=home;this.root=root;this.execute=execute;this.kickoff=kickoff||this.dispatchStart.bind(this)}
 async dispatchStart(project,message,key){
  const {pathToFileURL}=require('node:url')
  const core=await import(pathToFileURL(path.join(this.home,'openshell_controller/scripts/inter-sandbox-chat-core.mjs')).href)
  const posted=await core.postChatMessage({room:project.room,sender:'Demo visitor',origin:'operator',message,targetSandboxNames:['hermes-01'],idempotencyKey:key})
  if(!posted.ok)throw Error('Could not save the project start goal.')
  await require('./lead-chat').dispatch(path.join(this.home,'openshell_controller/scripts/inter-sandbox-chat-hermes-dispatch.mjs'),{room:project.room,sandboxName:'hermes-01',message:posted.message})
 }
 async recordStartHandoff(project,key){
  const dir=path.join(this.home,'.local/state/swarm-coordinator'),file=path.join(dir,'state.json'),lock=path.join(dir,'.lock')
  for(let i=0;;i++){try{await fs.mkdir(lock);break}catch(e){if(e.code!=='EEXIST'||i>=200)throw e;await new Promise(r=>setTimeout(r,25))}}
  try{const s=JSON.parse(await fs.readFile(file,'utf8')),r=s.projectRuns?.[project.id];if(r?.startHandoff?.key===key){r.startHandoff.deliveredAt=new Date().toISOString();const tmp=file+'.handoff-'+randomUUID();await fs.writeFile(tmp,JSON.stringify(s,null,2)+'\n',{mode:0o600});await fs.rename(tmp,file)}}finally{await fs.rmdir(lock)}
 }

 async prepare(mode,prompt){
  if(this.busy)throw error('Another project is being prepared.',409)
  this.busy=true
  try{return await this.prepareUnlocked(mode,prompt)}finally{this.busy=false}
 }
 async prepareUnlocked(mode,prompt){
  if(!['wayfarer','custom'].includes(mode))throw error('Choose a project request mode.')
  if(mode==='custom'&&(typeof prompt!=='string'||!prompt.trim()||prompt.length>4000))throw error('Describe your project in up to 4,000 characters.')
  const registryFile=path.join(this.home,'.local/state/swarm-ide/projects.json')
  const registry=JSON.parse(await fs.readFile(registryFile,'utf8'))
  let state={};try{state=JSON.parse(await fs.readFile(path.join(this.home,'.local/state/swarm-coordinator/state.json'),'utf8'))}catch(e){if(e.code!=='ENOENT')throw e}
  const busy=Object.values(state.tasks||{}).some(t=>!['done','cancelled'].includes(t.status))
  // Switching active roots with live leases strands workers. Keep the existing
  // project intact; an operator can finish or Reset before starting another.
  if(busy)throw error('Finish or reset the current workload before starting another project. You can still ask Allen questions.',409)
  const active=registry.projects.find(p=>p.id===registry.activeProjectId)
  if(active?.goalRatification)throw error('This protected project requires its authenticated goal controls.',409)
  const {defaultOrganization,members}=await import(path.join(__dirname,"../../scripts/team-organization.mjs"))
  const org=defaultOrganization(),orchestration={dispatcher:org.lead,reviewer:org.supervisor,organization:org,taskBoard:true,workerConcurrency:28,workerAgents:members(org).filter(m=>["developer","qa","staff-engineer"].includes(m.role)).map(m=>m.agent)}
  let project,message
  if(mode==='wayfarer'){
   const target=path.join(this.home,'work/swarm-projects/travel-website-baseline')
   await fs.mkdir(target,{recursive:true})
   if(await fs.realpath(target)!==target)throw error('Unsafe project directory.')
   if(!(await fs.readdir(target)).length)await this.execute(process.execPath,[path.join(this.root,'demo/travel-website/prepare-demo.mjs')],{timeout:30000,maxBuffer:262144})
   const prepared=JSON.parse(await fs.readFile(registryFile,'utf8'))
   project=prepared.projects.find(p=>p.id==='travel-website-baseline')
   if(!project||project.goalRatification||project.path!==target)throw error('Wayfarer project is not correctly registered.')
   project.orchestration={...project.orchestration,...orchestration}
   project.frontend={framework:"react",build:"vite",language:"javascript-jsx"}
   prepared.activeProjectId=project.id;await this.saveRegistry(registryFile,prepared)
   message='Start the Wayfarer Travel Demo. Execute docs/DEMO_GOAL.md in this project. Allen reads docs/PRODUCT_DEVELOPMENT_PLAN.txt, queries plan_dispatch_status and uses dispatch_plan_stories for the current stage only. Complete that stage and its website repairs before advancing. Do not invent packets or bypass the saved plan. Developers claim independent tasks; managers resolve blockers. The fresh workspace has requirements and React tooling only. Dispatch the saved bootstrap shell story immediately, before dependent modules are complete. Keep independent feature work parallel and integrate each delivery. Respect QA backlog limits; never create contract-test busywork to occupy agents. Team QA reviews once; Mackenzie triages escalations and reports to Allen. Keep the actual website preview integrated throughout development. '+(prompt?.trim()?'Additional project requirements: '+prompt.trim():'')
  }else{
   const id='custom-'+randomUUID().slice(0,8),target=path.join(this.home,'work/swarm-projects',id)
   await fs.mkdir(path.join(target,'docs'),{recursive:true})
   if(await fs.realpath(target)!==target)throw error('Unsafe custom project directory.')
   project={id,name:'Custom Project',path:target,rootName:'project-'+id,relativePath:'.',room:'swarm-project-'+id,createdAt:new Date().toISOString(),orchestration,workload:{id,goalId:id,kind:'custom',prompt:prompt.trim()}}
   await fs.writeFile(path.join(target,'docs/PROJECT_BRIEF.md'),'# Project brief\n\n'+prompt.trim()+'\n')
   await fs.writeFile(path.join(target,'docs/ARCHITECTURE.md'),'# Coordination requirements\n\nSee PROJECT_BRIEF.md for the requested product. Allen must choose a coherent architecture and concrete component contracts for this request, then delegate through middle managers and team managers with exact disjoint paths to all available developers and QA. Assign an integration owner early and keep saved web content visible in the preview when the product is a website. Do not impose travel-specific modules or interfaces on this custom project. Team QA owns one evidence-based review per task; Mackenzie monitors blockers and escalates to Allen. Neither coordinator implements deliverable code. Delegate architecture details as needed and communicate shared contracts before dependencies are built.\n')
   await fs.writeFile(path.join(target,'docs/ACCEPTANCE_CRITERIA.md'),'# Acceptance criteria\n\nImplement the operator brief in PROJECT_BRIEF.md with usable features and appropriate tests. Task instructions must specify concrete acceptance checks and owned paths. Workers submit evidence to their team QA; managers coordinate integration and corrections through the reporting chain. Website projects must render actual saved work and pass browser checks. No completion claims before review.\n')
   await this.execute('git',['init','--initial-branch=codex/'+id,target],{timeout:10000})
   registry.projects.push(project);registry.activeProjectId=id;await this.saveRegistry(registryFile,registry)
   message='Start this custom project from the operator brief: '+prompt.trim()+'. Read docs/PROJECT_BRIEF.md, docs/ARCHITECTURE.md and docs/ACCEPTANCE_CRITERIA.md. Allen must decompose work for middle managers; team managers dispatch independent work to every developer and QA. Team QA reviews once; Mackenzie reports escalations to Allen. Do not stop at a plan. Keep actual saved preview content integrated when applicable.'
  }
  return {project,message}
 }
 async saveRegistry(file,value){const tmp=file+'.dashboard-'+randomUUID()+'.tmp';await fs.writeFile(tmp,JSON.stringify(value,null,2)+'\n',{mode:0o600});await fs.rename(tmp,file)}
 async activateProjectRun(project,startMessage){
  const dir=path.join(this.home,'.local/state/swarm-coordinator'),file=path.join(dir,'state.json'),lock=path.join(dir,'.lock')
  await fs.mkdir(dir,{recursive:true})
  for(let attempt=0;;attempt++){try{await fs.mkdir(lock);break}catch(e){if(e.code!=='EEXIST'||attempt>=200)throw e;await new Promise(r=>setTimeout(r,25))}}
  try{
   const registry=JSON.parse(await fs.readFile(path.join(this.home,'.local/state/swarm-ide/projects.json'),'utf8'))
   const current=registry.projects.find(p=>p.id===project.id)
   if(!current||current.goalRatification||registry.activeProjectId!==project.id)throw error('Cannot start inactive or protected project.',409)
   let state={tasks:{},events:[]};try{state=JSON.parse(await fs.readFile(file,'utf8'))}catch(e){if(e.code!=='ENOENT')throw e}
   state.projectRuns||={}
   if(state.projectRuns[project.id]?.status==='running'&&!startMessage)return
   const at=new Date().toISOString()
   const previous=state.projectRuns[project.id]
   state.projectRuns[project.id]={...previous,status:'running',updatedAt:previous?.status==='running'?previous.updatedAt:at,startedBy:'dashboard-operator'}
   if(startMessage&&!previous?.startHandoff)state.projectRuns[project.id].startHandoff={key:'dashboard-start-'+project.id+'-'+at,message:startMessage}

   state.events||=[];if(previous?.status!=='running')state.events.push({type:'project.started',projectId:project.id,agent:'operator',at})
   const tmp=file+'.start-'+randomUUID()+'.tmp';await fs.writeFile(tmp,JSON.stringify(state,null,2)+'\n',{mode:0o600});await fs.rename(tmp,file)
  }finally{await fs.rmdir(lock)}
 }
 async resume(project){
  let startMessage
  const pause=path.join(this.home,'.local/state/swarm-ide/paused.json')
  if(project?.path&&!(await fs.readdir(project.path)).length){
   await fs.mkdir(path.dirname(pause),{recursive:true});await fs.writeFile(pause,JSON.stringify({paused:true,reason:'Preparing fresh run requirements',at:new Date().toISOString()}),{mode:0o600})
   if(project.id!=='travel-website-baseline')throw Error('The project workspace is empty. Restore its requirements before Start; work remains paused.')
   const prepared=await this.prepare('wayfarer','');project=prepared.project;startMessage=prepared.message
  }
  const optional=['swarm-chat-delivery-watchdog.timer','swarm-chat-access-reconciler.timer','swarm-react-preview.service']
  const units=['nemoclaw-openshell-control.service','nemoclaw-mcp-gateway-proxy.socket','swarm-broker-renew.timer']
  for(const unit of optional){
   const {stdout}=await this.execute('systemctl',['--user','show',unit,'--property=LoadState','--value'],{timeout:10000})
   if(stdout.trim()==='loaded')units.push(unit)
   else if(stdout.trim()!=='not-found')throw new Error('Optional service unavailable: '+unit+' ('+stdout.trim()+')')
  }
  await this.execute('systemctl',['--user','unmask',...units],{timeout:10000})
  await this.execute('systemctl',['--user','start',...units],{timeout:30000})
  await this.execute('systemctl',['--user','start','swarm-broker-renew.service'],{timeout:120000})
  if(project)await this.activateProjectRun(project,startMessage)
  await fs.rm(pause,{force:true})
  if(project){
   const state=JSON.parse(await fs.readFile(path.join(this.home,'.local/state/swarm-coordinator/state.json'),'utf8'))
   const handoff=state.projectRuns?.[project.id]?.startHandoff
   if(handoff&&!handoff.deliveredAt){
    try{await this.kickoff(project,handoff.message,handoff.key);await this.recordStartHandoff(project,handoff.key)}
    catch(error){await fs.writeFile(pause,JSON.stringify({paused:true,reason:'Start goal handoff failed; retry Start',at:new Date().toISOString()}),{mode:0o600});throw error}
   }
  }
  await fs.rm(pause,{force:true})
 }
}
module.exports={ProjectRequests}
