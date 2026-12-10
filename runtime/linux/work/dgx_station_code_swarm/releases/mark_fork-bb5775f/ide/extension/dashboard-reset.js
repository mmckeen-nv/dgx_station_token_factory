'use strict'
const { spawn } = require('node:child_process')
const path = require('node:path')
const fs = require('node:fs')
const { agentDisplayName } = require('./agent-roles')
class DashboardReset {
 constructor({ root = process.env.SWARM_IDE_PROJECT_ROOT || '__DGX_LINUX_HOME__/work/code-agent-swarm', launch = spawn, statusFile = null } = {}) { this.root=root;this.launch=launch;this.statusFile=statusFile;this._status={state:'idle'} }
 get status() {
  if(this.statusFile){try{this._status=JSON.parse(fs.readFileSync(this.statusFile,'utf8'))}catch{}}
  if(this._status.state==='running'&&this._status.childPid&&this.child?.pid!==this._status.childPid){try{process.kill(this._status.childPid,0)}catch{this.status={...this._status,state:'failed',progress:'Reset interrupted; inspect recovery logs before retrying.'}}}
  return this._status
 }
 set status(value) {
  this._status=value
  if(this.statusFile){fs.mkdirSync(path.dirname(this.statusFile),{recursive:true,mode:0o700});const temp=this.statusFile+'.'+process.pid+'.tmp';fs.writeFileSync(temp,JSON.stringify(value),{mode:0o600});fs.renameSync(temp,this.statusFile)}
 }
 start({confirmed,scope}={}) {
  if(confirmed!==true||scope!=='all-primary-workspace')throw new Error('Clean reset requires explicit confirmation of all agents and the primary workspace.')
  if(this.status.state==='running')throw new Error('A reset is already running.')
  const startedAt=new Date().toISOString();this.status={state:'running',startedAt}
  try {
   const child=this.launch(process.execPath,[path.join(this.root,'scripts/swarm-reset.mjs'),'all','--clean-workspace','--confirm'],{stdio:['ignore','pipe','pipe'],env:process.env})
   this.child=child
   this.status={...this._status,...(child.pid?{childPid:child.pid}:{})}
   child.stdout.on('data',data=>{
    const text=data.toString().trim();console.log('[dashboard reset]',text)
    const phase=text.match(/(?:Stopped|Ready) \d+\/\d+ agents|Resetting token telemetry|Context cleared for \d+\/\d+ workers/);if(phase)this.status={...this._status,progress:phase[0]}
    const match=text.match(/(?:Stopping|Starting) (hermes-(\d{2}))/)
    if(match)this.status={...this._status,progress:(text.includes('Stopping')?'Stopping ':'Restarting ')+agentDisplayName(match[1])+' ('+Number(match[2])+'/30)'}
   })
   child.stderr.on('data',data=>console.error('[dashboard reset]',data.toString().trim()))
   let finished=false
   const finish=(state)=>{if(!finished){finished=true;this.status={state,startedAt,finishedAt:new Date().toISOString()};this.child=null}}
   child.once('error',error=>{console.error('Reset launch failed:',error.message);finish('failed')})
   child.once('close',code=>finish(code===0?'completed':'failed'))
  }catch(error){this.status={state:'failed',startedAt,finishedAt:new Date().toISOString()};throw error}
  return this.status
 }
}
module.exports={DashboardReset}
