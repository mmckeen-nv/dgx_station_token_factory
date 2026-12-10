'use strict';
const fs=require('node:fs/promises'),path=require('node:path'),{spawn}=require('node:child_process');
const SCRIPT='__DGX_LINUX_HOME__/work/flint-beam-routing-20261027/private_routes.py';
let pending=false;
function run(data){return new Promise((resolve,reject)=>{const p=spawn('/usr/bin/python3',[SCRIPT],{stdio:['pipe','pipe','ignore']});let text='';const timer=setTimeout(()=>{p.kill();reject(Error('Endpoint operation timed out'));},110000);p.stdout.on('data',c=>{text+=c;if(text.length>131072)p.kill();});p.on('error',reject);p.on('close',()=>{clearTimeout(timer);try{const out=JSON.parse(text);if(!out.ok)reject(Error(out.error||'Operation rejected'));else resolve(out.result);}catch(e){reject(e);}});p.stdin.end(JSON.stringify(data));});}
function json(res,status,data){res.writeHead(status,{'Content-Type':'application/json','Cache-Control':'no-store','X-Content-Type-Options':'nosniff'});res.end(JSON.stringify(data));}
// The SSH tunnel is an authenticated local operator transport. Reuse the
// dashboard's normal server-side session only for literal loopback requests.
// Direct LAN clients must still supply their own valid dashboard cookie.
function isTunnelRequest(req){
 try{
  if(!['__DGX_LOOPBACK__','::1','::ffff:__DGX_LOOPBACK__'].includes(req.socket?.remoteAddress))return false;
  const host=new URL('http://'+req.headers.host);
  return ['localhost','__DGX_LOOPBACK__','[::1]'].includes(host.hostname)&&!host.username&&!host.password&&host.pathname==='/'&&!host.search&&!host.hash;
 }catch{return false;}
}
async function routingAccess(req,{fetcher=fetch,operatorSession,inventory=()=>require('./vm-session.cjs').inventory()}={}){
 const accepted=async response=>{
  await response.arrayBuffer();
  if(response.status===200)return true;
  if([401,403].includes(response.status))return false;
  throw Error('Routing sign-in service is temporarily unavailable.');
 };
 const verify=async cookie=>{
  if(!cookie)return false;
  const response=await fetcher('http://__DGX_LOOPBACK__:3000/api/vms',{headers:{Cookie:cookie},redirect:'manual',signal:AbortSignal.timeout(5000)});
  return accepted(response);
 };
 if(req.headers.cookie&&await verify(req.headers.cookie))return true;
 if(!isTunnelRequest(req))return false;
 // inventory renews an expired tunnel session before it checks the credential again.
 if(operatorSession)return verify(await operatorSession());
 return accepted(await inventory());
}
async function authenticate(req,dependencies){
 try{return await routingAccess(req,dependencies);}catch{return false;}
}

const MODEL_VIEW_FIELDS=['key','id','label','enabled','available','active','context_window','max_output_tokens','max_input_tokens','max_concurrency','supports_vision','validation_status','vision_validation_status','health_retry_seconds'];
function routingView(data){return {provider_policy:['escalation','overflow','provider-first'].includes(data.provider_policy)?data.provider_policy:null,provider_preset:data.provider_preset==='custom'?'custom':'default',config:{enabled:data.config?.enabled===true,overflow_enabled:data.config?.overflow_enabled===true,revision:Number(data.config?.revision)||0},switchyard_enabled:data.switchyard_enabled===true,models:(data.models||[]).map(model=>Object.fromEntries(MODEL_VIEW_FIELDS.filter(key=>Object.hasOwn(model,key)).map(key=>[key,model[key]])))};}
let viewCache,viewAt=0,viewPending;
async function readView(){if(viewCache&&Date.now()-viewAt<5000)return viewCache;if(viewPending)return viewPending;viewPending=run({action:'status'}).then(data=>{const view=routingView(data);if(!viewCache||view.config.revision>=viewCache.config.revision){viewCache=view;viewAt=Date.now();}return viewCache;}).finally(()=>viewPending=null);return viewPending;}

async function handle(req,res,url,root){
 if(url.pathname==='/api/routing-view'){
  if(req.method!=='GET'){res.writeHead(405);res.end();return true;}
  try{
   const [view,canManage]=await Promise.all([readView(),routingAccess(req)]);
   json(res,200,{...view,can_manage:canManage});
  }catch{json(res,503,{error:'Routing status is temporarily unavailable.'});}
  return true;
 }
 const assets={'/cloud-motion.js':['cloud-motion.js','text/javascript'],'/routing.js':['routing.js','text/javascript'],'/routing.css':['routing.css','text/css']};
 if(assets[url.pathname]){if(req.method!=='GET'){res.writeHead(405);res.end();return true;}const [name,type]=assets[url.pathname];res.writeHead(200,{'Content-Type':type,'Cache-Control':'no-store'});res.end(await fs.readFile(path.join(root,name)));return true;}
 if(url.pathname!=='/api/routing')return false;
 let allowed;
 try{allowed=await routingAccess(req);}catch{json(res,503,{error:'Routing sign-in service is temporarily unavailable.'});return true;}
 if(!allowed){json(res,401,{error:'Sign in to the swarm on port 3000 to manage routing.'});return true;}
 if(req.method==='GET'){json(res,200,await run({action:'status'}));return true;}
 if(req.method!=='POST'){res.writeHead(405);res.end();return true;}
 // Cross-origin pages and simple form requests cannot operate routing controls.
 if(req.headers.origin!=='http://'+req.headers.host&&req.headers.origin!=='https://'+req.headers.host||req.headers['x-swarm-action']!=='routing'||!String(req.headers['content-type']).startsWith('application/json')){json(res,403,{error:'Same-origin routing action required'});return true;}
 let exclusive=false;
 try{
  let raw='';for await(const chunk of req){raw+=chunk;if(Buffer.byteLength(raw)>2048)throw Error('Request too large');}
  const body=JSON.parse(raw);if(!['test','enable','disable','rollback','save','catalog','model','capacity'].includes(body.action))throw Error('Unknown routing action');
  // The policy writer holds the file lock. A slow endpoint test can run
  // alongside an absolute enable/disable request without blocking the switch.
  exclusive=!['enable','disable'].includes(body.action);
  if(exclusive&&pending){exclusive=false;json(res,409,{error:'A routing operation is already running'});return true;}
  if(exclusive)pending=true;
  const result=await run({action:body.action,revision:body.revision,options:body.options});
  if(result.config){
   const view=routingView(result);
   if(!viewCache||view.config.revision>=viewCache.config.revision){viewCache=view;viewAt=Date.now();}
  }else{viewAt=0;}
  json(res,200,result.config?{...routingView(result),can_manage:true}:result);
 }catch(e){json(res,409,{error:e.message});}finally{if(exclusive)pending=false;}
 return true;
}
module.exports={handle,run,routingView,authenticate,isTunnelRequest};
