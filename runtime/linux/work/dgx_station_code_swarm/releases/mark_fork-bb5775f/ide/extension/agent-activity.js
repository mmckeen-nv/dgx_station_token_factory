function latestProjectTasksByAssignee(tasks, projectId) {
  const latest = new Map()
  for (const task of Array.isArray(tasks) ? tasks : []) {
    if ((task?.projectId || 'current') !== projectId || !task?.assignee) continue
    const current = latest.get(task.assignee)
    if (!current || String(task.updatedAt || '').localeCompare(String(current.updatedAt || '')) > 0) {
      latest.set(task.assignee, task)
    }
  }
  return latest
}

function taskIdFromWorkerJob(job) {
  const message = job?.payload?.message || {}
  const keyMatch = String(message.idempotencyKey || '').match(/^swarm-assignment:(task-\d+):/)
  if (keyMatch) return keyMatch[1]
  return String(message.message || '').match(/\b(?:Assignment|Continue)\s+(task-\d+)\b/i)?.[1] || null
}

function taskActivityFor(task, {
  hasLiveExecution = false, activePaths = [], nowMs = Date.now(), launchGraceMs = 120_000,
} = {}) {
  if (!task) return null
  const entry = {
    source: 'task', taskId: task.taskId, title: task.title, status: task.status,
    note: task.note, paths: activePaths, updatedAt: task.updatedAt, projectId: task.projectId,
  }
  if (task.status === 'in_progress' && (activePaths.length || hasLiveExecution)) {
    return { ...entry, working: true }
  }
  if (task.status === 'in_progress') {
    const updatedAt = Date.parse(task.updatedAt || '')
    const starting = Number.isFinite(updatedAt) && nowMs - updatedAt <= launchGraceMs
    return {
      ...entry,
      source: starting ? 'task-starting' : 'task-orphaned',
      status: starting ? 'assigned' : 'blocked',
      working: false,
      note: starting
        ? 'Worker dispatch is starting; no live execution has been observed yet.'
        : `Task claims in_progress but has no live Worker execution.${task.note ? ` Last task note: ${task.note}` : ''}`,
    }
  }
  return ['assigned', 'blocked', 'review'].includes(task.status) ? { ...entry, working: false } : null
}

function activeWorkerJobsByAssignee(jobs, tasks, activeProjectId) {
  const taskById = new Map((Array.isArray(tasks) ? tasks : []).map((task) => [task?.taskId, task]))
  const active = new Map()
  for (const job of Array.isArray(jobs) ? jobs : []) {
    const assignee = job?.payload?.sandboxName
    if (!/^hermes-\d{2}$/.test(assignee || '')) continue
    const taskId = taskIdFromWorkerJob(job)
    const task = taskById.get(taskId)
    const room = job?.payload?.room || job?.payload?.message?.room || ''
    const projectId = task?.projectId || String(room).replace(/^swarm-project-/, '') || 'unknown'
    // A live systemd unit can be either executing or waiting on the global
    // admission-slot flock.  The durable coordinator task state is what
    // distinguishes those cases; the unit's presence alone does not mean the
    // model is actively working.
    const status = task?.status || 'in_progress'
    const entry = {
      source: 'worker-job', working: status === 'in_progress', status,
      taskId: taskId || undefined, title: task?.title || 'Active worker job', note: task?.note || '',
      paths: Array.isArray(task?.paths) ? task.paths : [], projectId,
      crossProject: projectId !== activeProjectId, queuedAt: job?.queuedAt || '',
    }
    const current = active.get(assignee)
    if (!current || String(entry.queuedAt).localeCompare(String(current.queuedAt)) > 0) active.set(assignee, entry)
  }
  return active
}

function workerJobIdsFromUnitList(output) {
  const ids = new Set()
  for (const match of String(output || '').matchAll(/\bswarm-worker-(hermes-\d{2}-[a-z0-9][a-z0-9-]*)\.service\b/g)) ids.add(match[1])
  return ids
}

function supervisorFailureRelevant(job, state, projectId) {
  const tasks = Object.values(state?.tasks || {})
  if (!tasks.length) return true
  const roomProject = String(job?.payload?.room || job?.payload?.message?.room || '').replace(/^swarm-project-/, '')
  const scopedProject = projectId || roomProject || 'current'
  const message = String(job?.payload?.message?.message || '')
  const taskIds = [...new Set(message.match(/\btask-\d+\b/g) || [])]
  const unresolved = new Set(['open', 'assigning', 'assigned', 'in_progress', 'blocked', 'review'])
  if (taskIds.length) {
    return taskIds.some((taskId) => {
      const task = state.tasks?.[taskId]
      return task && (task.projectId || 'current') === scopedProject && unresolved.has(task.status)
    })
  }
  return tasks.some((task) => (task?.projectId || 'current') === scopedProject && unresolved.has(task.status))
}

function supervisorRecoveryDisposition(activity) {
  if (!activity || !['blocked', 'recovery'].includes(activity.status)) return 'resolved'
  if (activity.jobId) return 'proposal'
  return activity.status === 'blocked' ? 'watchdog-pending' : 'resolved'
}

module.exports = { activeWorkerJobsByAssignee, latestProjectTasksByAssignee, supervisorFailureRelevant, supervisorRecoveryDisposition, taskActivityFor, taskIdFromWorkerJob, workerJobIdsFromUnitList }
