'use strict'
function teamFor(agent, paths = []) {
  if (['hermes-01', 'hermes-02'].includes(agent)) return 'Coordination'
  const scope = paths.join(' ')
  if (/styles\/|assets\/|src\/(navigation|accessibility|feedback)\//.test(scope)) return 'Design & Experience'
  if (/src\/(catalog|search|destinations|hotels|filters|activities|compare|categories|recent)\//.test(scope)) return 'Discovery'
  if (/src\/(favorites|itinerary|booking|pricing|budget|packing|travelers|share|notes)\//.test(scope)) return 'Trip Planning'
  if (/src\/(integration|contracts|currency|dates)\/|src\/app\.js|index\.html|tests\//.test(scope)) return 'Platform & Quality'
  return 'Available Developers'
}
class RecordedAgentRates {
  constructor({ now = Date.now } = {}) { this.now = now; this.samples = new Map(); this.epoch = null }
  sample(agents, epoch) {
    if (this.epoch !== epoch) { this.samples.clear(); this.rates=new Map(); this.epoch = epoch }
    const at = this.now()
    for (const agent of agents) {
      const counts = agent.tokens.cumulative
      let points = this.samples.get(agent.agentName || agent.name || agent.identity) || []
      const key = agent.agentName || agent.name || agent.identity
      const latest = points.at(-1)
      if (counts.state === 'unavailable') { agent.outputRate = { state: 'unavailable', value: null }; continue }
      // Hermes/provider output includes reasoning as a subset. Never add it twice.
      // Reasoning-only reports still contribute when a provider omits headline output.
      const reasoning = Number(counts.counts.reasoning ?? counts.counts.thinking ?? 0) || 0
      const output = Math.max(Number(counts.counts.output) || 0, reasoning)
      if (latest && output < latest.output) { agent.outputRate = this.rates?.get(key) || {state:"warming",value:null}; continue }
      points.push({ at, output, reasoning });
      // Retain the predecessor of the window, even when collection takes longer than it.
      while (points.length > 2 && points[1].at <= at - 10000) points.shift()
      this.samples.set(key, points)
      const first = points[0], elapsed = at - first.at, delta = output - first.output
      agent.outputRate = { state: elapsed < 5000 ? 'warming' : 'recorded', value: elapsed >= 5000 ? delta * 1000 / elapsed : null, reasoningValue: elapsed >= 5000 ? Math.max(0, reasoning - first.reasoning) * 1000 / elapsed : null, includesReasoning: true, windowSeconds: elapsed / 1000 }
      this.rates ||= new Map(); this.rates.set(key,agent.outputRate)
    }
  }
}
module.exports = { teamFor, RecordedAgentRates }
