'use strict';
const http = require('node:http');
const {execFile, execFileSync} = require('node:child_process');
const {promisify} = require('node:util');
const path = require('node:path');
const fs = require('node:fs');
const pausePath = '__DGX_SERVICE_ROOT__/state/PAUSE';
const run = promisify(execFile);
const helper = path.join(__dirname, 'native_session.py');
const workers = JSON.parse(execFileSync('python3', [helper, 'list']));
const allowedParent = new Set(['http://__DGX_LOOPBACK__:3110', 'http://localhost:3110', 'http://__DGX_LOOPBACK__:23110', 'http://localhost:23110']);
const pending = new Map();
let warming=0;
const nativeScope = require('./native_scope.cjs');
const fleetState='__DGX_SERVICE_ROOT__/state/workers.json';
let archiveBusy=false, archived='';
let lastRead=0,lastState={};
function turns(){
    if(Date.now()-lastRead>200){
        lastRead=Date.now();
        try{lastState=JSON.parse(fs.readFileSync(fleetState,'utf8'));}catch{lastState={};}
    }
    return lastState;
}
function trackArchives(){
    if(archiveBusy||fs.existsSync(pausePath))return;
    const states=turns();
    const ids=Object.keys(workers).filter(id=>workers[id][1]==='opencode' && states[id]?.status==='working');
    const key=ids.map(id=>id+':'+states[id].turn).join(',');
    if(key===archived)return;
    archiveBusy=true;
    run('python3',[helper,'archive'],{timeout:18000}).then(({stdout})=>{
        if(Object.keys(JSON.parse(stdout)).length===ids.length)archived=key;
    }).catch(()=>{}).finally(()=>{archiveBusy=false;});
}
setInterval(trackArchives,3000).unref();trackArchives();
function allowed(req, port) {
    const host = req.headers.host;
    if (!['__DGX_LOOPBACK__:' + port, 'localhost:' + port].includes(host)) return false;
    if (req.headers.origin && req.headers.origin !== 'http://' + host) return false;
    if (req.headers['sec-fetch-site'] === 'cross-site') {
        try {
            return req.url === '/__enter' && req.method === 'GET' &&
                ['iframe','document'].includes(req.headers['sec-fetch-dest']) &&
                allowedParent.has(new URL(req.headers.referer).origin);
        } catch { return false; }
    }
    return true;
}
function headers(req, port) {
    const h = {...req.headers, host: '__DGX_LOOPBACK__:' + port};
    if (h.origin) h.origin = 'http://' + h.host;
    return h;
}
const csp = "frame-ancestors 'self' " + Array.from(allowedParent).join(' ');
for (const [id, [port]] of Object.entries(workers)) {
    const socketPath = '/run/tokenfactory-native/' + id + '.sock';
    let lastUsed=0, connections=0; let attached;
    const sockets = new Set();
    const sessions = new Set();
    function isActive(scope){
        const now=turns()[id];
        return !!scope && attached?.turn===scope.turn && attached?.session===scope.session &&
            now?.turn===scope.turn && now?.status==='working' && !paused();
    }
    const focused=['openclaw','opencode'].includes(workers[id][1]);
    if(focused)setInterval(()=>{
        for(const record of sessions)if(!isActive(record.scope))record.client.destroy();
    },1000).unref();
    function paused() { return fs.existsSync(pausePath); }
    function prepare(){
        if (!pending.has(id)){
            const state=turns()[id];
            pending.set(id,run('python3', [helper,id],{timeout:55000}).then(({stdout})=>{
                const entry=JSON.parse(stdout),now=turns()[id];
                if(!state||now?.status!=='working'||state.turn!==now.turn)throw Error('Worker changed turn.');
                attached={turn:now.turn,session:entry.session};
                return entry;
            }).finally(()=>pending.delete(id)));
        }
        return pending.get(id);
    }
    // Warm the UI relay for an existing native turn only. The sandbox still owns
    // the turn. No browser, model call, terminal client or operator input is started.
    const warmable=['hermes','opencode'].includes(workers[id][1]);
    let warmTurn, retryAfter=0;
    if(warmable)setInterval(async()=>{
        if(warming>=2||paused()||connections||pending.has(id)||Date.now()<retryAfter)return;
        const state=turns()[id];
        if(state?.status!=='working'||state.turn===warmTurn||Date.now()/1000-state.started_at<4)return;
        warming++;
        lastUsed=Date.now();
        try{await prepare();warmTurn=state.turn;}
        catch{retryAfter=Date.now()+15000;}
        finally{warming--;if(paused())halt();}
    },2400+(port%19)*97).unref();
    function halt() {
        if (!lastUsed && !connections) return;
        lastUsed=0;warmTurn=undefined;
        for (const peer of sockets) peer.destroy();
        run('python3',[helper,'stop',id],{timeout:8000}).catch(()=>{});
    }
    setInterval(()=>{if(paused()) halt();},2000).unref();
    setInterval(()=>{
        if(warmable&&warmTurn!==undefined&&isActive(attached))return;
        if (lastUsed && connections===0 && !pending.has(id) && Date.now()-lastUsed>120000) {
            lastUsed=0;warmTurn=undefined;
            run('python3',[helper,'stop',id],{timeout:8000}).catch(()=>{});
        }
    },20000).unref();
    const server = http.createServer(async (req, res) => {
        if (!allowed(req, port)) {res.writeHead(403); res.end(); return;}
        if (req.url==='/__turn' && req.method==='GET'){
            const st=turns()[id];
            res.writeHead(200,{'Content-Type':'application/json','Cache-Control':'no-store'});
            res.end(JSON.stringify({working:!paused() && st?.status==='working',turn:st?.turn}));return;
        }
        if(req.url==='/__worker-follow.js' && req.method==='GET'){
            res.writeHead(200,{'Content-Type':'application/javascript','Cache-Control':'no-store'});
            res.end(`(() => {const opened=Number(document.currentScript.dataset.turn);
                let busy=false;
                setInterval(async()=>{if(busy)return;busy=true;
                    try{const resp=await fetch('/__turn',{cache:'no-store'});if(!resp.ok)return;
                    const now=await resp.json();
                    if(!now.working){
                        // Keep the last rendered screen in place. Block input until the
                        // supervisor owns another live session and the relay reconnects.
                        document.body.inert=true;
                        if(!document.querySelector('[data-turn-hold]')){
                            const bar=document.createElement('div');
                            bar.dataset.turnHold='';bar.textContent='Between runs · reconnecting automatically';
                            bar.style.cssText='position:fixed;bottom:0;left:0;right:0;z-index:2147483647;padding:12px;text-align:center;background:#11202f;color:#cbe7fa;font:14px system-ui';
                            document.body.append(bar);
                        }
                    }else if(now.turn!==opened||document.body.inert)location.replace('/__enter');}
                    catch{}finally{busy=false;}},2400);
            })();`);return;
        }
        function waiting(reason){
            res.writeHead(503,{'Content-Type':'text/html; charset=utf-8','Cache-Control':'no-store','Referrer-Policy':'no-referrer','Content-Security-Policy':csp});
            const label=paused()?'Work paused':turns()[id]?.status==='working'?
                'Connecting to the current session':'Between runs';
            res.end('<!doctype html><html lang="en"><meta charset="utf-8"><meta name="color-scheme" content="dark"><meta http-equiv="refresh" content="4;url=/__enter"><title>'+label+'</title>'+
                '<body style="background:#0c151f;color:#dbe9f7;margin:0;display:grid;place-items:center;height:100dvh;font:15px system-ui;text-align:center"><main><strong>'+label+
                '</strong><p style="color:#9ab3cb">The agent pane reconnects automatically.</p></main></body></html>');
        }
        if (paused()) {waiting('Work is paused.');return;}
        lastUsed=Date.now();
        if (req.url === '/__enter') {
            prepare();
            try {
                const entry = await pending.get(id);
                res.writeHead(302, {Location:entry.path, 'Cache-Control':'no-store', 'Referrer-Policy':'no-referrer'});
                res.end();
            } catch(error) {
                let msg = 'Native session unavailable.';
                try { msg = JSON.parse(error.stdout).error || msg; } catch {}
                waiting(msg);
            }
            return;
        }
        const hReq=headers(req,port);
        const documentRequest=focused && req.method==='GET' && (req.headers.accept||'').includes('text/html');
        if(documentRequest)hReq['accept-encoding']='identity';
        const upstream=http.request({socketPath, path:req.url, method:req.method, headers:hReq}, r=>{
            const h={...r.headers};
            delete h['x-frame-options'];
            const orig=h['content-security-policy'] || '';
            h['content-security-policy']=orig.split(';').filter(x=>x.trim()&&!/^\s*frame-ancestors/i.test(x)).concat(csp).join('; ');
            h['referrer-policy']='no-referrer';
            if(documentRequest && attached && /text\/html/i.test(h['content-type']||'') && !h['content-encoding']){
                // The native single-page client can also be opened on its own.
                // Reload its attach URL on supervisor rollover, never open a turn.
                const turn=attached.turn;
                let body='';r.setEncoding('utf8');
                r.on('data',chunk=>{body+=chunk;});
                r.on('end',()=>{
                    body=body.replace(/<\/body>/i,'<script src="/__worker-follow.js" data-turn="'+turn+'"></script></body>');
                    h['content-length']=Buffer.byteLength(body);h['cache-control']='no-store';
                    delete h['transfer-encoding'];delete h.etag;
                    res.writeHead(r.statusCode,h);res.end(body);
                });
            }else{res.writeHead(r.statusCode,h);r.pipe(res);}
        });
        upstream.on('error',()=>{if (!res.headersSent && documentRequest) return waiting(); if (!res.headersSent) res.writeHead(503); res.end('Native worker session is unavailable.');});
        res.on('close',()=>upstream.destroy()); req.pipe(upstream);
    });
    server.on('connection',peer=>{sockets.add(peer);peer.once('close',()=>sockets.delete(peer));});
    server.on('upgrade',(req,client,head)=>{
        if (paused() || !allowed(req,port)) {client.destroy();return;}
        lastUsed=Date.now();
        connections++;
        client.once('close',()=>{connections--;lastUsed=Date.now();});
        if(focused){
            const record={client,scope:attached};
            if(!isActive(record.scope)){client.destroy();return;}
            sessions.add(record);client.once('close',()=>sessions.delete(record));
        }
        if(workers[id][1]==='openclaw'){
            const scope=attached;
            if(!scope){client.destroy();return;}
            const isCurrent=()=>isActive(scope);
            if(!isCurrent()){client.destroy();return;}
            nativeScope.relay(req,client,head,{socketPath,port,session:scope.session,current:isCurrent});
            return;
        }
        const u=http.request({socketPath,path:req.url,headers:headers(req,port)});
        u.on('upgrade',(r,peer,extra)=>{
            client.write('HTTP/1.1 101 Switching Protocols\r\n'+Object.entries(r.headers).map(([k,v])=>k+': '+v).join('\r\n')+'\r\n\r\n');
            if (extra.length) client.write(extra); if (head.length) peer.write(head);
            peer.pipe(client); client.pipe(peer); peer.on('error',()=>client.destroy());client.on('error',()=>peer.destroy());
            client.on('close',()=>peer.destroy());
        });
        u.on('error',()=>client.destroy());u.on('response',r=>{r.resume();client.destroy();});u.end();
    });
    server.listen(port,'__DGX_LOOPBACK__');
}
