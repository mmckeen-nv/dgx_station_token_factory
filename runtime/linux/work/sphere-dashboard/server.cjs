'use strict';
const http = require('node:http');
const fs = require('node:fs/promises');
const path = require('node:path');
const HOME = process.env.SWARM_HOME || '__DGX_LINUX_HOME__';
const SOURCE = process.env.SWARM_SOURCE || 'http://__DGX_CORE_HOST__:3101';
const PORT = Number(process.env.SPHERE_PORT || 3110);
const {tokenPricing,estimateTokenCost,estimateDaysToROI}=require('./token-cost.cjs');
const ROOT = path.join(__dirname, 'public');
const vmProxy=require('./vm-desktops.cjs');
const windowsPilot=require('./windows-pilot.cjs');
const privateRouting=require('./private-routing.cjs');
const activeFleet=require('./autonomous.cjs');
const engineMetrics=require('./engine-metrics.cjs');
const nativeUIs=require('./native-uis.cjs');
// Fleet cards and counters share one upstream read per sampling interval.
let currentDashboardSample, dashboardSampleAt=0, dashboardSamplePending;
let lastDashboardRead=-Infinity;
function dashboardSample(requested=true){
 if(requested)lastDashboardRead=performance.now();
 const age=performance.now()-dashboardSampleAt;
 if(currentDashboardSample && age<1500)return Promise.resolve(currentDashboardSample);
 if(!dashboardSamplePending){
  dashboardSamplePending=Promise.all([
   fetch(SOURCE+'/api/snapshot',{signal:AbortSignal.timeout(15000)}).then(response=>{
    if(!response.ok)throw Error('Telemetry returned '+response.status);
    return response.json();
   }),
   engineMetrics.snapshot().catch(()=>null)
  ]).then(([sample,engine])=>{
   currentDashboardSample={...sample,engineMetrics:engine};
   dashboardSampleAt=performance.now();
   return currentDashboardSample;
  }).finally(()=>{dashboardSamplePending=null;});
 }
 if(currentDashboardSample && age<4500){
  dashboardSamplePending.catch(()=>{});
  return Promise.resolve(currentDashboardSample);
 }
 return dashboardSamplePending;
}
// Only keep the sample warm while a client is using the live dashboard.
setInterval(()=>{
 if(performance.now()-lastDashboardRead<15000)dashboardSample(false).catch(()=>{});
},2300).unref();
let inventory = {at:0, items:[]}, pending;
function targetFor(url) {
 const native=/^\/native\/((?:hermes|opencode|openclaw)-(0[1-9]|10))(?=\/|$)/.exec(url);
 if(native)return {id:native[1],port:nativeUIs.target(native[1]).port,prefix:native[0],path:url.slice(native[0].length)||'/'};
 const match = /^\/sandbox\/(hermes-(\d{2}))(?=\/|$)/.exec(url);
 if (!match || +match[2]<1 || +match[2]>96) return null;
 return {id:match[1], port:18800+Number(match[2]), prefix:match[0], path:url.slice(match[0].length)||'/'};
}
function rewriteHtml(html, prefix) {
 if(prefix.startsWith('/native/opencode-'))return html.replace(/((?:src|href)=['"])\/(?!\/)/g,'$1'+prefix+'/').replace(/(<script data-worker="[^"]+" data-session="[^"]+" src="[^"]+__panel-session\.js"><\/script>)/,function prependSessionShim(tag){return tag+'<script src="'+prefix+'/__swarm_scope.js"></script>';});
 if(prefix.startsWith('/native/openclaw-'))return html.replace(/data-openclaw-control-ui-base-path="[^"]*"/,'data-openclaw-control-ui-base-path="'+prefix+'"').replace(/((?:src|href)=['"])\/(?!\/)/g,'$1'+prefix+'/');
 return html.replace(/((?:src|href)=['"])\/(?!\/)/g, '$1'+prefix+'/')
 .replace(/window\.__HERMES_BASE_PATH__\s*=\s*"[^"]*"/, 'window.__HERMES_BASE_PATH__='+JSON.stringify(prefix)).replace('/assets/index-DE8KfxAS.js"','/assets/index-DE8KfxAS.js?sphere-follow=1"').replace('<head>', '<head><script src="/native-activity.js"></script>');
}
async function getInventory() {
 if(Date.now()-inventory.at<15000)return inventory.items;
 if(pending)return pending;
 pending=(async()=>{
  const items=[];
  // Probe only already-forwarded native dashboards. Never start or restart a sandbox.
  const {execFile}=require('node:child_process');
  const {promisify}=require('node:util');
  const {stdout}=await promisify(execFile)('ss',['-lnt'],{timeout:2000});
  const ports=[...new Set([...stdout.matchAll(/:(188\d{2})\s/g)].map(m=>+m[1]))].filter(p=>p>18800&&p<=18896);
  for(let i=0;i<ports.length;i+=6)await Promise.all(ports.slice(i,i+6).map(async port=>{
   try {const r=await fetch('http://__DGX_LOOPBACK__:'+port+'/',{signal:AbortSignal.timeout(2000)});const html=await r.text();if(r.ok&&html.includes('__HERMES_BASE_PATH__')){const id='hermes-'+String(port-18800).padStart(2,'0');items.push({id,runtime:'Hermes',url:'/sandbox/'+id+'/',available:true});}}catch{}
  }));
  inventory={at:Date.now(),items:items.sort((a,b)=>a.id.localeCompare(b.id))};return inventory.items;
 })().finally(()=>pending=null);return pending;
}
function proxyNative(req,res,target) {
 const headers={...req.headers,host:'__DGX_LOOPBACK__:'+target.port,'accept-encoding':'identity'};
 // Origin belongs to the native app after this fixed, sandbox-specific proxy hop.
 if(headers.origin)headers.origin='http://__DGX_LOOPBACK__:'+target.port;
 const upstream=http.request({hostname:'__DGX_LOOPBACK__',port:target.port,path:target.path,method:req.method,headers},response=>{
  const h={...response.headers};delete h['content-length'];delete h['transfer-encoding'];
  if(h.location?.startsWith('/'))h.location=target.prefix+h.location;
  if(h['set-cookie'])h['set-cookie']=h['set-cookie'].map(c=>c.replace(/Path=\//i,'Path='+target.prefix+'/'));
  if(target.id.startsWith('opencode-')&&target.path.split('?')[0]==='/assets/index-BVEDUzgq.js'){
   delete h.etag;h['cache-control']='no-store';let body='';response.setEncoding('utf8');response.on('data',c=>body+=c);response.on('end',()=>{res.writeHead(response.statusCode,h);res.end(body.replace('get component(){return e.router??Qfe},root:','get component(){return e.router??Qfe},get base(){return window.__SWARM_NATIVE_BASE__||""},root:').replace('NJ=()=>location.hostname.includes("opencode.ai")?"http://localhost:4096":location.origin','NJ=()=>window.__SWARM_NATIVE_BASE__?location.origin+window.__SWARM_NATIVE_BASE__:location.hostname.includes("opencode.ai")?"http://localhost:4096":location.origin').replace('Xtt=()=>{const e=FJ();return e||NJ()}','Xtt=()=>{if(window.__SWARM_NATIVE_BASE__)return location.origin+window.__SWARM_NATIVE_BASE__;const e=FJ();return e||NJ()}').replace('new URL(a.path,e.baseUrl)','new URL(e.baseUrl.replace(/\\/$/,"")+a.path)').replace('new URL(n,e.url)','new URL(e.url.replace(/\\/$/,"")+n)').replace('console.error("[global-sdk] event stream failed",{url:e.http.url,fetch:i?"platform":"webview",error:F})','console.error("[global-sdk] event stream failed "+e.http.url+" "+String(F))').replaceAll('"/assets/','"'+target.prefix+'/assets/'));});
  }else if((h['content-type']||'').includes('text/html')){
   let body='';response.setEncoding('utf8');response.on('data',c=>body+=c);response.on('end',()=>{res.writeHead(response.statusCode,h);res.end(rewriteHtml(body,target.prefix));});
  }else{res.writeHead(response.statusCode,h);response.pipe(res);}
 });
 upstream.on('error',()=>{if(!res.headersSent)res.writeHead(502,{'Content-Type':'text/plain'});res.end('Native sandbox UI is unavailable. Return to the sphere and retry.');});
 req.pipe(upstream);res.on('close',()=>upstream.destroy());
}
function localRequest(req) {
 try {const host=new URL('http://'+req.headers.host).hostname;if(!['__DGX_LOOPBACK__','localhost','[::1]','__DGX_CORE_HOST__'].includes(host))return false;// Isolated output frames have an opaque origin. Permit only immutable published reads.
if(req.headers.origin==='null'&&['GET','HEAD'].includes(req.method)&&/^\/api\/(?:lab-view\/[a-f0-9]{64}\/[A-Za-z0-9%_./~+@() -]+|artifacts\/[a-f0-9]{64})$/.test(new URL(req.url,'http://localhost').pathname))return true;
return !req.headers.origin || new URL(req.headers.origin).host===req.headers.host;}catch{return false;}
}
function createServer() {
 const realtime=require('./realtime.cjs').createRealtime();
 const nativeStream=require('./native-stream.cjs').createNativeStream();
 const agentRestart=require('./agent-restart.cjs').createAgentRestart();
 const activeCost=require('./active-cost.cjs').createActiveCost(path.join(process.env.SWARM_ACTIVE_ROOT||'__DGX_LINUX_HOME__/work/autonomous-fleet-20261027','model-requests.jsonl'));
 const costs=require('./cost-period.cjs').createCostPeriod(path.join(__dirname,'cost-baseline.json'),activeCost);
 let resettingCosts=false;
 let liveRequest,liveResponse,liveRetry,closed=false;
 function connectTelemetry(){if(closed)return;liveRequest=http.get(SOURCE+'/api/live',response=>{liveResponse=response;response.resume();response.on('end',retry);response.on('error',retry);});liveRequest.on('error',retry);}
 function retry(){if(closed||liveRetry)return;liveRetry=setTimeout(()=>{liveRetry=null;connectTelemetry();},5000);liveRetry.unref();}
 const server=http.createServer(async(req,res)=>{
  try {
   if(!localRequest(req)){res.writeHead(403);res.end('Trusted dashboard origin required');return;}
   const url=new URL(req.url,'http://localhost');
   if(url.pathname.startsWith('/claw-terminal/')&&await require('./claw-terminal.cjs').handle(req,res,url))return;
   if(require('./grafana-proxy.cjs').handle(req,res,url))return;
   if(await require('./hermes-mission.cjs').handle(req,res,url,privateRouting.authenticate))return;
   if(await require("./factory-live.cjs").handle(req,res,url,privateRouting.authenticate))return;
   const fontAsset={'/fonts/NVIDIASans_Rg.woff2':['NVIDIASans_Rg.woff2','font/woff2'],'/fonts/NVIDIASans_Bd.woff2':['NVIDIASans_Bd.woff2','font/woff2'],'/fonts/NVIDIA_Sans_EULA.pdf':['NVIDIA_Sans_EULA.pdf','application/pdf']}[url.pathname];
   if(fontAsset&&(req.method==='GET'||req.method==='HEAD')){res.writeHead(200,{'Content-Type':fontAsset[1],'Cache-Control':'public, max-age=86400'});res.end(req.method==='HEAD'?undefined:await fs.readFile(path.join(ROOT,'fonts',fontAsset[0])));return;}
   if(require('./analysis_proxy.cjs').handle(req,res,url))return;
   if(await require('./work-control.cjs').handle(req,res,url))return;
   if(await require('./muse-control.cjs').handle(req,res,url,ROOT))return;
   if(await require('./telemetry-reset.cjs').handle(req,res,url,{authenticate:privateRouting.authenticate,readQuality:async()=>{const response=await fetch('http://__DGX_CORE_HOST__:3106/api/metrics',{signal:AbortSignal.timeout(5000)});if(!response.ok)throw Error('Escalation telemetry unavailable');return require('./quality.cjs').qualityView(await response.json());}}))return;
   if(await require('./evidence.cjs').handle(req,res,url,ROOT))return;
   if(await require('./switchyard-overview.cjs').handle(req,res,url,ROOT))return;
   if(await privateRouting.handle(req,res,url,ROOT))return;
   if(await windowsPilot.handle(req,res,url,ROOT))return;
   if(await vmProxy.handle(req,res,url,ROOT))return;
   if(url.pathname==='/api/quality'){
    const upstream=await fetch('http://__DGX_CORE_HOST__:3106/api/metrics',{signal:AbortSignal.timeout(5000)});
    if(!upstream.ok)throw Error('Quality metrics unavailable');
    const data=await require('./telemetry-reset.cjs').applyQuality(require('./quality.cjs').qualityView(await upstream.json()));
    res.writeHead(200,{'Content-Type':'application/json','Cache-Control':'no-store'});res.end(JSON.stringify(data));return;
   }
   const native=targetFor(req.url);
   // Scoped OpenClaw deep link reloads enter through its native signed-in chat URL.
   if(native?.id.startsWith('openclaw-') && req.method==='GET' && /^\/chat\/main\/[^/]+$/.test(new URL(native.path,'http://localhost').pathname)){
    res.writeHead(302,{Location:'/native-entry?id='+native.id,'Cache-Control':'no-store'});res.end();return;
   }
   if(native){if(native.id.startsWith('opencode-')&&native.path==='/__swarm_scope.js'){res.writeHead(200,{'Content-Type':'text/javascript','Cache-Control':'no-store'});res.end(await fs.readFile(path.join(ROOT,'native-scope.js')));return;}if(req.method==='GET'&&new URL(native.path,'http://localhost').pathname==='/assets/index-DE8KfxAS.js'){res.writeHead(200,{'Content-Type':'text/javascript','Cache-Control':'no-store'});res.end(await fs.readFile(path.join(__dirname,'native/index-DE8KfxAS.js')));return;}proxyNative(req,res,native);return;}
   if(url.pathname==='/api/agents/restart'&&(req.method==='GET'||req.method==='POST')){
    if(req.method==='POST'&&req.headers['x-swarm-action']!=='restart-agents'){res.writeHead(403);res.end();return;}
    const accepted=req.method==='POST'?agentRestart.start():true;
    res.writeHead(req.method==='POST'?(accepted?202:409):200,{'Content-Type':'application/json','Cache-Control':'no-store'});res.end(JSON.stringify(agentRestart.status()));return;
   }
   if(url.pathname==='/api/costs/reset'&&req.method==='POST'){
    if(resettingCosts){res.writeHead(409);res.end();return;}
    resettingCosts=true;
    try{const r=await fetch(SOURCE+'/api/snapshot',{signal:AbortSignal.timeout(15000)});if(!r.ok)throw Error('Cost telemetry unavailable');const s=await r.json();s.engineMetrics=await engineMetrics.snapshot().catch(()=>null);await costs.reset(s);res.writeHead(200,{'Content-Type':'application/json','Cache-Control':'no-store'});res.end(JSON.stringify(await costs.view(s)));}finally{resettingCosts=false;}
    return;
   }
   if(req.method!=='GET'){res.writeHead(405);res.end();return;}
   res.setHeader('Cache-Control','no-store');
   if(url.pathname==='/api/models'){
    const identify=async(port,expected)=>{try{
     const r=await fetch('http://__DGX_LOOPBACK__:'+port+'/v1/models',{signal:AbortSignal.timeout(2000)});
     if(!r.ok)throw Error();
     const rows=(await r.json()).data||[], model=rows.find(m=>m.id===expected)||(rows.length===1?rows[0]:null);
     return {available:!!model,id:model?.id||null};
    }catch{return {available:false,id:null};}};
    const [beam,flint]=await Promise.all([identify(8005,'reflection/Beam-1.0-501B-A23B-NVFP4'),identify(8007,'muse-glimmer-nvfp4')]);let routingEnabled=false;
    try{routingEnabled=JSON.parse(await fs.readFile('__DGX_LINUX_HOME__/work/flint-beam-routing-20261027/routing-config.json','utf8')).enabled===true;}catch{}
    res.setHeader('Content-Type','application/json');res.end(JSON.stringify({beam,flint,routingEnabled}));return;
   }
   if(url.pathname==='/api/metrics'){
    const s=await dashboardSample();
    res.setHeader('Content-Type','application/json');res.end(JSON.stringify({outputRate:s.engineMetrics||{state:'unavailable'},engineMetrics:s.engineMetrics,...await costs.view(s)}));return;
   }
   if(url.pathname==='/api/engine-metrics'){res.setHeader('Content-Type','application/json');res.end(JSON.stringify(await engineMetrics.snapshot()));return;}
   if(url.pathname==='/api/traffic-stream'){realtime.attach(req,res);return;}
   if(url.pathname==='/native-entry'){const id=url.searchParams.get('id');if(!nativeUIs.target(id)){res.writeHead(400);res.end('Unknown agent');return;}try{let location=await nativeUIs.entry(id);if(nativeUIs.target(id)){const nativeUrl=new URL(location);location='/native/'+id+nativeUrl.pathname+nativeUrl.search+nativeUrl.hash;}res.writeHead(302,{Location:location,'Cache-Control':'no-store'});res.end();}catch{nativeUIs.reconnecting(res);}return;}
   if(url.pathname==='/api/worker'){
    const id=url.searchParams.get('id');if(!activeFleet.validId(id)){res.writeHead(400);res.end();return;}
    res.setHeader('Content-Type','application/json');res.end(JSON.stringify(await activeFleet.worker(id)));return;
   }
   if(/^\/worker\/(hermes|opencode|openclaw)-(0[1-9]|10)\/$/.test(url.pathname)){
    res.setHeader('Content-Type','text/html');res.end(await fs.readFile(path.join(ROOT,'worker.html')));return;
   }
   if(url.pathname.startsWith('/airfoil/'))return await require('./airfoil.cjs').handle(req,res,url);
   if(url.pathname==='/api/fleet'){
    const [live,s]=await Promise.all([activeFleet.snapshot(),dashboardSample()]);
    if(live)await Promise.all(live.agents.map(async a=>{try{a.backgroundText=(await activeFleet.worker(a.id)).log.slice(-1600);}catch{a.backgroundText='';}}));const native=live?[]:await getInventory();const agents=new Map((s.agents||[]).map(a=>[a.internalName,a]));
    res.setHeader('Content-Type','application/json');res.end(JSON.stringify({sampledAt:Date.now(),model:s.model,fleetSource:live?'active-autonomous':'native-hermes',activeModelRequests:live?.active_model_requests,agents:live?[...live.agents,await require('./airfoil.cjs').worker()]:native.map(n=>({...agents.get(n.id),...n})),events:s.teamFlow||[],outputRate:s.engineMetrics||{state:'unavailable'},aggregateTokens:s.aggregateTokens,...await costs.view(s),pricing:tokenPricing,telemetryEpoch:s.telemetryEpoch,refreshedAt:s.refreshedAt}));return;
   }
   if(url.pathname==='/api/feed'){
    const agent=url.searchParams.get('agent');if(!/^hermes-\d{2}$/.test(agent||'')){res.writeHead(400);res.end();return;}
    const r=await fetch(SOURCE+'/api/agent-feed?agent='+encodeURIComponent(agent),{signal:AbortSignal.timeout(10000)});res.writeHead(r.status,{'Content-Type':'application/json'});res.end(await r.text());return;
   }
   const file={'/cluster-preview':'cluster-preview.html','/cluster-preview.css':'cluster-preview.css','/cluster-preview.js':'cluster-preview.js','/':'index.html','/silent.js':'silent.js','/activity.js':'activity.js','/quality.js':'quality.js','/traffic.js':'traffic.js','/slingshot.js':'slingshot.js','/native-activity.js':'native-activity.js'}[url.pathname];
   if(!file){res.writeHead(404);res.end();return;}
   res.setHeader('Content-Type',file.endsWith('.js')?'text/javascript':file.endsWith('.css')?'text/css':'text/html');res.end(await fs.readFile(path.join(ROOT,file)));
  }catch(e){res.writeHead(503,{'Content-Type':'application/json'});res.end(JSON.stringify({error:'Live fleet unavailable',detail:e.message}));}
 });
 server.on('upgrade',(req,socket,head)=>{
  if(windowsPilot.upgrade(req,socket,head,localRequest))return;
  if(vmProxy.upgrade(req,socket,head,localRequest))return;
  if(localRequest(req)&&req.url.startsWith('/claw-terminal/')&&require('./claw-terminal.cjs').upgrade(req,socket,head))return;
  const t=targetFor(req.url);if(!localRequest(req)||!t){socket.destroy();return;}
  if(nativeStream.upgrade(req,socket,head,t))return;
  const upstream=http.request({hostname:'__DGX_LOOPBACK__',port:t.port,path:t.path,headers:{...req.headers,host:'__DGX_LOOPBACK__:'+t.port,origin:'http://__DGX_LOOPBACK__:'+t.port}});
  upstream.on('upgrade',(res,peer,uphead)=>{
   socket.write('HTTP/1.1 101 Switching Protocols\r\n'+Object.entries(res.headers).map(([k,v])=>k+': '+v).join('\r\n')+'\r\n\r\n');
   if(uphead.length)socket.write(uphead);if(head.length)peer.write(head);socket.pipe(peer);peer.pipe(socket);
   socket.on('error',()=>peer.destroy());peer.on('error',()=>socket.destroy());socket.on('close',()=>peer.destroy());peer.on('close',()=>socket.destroy());
  });
  upstream.on('response',r=>{socket.end('HTTP/1.1 '+r.statusCode+' Rejected\r\nConnection: close\r\n\r\n');r.resume();});
  upstream.on('error',()=>socket.destroy());upstream.end();
 });server.on('listening',()=>{connectTelemetry();realtime.start();});server.on('close',()=>{closed=true;realtime.close();nativeStream.close();clearTimeout(liveRetry);liveResponse?.destroy();liveRequest?.destroy();});return server;
}
if(require.main===module){nativeUIs.start();require("./factory-live.cjs").start();createServer().listen(PORT,process.env.SPHERE_BIND||'__DGX_LOOPBACK__',()=>console.log('Sphere listening on private network and loopback:'+PORT));}
module.exports={targetFor,rewriteHtml,localRequest,createServer};
