const { readAgentLiveFeed } = require('./agent-live-feed')
'use strict'

const { randomBytes } = require('node:crypto')
const { pathToFileURL } = require('node:url')
const { agentRole, agentDisplayName } = require('./agent-roles')
const { taskIdFromWorkerJob } = require('./agent-activity')

const { OutputRate, outputShare } = require('./output-rate')

const COUNT_KEYS = ['input', 'output', 'reasoning', 'cacheRead', 'cacheWrite']

function counts(value = {}) {
  const result = {}
  for (const key of COUNT_KEYS) {
    const number = Number(key === 'reasoning' ? value?.reasoning ?? value?.thinking ?? value?.reasoning_tokens ?? value?.thinking_tokens : value?.[key])
    result[key] = Number.isSafeInteger(number) && number >= 0 ? number : 0
  }
  result.total = result.input + result.output
  return result
}

function agentIdentity(name) {
  const number = Number(String(name).match(/^hermes-(\d{2})$/)?.[1] || 0)
  return number >= 1 && number <= 96 ? `A${String(number).padStart(2, '0')}` : 'A??'
}

function newest(values) {
  return values.filter(Boolean).sort().at(-1) || null
}

function statusFor(runtime, activity) {
  if (String(runtime || '').toLowerCase() !== 'ready') return 'unavailable'
  if (activity?.working) return 'working'
  if (activity?.status === 'waiting') return 'waiting'
  if (activity?.status === 'blocked') {
    const note=String(activity.note||'');
    // Preserve genuine implementation failures and orphaned execution as red.
    const externalWait=activity.source!=='task-orphaned' && /(?:Deferred:|waiting (?:for|on)|awaiting |dependency not accepted|inference (?:stall|upstream unavailable|service unavailable)|host browser-check runner|cannot (?:find module|require).*playwright|preview build is stale|paused by manager)/i.test(note);
    return externalWait ? 'waiting' : 'blocked'
  }
  if (activity?.status === 'review') return 'review'
  if (activity?.status === 'assigned') return 'assigned'
  if (activity?.status === 'reserved') return 'reserved'
  return 'idle'
}

function currentWorkFor(status, activity, task) {
  if (['working', 'working-on-debt', 'assigned', 'review', 'waiting', 'blocked'].includes(status) && task?.title) return String(task.title).slice(0, 180)
  if (['working', 'working-on-debt', 'assigned', 'review', 'waiting', 'blocked', 'reserved'].includes(status) && activity?.title) {
    return String(activity.title).slice(0, 180)
  }
  if (status === 'unavailable') return 'Runtime is unavailable'
  if (status === 'review') return 'Awaiting review'
  if (status === 'assigned') return 'Waiting to claim assigned work'
  if (status === 'waiting') return 'Waiting for dependency or infrastructure'
  if (status === 'blocked') return 'Task is blocked'
  if (status === 'reserved') return 'Reserved for scoped work'
  return 'Waiting for work'
}

function safeJob(job, kind) {
  if (!job) return null
  const room = String(job.payload?.room || job.payload?.message?.room || '')
  return {
    id: String(job.jobId || '').slice(0, 160) || null,
    kind,
    activityKind: kind === 'worker' || job.payload?.reviewClaim?.taskId ? 'work' : job.payload?.message?.origin === 'operator' || /demo visitor|dashboard|operator/i.test(job.payload?.message?.sender || '') ? 'chat' : 'team-chat',
    taskId: kind === 'worker' ? taskIdFromWorkerJob(job) : job.payload?.reviewClaim?.taskId || null,
    executionStatus: kind === 'worker' ? 'running' : !job.progress?.startedAt ? 'queued' : ['blocked','failed','completed','cancelled'].includes(job.progress.status) ? 'stalled' : 'running',
    queuedAt: job.queuedAt || null,
    projectId: room.replace(/^swarm-project-/, '') || null,
  }
}

