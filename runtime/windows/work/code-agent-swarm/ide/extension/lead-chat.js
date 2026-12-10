'use strict'
const fs = require('node:fs/promises')
const path = require('node:path')
const { pathToFileURL } = require('node:url')
const { execFile } = require('node:child_process')
const { randomUUID } = require('node:crypto')
function dispatch(file, payload) {
  return new Promise((resolve, reject) => {
    const child = execFile(process.execPath, [file], { timeout: 150000, maxBuffer: 2 * 1024 * 1024, env: { ...process.env, SWARM_WORKER_CONCURRENCY: process.env.SWARM_WORKER_CONCURRENCY || '28', SWARM_NATIVE_HERMES_TURN_TIMEOUT_MS: process.env.SWARM_NATIVE_HERMES_TURN_TIMEOUT_MS || '900000', SWARM_HERMES_TURN_TIMEOUT_MS: process.env.SWARM_HERMES_TURN_TIMEOUT_MS || '900000', INTER_SANDBOX_CHAT_ASYNC_SUPERVISOR: payload.conversationOnly ? '0' : '1' } }, (error, stdout) => {
      const lines = String(stdout).trim().split('\n').reverse()
      let result
      for (const line of lines) { try { result = JSON.parse(line); break } catch {} }
      if (!error && !payload.conversationOnly && result?.status==='processed' && result.duplicate && !['failed','cancelled'].includes(result.priorStatus)) { resolve('Allen has already received this project request.'); return }
      if (error || result?.status !== 'processed' || !result.reply || /^(?:API call failed|Error:|Failed to connect|No response received)/i.test(result.reply.trim())) reject(new Error('Allen could not respond. Check the Hermes connection and try again.'))
      else resolve(payload.conversationOnly?result.reply:result.reply.replaceAll('hermes-01','Allen'))
    })
    child.stdin.end(JSON.stringify(payload))
  })
}
class LeadChat {
  constructor({ home, controllerRoot = path.join(home, 'openshell_controller'), core, requests, respond = dispatch } = {}) {
    this.requests=requests; this.home = home; this.controllerRoot = controllerRoot; this.core = core; this.respond = respond; this.pending = new Map(); this.failures = new Map()
  }
  async chatCore() { return this.core ||= await import(pathToFileURL(path.join(this.controllerRoot, 'scripts/inter-sandbox-chat-core.mjs')).href) }
  room(project) { return project.room + '-lead-chat' }
  async view(project) {
    const core = await this.chatCore(), store = await core.readStore()
    const privateMessages=store.rooms?.[this.room(project)]?.messages || [];const teamMessages=(store.rooms?.[project.room]?.messages||[]).filter(m=>['hermes-01','hermes-02'].includes(m.sender));const messages = [...privateMessages,...teamMessages].sort((a,b)=>Date.parse(a.at)-Date.parse(b.at)).filter(m => m.sender === 'Demo visitor' || ['hermes-01','hermes-02'].includes(m.sender)).slice(-40).map(m => ({ id: m.id, at: m.at, author:m.sender==='hermes-02'?'Mackenzie · Supervisor':'Allen · Project Lead', role: ['hermes-01','hermes-02'].includes(m.sender) ? (/^API call failed/i.test(m.message)?'error':'assistant') : 'user', text: m.message }))
    let paused = false
    try { await fs.access(path.join(this.home, '.local/state/swarm-ide/paused.json')); paused = true } catch {}
    return { projectId: project.id, name: 'Allen', role: 'Project Lead', messages, pending: this.pending.get(project.id) || null, error: this.failures.get(project.id) || null, paused }
  }
  async send(project, text, mode='ask') {
    if(!['ask','change','custom','wayfarer'].includes(mode))throw Object.assign(new Error('Choose a valid chat mode.'),{status:400})
    if(['custom','wayfarer'].includes(mode))return this.startProject(project,text,mode)

    if (!project?.id || !project.room) throw Object.assign(new Error('Select a project first.'), { status: 400 })
    if (typeof text !== 'string' || !text.trim() || text.length > 4000) throw Object.assign(new Error('Enter a message of up to 4,000 characters.'), { status: 400 })
    if (this.pending.has(project.id)) throw Object.assign(new Error('Allen is still responding to your last message.'), { status: 409 })
    if (/^\/goal(?:\s|$)/i.test(text.trim())) throw Object.assign(new Error('Use the project goal submission controls to start a workload.'), { status: 400 })
    const id = randomUUID(); this.pending.set(project.id, { id, startedAt: new Date().toISOString() }); this.failures.delete(project.id)
    try {
      const core = await this.chatCore(), room = this.room(project)
      // No broadcast/agent targets: this dedicated conversation must not be
      // picked up by the autonomous room dispatcher when work is resumed.
      const posted = await core.postChatMessage({ room, sender: 'Demo visitor', origin: 'operator', message: text.trim(), idempotencyKey: 'dashboard-chat-' + id })
      if (!posted.ok) throw new Error('Could not save your message.')
      let payload = { room, sandboxName: 'hermes-01', conversationOnly: true, projectContextRoom: project.room, message: posted.message }
      if(mode==='change'){
        try { await fs.access(path.join(this.home,'.local/state/swarm-ide/paused.json')); throw Object.assign(new Error('The project is paused. Resume it before sending an action request.'),{status:409}) } catch(error){if(error.code!=='ENOENT')throw error}
        const instruction='Operator request for the current project. Interpret the request: answer questions, coordinate changes or priorities, or investigate stalled work. Read the current plan, task board and relevant evidence; for recovery coordinate with Mackenzie and existing owners. Dispatch eligible work through the established workflow. Preserve completed work, QA and stage gates; do not duplicate active assignments or reset/start another project. For an actionable change, reuse matching work or call create_operator_change_task with this operator message ID and a stable workKey; return the actual task ID. Do not stop at chat delegation. Questions need an answer, not an invented task. Report the action taken or exact remaining blocker.';
        const handoff=await core.postChatMessage({room:project.room,sender:'Demo visitor',origin:'operator',message:instruction+'\n\nOperator: '+text.trim(),targetSandboxNames:['hermes-01'],idempotencyKey:'dashboard-action-'+id});
        if(!handoff.ok)throw new Error('Could not save the action request.');
        payload={room:project.room,sandboxName:'hermes-01',message:handoff.message};
      }
      this.respond(path.join(this.controllerRoot, 'scripts/inter-sandbox-chat-hermes-dispatch.mjs'), payload)
        .then(reply => core.postChatMessage({ room, sender: 'hermes-01', origin: 'sandbox', message: reply, idempotencyKey: 'dashboard-reply-' + id }))
        .catch(error => { this.failures.set(project.id, error.message) })
        .finally(() => { this.pending.delete(project.id) })
      return await this.view(project)
    } catch (error) { this.pending.delete(project.id); throw error }
  }
  async startProject(current, text, mode) {
    if(this.launching||this.pending.size)throw Object.assign(new Error('Allen is already processing a request.'),{status:409})
    if(!this.requests)throw Object.assign(new Error('Project launch is unavailable.'),{status:503})
    if(typeof text!=='string'||text.length>4000||/^\/goal(?:\s|$)/i.test(text.trim()))throw Object.assign(new Error('Enter a project brief of up to 4,000 characters.'),{status:400})
    this.launching=true
    let preparedId
    try {
      const {project,message}=await this.requests.prepare(mode,text)
      preparedId=project.id
      const core=await this.chatCore(),room=this.room(project),id=randomUUID()
      const visible=await core.postChatMessage({room,sender:'Demo visitor',origin:'operator',message:mode==='wayfarer'?'Start Wayfarer Demo'+(text.trim()?': '+text.trim():''):text.trim(),idempotencyKey:'dashboard-project-request-'+id})
      if(!visible.ok)throw new Error('Could not save the project request.')
      this.pending.set(project.id,{id,startedAt:new Date().toISOString()});this.failures.delete(project.id)
      // Dispatch the actual operator message to the native Lead, never perform
      // broker task mutations or impersonate the Lead from the dashboard.
      const posted=await core.postChatMessage({room:project.room,sender:'Demo visitor',origin:'operator',message,targetSandboxNames:['hermes-01'],idempotencyKey:'dashboard-project-handoff-'+id})
      if(!posted.ok)throw new Error('Could not save the Lead handoff.')
      const payload={room:project.room,sandboxName:'hermes-01',message:posted.message}
      this.requests.resume(project).then(()=>this.respond(path.join(this.controllerRoot,'scripts/inter-sandbox-chat-hermes-dispatch.mjs'),payload))
        .then(reply=>core.postChatMessage({room,sender:'hermes-01',origin:'sandbox',message:reply,idempotencyKey:'dashboard-project-receipt-'+id}))
        .catch(error=>{this.failures.set(project.id,error.message)})
        .finally(()=>{this.pending.delete(project.id)})
      return await this.view(project)
    }catch(error){if(preparedId)this.pending.delete(preparedId);throw error}finally{this.launching=false}
  }

}
module.exports = { LeadChat, dispatch }
