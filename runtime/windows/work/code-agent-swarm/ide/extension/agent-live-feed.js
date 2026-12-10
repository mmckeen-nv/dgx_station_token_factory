'use strict'
const fs=require('node:fs/promises'),path=require('node:path'),os=require('node:os')
const {agentDisplayName}=require('./agent-roles')
const pattern=/^hermes-(0[1-9]|[1-8][0-9]|9[0-6])$/
async function readJson(file,fallback){try{return JSON.parse(await fs.readFile(file,'utf8'))}catch{return fallback}}
async function tail(file){let h;try{h=await fs.open(file,'r');const s=await h.stat(),size=Math.min(s.size,512*1024),b=Buffer.alloc(size);await h.read(b,0,size,s.size-size);let text=b.toString();if(s.size>size)text=text.slice(text.indexOf('\n')+1);return text}catch{return ''}finally{await h?.close()}}
async function readAgentLiveFeed({agent,projectId,room,home=os.homedir(),directory=path.join(home,'.local/state/swarm-agent-output')}={}){
 if(!pattern.test(agent||''))return null
 const ledger=await readJson(path.join(home,'.local/state/swarm-agent-activity/token-usage.json'),{}),resetAt=Date.parse(ledger.resetAt||'')||0
 const raw=await tail(path.join(directory,agent+'.jsonl')),events=[]
 for(const line of raw.split('\n')){let e;try{e=JSON.parse(line)}catch{continue}
  if(e.agent!==agent||e.projectId!==projectId||!['code','output'].includes(e.kind)||typeof e.text!=='string'||!e.text.trim()||Date.parse(e.at)<resetAt)continue
  events.push({id:e.id,at:e.at,kind:e.kind,taskId:e.taskId,path:e.path,text:e.text.slice(0,48000),truncated:!!e.truncated})
 }
 const stream=await readJson(path.join(directory,agent+'.stream.json'),{events:[]})
 for(const e of stream.events||[]){if(e.agent!==agent||e.projectId!==projectId||e.kind!=='code'||typeof e.text!=='string'||!e.text.trim()||Date.parse(e.at)<resetAt)continue;if(events.some(saved=>saved.kind==='code'&&saved.path===e.path&&Date.parse(saved.at)>=Date.parse(e.at)))continue;events.push({...e,text:e.text.slice(0,48000)})}
 const chat=await readJson(path.join(home,'.nemoclaw-dashboard/inter-sandbox-chat.json'),{rooms:{}})
 for(const m of chat.rooms?.[room]?.messages||[]){
  const sender=String(m.sender||''),targets=m.targets?.sandboxNames||[]
  // Actual agent conversation, not operator prompts or unaddressed input context.
  if(m.origin!=='sandbox'||!pattern.test(sender)||!(sender===agent||targets.includes(agent))||typeof m.message!=='string'||Date.parse(m.at)<resetAt)continue
  events.push({id:'chat-'+m.id,at:m.at,kind:'chat',sender,senderName:agentDisplayName(sender),targets:targets.filter(n=>pattern.test(n)).map(n=>({agent:n,name:agentDisplayName(n)})),text:m.message.slice(0,16000)})
 }
 events.sort((a,b)=>Date.parse(a.at)-Date.parse(b.at)||String(a.id).localeCompare(String(b.id)))
 return {agent,projectId,sampledAt:new Date().toISOString(),events:events.slice(-100),state:events.length?'live':'empty'}
}
module.exports={readAgentLiveFeed}
