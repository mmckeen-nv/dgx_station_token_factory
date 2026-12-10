'use strict';
const fs=require('node:fs');
const WS=require('/usr/share/nodejs/ws');
const wss=new WS.WebSocketServer({noServer:true,maxPayload:16*1024*1024,perMessageDeflate:false});
function narrowHealth(obj,session) {
    if (!obj || typeof obj!=='object') return;
    if (Array.isArray(obj)) {for (const v of obj) narrowHealth(v,session); return;}
    if (Array.isArray(obj.recent) && obj.recent.every(v=>v&&typeof v.key==='string')) {
        obj.recent=obj.recent.filter(v=>v.key===session);
        if (typeof obj.count==='number') obj.count=obj.recent.length;
    }
    for (const v of Object.values(obj)) narrowHealth(v,session);
}
function scopeRequest(m,session) {
    const p=m.params||(m.params={});
    if (m.method==='sessions.list') {
        p.search=session;p.offset=0;p.limit=1;delete p.activeMinutes;
    }
    if (m.method==='sessions.preview') p.keys=(p.keys||[]).filter(k=>k===session);
    if (m.method==='sessions.resolve' && !p.key && !p.sessionId) p.key=session;
    if (['sessions.create','sessions.fork','sessions.reset','sessions.delete','sessions.cleanup'].includes(m.method)) return false;
    if (/^(sessions\.|chat\.|agent$)/.test(m.method)) {
        if (p.key && p.key!==session || p.sessionKey && p.sessionKey!==session ||
            p.sessionId && p.sessionId!==session.split(':').pop()) return false;
    }
    return true;
}
function scopeMessage(msg,method,session) {
    const p=msg.payload;
    if (!p) return true;
    if (method==='sessions.list') {
        p.sessions=(p.sessions||[]).filter(v=>v.key===session);
        p.count=p.totalCount=p.sessions.length;p.nextOffset=null;p.hasMore=false;
    }
    if (method==='health' || method==='connect' || msg.event==='health') narrowHealth(p,session);
    if (msg.type==='event') {
        const key=p.sessionKey||p.key||p.session?.key;
        if (key && /^(agent|chat|session)/.test(msg.event||'') && key!==session) return false;
        if (Array.isArray(p.sessions))p.sessions=p.sessions.filter(v=>v.key===session);
    }
    return true;
}
function relay(req,socket,head,{socketPath,port,session,current}) {
    wss.handleUpgrade(req,socket,head,client=>{
        // The private operator connection, native auth challenge, device signature
        // and all native messages remain end to end. Scope only session selection.
        const remote=new WS('ws+unix://'+socketPath+':'+req.url,{
            headers:{Host:'__DGX_LOOPBACK__:'+port},
            origin:'http://__DGX_LOOPBACK__:'+port,perMessageDeflate:false,maxPayload:16*1024*1024
        });
        const pending=new Map();const queued=[];
        function close(){client.terminate();remote.terminate();}
        function forward(bytes){
            if(remote.readyState===WS.OPEN)remote.send(bytes);
            else if(remote.readyState===WS.CONNECTING && queued.length<8)queued.push(bytes);
            else close();
        }
        remote.once('open',()=>{for(const b of queued)remote.send(b);queued.length=0;});
        client.on('message',(data,binary)=>{
            if(binary || !current()) {close();return;}
            let m;try{m=JSON.parse(data);}catch{close();return;}
            if(m.type!=='req'||typeof m.method!=='string'||typeof m.id!=='string'){close();return;}
            if(!scopeRequest(m,session)){
                client.send(JSON.stringify({type:'res',id:m.id,ok:false,error:{code:'INVALID_REQUEST',message:'This view is attached to the current worker session.'}}));return;
            }
            pending.set(m.id,m.method);
            forward(JSON.stringify(m));
        });
        remote.on('message',(data,binary)=>{
            if(binary || !current()){close();return;}
            let m;try{m=JSON.parse(data);}catch{close();return;}
            const method=pending.get(m.id);
            if(m.type==='res')pending.delete(m.id);
            if(scopeMessage(m,method,session) && client.readyState===WS.OPEN)client.send(JSON.stringify(m));
        });
        client.on('error',close);remote.on('error',close);
        client.on('close',()=>remote.terminate());remote.on('close',()=>client.terminate());
    });
}
module.exports={relay,scopeRequest,scopeMessage};