function activeJobFor(name, workerJobs, supervisorJobs) {
  const workers = workerJobs.filter(job => job?.payload?.sandboxName === name || job?.payload?.sandboxId === name)
  if (workers.length) return safeJob(workers.at(-1), 'worker')
  const matches = supervisorJobs.filter(job => !job.coalescedInto && job?.payload?.sandboxName === name)
    .sort((a, b) => Number(Boolean(b.progress?.startedAt)) - Number(Boolean(a.progress?.startedAt)) ||
      Date.parse(b.progress?.startedAt || b.queuedAt || '') - Date.parse(a.progress?.startedAt || a.queuedAt || ''))
  return safeJob(matches[0], name === 'hermes-01' ? 'project-lead' : 'supervisor')
}

function latestTaskFor(name, tasks, projectId, activity) {
  if (activity?.taskId && tasks[activity.taskId]?.projectId === projectId && tasks[activity.taskId]?.assignee === name) return tasks[activity.taskId]
  return Object.values(tasks).filter((task) => task?.assignee === name && (task.projectId || 'current') === projectId)
    .sort((left, right) => String(left.updatedAt || left.createdAt || '').localeCompare(String(right.updatedAt || right.createdAt || ''))).at(-1) || null
}

function usageFor(value, working) {
  const cumulative = value?.cumulative || { state: 'unavailable', counts: {} }
  const current = value?.currentTurn || { state: 'unavailable', counts: null }
  return {
    cumulative: { state: cumulative.state || 'unavailable', counts: counts(cumulative.counts), sampledAt: cumulative.sampledAt || null },
    currentTurn: {
      state: !working && value?.activeTurn ? 'stale' : current.state || 'unavailable',
      counts: current.counts ? counts(current.counts) : null,
      startedAt: current.startedAt || null,
      finishedAt: current.finishedAt || null,
    },
    source: {
      database: value?.source?.database || 'unavailable',
      directApi: value?.source?.directApi || 'unavailable',
      semantics: 'input-plus-output',
    },
  }
}

function aggregateUsage(agents) {
  const result = counts()
  let exactAgents = 0
  let reportedAgents = 0
  for (const agent of agents) {
    const cumulative = agent.tokens.cumulative
    if (cumulative.state === 'exact') exactAgents += 1
    if (cumulative.state !== 'unavailable') {
      reportedAgents += 1
      for (const key of COUNT_KEYS) result[key] += cumulative.counts[key]
    }
  }
  result.total = result.input + result.output
  return {
    state: exactAgents === agents.length ? 'exact' : reportedAgents ? 'partial' : 'unavailable',
    exactAgents,
    reportedAgents,
    expectedAgents: agents.length,
    counts: result,
  }
}

function taskMetadata(task) {
  if (!task) return null
  return {
    id: task.taskId || null,
    title: String(task.title || '').slice(0, 180) || null,
    status: task.status || null,
    projectId: task.projectId || 'current',
    createdAt: task.createdAt || null,
    updatedAt: task.updatedAt || null,
  }
}

function leaseMetadata(state, name, taskId, now) {
  const currentTime = Date.parse(now)
  return Object.entries(state.leases || {}).filter(([, lease]) =>
    lease?.agent === name && (!taskId || lease.taskId === taskId) &&
      (!lease.expiresAt || !Number.isFinite(currentTime) || (() => {
        const numeric = Number(lease.expiresAt)
        const expiresAt = Number.isFinite(numeric) ? numeric : Date.parse(lease.expiresAt)
        return !Number.isFinite(expiresAt) || expiresAt > currentTime
      })()),
  ).map(([leasedPath, lease]) => ({
    path: String(leasedPath).slice(0, 300),
    taskId: lease.taskId || null,
    expiresAt: lease.expiresAt || null,
  }))
}

function statusCounts(agents) {
  const result = { working: 0, 'working-on-debt': 0, waiting: 0, idle: 0, assigned: 0, review: 0, blocked: 0, reserved: 0, unavailable: 0 }
  for (const agent of agents) result[agent.status] = (result[agent.status] || 0) + 1
  return result
}

