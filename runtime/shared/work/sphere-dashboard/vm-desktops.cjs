'use strict';
const http=require('node:http'),fs=require('node:fs/promises'),path=require('node:path');
const isInventory=p=>p==='/api/vms';
const isSocket=p=>/^\/api\/vms\/0[1-6]\/desktop$/.test(p);
function headers(req,cookie){return {...req.headers,cookie,host:'__DGX_CORE_HOST__:3000',origin:'http://__DGX_CORE_HOST__:3000'};}
const visualizer=require('./vm-visualizer.cjs'),desktopSession=require('./vm-session.cjs');
async function handle(req,res,url,root){
 if(await visualizer.handle(req,res,url,root))return true;
 if(url.pathname==='/api/vm-workloads'){
  const auth=await desktopSession.inventory();
  if(!auth.ok){res.writeHead(auth.status);res.end('{}');return true;}
  const workers=[];for(let i=1;i<=6;i++){const id=String(i).padStart(2,'0');try{const d=JSON.parse(await fs.readFile('__DGX_LINUX_HOME__/work/vm-workloads-20261028/vm-status-v2/'+id+'.json','utf8').catch(()=>fs.readFile('__DGX_LINUX_HOME__/work/vm-workloads-20261028/vm-status/'+id+'.json','utf8')));d.fresh=Date.now()/1000-d.heartbeat_at<45;workers.push(d);}catch{}}
  res.writeHead(200,{'Content-Type':'application/json','Cache-Control':'no-store'});res.end(JSON.stringify({workers}));return true;
 }
 if(isInventory(url.pathname)){
  if(req.method!=='GET'){res.writeHead(405);res.end();return true;}
  const cookie=await desktopSession.session();
  const upstream=http.request({hostname:'__DGX_LOOPBACK__',port:3000,path:'/api/vms',headers:headers(req,cookie)},r=>{res.writeHead(r.statusCode,{'Content-Type':'application/json','Cache-Control':'no-store'});r.pipe(res);});
  upstream.on('error',()=>{res.writeHead(503);res.end('{"error":"Desktop broker unavailable"}');});upstream.end();return true;
 }
 let file;
 if(/^\/vm\/0[1-6]\/$/.test(url.pathname))file=path.join(root,'vm-desktop.html');
 else if(url.pathname==='/vm-desktop.js')file=path.join(root,'vm-desktop.js');
 else if(url.pathname.startsWith('/vendor/novnc/')){const relative=url.pathname.slice('/vendor/novnc/'.length);if(!/^[a-zA-Z0-9_./-]+$/.test(relative)||relative.split('/').includes('..')){res.writeHead(404);res.end();return true;}file=path.join(root,'vendor/novnc',relative);}
 else return false;
 try{const data=await fs.readFile(file);res.writeHead(200,{'Content-Type':file.endsWith('.html')?'text/html':file.endsWith('.js')?'text/javascript':'text/plain','Cache-Control':'no-store','X-Content-Type-Options':'nosniff','Content-Security-Policy':"frame-ancestors 'self'",'Referrer-Policy':'same-origin'});res.end(data);}catch{res.writeHead(404);res.end();}return true;
}
function upgrade(req,socket,head,localRequest){
 const url=new URL(req.url,'http://localhost');if(visualizer.upgrade(req,socket,head,localRequest))return true;if(!isSocket(url.pathname))return false;
 // Reject an absent/foreign Origin before the fixed same-origin backend proxy hop.
 if(!localRequest(req)||!req.headers.origin||!['http://'+req.headers.host,'https://'+req.headers.host].includes(req.headers.origin)){socket.end('HTTP/1.1 403 Forbidden\r\nConnection: close\r\n\r\n');return true;}
 desktopSession.session().then(cookie=>{
 if(socket.destroyed)return;
 const upstream=http.request({hostname:'__DGX_LOOPBACK__',port:3000,path:url.pathname+url.search,headers:headers(req,cookie)});
 upstream.on('upgrade',(res,peer,uphead)=>{socket.write('HTTP/1.1 101 Switching Protocols\r\n'+Object.entries(res.headers).map(([k,v])=>k+': '+v).join('\r\n')+'\r\n\r\n');if(uphead.length)socket.write(uphead);if(head.length)peer.write(head);socket.pipe(peer);peer.pipe(socket);socket.on('error',()=>peer.destroy());peer.on('error',()=>socket.destroy());socket.on('close',()=>peer.destroy());peer.on('close',()=>socket.destroy());});
 upstream.on('response',r=>{socket.end('HTTP/1.1 '+r.statusCode+' Rejected\r\nConnection: close\r\n\r\n');r.resume();});upstream.on('error',()=>socket.destroy());upstream.end();}).catch(()=>socket.end('HTTP/1.1 503 Service Unavailable\r\nConnection: close\r\n\r\n'));return true;
}
module.exports={handle,upgrade};
