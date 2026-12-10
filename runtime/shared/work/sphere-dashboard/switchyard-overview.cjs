'use strict';
const fs=require('node:fs/promises'),path=require('node:path'),crypto=require('node:crypto');
const ROOT='__DGX_LINUX_HOME__/work/flint-beam-routing-20261027';
const keys=['flint','beam','glm','glm_flash','kimi','deepseek','nemotron'];
const buckets=new Map();let observedSince=Date.now()/1000,resetAt=0;const telemetry=require('./telemetry-reset.cjs');
const boot=crypto.randomUUID();let seq=0,offset=null,inode=null,partial='',events=[],reading=null,statusCache=null;
function clean(row){
 if(!row||!['incoming','route','escalation','decision'].includes(row.phase)||!Number.isFinite(row.at)||Math.abs(Date.now()/1000-row.at)>300)return null;
 if(!/^(?:hermes|opencode|openclaw|ubuntu|windows)-\d{2}$/.test(row.worker||''))return null;
 if(row.model&&!keys.includes(row.model)||row.source_model&&!keys.includes(row.source_model))return null;
 const cleanText=v=>typeof v==='string'?v.replace(/[^a-zA-Z0-9_.: /()=-]/g,'').slice(0,150):null;
 return {request_id:cleanText(row.request_id),seq:++seq,at:row.at,worker:row.worker,phase:row.phase,model:row.model||null,source_model:row.source_model||null,reason:cleanText(row.reason),source:cleanText(row.source)};
}
function record(target,e){
 const second=Math.floor(e.at),b=target.get(second)||{incoming:0,cloudRoutes:0,routesByModel:{}};
 if(e.phase==='incoming')b.incoming++;
 if(e.phase==='route'&&keys.includes(e.model)){
  b.routesByModel[e.model]=(b.routesByModel[e.model]||0)+1;
  if(!['flint','beam'].includes(e.model))b.cloudRoutes++;
 }
 target.set(second,b);
}
function summarize(target,current){
 const stats={incoming:0,cloudRoutes:0,routesByModel:Object.fromEntries(keys.map(k=>[k,0]))};
 for(const [second,b] of target){
  if(second<Math.floor(current)-299){target.delete(second);continue;}
  stats.incoming+=b.incoming;stats.cloudRoutes+=b.cloudRoutes;
  for(const key of keys)stats.routesByModel[key]+=b.routesByModel[key]||0;
 }
 return stats;
}
async function pump(){
 if(reading)return reading;
 reading=(async()=>{let h;try{h=await fs.open(path.join(ROOT,'overview-events.jsonl'),'r');const s=await h.stat();if(offset===null||inode!==s.ino||s.size<offset){offset=s.size;inode=s.ino;partial='';return;}
 const length=Math.min(1024*1024,s.size-offset);if(!length)return;const b=Buffer.alloc(length);const {bytesRead}=await h.read(b,0,length,offset);offset+=bytesRead;const lines=(partial+b.subarray(0,bytesRead).toString()).split('\n');partial=lines.pop();if(partial.length>16384)partial='';for(const line of lines){if(line.length>8192)continue;try{const e=clean(JSON.parse(line));if(e&&e.at*1000>=resetAt){events.push(e);record(buckets,e);}}catch{}}
 events=events.filter(e=>e.at>Date.now()/1000-300).slice(-2000);
 }catch(e){if(e.code!=='ENOENT')throw e;}finally{await h?.close();}})();try{await reading;}finally{reading=null;}
}
async function policy(){if(statusCache&&Date.now()-statusCache.at<3000)return statusCache;const read=async file=>{try{return JSON.parse(await fs.readFile(path.join(ROOT,file),'utf8'));}catch{return null;}};
 const [local,external]=await Promise.all([read('routing-config.json'),read('private-routing/config.json')]);
 statusCache={at:Date.now(),available:!!local&&!!external,enabled:local?.enabled===true,externalEnabled:external?.enabled===true,overflowEnabled:external?.overflow_enabled===true,difficultyEnabled:external?.enabled===true&&local?.difficulty_classifier_enabled===true,routingMode:external?.enabled===true?'difficulty':'muse-first-escalation',models:keys.slice(2).map(key=>({key,enabled:external?.enabled===true&&external?.models?.[key]?.enabled!==false}))};return statusCache;}
async function handle(req,res,url,publicRoot){
 const asset={'/architecture.js':'text/javascript','/architecture.css':'text/css','/switchyard-overview.js':'text/javascript','/switchyard-overview.css':'text/css','/model-catalog.js':'text/javascript'}[url.pathname];
 if(asset&&req.method==='GET'){res.writeHead(200,{'Content-Type':asset,'Cache-Control':'no-cache'});res.end(await fs.readFile(path.join(publicRoot,url.pathname.slice(1))));return true;}
 if(url.pathname!=='/api/switchyard-overview'||req.method!=='GET')return false;
 const reset=await telemetry.getState();if(reset.at>resetAt){resetAt=reset.at;buckets.clear();events=[];observedSince=Math.max(observedSince,reset.at/1000);}
 await pump();const p=await policy(),cursor=Number(url.searchParams.get('after')||seq);const current=Date.now()/1000;const stats=summarize(buckets,current);
 res.writeHead(200,{'Content-Type':'application/json','Cache-Control':'no-store'});res.end(JSON.stringify({boot,cursor:seq,streamReady:offset!==null,updatedAt:Date.now(),policy:p,events:events.filter(e=>e.seq>cursor).slice(-300),stats,telemetryReset:{id:reset.id,at:reset.at},observedSince,coverage:'Since dashboard observation began or telemetry reset, capped to the last 5 minutes'}));return true;
}
module.exports={handle,clean,record,summarize};
