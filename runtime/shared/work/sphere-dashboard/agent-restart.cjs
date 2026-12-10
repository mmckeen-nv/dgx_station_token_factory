'use strict';
const fs=require('node:fs'),path=require('node:path');
const {promisify}=require('node:util'),{execFile}=require('node:child_process');
function createAgentRestart(run=promisify(execFile),root=__dirname){
 const file=path.join(root,'agent-reset-state.json');let pending=null;
 const read=()=>{try{return JSON.parse(fs.readFileSync(file,'utf8'));}catch{return {status:'idle'};}};
 const save=s=>{fs.writeFileSync(file+'.tmp',JSON.stringify(s));fs.renameSync(file+'.tmp',file);};
 function start(){
  if(pending||read().status==='restarting')return false;
  const resuming=read().status==='failed'&&read().workClearingStarted===true;
  if(!resuming)save({status:'restarting',phase:'launching',startedAt:new Date().toISOString(),message:'Checking all 30 agents before reset'});
  pending=(async()=>{
   try{
    // Independent service survives a dashboard reload. Python owns durable progress.
    await run('systemd-run',['--user','--wait','--collect','--unit=swarm-reset-all-'+Date.now(),'--property=RuntimeMaxSec=1800','python3',path.join(root,'fresh-start.py'),'--execute',...(resuming?['--resume']:[])],{timeout:1860000,maxBuffer:1048576});
   }catch(error){
    const s=read();
    if(s.status==='restarting'&&s.phase==='launching')save({...s,status:'failed',message:'Could not launch the reset service. Check the user service manager.',errorCode:error.code||'launch-failed'});
    // Preserve the precise failure and phase written by the reset process.
   }finally{pending=null;}
  })();return true;
 }
 return {start,status:read,settled:()=>pending};
}
module.exports={createAgentRestart};
