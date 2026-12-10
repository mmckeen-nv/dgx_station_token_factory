'use strict';
const fs=require('node:fs/promises'),path=require('node:path'),crypto=require('node:crypto');
function createTelemetryReset(file){
 let state,pending=false;
 async function getState(){if(state)return state;try{const value=JSON.parse(await fs.readFile(file,'utf8'));if(typeof value.id!=='string'||!Number.isFinite(value.at)||!Number.isFinite(value.escalationBaseline))throw Error('Invalid telemetry baseline');state=value;}catch(e){if(e.code!=='ENOENT')throw e;state={id:'initial',at:0,escalationBaseline:0};}return state;}
 const publicState=s=>({id:s.id,at:s.at});
 async function reset(quality){
  if(pending)throw Error('Telemetry reset already in progress');pending=true;
  try{const previous=await getState();if(!Number.isFinite(quality.escalations))throw Error('Escalation telemetry unavailable');
   const next={id:crypto.randomUUID(),at:Math.max(Date.now(),previous.at+1),escalationBaseline:quality.escalations,snapshotAt:quality.updatedAt};
   const tmp=file+'.'+crypto.randomUUID()+'.tmp';await fs.writeFile(tmp,JSON.stringify(next,null,2)+'\n',{mode:0o600});await fs.rename(tmp,file);state=next;return publicState(next);
  }finally{pending=false;}
 }
 async function applyQuality(data){const s=await getState();return {...data,escalations:Number.isFinite(data.escalations)?Math.max(0,data.escalations-s.escalationBaseline):null,telemetryReset:publicState(s)};}
 const json=(res,code,obj)=>{res.writeHead(code,{'Content-Type':'application/json','Cache-Control':'no-store'});res.end(JSON.stringify(obj));};
 async function handle(req,res,url,{authenticate,readQuality}){
  if(!['/api/telemetry','/api/telemetry/reset'].includes(url.pathname))return false;
  if(url.pathname==='/api/telemetry'&&req.method==='GET'){json(res,200,{telemetryReset:publicState(await getState()),can_manage:await authenticate(req)});return true;}
  if(url.pathname!=='/api/telemetry/reset'||req.method!=='POST'){json(res,405,{error:'Method not allowed'});return true;}
  let sameOrigin=false;try{const origin=new URL(req.headers.origin);sameOrigin=['http:','https:'].includes(origin.protocol)&&origin.host===req.headers.host;}catch{}
  if(!sameOrigin||req.headers['x-swarm-action']!=='reset-telemetry'){json(res,403,{error:'Same-origin telemetry action required'});return true;}
  if(!await authenticate(req)){json(res,401,{error:'Sign in to manage telemetry'});return true;}
  try{json(res,200,{ok:true,telemetryReset:await reset(await readQuality())});}catch(e){json(res,409,{error:e.message});}return true;
 }
 return {getState,reset,applyQuality,handle};
}
module.exports={createTelemetryReset,...createTelemetryReset(path.join(__dirname,'telemetry-reset.json'))};
