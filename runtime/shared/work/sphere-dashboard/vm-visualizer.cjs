'use strict';
const http=require('node:http'),fs=require('node:fs/promises'),path=require('node:path'),crypto=require('node:crypto');

const sourceHash='01d39569615f502a619f2987d09b6680d015808d67788f309c8431a5e9f12757',optimizedHash='d2c3ebf4af492c8a235d3ef1b7599c452bd3ca88ddca9e5a16988c4e78c5000f';let optimizedCache;
const digest=data=>crypto.createHash('sha256').update(data).digest('hex');
async function clientHTML(data,root){
 if(digest(data)!==sourceHash)return data.toString();
 if(!optimizedCache)optimizedCache=fs.readFile(path.join(root,'vm-viser-client.html')).then(value=>digest(value)===optimizedHash?value.toString():null).catch(()=>null);
 return await optimizedCache||data.toString();
}
const route=p=>p==='/vm-visualizer/04/'||p==='/vm-visualizer/04';
const desktopSession=require('./vm-session.cjs');
async function authenticated(req){try{const r=await desktopSession.inventory();await r.arrayBuffer();return r.ok;}catch{return false;}}
const metricRevision='viser-1.0.30-performance-v2';const metricRates=new Map();
async function rendererMetric(req,res){
 const respond=code=>{res.writeHead(code,{'Cache-Control':'no-store'});res.end();};
 if(req.method!=='POST'){respond(405);return;}
 if(!['http://'+req.headers.host,'https://'+req.headers.host].includes(req.headers.origin)){respond(403);req.resume();return;}
 if((req.headers['content-type']||'').split(';')[0]!=='application/json'||Number(req.headers['content-length']||0)>1024){respond(413);req.resume();return;}
 const now=Date.now(),key=req.socket.remoteAddress||'unknown';for(const [k,at] of metricRates)if(now-at>60000)metricRates.delete(k);
 if(metricRates.size>=32&&!metricRates.has(key)||now-(metricRates.get(key)||0)<1500){respond(429);req.resume();return;}
 metricRates.set(key,now);
 if(!await authenticated(req)){respond(401);req.resume();return;}
 try{
  const raw=await new Promise((resolve,reject)=>{let size=0,chunks=[];const timer=setTimeout(()=>{reject(Error('timeout'));req.destroy();},3000);req.on('data',d=>{size+=d.length;if(size>1024){clearTimeout(timer);reject(Error('size'));req.destroy();}else chunks.push(d);});req.on('end',()=>{clearTimeout(timer);resolve(Buffer.concat(chunks).toString());});req.on('error',()=>{clearTimeout(timer);reject(Error('request'));});});
  const m=JSON.parse(raw);if(m.revision!==metricRevision||m.vm!=='04'||!Number.isInteger(m.frames)||m.frames<0||m.frames>3000||!Number.isFinite(m.seconds)||m.seconds<2||m.seconds>15||!Number.isInteger(m.draw_calls)||m.draw_calls<m.frames||m.draw_calls>10000000||!Number.isFinite(m.dpr)||m.dpr<0.1||m.dpr>4)throw Error('invalid');
  const fps=m.frames/m.seconds;if(fps>240)throw Error('invalid');
  const result={at:new Date().toISOString(),vm:'04',revision:metricRevision,measurement:'passive WebGL draw frames; source pose delivery is measured separately',sample_seconds:m.seconds,draw_frames:m.frames,draw_calls:m.draw_calls,draw_fps:fps,device_pixel_ratio:m.dpr,focused_target_hz:30,meets_24_hz:fps>=24};
  const dest='__DGX_LINUX_HOME__/work/vm-visualizer-tunnel-20261028/latest-renderer.json',temp=dest+'.'+crypto.randomUUID()+'.tmp';await fs.writeFile(temp,JSON.stringify(result,null,2)+'\n',{mode:0o600,flag:'wx'});await fs.rename(temp,dest);respond(204);
 }catch{if(!res.headersSent&&!res.destroyed)respond(400);}
}

async function handle(req,res,url,root){
 if(url.pathname==='/api/vm-scene-metrics'){await rendererMetric(req,res);return true;}
 if(url.pathname==='/vm-scene-meter.js'){try{res.writeHead(200,{'Content-Type':'text/javascript','Cache-Control':'no-store'});res.end(await fs.readFile(path.join(root,'vm-scene-meter.js')));}catch{res.writeHead(404);res.end();}return true;}
 if(!route(url.pathname))return false;
 if(req.method!=='GET'){res.writeHead(405);res.end();return true;}
 if(!await authenticated(req)){res.writeHead(401);res.end('Dashboard sign-in required');return true;}
 const upstream=http.get({hostname:'__DGX_LOOPBACK__',port:41089,path:'/',headers:{Accept:'text/html'}},r=>{const chunks=[];r.on('data',d=>chunks.push(d));r.on('end',async()=>{const html=await clientHTML(Buffer.concat(chunks),root);res.writeHead(r.statusCode,{'Content-Type':'text/html','Cache-Control':'no-store','Content-Security-Policy':"frame-ancestors 'self'",'Referrer-Policy':'same-origin','X-Content-Type-Options':'nosniff'});res.end(html.replace('<head>','<head><script src="/vm-scene-meter.js"></script>'));});});upstream.setTimeout(8000,()=>upstream.destroy());upstream.on('error',()=>{if(!res.headersSent)res.writeHead(503);res.end('Live scene temporarily unavailable. Desktop remains available.');});return true;
}
function upgrade(req,socket,head,localRequest){const url=new URL(req.url,'http://localhost');if(!route(url.pathname))return false;
 if(!localRequest(req)||!['http://'+req.headers.host,'https://'+req.headers.host].includes(req.headers.origin)){socket.end('HTTP/1.1 403 Forbidden\r\n\r\n');return true;}
 authenticated(req).then(ok=>{if(!ok){socket.end('HTTP/1.1 401 Unauthorized\r\n\r\n');return;}
 const headers={};for(const k of ['upgrade','connection','sec-websocket-key','sec-websocket-version','sec-websocket-protocol','sec-websocket-extensions'])if(req.headers[k])headers[k]=req.headers[k];headers.host='__DGX_LOOPBACK__:41088';
 const u=http.request({hostname:'__DGX_LOOPBACK__',port:41089,path:'/',headers});u.on('upgrade',(r,peer,uphead)=>{socket.write('HTTP/1.1 101 Switching Protocols\r\n'+Object.entries(r.headers).map(([k,v])=>k+': '+v).join('\r\n')+'\r\n\r\n');if(uphead.length)socket.write(uphead);if(head.length)peer.write(head);socket.pipe(peer);peer.pipe(socket);let checking=false;const authTimer=setInterval(async()=>{if(checking)return;checking=true;try{if(!await authenticated(req)){socket.destroy();peer.destroy();}}finally{checking=false;}},30000);authTimer.unref();socket.on('close',()=>{clearInterval(authTimer);peer.destroy();});peer.on('close',()=>{clearInterval(authTimer);socket.destroy();});socket.on('error',()=>peer.destroy());peer.on('error',()=>socket.destroy());});u.on('response',r=>{r.resume();socket.end('HTTP/1.1 502 Bad Gateway\r\n\r\n');});u.on('error',()=>socket.destroy());u.end();});return true;
}
module.exports={handle,upgrade};