function buildAgentDashboardSnapshot({
  agentNames, sandboxes = [], activity = new Map(), state = {}, workerJobs = [], supervisorJobs = [], usage = new Map(),
  projectId = 'current', now = new Date().toISOString(),
}) {
  const sandboxByName = new Map(sandboxes.map((sandbox) => [sandbox.name, sandbox]))
  const tasks = state.tasks || {}
  const agents = agentNames.map((name) => {
    const runtime = sandboxByName.get(name)
    const current = activity.get(name) || null
    const job = activeJobFor(name, workerJobs, supervisorJobs)
    let status = job?.projectId === projectId && runtime?.phase === 'Ready' ? (job.executionStatus === 'running' ? 'working' : 'waiting') : statusFor(runtime?.phase || 'unavailable', current)
    const task = job?.taskId && tasks[job.taskId] || latestTaskFor(name, tasks, projectId, current)
    if(job?.kind==='worker' && task?.status && task.status!=='in_progress') status = task.status==='review' ? 'review' : 'waiting'
    if(status==='blocked'&&task?.techDebt&&!task.techDebt.resolvedAt&&task.status==='blocked')status='waiting'
    if (status === 'working' && job?.kind === 'worker' && task?.status === 'in_progress' &&
        task.assignee === name && (task.projectId || 'current') === projectId &&
        task.techDebt && !task.techDebt.resolvedAt) status = 'working-on-debt'
    const tokenState = usageFor(usage.get(name), ['working', 'working-on-debt'].includes(status))
    return {
      identity: agentIdentity(name),
      internalName: name,
      displayName: agentDisplayName(name),
      role: agentRole(name),
      status,
      activityKind: ['working', 'working-on-debt'].includes(status) ? job?.activityKind || 'work' : null,
      runtime: runtime?.phase || 'Unavailable',
      currentWork: currentWorkFor(status, current, task),
      projectId: current?.projectId || task?.projectId || job?.projectId || projectId,
      task: taskMetadata(task),
      job,
      leases: leaseMetadata(state, name, task?.taskId || current?.taskId, now),
      lastActivityAt: newest([
        current?.updatedAt, current?.queuedAt, task?.updatedAt, task?.createdAt, job?.queuedAt,
        tokenState.cumulative.sampledAt, usage.get(name)?.lastActivityAt,
      ]),
      tokens: tokenState,
    }
  })
  return {
    schemaId: 'swarm.agent-activity-dashboard/v1',
    projectId,
    refreshedAt: now,
    agents: agents.map(agent => ({ ...agent, outputShare: outputShare(agent, agents) })),
    status: statusCounts(agents),
    aggregateTokens: aggregateUsage(agents),
    semantics: {
      total: 'Input + output. Reasoning and cache counters are not re-added.',
      sources: 'Exact Hermes session DB + exact Hermes session DB + exact direct API usage.',
      scope: 'Usage since the last clean reset, including recorded direct API usage.',
      privacy: 'No prompts, responses, credentials, or raw logs are included.',
    },
  }
}

function compactTokens(value) {
  const n = Number(value || 0)
  if (n < 1000) return String(n)
  const unit = n >= 999950000 ? ['B', 1e9] : n >= 999950 ? ['M', 1e6] : ['K', 1e3]
  return (n / unit[1]).toFixed(1).replace(/\.0$/, '') + unit[0]
}

function dashboardHtml(nonce) {
  return require('node:fs').readFileSync(require('node:path').join(__dirname, 'agent-dashboard.html'), 'utf8')
    .replace('__FLOW_ROUTER__', require('./flow-router').routeFlow.toString()).replaceAll('__NONCE__', nonce).replace('__COMPACT__', compactTokens.toString())
    .replace('__TOKEN_PRICING__', JSON.stringify(require('./token-cost').tokenPricing))
    .replace('__TOKEN_COST__', require('./token-cost').estimateTokenCost.toString())
    .replace('__DAYS_TO_ROI__', require('./token-cost').estimateDaysToROI.toString())
}

