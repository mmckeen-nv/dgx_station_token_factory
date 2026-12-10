'use strict'
const fs=require('node:fs/promises'),path=require('node:path'),{promisify}=require('node:util'),{execFile}=require('node:child_process')
const {schema,validateParameters}=require('./model-parameters.cjs')
const FLAGS=new Set(['--nnodes','--node-rank','--cpu-offload-gb','--cpu-offload-params','--engram-config','--enable-auto-tool-choice','--tool-call-parser','--reasoning-parser','--model','--served-model-name','--tensor-parallel-size','--pipeline-parallel-size','--max-model-len','--max-num-seqs','--max-num-batched-tokens','--gpu-memory-utilization','--kv-cache-memory-bytes','--kv-cache-dtype','--dtype','--quantization','--enable-prefix-caching','--disable-log-requests','--enable-chunked-prefill'])
function launchParams(argv=[]){if(argv[0]==='-lc'&&typeof argv[1]==='string')argv=argv[1].split(/\s+/);const out={};for(let i=0;i<argv.length;i++){const [key,value]=String(argv[i]).split('=',2);if(!FLAGS.has(key))continue;out[key]=value??(argv[i+1]&&!String(argv[i+1]).startsWith('--')?String(argv[++i]):true)}return out}
async function json(file,fallback){try{return JSON.parse(await fs.readFile(file,'utf8'))}catch(e){if(e.code==='ENOENT')return fallback;throw e}}
class DebugControls{
 constructor({home,execute=promisify(execFile),resume,telemetry=async()=>null,fetcher=fetch,readiness,retryBlocked,diagnoseRecover}){this.retryBlocked=retryBlocked;this.diagnoseRecover=diagnoseRecover;Object.assign(this,{home,execute,resume,telemetry,fetcher});this.readinessMonitor=readiness||new (require('./swarm-readiness.cjs').SwarmReadiness)({home,execute,fetcher});this.busy=false;this.pauseFile=path.join(home,'.local/state/swarm-ide/paused.json')}
 async readiness(){const r=await this.readinessMonitor.status();return this.busy?{...r,state:'starting',message:'Applying a debug action…',canStart:false}:r}
 async liveAgents(){const {stdout}=await this.execute('systemctl',['--user','list-units','--state=active,activating,deactivating,reloading','--no-legend','--plain','swarm-worker-*','swarm-supervisor-*'],{timeout:5000,maxBuffer:128000});return new Set([...stdout.matchAll(/swarm-(?:worker|supervisor)-(hermes-\d+)-[^\s]+/g)].map(m=>m[1]))}
 async activity(){const {stdout}=await this.execute('systemctl',['--user','list-units','--state=active,activating,deactivating,reloading','--no-legend','--plain','swarm-worker-*','swarm-supervisor-*'],{timeout:5000,maxBuffer:128000});return [...new Set([...stdout.matchAll(/swarm-(?:worker|supervisor)-(hermes-\d+)-[^\s]+/g)].map(m=>m[0]))].length}
 async profiles(){const c=await json(path.join(this.home,'.config/swarm-ide/debug-models.json'),{profiles:[]});return c.profiles||[]}
 async status(){
 const [paused,registry,state,inference,profiles]=await Promise.all([json(this.pauseFile,null),json(path.join(this.home,'.local/state/swarm-ide/projects.json'),{}),json(path.join(this.home,'.local/state/swarm-coordinator/state.json'),{}),json(path.join(this.home,'.config/swarm-ide/inference.json'),{}),this.profiles()]);
 const project=registry.projects?.find(p=>p.id===registry.activeProjectId);let activeTurns=null,launch={},launchState='unavailable',servedModel=null;
 await Promise.all([this.activity().then(v=>activeTurns=v).catch(()=>{}),(async()=>{try{const {stdout}=await this.execute('docker',['ps','--format','{{.Names}}'],{timeout:3000});const containers=stdout.trim().split('\n').filter(n=>/^(deepseek|glm|vllm)[a-zA-Z0-9_.-]*$/.test(n));if(containers.length!==1)return;const r=await this.execute('docker',['inspect','--format','{{json .Config.Cmd}}',containers[0]],{timeout:3000,maxBuffer:64000});launch=launchParams(JSON.parse(r.stdout));launchState=Object.keys(launch).length?'observed':'unavailable'}catch{}})(),(async()=>{try{const r=await this.fetcher('http://__DGX_LOOPBACK__:8000/v1/models',{signal:AbortSignal.timeout(2000)});if(r.ok)servedModel=(await r.json()).data?.[0]?.id||null}catch{}})()]);
 const diagnosis=await json(path.join(this.home,'.local/state/swarm-ide/diagnose-recovery.json'),null);
 const counts={};for(const t of Object.values(state.tasks||{}))if(t.projectId===project?.id)counts[t.status]=(counts[t.status]||0)+1;
 return {sampledAt:new Date().toISOString(),paused:!!paused,pauseReason:paused?.reason||null,activeTurns,project:project?{id:project.id,name:project.name}:null,tasks:counts,blockedRecovery:state.operatorBlockedRecovery?.[project?.id]||null,diagnoseRecovery:diagnosis?.projectId===project?.id?diagnosis:null,parallel:{dependencyScheduling:!!project?.orchestration?.dependencyScheduling,automaticDispatch:!!project?.orchestration?.fastDispatch},inference:{configuredModel:inference.model||null,servedModel,context:inference.context||null,output:inference.output||null,launch,launchState},telemetry:await this.telemetry(),switchStatus:await json(path.join(this.home,'.local/state/swarm-ide/model-switch.json'),null),busy:this.busy||(await json(path.join(this.home,'.local/state/swarm-ide/model-switch.json'),{})).state==='running',parameterSchema:schema,models:profiles.map(p=>({id:p.id,label:p.label,model:p.model,parameters:p.parameters||{},enabled:!!p.switchScript,reason:p.switchScript?null:(p.reason||'No validated switch recipe installed'),current:p.model===inference.model}))}
 }
 async action(input){
 if((await json(path.join(this.home,'.local/state/swarm-ide/model-switch.json'),{})).state==='running')throw Object.assign(Error('Model switch in progress. Work must remain paused.'),{status:409});
 if(this.busy)throw Object.assign(Error('Another debug action is in progress.'),{status:409});this.busy=true;
 try{
 if(!['pause','resume','start','model','parameters','retry-blocked','diagnose-recover'].includes(input.action))throw Error('Unknown debug action.');
 if(input.action==='diagnose-recover'||input.action==='retry-blocked'){
 const recover=this.diagnoseRecover||this.retryBlocked||(await import(path.join(__dirname,'../../scripts/diagnose-recovery.mjs'))).diagnoseAndRecover
 const recovery=await recover({home:this.home,liveAgents:()=>this.liveAgents(),source:'manual',fetcher:this.fetcher})
 const counts=recovery.counts||{queued:recovery.queued?.length||0,held:recovery.skipped?.length||0}
 return {message:Object.entries(counts).map(([k,v])=>v+' '+k.replaceAll('-',' ')).join(' · ')+'. Queued actions still require execution and independent QA.',recovery}
 }

 if(input.action==='parameters'){
 const file=path.join(this.home,'.config/swarm-ide/debug-models.json');const config=await json(file,{profiles:[]});const p=config.profiles.find(p=>p.id===input.modelId);if(!p)throw Error('Unknown model profile.');p.parameters=validateParameters(input.parameters);p.parametersUpdatedAt=new Date().toISOString();const tmp=file+'.tmp';await fs.writeFile(tmp,JSON.stringify(config,null,2)+'\n',{mode:0o600});await fs.rename(tmp,file);return {message:'Parameters saved. Running inference is unchanged. Pause, drain, and apply this model to use them.'}}
 if(input.action==='pause'){await fs.mkdir(path.dirname(this.pauseFile),{recursive:true});const tmp=this.pauseFile+'.debug.tmp';await fs.writeFile(tmp,JSON.stringify({paused:true,reason:'Operator paused work from Debug; active turns may finish.',at:new Date().toISOString()}),{mode:0o600});await fs.rename(tmp,this.pauseFile);return {message:'New work paused. Active turns may finish; saved work and leases are preserved.'}}
 if(input.action==='resume'||input.action==='start'){const ready=await this.readinessMonitor.status();if(!ready.canStart)throw Object.assign(Error(ready.state==='running'?'Work is already running.':ready.message),{status:409});const sw=await json(path.join(this.home,'.local/state/swarm-ide/model-switch.json'),null);if(sw){const configured=await json(path.join(this.home,'.config/swarm-ide/inference.json'),{});try{const response=await this.fetcher('http://__DGX_LOOPBACK__:8000/v1/models',{signal:AbortSignal.timeout(3000)});if(!response.ok||(await response.json()).data?.[0]?.id!==configured.model)throw Error('Mismatch')}catch{throw Error('Inference is not healthy on the configured model. Work remains paused.')}}const r=await json(path.join(this.home,'.local/state/swarm-ide/projects.json'),{});const p=r.projects?.find(p=>p.id===r.activeProjectId);if(!p)throw Error('No active project to resume.');await this.resume(p);return {message:'Work resumed.'}}
 if(input.confirmed!==true)throw Error('Confirm the model change first.');
 if(!await json(this.pauseFile,null))throw Error('Pause Work first, then wait for active turns to finish.');
 if(await this.activity()!==0)throw Error('Active turns are still draining. The model was not changed.');
 const p=(await this.profiles()).find(p=>p.id===input.modelId);if(!p?.switchScript||!path.isAbsolute(p.switchScript))throw Error('This model has no validated switch recipe.');
 const current=await json(path.join(this.home,'.config/swarm-ide/inference.json'),{});
 const statusFile=path.join(this.home,'.local/state/swarm-ide/model-switch.json');await fs.writeFile(statusFile,JSON.stringify({state:'running',message:'Starting validated switch recipe',updatedAt:new Date().toISOString()}),{mode:0o600});
 // The trusted operator-owned recipe must perform health checks and rollback. Browser input never becomes a command.
 try{await this.execute('systemd-run',['--user','--unit=swarm-debug-model-switch','--collect',p.switchScript,p.id],{timeout:10000,maxBuffer:64000})}catch{await fs.writeFile(statusFile,JSON.stringify({state:'failed',message:'Could not launch switch recipe; inference unchanged.'}),{mode:0o600});throw Error('Model switch failed. Work remains paused; inspect the operator switch log before resuming.')}
 return {message:'Model switch started. Work remains paused; progress appears below.'}
 }finally{this.busy=false}
 }
}
module.exports={DebugControls,launchParams}
