'use strict';
const fs=require('node:fs/promises'),path=require('node:path'),crypto=require('node:crypto');
function createMuseControl({root,authenticate,clock=()=>Date.now()/1000,alive=pid=>{try{process.kill(pid,0);return true;}catch{return false;}}}){
 const json=(res,code,obj)=>{res.writeHead(code,{'Content-Type':'application/json','Cache-Control':'no-store','X-Content-Type-Options':'nosniff'});res.end(JSON.stringify(obj));};
 async function readStatus(){
  const s=JSON.parse(await fs.readFile(path.join(root,'status.json'),'utf8'));
  const fresh=Number.isInteger(s.pid)&&s.pid>0&&alive(s.pid)&&clock()-s.updated_at<(s.phase==='restarting'?120:35);
  let requestPending=false;try{const r=JSON.parse(await fs.readFile(path.join(root,'manual-request.json'),'utf8'));requestPending=clock()-r.at<120;}catch{}
  const keys=['phase','reason','automatic','stall_seconds','startup_grace_seconds','cooldown_seconds','pending_requests','prompt_tokens','output_tokens','no_progress_seconds','updated_at','last_manual'];
  const view=Object.fromEntries(keys.filter(k=>Object.hasOwn(s,k)).map(k=>[k,s[k]]));view.last_restart=s.attempts?.at(-1)||null;
  return {...view,available:fresh,request_pending:requestPending,can_restart:fresh&&!requestPending&&!['held','startup','restarting'].includes(s.phase)};
 }
 async function handle(req,res,url,publicRoot){
  if(url.pathname==='/muse-controls.js'&&req.method==='GET'){res.writeHead(200,{'Content-Type':'text/javascript','Cache-Control':'no-store'});res.end(await fs.readFile(path.join(publicRoot,'muse-controls.js')));return true;}
  if(!['/api/muse/watchdog','/api/muse/restart'].includes(url.pathname))return false;
  if(url.pathname==='/api/muse/watchdog'&&req.method==='GET'){
   try{const [s,auth]=await Promise.all([readStatus(),authenticate(req)]);json(res,200,{...s,can_manage:auth});}catch{json(res,503,{available:false,error:'Muse watchdog is unavailable'});}return true;
  }
  if(url.pathname!=='/api/muse/restart'||req.method!=='POST'){json(res,405,{error:'Method not allowed'});return true;}
  if(!['http://'+req.headers.host,'https://'+req.headers.host].includes(req.headers.origin)||req.headers['x-swarm-action']!=='restart-muse'||!String(req.headers['content-type']).startsWith('application/json')){json(res,403,{error:'Same-origin Muse action required'});return true;}
  if(!await authenticate(req)){json(res,401,{error:'Sign in to restart Muse'});return true;}
  try{
   let raw='';for await(const chunk of req){raw+=chunk;if(Buffer.byteLength(raw)>256)throw Error('Request too large');}
   const body=JSON.parse(raw||'{}');if(!body||Array.isArray(body)||Object.keys(body).length)throw Error('Restart accepts no arguments');
   const s=await readStatus();if(!s.can_restart)throw Error(!s.available?'Watchdog is unavailable':s.request_pending?'A restart is already queued':'Muse is starting, restarting, or held by an operator');
   const request={id:crypto.randomUUID(),at:clock()};
   await fs.writeFile(path.join(root,'manual-request.json'),JSON.stringify(request)+'\n',{flag:'wx',mode:0o600});
   json(res,202,{ok:true,request_id:request.id,message:'Muse restart queued. Saved agent work is preserved.'});
  }catch(e){json(res,409,{error:e.code==='EEXIST'?'A restart is already queued':e.message});}return true;
 }
 return {handle,readStatus};
}
module.exports={createMuseControl,...createMuseControl({root:'__DGX_LINUX_HOME__/work/muse-watchdog-20261102',authenticate:req=>require('./private-routing.cjs').authenticate(req)})};
