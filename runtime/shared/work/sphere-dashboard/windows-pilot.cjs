'use strict';
const fs=require('node:fs/promises'),path=require('node:path'),net=require('node:net'),{WebSocketServer,WebSocket}=require('ws');
const wss=new WebSocketServer({noServer:true,clientTracking:false,perMessageDeflate:false,maxPayload:4*1024*1024});
async function handle(req,res,url,root){
 const names={'/windows/01/':'windows-pilot.html','/windows-pilot.js':'windows-pilot.js'};let file=names[url.pathname];if(/^\/windows\/0[1-6]\/$/.test(url.pathname))file='windows-pilot.html';if(url.pathname==='/api/windows-fleet'){const response=await fetch('http://__DGX_CORE_HOST__:41100/api/workers');res.writeHead(response.status,{'Content-Type':'application/json','Cache-Control':'no-store'});res.end(await response.text());return true;} const lease=url.pathname.match(/^\/api\/windows\/(0[1-6])\/control$/);if(lease){if(req.method!=='POST'||!['http://'+req.headers.host,'https://'+req.headers.host].includes(req.headers.origin)){res.writeHead(403);res.end();return true;}const dir='__DGX_LINUX_HOME__/work/windows-fleet-20261030/control';await fs.mkdir(dir,{recursive:true});await fs.writeFile(path.join(dir,'windows-'+lease[1]+'.json'),JSON.stringify({until:Date.now()/1000+20}));res.writeHead(200);res.end('{}');return true;}if(!file)return false;
 if(req.method!=='GET'){res.writeHead(405);res.end();return true;}
 res.writeHead(200,{'Content-Type':file.endsWith('.js')?'text/javascript':'text/html','Cache-Control':'no-store','Content-Security-Policy':"default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; connect-src 'self' ws: wss:; img-src 'self' data:; frame-ancestors 'self'",'X-Content-Type-Options':'nosniff'});res.end(await fs.readFile(path.join(root,file)));return true;
}
function upgrade(req,socket,head,localRequest){
 const match=req.url.match(/^\/api\/windows\/(0[1-6])\/desktop$/);if(!match)return false;
 if(!localRequest(req)||!req.headers.origin||!['http://'+req.headers.host,'https://'+req.headers.host].includes(req.headers.origin)){socket.end('HTTP/1.1 403 Forbidden\r\n\r\n');return true;}
 wss.handleUpgrade(req,socket,head,ws=>{
  const peer=net.connect({host:'__DGX_LOOPBACK__',port:15920+Number(match[1])});peer.on('data',data=>{if(ws.readyState!==WebSocket.OPEN||ws.bufferedAmount>8*1024*1024){peer.destroy();ws.close();return;}ws.send(data,{binary:true});});
  ws.on('message',data=>peer.write(data));peer.on('error',()=>ws.close());peer.on('close',()=>ws.close());ws.on('close',()=>peer.destroy());ws.on('error',()=>peer.destroy());
 });return true;
}
module.exports={handle,upgrade};
