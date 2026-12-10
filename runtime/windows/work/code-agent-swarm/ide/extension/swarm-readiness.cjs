'use strict'
const fs=require('node:fs/promises'),path=require('node:path'),{pathToFileURL}=require('node:url')
const SERVICES=['nemoclaw-openshell-control.service','nemoclaw-mcp-gateway-proxy.socket','swarm-broker-renew.timer','swarm-team-dispatch.service']
async function read(file,fallback){try{return JSON.parse(await fs.readFile(file,'utf8'))}catch(e){if(e.code==='ENOENT')return fallback;throw e}}
class SwarmReadiness {
 constructor({home,execute,fetcher=fetch,root=path.resolve(__dirname,'../..'),size=Number(process.env.SWARM_SIZE||96),probe,now=Date.now}) {
  Object.assign(this,{home,execute,fetcher,root,now});this.names=Array.from({length:Math.max(1,Math.min(96,size))},(_,i)=>`hermes-${String(i+1).padStart(2,'0')}`)
  this.probe=probe|| (async name=>{const m=await import(pathToFileURL(path.join(root,'scripts/swarm-reset.mjs')).href);await m.probeSandboxBroker(name,{openshell:path.join(home,'.local/bin/openshell'),run:m.runResetCommand,attempts:1})})
  this.brokers=null;this.checking=null;this.epoch=null
 }
 async workers(epoch){
  if(this.checking)return
  this.checking=(async()=>{const failed=[];let next=0;await Promise.all(Array.from({length:4},async()=>{while(next<this.names.length){const name=this.names[next++];try{await this.probe(name)}catch{failed.push(name)}}}));if(this.epoch===epoch)this.brokers={at:this.now(),failed}})().finally(()=>{this.checking=null})
 }
 async status(){
  try {
   const dir=path.join(this.home,'.local/state/swarm-ide')
   const [paused,registry,reset,sw,inference]=await Promise.all([read(path.join(dir,'paused.json'),null),read(path.join(dir,'projects.json'),{}),read(path.join(dir,'dashboard-reset-status.json'),{}),read(path.join(dir,'model-switch.json'),{}),read(path.join(this.home,'.config/swarm-ide/inference.json'),{})])
   const epoch=JSON.stringify([reset,sw,inference.model,registry.activeProjectId])
   if(this.epoch!==epoch){this.epoch=epoch;this.brokers=null}
   const result=(state,message,extra={})=>({state,message,canStart:false,paused:!!paused,checkedAt:new Date(this.now()).toISOString(),...extra})
   if(reset.state==='running')return result('resetting','Reset in progress. Waiting for worker recovery.')
   if(sw.state==='running')return result('starting','Inference is being switched. Work remains paused.')
   if(reset.state==='failed')return result('attention','Reset failed. Review the reset status before starting.')
   if(!registry.projects?.some(p=>p.id===registry.activeProjectId))return result('attention','Select or create a project before starting.')
   const [serviceChecks,model]=await Promise.all([
    Promise.all(SERVICES.map(async unit=>{try{const r=await this.execute('systemctl',['--user','is-active',unit],{timeout:3000});return r.stdout.trim()==='active'?null:unit}catch{return unit}})),
    (async()=>{try{const r=await this.fetcher('http://__DGX_LOOPBACK__:8000/v1/models',{signal:AbortSignal.timeout(2500)});return r.ok?(await r.json()).data?.[0]?.id:null}catch{return null}})()
   ])
   const unavailable=serviceChecks.filter(Boolean)
   if(unavailable.length){this.brokers=null;return result('attention','A required service is unavailable.',{unavailable})}
   if(!model||!inference.model||model!==inference.model)return result('attention','Inference is unavailable or does not match the configured model.')
   if(!this.brokers||this.now()-this.brokers.at>=60000){void this.workers(epoch);return result('checking','Checking authenticated worker tool access…')}
   const workers={ready:this.names.length-this.brokers.failed.length,total:this.names.length,checkedAt:new Date(this.brokers.at).toISOString(),unavailable:this.brokers.failed}
   if(workers.ready!==workers.total)return result('attention',`${workers.ready}/${workers.total} workers have working tool access.`,{workers})
   return result(paused?'ready':'running',paused?'Ready to start. Inference, dispatch and worker tools are available.':'Work is enabled. Inference, dispatch and worker tools are available.',{canStart:!!paused,workers})
  }catch{return {state:'attention',message:'Readiness could not be verified. Refresh to check again.',canStart:false,checkedAt:new Date(this.now()).toISOString()}}
 }
}
module.exports={SwarmReadiness,SERVICES}
