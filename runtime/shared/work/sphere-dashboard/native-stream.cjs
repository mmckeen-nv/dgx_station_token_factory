'use strict';
const http=require('node:http');
const {WebSocketServer}=require('ws');
const eventPaths=new Set(['/global/event','/event','/api/event']);
function createNativeStream(){
 const wss=new WebSocketServer({noServer:true,maxPayload:1024});
 function upgrade(req,socket,head,target){
  const url=new URL(target.path,'http://localhost');
  if(!url.searchParams.has('__swarm_stream'))return false;
  if(!target.id.startsWith('opencode-')||!eventPaths.has(url.pathname)){socket.destroy();return true;}
  url.searchParams.delete('__swarm_stream');
  wss.handleUpgrade(req,socket,head,ws=>{
   const upstream=http.get({hostname:'__DGX_LOOPBACK__',port:target.port,path:url.pathname+url.search,headers:{host:'__DGX_LOOPBACK__:'+target.port,accept:'text/event-stream'}},res=>{
    if(res.statusCode!==200||!String(res.headers['content-type']).includes('text/event-stream')){res.resume();ws.close(1011,'Event stream unavailable');return;}
    res.on('data',chunk=>{if(ws.readyState!==1)return;if(ws.bufferedAmount>1024*1024){res.destroy();ws.close(1013,'Slow consumer');return;}ws.send(chunk);});
    res.on('end',()=>ws.close(1000,'Stream ended'));res.on('error',()=>ws.close(1011,'Stream interrupted'));
    ws.once('close',()=>res.destroy());
   });
   upstream.on('error',()=>ws.close(1011,'Event stream unavailable'));
   ws.on('error',()=>upstream.destroy());ws.once('close',()=>upstream.destroy());
   const heartbeat=setInterval(()=>{if(ws.readyState===1)ws.ping();},20000);heartbeat.unref();ws.once('close',()=>clearInterval(heartbeat));
  });return true;
 }
 return {upgrade,close(){for(const ws of wss.clients)ws.terminate();wss.close();}};
}
module.exports={createNativeStream};
