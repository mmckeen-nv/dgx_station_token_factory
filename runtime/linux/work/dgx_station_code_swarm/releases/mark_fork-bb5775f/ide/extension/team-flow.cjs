'use strict'
const {createHash}=require('node:crypto')
function teamFlow({state={},messages=[],organization,projectId,commits=[]}) {
 const people=new Map(),out=[]
 if(!organization)return out
 people.set(organization.lead,{parent:null});people.set(organization.supervisor,{parent:organization.lead})
 for(const g of organization.groups) {people.set(g.manager,{parent:organization.lead});for(const t of g.teams){people.set(t.manager,{parent:g.manager,qa:t.qa});for(const a of [t.qa,...t.developers])people.set(a,{parent:t.manager,qa:t.qa})}}
 const add=(id,at,kind,from,to,label)=>{if(!from||!to||from===to||![from,to].every(a=>people.has(a)||['files','git','comfy'].includes(a))||!Number.isFinite(Date.parse(at)))return;out.push({id,at,kind,from,to,label:String(label||'').slice(0,160)})}
 for(const e of state.events||[]) {
  if(e.projectId!==projectId)continue
  const t=state.tasks?.[e.taskId],id='event:'+createHash('sha256').update(JSON.stringify(e)).digest('hex').slice(0,20),owner=e.assignee||t?.assignee,reviewer=t?.reviewer||people.get(owner)?.qa
  if(e.type==='task.assigned')add(id,e.at,'packet',e.agent,e.assignee,e.taskId+' · assigned')
  if(e.type==='task.updated'&&e.status==='review')add(id,e.at,'submission',e.agent,reviewer,e.taskId+' · code submitted')
  if(e.type==='task.updated'&&e.status==='blocked')add(id,e.at,'blocker',e.agent,people.get(e.agent)?.parent,e.taskId+' · blocked')
  if(e.type==='task.review_repair_required')add(id,e.at,'blocker',e.reviewer,owner,e.taskId+' · changes requested')
  if(e.type==='task.review_accepted')add(id,e.at,'approved',e.reviewer,owner,e.taskId+' · QA accepted')
  if(e.type==='image.requested')add(id,e.at,'image',e.agent,'comfy',e.taskId+' · image requested')
  if(e.type==='image.generated')add(id,e.at,'image','comfy',e.agent,e.taskId+' · image ready')
  if(e.type==='image.failed')add(id,e.at,'blocker','comfy',e.agent,e.taskId+' · image generation failed')
  if(e.type==='file.written')add(id,e.at,'saved',e.agent,'files',String(e.path||'').split(':').slice(1).join(':')+' · saved')
 }
 for(const m of messages){const text=m.message||m.text||'',from=m.sender;if(!people.has(from))continue;const packet=/^Work packet /.test(text),block=/^(?:BLOCKER\s*:|BLOCKED\s*:|REJECTED\s*:|TAKEOVER\s+task-|Packet\s+\S+\s+blocked\s*:)/i.test(text.trim());if(/^(Assignment |task-\d+ (entered review|review outcome))/.test(text))continue;let targets=m.targets?.sandboxNames||[];if(!targets.length&&block)targets=[people.get(from)?.parent];for(const to of targets)add('chat:'+m.id+':'+to,m.at||m.createdAt||new Date(Number(m.id.split('-')[0])).toISOString(),packet?'packet':block?'blocker':'chat',from,to,text)}
 for(const c of commits)add('commit:'+c.hash,c.at,'commit','files','git',c.hash.slice(0,7)+' · '+c.subject)
 return out.sort((a,b)=>Date.parse(a.at)-Date.parse(b.at)||a.id.localeCompare(b.id)).slice(-120)
}
module.exports={teamFlow}
