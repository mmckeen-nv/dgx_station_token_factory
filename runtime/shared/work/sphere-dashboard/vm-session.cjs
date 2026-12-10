'use strict';
// Desktop-only server session: normal dashboard login, never sent to the browser.
const fs=require('node:fs/promises');
const base='http://__DGX_LOOPBACK__:3000';
let cookie='',expires=0,pending,blockedUntil=0;
async function password(){
 const text=await fs.readFile('__DGX_LINUX_HOME__/openshell_controller/.env.local','utf8');
 const line=text.split(/\r?\n/).find(x=>/^\s*(?:export\s+)?OPENSHELL_CONTROL_PASSWORD\s*=/.test(x));
 if(!line)throw Error('Desktop login is not configured');
 let value=line.slice(line.indexOf('=')+1).trim();
 if(value.startsWith('"')&&value.endsWith('"')){try{value=JSON.parse(value);}catch{value=value.slice(1,-1);}}
 else if(value.startsWith("'")&&value.endsWith("'"))value=value.slice(1,-1);
 if(!value)throw Error('Desktop login is not configured');return value;
}
async function session(){
 if(cookie&&Date.now()<expires)return cookie;
 if(pending)return pending;
 if(Date.now()<blockedUntil)throw Error('Desktop authentication temporarily unavailable');
 pending=(async()=>{
  const r=await fetch(base+'/api/auth/login',{method:'POST',headers:{'Content-Type':'application/json',Origin:base},body:JSON.stringify({password:await password()}),redirect:'manual',signal:AbortSignal.timeout(8000)});
  await r.arrayBuffer();
  const set=r.headers.getSetCookie().find(x=>x.startsWith('openshell_control_session='));
  if(!r.ok||!set)throw Error('Desktop authentication unavailable');
  cookie=set.split(';')[0];const max=Number(/max-age=(\d+)/i.exec(set)?.[1]||3600);
  expires=Date.now()+Math.max(1000,Math.min(max*1000-60000,3600000));return cookie;
 })().catch(()=>{cookie='';expires=0;blockedUntil=Date.now()+60000;throw Error('Desktop authentication unavailable');}).finally(()=>{pending=null;});
 return pending;
}
async function inventory(){
 let r=await fetch(base+'/api/vms',{headers:{Cookie:await session()},redirect:'manual',signal:AbortSignal.timeout(8000)});
 if(r.status===401){await r.arrayBuffer();cookie='';expires=0;r=await fetch(base+'/api/vms',{headers:{Cookie:await session()},redirect:'manual',signal:AbortSignal.timeout(8000)});}return r;
}
module.exports={session,inventory};
