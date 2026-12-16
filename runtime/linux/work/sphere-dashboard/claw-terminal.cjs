'use strict';
// Native OpenClaw TUI attached to the existing Gateway session. No message,
// local agent, shell command string or externally listening terminal port.
const {spawn}=require('node:child_process');
const fs=require('node:fs/promises'),http=require('node:http'),path=require('node:path');
const scope=require('./current-session.cjs');
const active=new Map();
const prefix=/^\/claw-terminal\/(openclaw-0[1-7])\/(token|ws)?$/;
const loopback=req=>['127.0.0.1','::1','::ffff:127.0.0.1'].includes(req.socket.remoteAddress);
const sleep=ms=>new Promise(resolve=>setTimeout(resolve,ms));
// Killing the docker client does not shut down its in-container PTY.
// Tag each ttyd generation separately, including reconnects to the same agent.
const {randomUUID}=require('node:crypto');
const dispose=`
from pathlib import Path
import os,signal,sys
tag=('CONSTELLATION_TUI='+sys.argv[1]).encode()
for path in Path('/proc').glob('[0-9]*/environ'):
 try:
  if tag not in path.read_bytes().split(bytes(1)):continue
  if not os.readlink(path.parent/'fd/0').startswith('/dev/pts/'):continue
  os.kill(int(path.parent.name),signal.SIGTERM)
 except (ProcessLookupError,OSError):pass
`;
function release(container,tag){
 const child=spawn('docker',['exec',container,'python3','-c',dispose,tag],{stdio:'ignore',timeout:8000});
 child.on('error',()=>console.warn('Terminal cleanup unavailable'));
}
async function start(id,row){
 const container='swarm-autonomous-'+id+'-20261027',tag=randomUUID();
 const bin=path.join(__dirname,'native-ui-state','ttyd');
 const exe=await fs.access(bin,1).then(()=>bin,()=>'/usr/bin/ttyd');
 const folder=await fs.mkdtemp('/tmp/tf-claw-');
 row.socket=path.join(folder,'tty.sock');
 const child=row.child=spawn(exe,['-i',row.socket,'-W','-m','3','-t','fontSize=14','-t','disableLeaveAlert=true',
   'docker','exec','-it','--env','CONSTELLATION_TUI='+tag,'--workdir','/workspace',container,
   'env','HOME=/state/home','PATH=/tools/node-v24.22.1-linux-arm64/bin:/usr/bin:/bin',
   'OPENCLAW_CONFIG_PATH=/state/openclaw.json','OPENCLAW_STATE_DIR=/state/claw',
   '/tools/openclaw/node_modules/.bin/openclaw','tui','--session',row.session,'--history-limit','32'],
   {stdio:'ignore'});
 const cleanup=()=>{
  release(container,tag);
  if(active.get(id)===row)active.delete(id);
  fs.rm(folder,{recursive:true,force:true}).catch(()=>{});
 };
 child.once('exit',cleanup);child.once('error',cleanup);
 for(let i=0;i<60;i++){
  if(active.get(id)!==row)break;
  if(await fs.stat(row.socket).then(x=>x.isSocket(),()=>false))return;
  await sleep(50);
 }
 child.kill();throw Error('Session transport unavailable');
}
async function attach(id){
 const session=await scope.current(id);
 if(!/^agent:main:explicit:[0-9a-f-]{36}$/.test(session))throw Error('Between sessions');
 let row=active.get(id);
 if(row?.session!==session){
  row?.child?.kill();
  row={session,peers:new Set()};active.set(id,row);
  row.ready=start(id,row).catch(e=>{if(active.get(id)===row)active.delete(id);throw e});
 }
 row.used=Date.now();await row.ready;return row;
}
setInterval(()=>{
 for(const [id,row] of active){
  if(!row.peers.size && Date.now()-row.used>7000){row.child?.kill();continue;}
  scope.current(id).then(s=>{
   if(s!==row.session){for(const peer of row.peers)peer.destroy();row.child?.kill();}
  }).catch(()=>row.child?.kill());
 }
},4000).unref();
async function handle(req,res,url){
 const m=prefix.exec(url.pathname);if(!m)return false;
 if(!loopback(req)||req.method!=='GET'||m[2]==='ws'){res.writeHead(403).end();return true}
 try{
  const row=await attach(m[1]);
  const up=http.get({socketPath:row.socket,path:m[2]?'/token':'/'},reply=>{
   res.writeHead(reply.statusCode,{'Content-Type':reply.headers['content-type']||'text/html','Cache-Control':'no-store','X-Frame-Options':'SAMEORIGIN'});
   reply.pipe(res);
  });
  up.on('error',()=>{if(!res.headersSent)res.writeHead(503);res.end()});
 }catch{
  res.writeHead(503,{'Content-Type':'text/html','Cache-Control':'no-store','Refresh':'4'});
  res.end('<body style="background:#091622;color:#aac7d6;font:15px system-ui;padding:20px">Waiting for the next supervised OpenClaw session…</body>');
 }
 return true;
}
function upgrade(req,socket,head){
 const m=prefix.exec(req.url.split('?')[0]);if(!m)return false;
 if(!loopback(req)||m[2]!=='ws'||!req.headers.origin){socket.destroy();return true}
 attach(m[1]).then(row=>{
  if(socket.destroyed)return;
  const headers={connection:'Upgrade',upgrade:'websocket'};
  for(const k of ['sec-websocket-key','sec-websocket-version','sec-websocket-protocol'])if(req.headers[k])headers[k]=req.headers[k];
  const up=http.request({socketPath:row.socket,path:'/ws',headers});
  up.on('upgrade',(r,peer,extra)=>{
   if(socket.destroyed){peer.destroy();return}
   row.peers.add(socket);
   socket.on('close',()=>{row.peers.delete(socket);row.used=Date.now();peer.destroy()});
   peer.on('close',()=>socket.destroy());peer.on('error',()=>socket.destroy());
   socket.write('HTTP/1.1 101 Switching Protocols\r\n'+Object.entries(r.headers).map(([k,v])=>k+': '+v).join('\r\n')+'\r\n\r\n');
   if(extra.length)socket.write(extra);if(head.length)peer.write(head);
   socket.pipe(peer);peer.pipe(socket);
  });
  up.on('error',()=>socket.destroy());up.on('response',r=>{r.resume();socket.destroy()});up.end();
 }).catch(()=>socket.destroy());
 socket.on('error',()=>socket.destroy());
 return true;
}
module.exports={handle,upgrade};
