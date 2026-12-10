'use strict';
const fs=require('node:fs/promises'),path=require('node:path');
const ROOT=process.env.SWARM_ACTIVE_ROOT||'__DGX_LINUX_HOME__/work/autonomous-fleet-20261027';
const validId=id=>/^(hermes|opencode|openclaw)-(0[1-9]|10)$/.test(id||'');
async function tail(file,limit=24000){const f=await fs.open(file,'r');try{const stat=await f.stat(),length=Math.min(stat.size,limit),buffer=Buffer.alloc(length);await f.read(buffer,0,length,stat.size-length);return buffer.toString('utf8');}finally{await f.close();}}
let cached,cacheAt=0,pending,requestOffset=0,remainder='',totals=new Map();
async function readUsage(){
 const file=path.join(ROOT,'model-requests.jsonl'),f=await fs.open(file,'r');
 try{const stat=await f.stat();if(stat.size<requestOffset){requestOffset=0;remainder='';totals.clear();}
 // Bound startup history; subsequent reads consume only appended completion records.
 if(!requestOffset&&stat.size>1024*1024){requestOffset=stat.size-1024*1024;remainder='';}
 const length=Math.min(stat.size-requestOffset,1024*1024);if(!length)return;
 const b=Buffer.alloc(length);await f.read(b,0,length,requestOffset);requestOffset+=length;
 const lines=(remainder+b.toString('utf8')).split('\n');remainder=lines.pop();
 for(const line of lines){let row;try{row=JSON.parse(line);}catch{continue;}if(!validId(row.worker)||!row.ok||!row.usage)continue;
 const t=totals.get(row.worker)||{output:0,reasoning:0};t.output+=Number(row.usage.completion_tokens||0);t.reasoning+=Number(row.usage.completion_tokens_details?.reasoning_tokens||0);totals.set(row.worker,t);}
 }finally{await f.close();}
}
async function snapshot(){if(Date.now()-cacheAt<1000)return cached;if(pending)return pending;
 pending=(async()=>{let status;try{status=JSON.parse(await fs.readFile(path.join(ROOT,'status.json'),'utf8'));}catch(e){if(e.code==='ENOENT')return null;throw e;}
 const paused=await fs.access(path.join(ROOT,'STOP')).then(()=>true,()=>false);
 if(paused){
  const roster=JSON.parse(await fs.readFile(path.join(ROOT,'roster.json'),'utf8')).workers;
  status={...status,paused:true,active_model_requests:0,workers:roster.map(w=>({...w,status:'paused',task:null,active_requests:0,requests:0,model_calls:0}))};
 }else if(!Array.isArray(status.workers)||!Number.isFinite(Date.parse(status.updated_at))||Date.now()-Date.parse(status.updated_at)>20000){
  // The controller may be sampling slow GPU metrics while its live view remains responsive.
  const response=await fetch(process.env.SWARM_ACTIVE_STATUS_URL||'http://__DGX_CORE_HOST__:3105/api/status',{signal:AbortSignal.timeout(4000)});
  if(!response.ok)throw Error('Active fleet status is stale');
  const live=await response.json();
  if(!Array.isArray(live.workers)||!Number.isFinite(Date.parse(live.updated_at))||Date.now()-Date.parse(live.updated_at)>20000)throw Error('Active fleet status is stale');
  status={...live,statusSource:'supervisor-live'};
 }
 await readUsage();cached={...status,agents:status.workers.filter(w=>validId(w.id)).map(w=>({...w,runtime:{hermes:'Hermes',opencode:'OpenCode',openclaw:'OpenClaw'}[w.runtime],viewKind:'native-runtime',available:true,url:'/native-entry?id='+encodeURIComponent(w.id),currentWork:w.title+' · '+(status.paused?'Paused':w.task||'Awaiting task'),counts:{request:w.model_calls||0,...(totals.get(w.id)||{output:0,reasoning:0})}}))};cacheAt=Date.now();return cached;})().finally(()=>pending=null);return pending;
}
function clean(text){return text.replace(/\x1b\[[0-9;]*[A-Za-z]/g,'').replace(/(Bearer\s+|api[_-]?key["'\s:=]+)[^\s"',}]+/gi,'$1[redacted]');}
const logCache=new Map();
async function worker(id){if(!validId(id))throw Error('Unknown worker');const s=await snapshot(),agent=s?.agents.find(a=>a.id===id);if(!agent)throw Error('Worker unavailable');
 let log=logCache.get(id);if(!log||Date.now()-log.at>2000){const dir=path.join(ROOT,'workers',id,'logs');const names=(await fs.readdir(dir)).filter(n=>/^job-\d+-turn-\d+\.log$/.test(n)).sort();const name=names.at(-1);let text=name?await tail(path.join(dir,name)):'';
 log={at:Date.now(),file:name||null,text:clean(text)};logCache.set(id,log);}
 return {agent,updatedAt:s.updated_at,log:log.text,logFile:log.file,activeModelRequests:s.active_model_requests};
}
module.exports={snapshot,worker,validId,clean};
