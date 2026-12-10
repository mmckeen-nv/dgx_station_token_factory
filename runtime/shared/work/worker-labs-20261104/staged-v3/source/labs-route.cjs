// Trusted-renderer output at the existing gallery access boundary. Raw evidence is download-only.
const fs=require('node:fs/promises'),path=require('node:path');
exports.create=(root)=>async(req,res,url)=>{
 if(!url.pathname.startsWith('/labs/')&&!url.pathname.startsWith('/api/labs/'))return false;
 if(!['GET','HEAD'].includes(req.method)){res.writeHead(405);res.end();return true;}
 const json=async(status,data)=>{res.writeHead(status,{'Content-Type':'application/json','Cache-Control':'no-store'});res.end(req.method==='HEAD'?'':JSON.stringify(data));};
 try{
  const canonicalRoot=await fs.realpath(root);
  const bindings=JSON.parse(await fs.readFile(path.join(canonicalRoot,'bindings.json'))),allowed=new Set(bindings.workers.map(w=>w.worker));
  const latest=/^\/api\/labs\/([a-z]+-\d{2})$/.exec(url.pathname);
  if(latest){if(!allowed.has(latest[1])){await json(404,{error:'Unknown worker'});return true;}let p;try{p=JSON.parse(await fs.readFile(path.join(canonicalRoot,'publications',latest[1]+'-latest.json')))}catch{await json(200,{worker:latest[1],state:'awaiting-publication'});return true;}await json(200,{...p,state:'published',url:'/labs/releases/'+p.directory+'/'+(p.entry||'index.html')});return true;}
  let base=path.join(canonicalRoot,'previews'),rel=decodeURIComponent(url.pathname.slice(6)||'index.html');if(rel.startsWith('releases/')){base=path.join(canonicalRoot,'publications');rel=rel.slice(9)}
  const f=path.resolve(base,rel);if(!f.startsWith(path.resolve(base)+path.sep)){await json(404,{error:'Not found'});return true;}
  const actual=await fs.realpath(f);if(!actual.startsWith(path.resolve(base)+path.sep)){await json(404,{error:'Not found'});return true;}
  const ext=path.extname(f),types={'.html':'text/html','.js':'text/javascript','.css':'text/css','.json':'application/json','.jpg':'image/jpeg','.png':'image/png','.glb':'model/gltf-binary','.step':'application/step'};const bytes=await fs.readFile(f);
  const evidence=rel.startsWith('evidence/')||rel.includes('/evidence/');
  res.writeHead(200,{...(evidence?{'Content-Disposition':'attachment'}:{}),'Content-Type':evidence?'application/octet-stream':types[ext]||'application/octet-stream','Cache-Control':rel.includes('-latest')||ext==='.json'?'no-store':'no-cache','X-Content-Type-Options':'nosniff','Content-Security-Policy':evidence?"default-src 'none'; sandbox":"default-src 'self' data: blob:; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; connect-src 'self'; object-src 'none'; frame-ancestors 'self'; form-action 'none'"});res.end(req.method==='HEAD'?undefined:bytes);return true;
 }catch{await json(404,{error:'Publication unavailable; keep the last good view'});return true;}
};
