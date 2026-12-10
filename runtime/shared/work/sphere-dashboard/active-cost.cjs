'use strict';
const fs=require('node:fs/promises');
// Read the full ledger once per cost period, then only appended records.
function createActiveCost(file){
 let key,offset=0,remainder='',inode,counts,first,chain=Promise.resolve();
 async function read(start){
  const f=await fs.open(file,'r');try{
   const stat=await f.stat();
   if(key!==start||inode!==stat.ino||stat.size<offset){key=start;inode=stat.ino;offset=0;remainder='';counts={input:0,output:0,cachedInput:0,cacheKnownInput:0};first=null;}
   const cutoff=start?Date.parse(start):0;
   while(offset<stat.size){
    const buffer=Buffer.alloc(Math.min(65536,stat.size-offset));const {bytesRead}=await f.read(buffer,0,buffer.length,offset);if(!bytesRead)break;offset+=bytesRead;
    const lines=(remainder+buffer.toString('utf8',0,bytesRead)).split('\n');remainder=lines.pop();
    for(const line of lines){let row;try{row=JSON.parse(line);}catch{continue;}
     const at=Number(row.finished_at)*1000,input=row.usage?.prompt_tokens,output=row.usage?.completion_tokens;
     if(!row.ok||!Number.isFinite(at)||at<cutoff||![input,output].every(n=>Number.isFinite(n)&&n>=0))continue;
     const cache=row.usage?.prompt_tokens_details?.cached_tokens;
     if(Number.isFinite(cache)&&cache>=0&&cache<=input){counts.cachedInput+=cache;counts.cacheKnownInput+=input;}
     counts.input+=input;counts.output+=output;first=first===null?at:Math.min(first,at);
    }
   }
   return {state:'partial',counts:{...counts},startedAt:start||(first!==null?new Date(first).toISOString():null)};
  }finally{await f.close();}
 }
 return {since(start=null){const next=chain.then(()=>read(start));chain=next.catch(()=>{});return next;}};
}
module.exports={createActiveCost};
