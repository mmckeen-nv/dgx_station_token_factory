'use strict'
const fs = require('node:fs/promises')
const path = require('node:path')
const { promisify } = require('node:util')
const { execFile } = require('node:child_process')
const execFileAsync = promisify(execFile)
const ANSI = /\u001b\[[0-9;]*m/g
const { activeWorkerJobsByAssignee, latestProjectTasksByAssignee, supervisorFailureRelevant, taskActivityFor, workerJobIdsFromUnitList } = require('./agent-activity')
const { PROJECT_LEAD, SUPERVISOR } = require('./agent-roles')
function shortActivityText(value, limit = 420) {
  const text = String(value || '').replace(/\s+/g, ' ').trim()
  return text.length > limit ? text.slice(0, limit - 1) + '…' : text
}
function parseSandboxList(output) {
  return String(output || '')
    .replace(ANSI, '')
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter((line) => /^hermes-\d{2}\s/.test(line))
    .map((line) => {
      const fields = line.split(/\s{2,}/)
      return {
        name: fields[0],
        created: fields[1] || '',
        phase: fields[2] || 'Unknown',
      }
    })
    .sort((left, right) => left.name.localeCompare(right.name))
}

function dashboardPort(name) {
  const number = Number.parseInt(String(name).replace(/^hermes-/, ''), 10)
  if (number === 1) return 18789
  if (number >= 2 && number <= 10) return 18789 + number
  if (number >= 11 && number <= 96) return 18800 + number
  return null
}

async function readJson(pathname, fallback) {
  try {
    return JSON.parse(await fs.readFile(pathname, 'utf8'))
  } catch {
    return fallback
  }
}

async function readTail(pathname, maxBytes = 2 * 1024 * 1024) {
  let handle
  try {
    handle = await fs.open(pathname, 'r')
    const stats = await handle.stat()
    const length = Math.min(stats.size, maxBytes)
    const buffer = Buffer.alloc(length)
    await handle.read(buffer, 0, length, stats.size - length)
    return buffer.toString('utf8')
  } catch {
    return ''
  } finally {
    await handle?.close()
  }
}

async function readActiveSupervisorJobs(directory, { includeTerminalFailure = true, state = null, projectId = '', execute = execFileAsync, readRecord = readJson } = {}) {
  try {
    const { stdout } = await execute('systemctl', [
      '--user', 'list-units', '--state=active,activating,deactivating,reloading',
      '--plain', '--no-legend', 'swarm-supervisor-*',
    ], { timeout: 5000, maxBuffer: 1024 * 1024 })
    const live = new Set(String(stdout || '').split(/\r?\n/).map((line) => {
      const unit = line.trim().split(/\s+/)[0] || ''
      return unit.startsWith('swarm-supervisor-') && unit.endsWith('.service')
        ? unit.slice('swarm-supervisor-'.length, -'.service'.length)
        : ''
    }).filter(Boolean))
    // The activity dashboard needs live jobs, not archived payloads.
    // Query service liveness first; only explicit recovery views scan history.
    const names = includeTerminalFailure ? await fs.readdir(directory) : []
    const jobIds = includeTerminalFailure
      ? [...new Set([...live,...names.map(name=>name.match(/^(.*)\.(?:queued|failed|done)\.json$/)?.[1]).filter(Boolean)])]
      : [...live]
    const records = (await Promise.all(jobIds.map(async (jobId) => {
      const [queued, failed, done, recovered, claim, progress] = await Promise.all([
        readRecord(path.join(directory, `${jobId}.queued.json`), null),
        readRecord(path.join(directory, `${jobId}.failed.json`), null),
        readRecord(path.join(directory, `${jobId}.done.json`), null),
        readRecord(path.join(directory, `${jobId}.recovered.json`), null),
        readRecord(path.join(directory, `${jobId}.recovery-claim.json`), null),
        readRecord(path.join(directory, `${jobId}.progress.json`), null),
      ])
      const terminal = failed || done
      const job = queued || (terminal ? {
        jobId,
        queuedAt: terminal.payload?.message?.at || terminal.finishedAt || '',
        payload: terminal.payload,
      } : null)
      return job ? { job: progress ? { ...job, progress } : job, failed, done, recovered, claim,
        finishedAt: terminal?.finishedAt || '' } : null
    }))).filter(Boolean)
    const jobs = records.map((record) => record.job)
    const liveJobs = jobs.filter((job) => live.has(job.jobId) && !job.coalescedInto).sort((a, b) =>
      Date.parse(b.startedAt || b.queuedAt || '') - Date.parse(a.startedAt || a.queuedAt || ''))
    if (liveJobs.length) return liveJobs
    const newest = records.filter((record) => record.failed || record.done)
      .sort((a, b) => Date.parse(b.finishedAt) - Date.parse(a.finishedAt))[0]
    return includeTerminalFailure && newest?.failed && !newest.recovered && !newest.claim &&
      supervisorFailureRelevant(newest.job, state, projectId)
      ? [{ ...newest.job, terminalFailure: newest.failed }]
      : []
  } catch {
    // Never offer a destructive Supervisor retry when the IDE cannot prove
    // which exact transient unit is still live.
    return []
  }
}

async function readActiveWorkerJobs(directory) {
  try {
    const names = (await fs.readdir(directory)).filter((name) => name.endsWith('.queued.json')).sort()
    const jobs = (await Promise.all(names.map((name) => readJson(path.join(directory, name), null)))).filter(Boolean)
    try {
      const { stdout } = await execFileAsync('systemctl', [
        '--user', 'list-units', '--state=active,activating,deactivating,reloading',
        '--plain', '--no-legend', 'swarm-worker-*',
      ], { timeout: 5000, maxBuffer: 1024 * 1024 })
      const live = workerJobIdsFromUnitList(stdout)
      return jobs.filter((job) => live.has(job.jobId))
    } catch {
      // Conservatively retain queued jobs if liveness itself is unavailable;
      // this prevents the IDE from presenting a genuinely busy worker as idle.
      return jobs
    }
  } catch {
    return []
  }
}

function parseDispatchActivity(log) {
  const active = new Map()
  const dispatchOwners = new Map()
  for (const line of String(log || '').split(/\r?\n/)) {
    if (!line.includes('[inter-sandbox-chat-sidecar]')) continue
    const event = line.match(/\bevent=([^\s]+)/)?.[1]
    const messageId = line.match(/\bmessageId=("(?:[^"\\]|\\.)*")/)?.[1]
    const sandboxId = line.match(/\bsandboxId=("(?:[^"\\]|\\.)*")/)?.[1]
    const sandboxName = line.match(/\bsandboxName=("(?:[^"\\]|\\.)*")/)?.[1]
    if (!messageId || !sandboxId) continue
    let id; let sandbox
    try { id = JSON.parse(messageId); sandbox = JSON.parse(sandboxId) } catch { continue }
    const dispatchId = `${id}:${sandbox}`
    if (event === 'dispatch-start' && sandboxName) {
      let name
      try { name = JSON.parse(sandboxName) } catch { continue }
      dispatchOwners.set(dispatchId, name)
      active.set(name, { source: 'chat', title: 'Handling operator message', messageId: id })
    } else if (event === 'dispatch-complete' || event === 'dispatch-failed') {
      const name = dispatchOwners.get(dispatchId)
      if (name) active.delete(name)
    }
  }
  return active
}

async function loadAgentActivity(config, project = {}) {
  const projectId = project.id || 'current'
  const state = await readJson(config.coordinatorState, { tasks: {}, leases: {} })
  const [log, supervisorJobs, workerJobs] = await Promise.all([
    readTail(config.controllerLog),
    readActiveSupervisorJobs(config.supervisorJobs, { includeTerminalFailure: false, state, projectId }),
    readActiveWorkerJobs(config.workerJobs),
  ])
  const activity = parseDispatchActivity(log)
  const latestTasks = latestProjectTasksByAssignee(Object.values(state.tasks || {}), projectId)
  const liveWorkerActivity = activeWorkerJobsByAssignee(workerJobs, Object.values(state.tasks || {}), projectId)
  for (const [name, entry] of activity) {
    if (/^hermes-(?:0[3-9]|[1-8][0-9]|9[0-6])$/.test(name) && !liveWorkerActivity.has(name)) activity.delete(name)
  }
  for (const [name, entry] of liveWorkerActivity) activity.set(name, entry)
  const leases = Object.entries(state.leases || {})
  const now = Date.now()
  for (const [assignee, task] of latestTasks) {
    if (!/^hermes-\d{2}$/.test(assignee)) continue
    const paths = leases
      .filter(([, lease]) => lease.taskId === task.taskId && lease.agent === assignee &&
        (!lease.expiresAt || Date.parse(lease.expiresAt) > now))
      .map(([leasedPath]) => leasedPath)
    const entry = taskActivityFor(task, {
      hasLiveExecution: liveWorkerActivity.get(assignee)?.working === true,
      activePaths: paths,
      nowMs: now,
    })
    if (entry) activity.set(assignee, entry)
  }
  for (const [name, entry] of activity) {
    if (entry.source === 'chat') activity.set(name, { ...entry, working: true })
  }
  for (const [name, reservation] of Object.entries(state.reservations || {})) {
    if (!activity.has(name)) activity.set(name, { source: 'reservation', status: 'reserved', title: reservation.purpose, note: `Reserved by ${reservation.owner}` })
  }
  // Task history is scoped to the selected project, but worker occupancy is
  // global. A durable queued job means the worker must not appear idle or be
  // offered for new work when another project owns it.
  for (const [name, entry] of liveWorkerActivity) {
    activity.set(name, entry)
  }
  const projectJobs = supervisorJobs.filter((job) => (job.payload?.room || job.payload?.message?.room) === (project.room || 'swarm-ide'))
  const seenCoordinators = new Set()
  projectJobs.sort((a,b) => Number(Boolean(b.progress?.startedAt)) - Number(Boolean(a.progress?.startedAt)) ||
    Date.parse(b.progress?.startedAt || b.queuedAt) - Date.parse(a.progress?.startedAt || a.queuedAt))
  for (const job of projectJobs) {
    const coordinator = job.payload?.sandboxName || job.payload?.sandboxId
    if (!coordinator || seenCoordinators.has(coordinator)) continue
    seenCoordinators.add(coordinator)
    const ageMs = Math.max(0, Date.now() - Date.parse(job.progress?.startedAt || job.queuedAt || new Date().toISOString()))
    const status = job.terminalFailure
      ? 'recovery'
      : !job.progress?.startedAt ? 'waiting'
      : ['degraded', 'blocked'].includes(job.progress?.status)
      ? job.progress.status
      : ageMs >= 120000 ? 'blocked' : ageMs >= 60000 ? 'degraded' : 'in_progress'
    activity.set(coordinator, {
      source: 'supervisor-job', working: !['blocked', 'recovery', 'waiting'].includes(status), status, jobId: job.jobId,
      title: `Supervisor job ${job.jobId || 'running'}`,
      note: status === 'recovery'
        ? `The previous Supervisor turn failed at ${job.terminalFailure.finishedAt}. Mackenzie is idle; review one bounded recovery if the underlying work remains unresolved.`
        : status === 'blocked'
          ? `No completed result for 120 seconds. Review one bounded retry before the 180-second hard deadline.`
        : status === 'degraded'
          ? `No completed result for ${Math.floor(ageMs / 1000)}s; last output ${job.progress?.lastOutputAt || 'not observed'}; hard deadline ${job.progress?.deadlineAt || '180s'}.`
          : shortActivityText(job.payload?.message?.message, 240),
    })
  }
  return activity
}

module.exports = { parseSandboxList, dashboardPort, readJson, readTail, readActiveSupervisorJobs, readActiveWorkerJobs, parseDispatchActivity, loadAgentActivity }
