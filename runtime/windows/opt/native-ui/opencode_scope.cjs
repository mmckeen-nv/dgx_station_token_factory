'use strict';
const http=require('node:http');
const [listen,backend,session]=process.argv.slice(2);
if(!/^ses_[A-Za-z0-9]+$/.test(session))throw Error('A native session is required.');
// The stock "opencode attach" client still renders the terminal, commands,
// messages and tools. Limit its discovery and mutations to the running turn.
const base='http://__DGX_LOOPBACK__';
function send(res,status,data){
    res.writeHead(status,{'content-type':'application/json','cache-control':'no-store'});
    res.end(JSON.stringify(data));
}
http.createServer((req,res)=>{
    const url=new URL(req.url,base);
    const match=url.pathname.match(/\/sessions?\/(ses_[\w]+)/);
    const collection=/\/(session|sessions)\/?$/.test(url.pathname);
    const newSession=collection && req.method!=='GET';
    if ((match && match[1]!==session) || newSession || /\/(fork|share)$/.test(url.pathname)) {
        return send(res,403,{name:'Forbidden',message:'This terminal follows the supervised worker session.'});
    }
    if(collection && req.method==='GET'){
        // Pagination/search can exclude this session when other activity has
        // updated an old record. Look up the attached ID in the real server.
        const want=url.searchParams.get('search');
        url.pathname='/session/'+session;
        url.searchParams.delete('search');url.searchParams.delete('limit');url.searchParams.delete('roots');
        req.resume();
        const upstream=http.get(base+':'+backend+url.pathname+url.search,{headers:{'accept':'application/json'}},r=>{
            let body='';r.setEncoding('utf8');r.on('data',chunk=>{body+=chunk;});
            r.once('end',()=>{try{
                const row=JSON.parse(body);
                if(r.statusCode!==200||row.id!==session)return send(res,503,{error:'Current session has not registered.'});
                return send(res,200,!want || (row.title||'').toLowerCase().includes(want.toLowerCase())?[row]:[]);
            }catch{return send(res,502,{error:'Invalid native session response.'});}});
        });
        upstream.on('error',()=>send(res,503,{error:'Native session lookup unavailable.'}));return;
    }
    const u=http.request({host:'__DGX_LOOPBACK__',port:backend,method:req.method,path:req.url,
                          headers:{...req.headers,host:'__DGX_LOOPBACK__:'+backend}},r=>{
        res.writeHead(r.statusCode,r.headers);r.pipe(res);
        res.on('close',()=>r.destroy());
    });
    u.on('error',()=>{if(!res.headersSent)send(res,503,{error:'OpenCode server unavailable.'});else res.destroy();});
    req.pipe(u);
}).listen(+listen,'__DGX_LOOPBACK__');
