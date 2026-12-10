'use strict';
const {execFile}=require('node:child_process');
const {readFile}=require('node:fs/promises');
const path=require('node:path');
const vm=path.join(require('node:os').homedir(),'work','ubuntu-vms-20261028','');
let active=false;
async function handle(req,res,url,authenticate){
 if(url.pathname!=='/api/spaceflight/hermes')return false;
 const reply=(status,data)=>{res.writeHead(status,{'Content-Type':'application/json','Cache-Control':'no-store'});res.end(JSON.stringify(data));return true;};
 if(req.method!=='POST')return reply(405,{error:'Use POST'});
 if(req.headers.origin!=='http://'+req.headers.host&&req.headers.origin!=='https://'+req.headers.host)return reply(403,{error:'Open the Mission Lab dashboard to run Hermes.'});
 if(!await authenticate(req))return reply(403,{error:'An operator session is required to run Hermes.'});
 if(active)return reply(409,{error:'Hermes is planning another mission. Try again when it finishes.'});
 active=true;
 try{
  let body='';
  for await(const chunk of req){
   body+=chunk;
   if(Buffer.byteLength(body)>4096)return reply(413,{error:'Mission prompt is too long.'});
  }
  let prompt;
  try{prompt=JSON.parse(body).prompt;}catch{return reply(400,{error:'Enter a mission prompt.'});}
  if(typeof prompt!=='string'||!prompt.trim()||prompt.length>500)return reply(400,{error:'Enter a mission prompt of up to 500 characters.'});
  const {ssh_port}=JSON.parse(await readFile(path.join(vm,'vm-02/config.json')));
  const plan=await new Promise((resolve,reject)=>{
   const child=execFile('ssh',['-o','ExitOnForwardFailure=yes','-R','__DGX_LOOPBACK__:19172:__DGX_LOOPBACK__:8007','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=6','-o','UserKnownHostsFile='+path.join(vm,'known_hosts'),'-i',path.join(vm,'vm_ed25519'),'-p',String(ssh_port),'__DGX_GUEST_USER_AT____DGX_LOOPBACK__','python3 ~/workloads/spaceflight-lab/hermes-mission.py --operator-route'],{timeout:110000,maxBuffer:16000},(error,stdout)=>{
    if(error)return reject(error);
    try{resolve(JSON.parse(stdout));}catch(error){reject(error);}
   });
   child.stdin.on('error',()=>{});child.stdin.end(prompt.trim());
  });
  return reply(200,plan);
 }catch{return reply(502,{error:'Hermes could not produce a mission plan. Try again shortly.'});}
 finally{active=false;}
}
module.exports={handle};
