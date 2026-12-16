'use strict';
const dgram=require('node:dgram');
const kinds=new Set(['request','result','output','reasoning','tool','tool_call','complete']);
function validEvent(e,now=Date.now()){
 return e&&/^(?:(?:hermes|opencode|openclaw)-(?:0[1-9]|10)|(?:ubuntu|windows)-0[1-6])$/.test(e.worker)&&kinds.has(e.kind)&&(e.model===undefined||['beam','flint','glm','kimi','deepseek','nemotron','glm_flash','gpt_oss'].includes(e.model))&&typeof e.id==='string'&&e.id.length<100&&Number.isFinite(e.at)&&Math.abs(now-e.at)<3000;
}
function createRealtime(){
 const clients=new Set();let socket,heartbeat;const seen=new Set();
 function broadcast(e){if(!validEvent(e)||seen.has(e.id))return;seen.add(e.id);if(seen.size>4096)seen.delete(seen.values().next().value);
  const data='data: '+JSON.stringify({id:e.id,worker:e.worker,kind:e.kind,at:e.at,model:e.model})+'\n\n';
  for(const res of clients){if(res.writableLength>32768){res.destroy();clients.delete(res);}else res.write(data);}
 }
 function attach(req,res){res.writeHead(200,{'Content-Type':'text/event-stream','Cache-Control':'no-store','Connection':'keep-alive','X-Accel-Buffering':'no'});res.write('event: ready\ndata: '+JSON.stringify({serverNow:Date.now()})+'\n\n');clients.add(res);req.on('close',()=>clients.delete(res));}
 function start(){socket=dgram.createSocket('udp4');socket.on('message',raw=>{if(raw.length>1024)return;try{broadcast(JSON.parse(raw));}catch{}});socket.on('error',error=>console.error('Realtime event listener:',error.message));socket.bind(Number(process.env.SPHERE_EVENTS_PORT || 3112),'__DGX_LOOPBACK__');heartbeat=setInterval(()=>{for(const res of clients)res.write(': heartbeat\n\n');},10000);heartbeat.unref();}
 function close(){clearInterval(heartbeat);socket?.close();for(const res of clients)res.end();clients.clear();}
 return {attach,start,close};
}
module.exports={createRealtime,validEvent};
