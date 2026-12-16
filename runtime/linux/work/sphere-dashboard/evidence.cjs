'use strict';
const http=require('node:http');
const fs=require('node:fs/promises');
const path=require('node:path');
const routes=new Set(['/spaceflight-manual.html','/spaceflight-manual.css','/spaceflight-manual.js','/spaceflight-planner.js','/advanced-flight.js','/work','/work.js','/work.css','/missions.json','/result-preview.html','/result-preview.js','/result-preview.css','/live-work.js','/warehouse-floor.html']);
function allowed(p){return /^\/api\/lab-view\/[a-f0-9]{64}\/[A-Za-z0-9%_./~+@() -]+$/.test(p)||p==='/api/output-status'|| /^\/api\/agents\/(?:(hermes|opencode|openclaw)-(0[1-9]|10)|(?:ubuntu|windows)-0[1-6])\/work$/.test(p)||/^\/api\/work\/(?:(hermes|opencode|openclaw)-(0[1-9]|10)|(?:ubuntu|windows)-0[1-6])\/job-\d{6}(\/download)?$/.test(p)||/^\/(api\/(artifacts|preview)|viewer)\/[a-f0-9]{64}$/.test(p);}
async function handle(req,res,url,root){
 if(await require('./fusion-route.cjs').handle(req,res,url,root))return true;
 if(await require('./plasma-route.cjs').handle(req,res,url,root))return true;
 const card=url.pathname.match(/^\/api\/card-image\/((?:hermes|openclaw|opencode|ubuntu|windows)-\d{2})\/([a-f0-9]{64})\.jpg$/);
 if(card){
  if(!['GET','HEAD'].includes(req.method)){res.writeHead(405);res.end();return true}
  try{
   const file=path.join(require('os').homedir(),'work','constellation-card-previews',card[1],card[2]+'.jpg');
   const data=await fs.readFile(file);res.writeHead(200,{'Content-Type':'image/jpeg','Content-Length':data.length,'Cache-Control':'private, max-age=120','X-Content-Type-Options':'nosniff'});res.end(req.method==='HEAD'?undefined:data);
  }catch{res.writeHead(404);res.end()}
  return true;
 }
 if(!routes.has(url.pathname)&&!allowed(url.pathname))return false;
 if(req.method!=='GET'&&req.method!=='HEAD'){res.writeHead(405);res.end();return true;}
 if(routes.has(url.pathname)){
  const name=url.pathname==='/work'?'work.html':url.pathname.slice(1);
  const mime=name.endsWith('.js')?'text/javascript':name.endsWith('.css')?'text/css':name.endsWith('.json')?'application/json':'text/html';
  const data=await fs.readFile(path.join(root,name));res.writeHead(200,{'Content-Type':mime,'Cache-Control':'no-store','X-Content-Type-Options':'nosniff'});res.end(req.method==='HEAD'?undefined:data);return true;
 }
 const headers={'X-Forwarded-Host':req.headers.host};if(req.headers.range)headers.range=req.headers.range;
 const upstream=http.request({hostname:'__DGX_LOOPBACK__',port:3107,path:url.pathname+(url.pathname.startsWith('/api/lab-view/')&&url.searchParams.get('worker-view')==='1'?'?worker-view=1':''),method:req.method,headers},reply=>{
  const h={};for(const k of ['content-type','content-length','content-disposition','content-security-policy','content-range','accept-ranges','x-content-type-options','location','access-control-allow-origin','cross-origin-resource-policy','referrer-policy'])if(reply.headers[k])h[k]=reply.headers[k];h['cache-control']='no-store';res.writeHead(reply.statusCode,h);reply.pipe(res);
 });
 upstream.setTimeout(20000,()=>upstream.destroy(Error('Artifact service timeout')));
 upstream.on('error',()=>{if(!res.headersSent)res.writeHead(502,{'Content-Type':'text/plain'});res.end('Artifact catalog unavailable; retry shortly.');});
 res.on('close',()=>upstream.destroy());upstream.end();return true;
}
module.exports={handle,allowed};
