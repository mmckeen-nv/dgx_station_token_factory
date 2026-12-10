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
async function authenticate(req,{fetcher=fetch,operatorSession=()=>require('./vm-session.cjs').session()}={}){
 const verify=async cookie=>{
  if(!cookie)return false;
  const response=await fetcher('http://__DGX_LOOPBACK__:3000/api/vms',{headers:{Cookie:cookie},redirect:'manual',signal:AbortSignal.timeout(5000)});
  await response.arrayBuffer();return response.status===200;
 };
 try{
  if(req.headers.cookie&&await verify(req.headers.cookie))return true;
  if(!isTunnelRequest(req))return false;
  return await verify(await operatorSession());
 }catch{return false;}
}

const MODEL_VIEW_FIELDS=['key','id','label','enabled','available','active','context_window','max_output_tokens','max_input_tokens','max_concurrency','supports_vision','validation_status','vision_validation_status','health_retry_seconds'];
function routingView(data){return {provider_policy:['escalation','overflow','provider-first'].includes(data.provider_policy)?data.provider_policy:null,provider_preset:data.provider_preset==='custom'?'custom':'default',config:{enabled:data.config?.enabled===true,overflow_enabled:data.config?.overflow_enabled===true,revision:Number(data.config?.revision)||0},switchyard_enabled:data.switchyard_enabled===true,models:(data.models||[]).map(model=>Object.fromEntries(MODEL_VIEW_FIELDS.filter(key=>Object.hasOwn(model,key)).map(key=>[key,model[key]])))};}
let viewCache,viewAt=0,viewPending;
async function readView(){if(viewCache&&Date.now()-viewAt<5000)return viewCache;if(viewPending)return viewPending;viewPending=run({action:'status'}).then(data=>{viewCache=routingView(data);viewAt=Date.now();return viewCache;}).finally(()=>viewPending=null);return viewPending;}

async function handle(req,res,url,root){
 if(url.pathname==='/api/routing-view'){
  if(req.method!=='GET'){res.writeHead(405);res.end();return true;}
  const [view,canManage]=await Promise.all([readView(),authenticate(req)]);json(res,200,{...view,can_manage:canManage});return true;
 }
 const assets={'/cloud-motion.js':['cloud-motion.js','text/javascript'],'/routing.js':['routing.js','text/javascript'],'/routing.css':['routing.css','text/css']};
 if(assets[url.pathname]){if(req.method!=='GET'){res.writeHead(405);res.end();return true;}const [name,type]=assets[url.pathname];res.writeHead(200,{'Content-Type':type,'Cache-Control':'no-store'});res.end(await fs.readFile(path.join(root,name)));return true;}
 if(url.pathname!=='/api/routing')return false;
 if(!await authenticate(req)){json(res,401,{error:'Sign in to the swarm on port 3000 to manage routing.'});return true;}
 if(req.method==='GET'){json(res,200,await run({action:'status'}));return true;}
 if(req.method!=='POST'){res.writeHead(405);res.end();return true;}
 // Cross-origin pages and simple form requests cannot operate routing controls.
 if(req.headers.origin!=='http://'+req.headers.host&&req.headers.origin!=='https://'+req.headers.host||req.headers['x-swarm-action']!=='routing'||!String(req.headers['content-type']).startsWith('application/json')){json(res,403,{error:'Same-origin routing action required'});return true;}
 if(pending){json(res,409,{error:'A routing operation is already running'});return true;}
 pending=true;
 try{
  let raw='';for await(const chunk of req){raw+=chunk;if(Buffer.byteLength(raw)>2048)throw Error('Request too large');}
  const body=JSON.parse(raw);if(!['test','enable','disable','rollback','save','catalog','model','capacity'].includes(body.action))throw Error('Unknown routing action');
  const result=await run({action:body.action,revision:body.revision,options:body.options});
  viewCache=undefined;viewAt=0;
  json(res,200,result.config?{...routingView(result),can_manage:true}:result);
 }catch(e){json(res,409,{error:e.message});}finally{pending=false;}
 return true;
}
module.exports={handle,run,routingView,authenticate,isTunnelRequest};