class AgentDashboard {
  constructor({ vscode, context, loadSnapshot, loadProject }) {
    this.vscode = vscode
    this.context = context
    this.loadSnapshot = loadSnapshot
    this.loadProject = loadProject
    this.preview = new (require('./project-preview').ProjectPreview)()
    this.selectedAgent = null
    this.outputRate = new OutputRate()
    this.reset = new (require('./dashboard-reset').DashboardReset)({statusFile: require('node:path').join(require('node:os').homedir(), '.local/state/swarm-ide/dashboard-reset-status.json')})
    this.panel = null
    this.refreshing = false
    this.timer = null
  }

  show() {
    if (this.panel) { this.panel.reveal(this.vscode.ViewColumn.One); return }
    this.panel = this.vscode.window.createWebviewPanel('hermesSwarm.agentActivityDashboard', 'Agent Activity', this.vscode.ViewColumn.One, {
      enableScripts: true,
      retainContextWhenHidden: true,
    })
    const nonce = randomBytes(18).toString('base64')
    this.panel.webview.html = dashboardHtml(nonce)
    this.panel.webview.onDidReceiveMessage((message) => {
      if (message?.type === 'popoutPreview') {
        const uri=this.vscode.Uri.parse(`http://__DGX_LOOPBACK__:${this.preview.port}/preview-window`)
        Promise.resolve(this.vscode.env.asExternalUri ? this.vscode.env.asExternalUri(uri) : uri).then(url=>this.vscode.env.openExternal(url)).catch(error=>this.vscode.window.showWarningMessage(error.message))
      }
      if (message?.type === 'reset') {
        try { this.reset.start(message) } catch (error) { this.vscode.window.showWarningMessage(error.message) }
        this.panel?.webview.postMessage({ type: 'resetStatus', value: this.reset.status })
      }
      if (message?.type === 'feed' && this.selectedAgent) {
        Promise.resolve(this.loadProject?.()).then(project=>readAgentLiveFeed({agent:this.selectedAgent,projectId:project?.id,room:project?.room})).then(value=>this.panel?.webview.postMessage({type:'agentFeed',value})).catch(()=>{})
      }
      if (message?.type === 'select') {
        this.selectedAgent = /^A(?:0[1-9]|[12]\d|30)$/.test(message.identity || '') ? `hermes-${message.identity.slice(1)}` : null
        this.refresh(false)
      }
      if (message?.type === 'ready' || message?.type === 'refresh') this.refresh(true)
    }, null, this.context.subscriptions)
    this.panel.onDidDispose(() => {
      this.panel = null
      clearInterval(this.timer)
      this.timer = null
      this.preview.dispose()
    }, null, this.context.subscriptions)
    this.timer = setInterval(() => this.refresh(false), 3500)
    this.refresh(true)
  }

  async refresh(force = false) {
    if (!this.panel || this.refreshing) return
    if (!force && !this.panel.visible) return
    this.refreshing = true
    try {
      const [value, preview] = await Promise.all([
        this.loadSnapshot({ force, selectedAgent: this.selectedAgent }),
        this.preview.snapshot(await this.loadProject?.()),
      ])
      value.preview = preview
      value.outputRate = await this.outputRate.sample()
      value.reset = this.reset.status
      const project = await this.loadProject?.()
      value.agentFeed = await readAgentLiveFeed({agent:this.selectedAgent,projectId:value.projectId,room:project?.room})
      await this.panel.webview.postMessage({ type: 'snapshot', value })
    } catch (error) {
      if (force) this.vscode.window.showWarningMessage(`Agent activity dashboard could not refresh: ${error.message}`)
    } finally { this.refreshing = false }
  }

  dispose() {
    clearInterval(this.timer)
    this.preview.dispose()
    this.panel?.dispose()
  }
}

async function loadTelemetryModule(modulePath) {
  return await import(pathToFileURL(modulePath).href)
}

module.exports = { compactTokens, AgentDashboard, buildAgentDashboardSnapshot, dashboardHtml, loadTelemetryModule, agentIdentity, aggregateUsage, usageFor }
