'use strict';
const {constants, promises:fs}=require('node:fs');
const path=require('node:path');
const root=path.join(__dirname,'../airfoil-lab');
const field=path.join(root,'workspace/pressure.png');

async function worker(){
 const row={id:'cfd-01',runtime:'Hermes',viewKind:'native-runtime',displayName:'Airfoil CFD Lab',
   title:'Airfoil CFD Lab',url:'/native-entry?id=hermes-06',status:'delayed',available:true,
   task:'NACA 0012 external aerodynamics',currentWork:'Waiting for the airfoil worker',telemetryStale:true};
 try{
  const {updated,status,turns}=JSON.parse(await fs.readFile(path.join(root,'status.json'),'utf8'));
  if(Date.now()/1000-updated<30 && ['starting','working','paused','blocked','cooldown'].includes(status)){
   Object.assign(row,{status,turns,telemetryStale:false,currentWork:'Hermes · SU2 · '+status});
  }
 }catch{}
 try{
  const stat=await fs.lstat(field);
  if(stat.isFile())row.fieldVersion=Math.floor(stat.mtimeMs);
 }catch{}
 return row;
}

async function handle(req,res,url){
 res.setHeader('Cache-Control','no-store');
 res.setHeader('X-Content-Type-Options','nosniff');
 if(req.method!=='GET'){res.writeHead(405);res.end();return;}
 if(url.pathname==='/airfoil/'){
  res.setHeader('Content-Type','text/html;charset=utf-8');
  res.end(await fs.readFile(path.join(__dirname,'public/airfoil.html')));
  return;
 }
 if(url.pathname==='/airfoil/status'){
  res.setHeader('Content-Type','application/json');
  res.end(JSON.stringify(await worker()));
  return;
 }
 if(url.pathname==='/airfoil/pressure.png'){
  let file;
  try{
   file=await fs.open(field,constants.O_RDONLY|constants.O_NOFOLLOW|constants.O_NONBLOCK);
   const info=await file.stat();
   if(info.isFile() && info.size>8 && info.size<12*1024*1024){
    const data=await file.readFile();
    if(data.readUInt32BE(0)===0x89504e47){
     res.setHeader('Content-Type','image/png');
     res.end(data);
     return;
    }
   }
  }catch{}finally{await file?.close();}
 }
 res.writeHead(404);res.end();
}
module.exports={worker,handle};
