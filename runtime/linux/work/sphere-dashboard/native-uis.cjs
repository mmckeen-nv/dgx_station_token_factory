'use strict';
const http=require('node:http'),fs=require('node:fs/promises'),path=require('node:path');
const ROOT=process.env.SWARM_ACTIVE_ROOT||'__DGX_LINUX_HOME__/work/autonomous-fleet-20261027';
const {promisify}=require('node:util'),execFile=promisify(require('node:child_process').execFile);
const STATE=path.join(__dirname,'native-ui-state');
const scope=require('./current-session.cjs');
function target(id){const m=/^(hermes|opencode|openclaw)-(0[1-9]|10)$/.exec(id||'');if(!m)return null;const runtime=m[1],i=+m[2],index=i+({hermes:0,opencode:10,openclaw:20}[runtime]);return {id,runtime,port:23100+index,upstream:runtime==='opencode'?42019+i:43200+index};}
async function auth(t){if(t.runtime!=='opencode')return {};const c=JSON.parse(await fs.readFile(path.join(ROOT,'workers',t.id,'state/opencode.json'),'utf8'));return {authorization:'Basic '+Buffer.from('opencode:'+c.provider.fleet.options.apiKey).toString('base64')};}
function allowed(req,t){try{const h=new URL('http://'+req.headers.host);return ['__DGX_LOOPBACK__','localhost'].includes(h.hostname)&&+h.port===t.port&&(!req.headers.origin||new URL(req.headers.origin).host===h.host);}catch{return false;}}
async function entry(id){const t=target(id);if(!t)throw Error('Unknown native worker');const base='http://__DGX_LOOPBACK__:'+t.port;
 if(t.runtime==='opencode'){
  const sid=await scope.current(id);if(!sid)throw Error('Waiting for the current OpenCode session');
  return base+'/'+Buffer.from('/workspace').toString('base64url')+'/session/'+sid;
 }
 if(t.runtime==='hermes'){
  const root='http://__DGX_LOOPBACK__:'+t.upstream,html=await(await fetch(root,{signal:AbortSignal.timeout(4000)})).text(),token=/__HERMES_SESSION_TOKEN__="([^"]+)"/.exec(html)?.[1];
  const r=await fetch(root+'/api/sessions?limit=10&offset=0&sort=recent',{headers:{'X-Hermes-Session-Token':token||''},signal:AbortSignal.timeout(4000)});if(!r.ok)throw Error('Native Hermes unavailable');const d=await r.json(),s=d.sessions?.[0];return base+(s?'/chat?resume='+encodeURIComponent(s.id):'/sessions');
 }
 const token=(await fs.readFile(path.join(STATE,id+'.token'),'utf8')).trim();
 const key=await scope.current(id);if(!key)throw Error('Waiting for the current OpenClaw session');
 return base+'/chat?session='+encodeURIComponent(key)+'#token='+encodeURIComponent(token);
}
function reconnecting(res){
 if(res.headersSent){res.destroy();return;}
 res.writeHead(503,{'Content-Type':'text/html; charset=utf-8','Cache-Control':'no-store','Retry-After':'5'});
 res.end('<!doctype html><html><head><meta charset="utf-8"><meta http-equiv="refresh" content="5"><title>Reconnecting agent UI</title><style>body{background:#101723;color:#c7d6e8;font:14px system-ui;padding:24px}a{color:#8bcfff}</style></head><body><p>Reconnecting to the current agent session…</p><p>This window retries automatically every five seconds.</p><a href="">Retry now</a></body></html>');
}
function start(){scope.startArchiving();const servers=[];for(const runtime of ['hermes','opencode','openclaw'])for(let i=1;i<=10;i++){
 const t=target(runtime+'-'+String(i).padStart(2,'0'));
 const server=http.createServer(async(req,res)=>{if(!allowed(req,t)){res.writeHead(403);res.end('Local native UI origin required');return;}
 try{
 const pathname=new URL(req.url,'http://localhost').pathname;
 if(req.method==='GET' && ['openclaw','opencode'].includes(t.runtime)){
  if(pathname==='/__current-session'){
   res.writeHead(200,{'Content-Type':'application/json','Cache-Control':'no-store'});res.end(JSON.stringify({session:await scope.current(t.id)}));return;
  }
  if(pathname==='/__panel-session.js'){
   res.writeHead(200,{'Content-Type':'text/javascript','Cache-Control':'no-store'});res.end(await fs.readFile(path.join(__dirname,'public/panel-session.js')));return;
  }
  if(t.runtime==='opencode' && ['/session','/api/session','/experimental/session'].includes(pathname)){
   const result=await scope.list(t,pathname,auth);
   res.writeHead(200,{'Content-Type':'application/json','Cache-Control':'no-store'});res.end(JSON.stringify(result));return;
  }
 }
 if(req.url==='/__swarm_silent.js'){res.writeHead(200,{'Content-Type':'text/javascript','Cache-Control':'no-store'});res.end(await fs.readFile(path.join(__dirname,'public/silent.js')));return;}const headers={...req.headers,'accept-encoding':'identity',...await auth(t),host:'__DGX_LOOPBACK__:'+t.upstream};if(headers.origin)headers.origin='http://__DGX_LOOPBACK__:'+t.upstream;
 const upstream=http.request({hostname:'__DGX_LOOPBACK__',port:t.upstream,path:req.url,method:req.method,headers},r=>{const responseHeaders={...r.headers};if(t.runtime==='openclaw'){delete responseHeaders['x-frame-options'];if(responseHeaders['content-security-policy'])responseHeaders['content-security-policy']=responseHeaders['content-security-policy'].replace(/frame-ancestors[^;]*/,"frame-ancestors 'self' http://__DGX_LOOPBACK__:3110 http://localhost:3110");}if((responseHeaders['content-type']||'').includes('text/html')){
 delete responseHeaders['content-length'];delete responseHeaders['etag'];responseHeaders['cache-control']='no-store';
 let html='';r.setEncoding('utf8');r.on('data',chunk=>html+=chunk);r.on('end',async()=>{
 try {
  let panel='';
  if(['opencode','openclaw'].includes(t.runtime)){
   const sid=await scope.current(t.id);
   if(!sid){reconnecting(res);return;}
   panel='<script data-worker="'+t.id+'" data-session="'+sid+'" src="/__panel-session.js"></script>';
  }
  res.writeHead(r.statusCode,responseHeaders);
  res.end(html.replace(/<head([^>]*)>/i,'<head$1>'+panel+'<script src="/__swarm_silent.js"></script>'));
 } catch {reconnecting(res);}
 });
 }else{res.writeHead(r.statusCode,responseHeaders);r.pipe(res);}});upstream.on('error',()=>{reconnecting(res);});req.pipe(upstream);res.on('close',()=>upstream.destroy());
 }catch{reconnecting(res);}});
 server.on('upgrade',async(req,socket,head)=>{if(!allowed(req,t)){socket.destroy();return;}try{
 const headers={...req.headers,...await auth(t),host:'__DGX_LOOPBACK__:'+t.upstream};if(headers.origin)headers.origin='http://__DGX_LOOPBACK__:'+t.upstream;
 const upstream=http.request({hostname:'__DGX_LOOPBACK__',port:t.upstream,path:req.url,headers});upstream.on('upgrade',(r,peer,extra)=>{socket.write('HTTP/1.1 101 Switching Protocols\r\n'+Object.entries(r.headers).map(([k,v])=>k+': '+v).join('\r\n')+'\r\n\r\n');if(extra.length)socket.write(extra);if(head.length)peer.write(head);peer.pipe(socket);socket.pipe(peer);peer.on('error',()=>socket.destroy());socket.on('error',()=>peer.destroy());socket.on('close',()=>peer.destroy());});upstream.on('response',r=>{socket.end('HTTP/1.1 '+r.statusCode+' Rejected\r\n\r\n');r.resume();});upstream.on('error',()=>socket.destroy());upstream.end();
 }catch{socket.destroy();}});server.listen(t.port,'__DGX_LOOPBACK__');servers.push(server);
 }return servers;}
module.exports={target,entry,start,allowed,reconnecting};
