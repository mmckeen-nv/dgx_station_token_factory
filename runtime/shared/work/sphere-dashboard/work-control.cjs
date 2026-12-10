'use strict';
const fs=require('node:fs/promises'),{execFile}=require('node:child_process');
const root='__DGX_LINUX_HOME__/work/pause-work-20261102';let busy=false,checking=false,lastCheck=0;
const reply=(res,code,obj)=>{res.writeHead(code,{'Content-Type':'application/json','Cache-Control':'no-store'});res.end(JSON.stringify(obj));};
async function handle(req,res,url){
 if(url.pathname==='/work-controls.js'&&req.method==='GET'){res.writeHead(200,{'Content-Type':'text/javascript','Cache-Control':'no-store'});res.end(await fs.readFile(__dirname+'/public/work-controls.js'));return true;}
 if(!['/api/work/control','/api/work/pause','/api/work/resume'].includes(url.pathname))return false;
 const auth=await require('./private-routing.cjs').authenticate(req);
 if(req.method==='GET'&&url.pathname==='/api/work/control'){let s;try{s=JSON.parse(await fs.readFile(root+'/status.json'));}catch{s={phase:'running'};}if(!busy&&!checking&&!['pausing','resuming'].includes(s.phase)&&Date.now()-lastCheck>15000){checking=true;lastCheck=Date.now();execFile('python3',[root+'/work-control.py','status'],{timeout:100000,maxBuffer:65536},()=>{checking=false;});}reply(res,200,{...s,busy,can_manage:auth});return true;}
 if(req.method!=='POST'||url.pathname==='/api/work/control'){reply(res,405,{error:'Method not allowed'});return true;}
 const action=url.pathname.endsWith('/pause')?'pause':'resume';
 if(!auth){reply(res,401,{error:'Sign in to control work'});return true;}
 if(!['http://'+req.headers.host,'https://'+req.headers.host].includes(req.headers.origin)||req.headers['x-swarm-action']!==action+'-work'||!String(req.headers['content-type']).startsWith('application/json')){reply(res,403,{error:'Same-origin work control required'});return true;}
 let raw='';for await(const c of req){raw+=c;if(raw.length>256)break;}
 try{const b=JSON.parse(raw);if(!b||Array.isArray(b)||Object.keys(b).length)throw Error();}catch{reply(res,400,{error:'This action takes no arguments'});return true;}
 if(busy){reply(res,409,{error:'A work control action is already running'});return true;}
 busy=true;execFile('python3',[root+'/work-control.py',action],{timeout:340000,maxBuffer:65536},(e,out)=>{busy=false;if(e)fs.writeFile(root+'/status.json',JSON.stringify({phase:'partial',errors:['Work control did not finish; retry or inspect the hosts.'],updated_at:Date.now()/1000})).catch(()=>{});});
 reply(res,202,{ok:true,phase:action==='pause'?'pausing':'resuming'});return true;
}
module.exports={handle};
